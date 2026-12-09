"""Lógica de negocio de lotes hacia Corea: armado automático, Ministerio de Salud y retiro con FedEx."""
import csv
import io
import os
import uuid
import logging
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from src.adapters.fedex import FedEx, get_fedex
from src.adapters.ministerio_salud import MinisterioSalud, get_ministerio_salud
from src.core.almacenamiento import service as almacenamiento
from src.core.common.errors import ApiError
from src.core.enums import EstadoEstudio, EstadoLote, TipoAviso
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Estudio, Lote, Paciente, Usuario
from src.core.turnos.calendario import (
    HORA_APERTURA,
    HORA_CIERRE,
    ZONA_ARGENTINA,
    es_dia_habil,
    feriados_entre,
)
from src.core.avisos import service as avisos_service
from src.core.avisos.mail_service import MailSender

logger = logging.getLogger(__name__)
TAMANO_LOTE = 10
DIRECCION_CENTRAL_DEFECTO = "Laboratorio Central, La Plata, Buenos Aires"


def _generar_csv_lote(session: Session, estudios: list[Estudio]) -> bytes:
    """Genera el CSV con los pacientes del lote para enviar al Ministerio de Salud."""
    salida = io.StringIO()
    writer = csv.writer(salida)
    writer.writerow(["estudio_id", "dni", "apellido", "nombre", "fecha_nacimiento", "es_pompe_urgente"])

    for estudio in estudios:
        paciente = session.get(Paciente, estudio.paciente_id)
        usuario = session.get(Usuario, estudio.paciente_id)
        writer.writerow([
            str(estudio.id),
            paciente.dni if paciente else "",
            usuario.apellido if usuario else "",
            usuario.nombre if usuario else "",
            paciente.fecha_nacimiento.isoformat() if paciente else "",
            "si" if estudio.es_pompe_urgente else "no",
        ])

    return salida.getvalue().encode("utf-8")


def intentar_armar_lotes(
    session: Session,
    ministerio: MinisterioSalud | None = None,
    *,
    hacer_commit: bool = False,
) -> list[Lote]:
    
    """Arma y sella automáticamente lotes con los estudios en "esperando_armado_lote".
    -caso normal: agrupa 10 muestras.
    -caso de urgencia Pompe (menores de 4 meses): arma lote en el momento con todas las muestras disponibles (hasta 10).
    """
    disponibles = list(
        session.scalars(
            select(Estudio)
            .where(
                Estudio.estado == EstadoEstudio.esperando_armado_lote,
                Estudio.lote_id.is_(None),
            )
            .order_by(Estudio.es_pompe_urgente.desc(), Estudio.created_at.asc())
            .with_for_update()
        )
    )

    lotes_creados: list[Lote] = []
    if not disponibles:
        return lotes_creados

    ministerio = ministerio or get_ministerio_salud()

    while len(disponibles) >= TAMANO_LOTE or any(e.es_pompe_urgente for e in disponibles):
        muestras = disponibles[:TAMANO_LOTE]
        disponibles = disponibles[TAMANO_LOTE:]
        es_urgente = any(e.es_pompe_urgente for e in muestras)

        lote = Lote(
            estado=EstadoLote.esperando_autorizacion_ministerio,
            es_urgente=es_urgente,
        )
        session.add(lote)
        session.flush()

        for estudio in muestras:
            estudio.lote_id = lote.id

        csv_bytes = _generar_csv_lote(session, muestras)
        lote.csv_url = almacenamiento.guardar(session, csv_bytes, "text/csv", f"lote-{lote.id}.csv")

        pdf_bytes = ministerio.autorizar_lote(lote.id, csv_bytes, len(muestras))
        lote.autorizacion_pdf_url = almacenamiento.guardar(
            session, pdf_bytes, "application/pdf", f"autorizacion-ministerio-{lote.id}.pdf"
        )

        # Cumple el CheckConstraint: sellado_at solo se setea con autorizacion_pdf_url presente.
        lote.sellado_at = datetime.now(timezone.utc)
        lote.estado = EstadoLote.esperando_retiro
        lotes_creados.append(lote)

    if hacer_commit and lotes_creados:
        session.commit()
    return lotes_creados


def _validar_horario_retiro(session: Session, fecha_hora: datetime) -> None:
    """Valida que la fecha sea futura y caiga de lunes a viernes, 9 a 18 hs (hora de Arg), y no en feriados"""
    if fecha_hora.tzinfo is None:
        raise ApiError(400, "FECHA_SIN_ZONA", "La fecha y hora de retiro tiene que incluir zona horaria")
    if fecha_hora <= datetime.now(timezone.utc):
        raise ApiError(409, "FECHA_PASADA", "La fecha y hora de retiro debe ser posterior al momento actual")

    local = fecha_hora.astimezone(ZONA_ARGENTINA)
    feriados = feriados_entre(session, local.date(), local.date())
    if not es_dia_habil(local.date(), feriados):
        raise ApiError(409, "DIA_NO_HABIL", "El retiro con FedEx solo se programa en días hábiles (lunes a viernes, sin feriados)")

    hora_local = local.time().replace(tzinfo=None)
    if not (HORA_APERTURA <= hora_local <= HORA_CIERRE):
        raise ApiError(409, "HORARIO_INVALIDO", "El retiro con FedEx solo se programa entre las 09:00 y las 18:00")


def programar_retiro_fedex(
    session: Session,
    lote_id: uuid.UUID,
    fecha_hora: datetime,
    lugar: str | None = None,
    fedex: FedEx | None = None,
) -> Lote:

    """Coordina el retiro del lote sellado con la API de FedEx"""
    lote = session.scalars(
        select(Lote).options(selectinload(Lote.estudios)).where(Lote.id == lote_id).with_for_update()
    ).first()
    if lote is None:
        raise ApiError(404, "LOTE_NO_ENCONTRADO", "El lote no existe")
    if lote.estado != EstadoLote.esperando_retiro or lote.sellado_at is None:
        raise ApiError(409, "LOTE_NO_SELLADO", "Solo se puede programar el retiro de un lote sellado en espera de retiro")
    if lote.retiro_programado_at is not None:
        raise ApiError(409, "RETIRO_YA_PROGRAMADO", "Este lote ya tiene un retiro programado con FedEx")

    _validar_horario_retiro(session, fecha_hora)

    direccion = (lugar or "").strip() or (os.environ.get("LABORATORIO_CENTRAL_DIRECCION") or "").strip() or DIRECCION_CENTRAL_DEFECTO
    fedex = fedex or get_fedex()
    retiro = fedex.programar_retiro(direccion, fecha_hora)

    lote.retiro_programado_at = fecha_hora
    lote.fedex_url_seguimiento = retiro.url_seguimiento
    session.commit()
    return lote


def _marcar_lote_en_viaje(session: Session, lote: Lote) -> None:
    """Pasa el lote y todos sus estudios a `en_viaje_a_corea` sin hacer commit, se hace afuera"""
    lote.estado = EstadoLote.en_viaje_a_corea
    for estudio in lote.estudios:
        if estudio.estado != EstadoEstudio.en_viaje_a_corea:
            cambiar_estado_estudio(session, estudio, EstadoEstudio.en_viaje_a_corea, usuario_id=None)


def sincronizar_retiro_fedex(
    session: Session,
    lote_id: uuid.UUID,
    fedex: FedEx | None = None,
    *,
    forzar_mock: bool = False,
) -> tuple[Lote, str]:

    """Consulta el estado en FedEx (`GET /retiros/{uuid}`). Si está 'RETIRADO', pasa lote y estudios a `en_viaje_a_corea`."""
    lote = session.scalars(
        select(Lote).options(selectinload(Lote.estudios)).where(Lote.id == lote_id).with_for_update()
    ).first()
    if lote is None:
        raise ApiError(404, "LOTE_NO_ENCONTRADO", "El lote no existe")
    if lote.estado == EstadoLote.en_viaje_a_corea:
        return lote, "RETIRADO"
    if not lote.fedex_url_seguimiento:
        raise ApiError(409, "RETIRO_NO_PROGRAMADO", "El lote todavía no tiene un retiro programado con FedEx")

    if forzar_mock and lote.fedex_url_seguimiento.startswith("mock://"):
        estado_fedex = "RETIRADO"
    else:
        fedex = fedex or get_fedex()
        estado_fedex = fedex.consultar_estado(lote.fedex_url_seguimiento, lote.retiro_programado_at)

    if estado_fedex == "RETIRADO":
        _marcar_lote_en_viaje(session, lote)
        session.commit()

    return lote, estado_fedex

def sincronizar_retiros_fedex_vencidos(session: Session, fedex: FedEx | None = None) -> int:
    """Consulta FedEx solo para lotes cuya hora de retiro programada ya pasó. Devuelve cuántos pasaron a En viaje."""
    ahora = datetime.now(timezone.utc)
    vencidos = list(
        session.scalars(
            select(Lote)
            .options(selectinload(Lote.estudios))
            .where(
                Lote.estado == EstadoLote.esperando_retiro,
                Lote.fedex_url_seguimiento.is_not(None),
                Lote.retiro_programado_at.is_not(None),
                Lote.retiro_programado_at <= ahora,
            )
        )
    )
    if not vencidos:
        return 0

    fedex = fedex or get_fedex()
    actualizados = 0
    for lote in vencidos:
        try:
            estado_fedex = fedex.consultar_estado(lote.fedex_url_seguimiento, lote.retiro_programado_at)
        except Exception:
            logger.warning("No se pudo consultar FedEx para el lote %s", lote.id, exc_info=True)
            continue
        if estado_fedex == "RETIRADO":
            _marcar_lote_en_viaje(session, lote)
            actualizados += 1

    if actualizados:
        session.commit()
    return actualizados

def listar_lotes(session: Session) -> dict:
    """Devuelve todos los lotes ordenados del más reciente al más antiguo, y las muestras esperando armado"""
    sincronizar_retiros_fedex_vencidos(session)
    lotes = list(
        session.scalars(
            select(Lote)
            .options(selectinload(Lote.estudios))
            .order_by(Lote.created_at.desc())
        )
    )
    esperando = session.scalar(
        select(func.count(Estudio.id)).where(
            Estudio.estado == EstadoEstudio.esperando_armado_lote,
            Estudio.lote_id.is_(None),
        )
    ) or 0
    return {"lotes": lotes, "muestras_esperando": esperando, "tamano_lote": TAMANO_LOTE}


def leer_documento_lote(session: Session, lote_id: uuid.UUID, tipo: str) -> almacenamiento.ArchivoLeido:
    """Lee el CSV o el PDF de autorización del Ministerio asociados al lote."""
    lote = session.get(Lote, lote_id)
    if lote is None:
        raise ApiError(404, "LOTE_NO_ENCONTRADO", "El lote no existe")
    ruta = lote.csv_url if tipo == "csv" else lote.autorizacion_pdf_url
    if not ruta:
        raise ApiError(404, "DOCUMENTO_NO_DISPONIBLE", "El lote todavía no tiene ese documento")
    return almacenamiento.leer(session, ruta)

def notificar_remuestreo(session: Session,estudio_id: uuid.UUID, administrativo: Usuario, mail: MailSender | None = None) -> Estudio:
    """Cuando Corea informa que la muestra llegó desnaturalizada, se desvincula el estudio del lote anterior, 
    se notifica al paciente, y lo devuelve al estado "pagado" para repetir la extracción sin cargo"""

    estudio = session.scalars(
        select(Estudio).where(Estudio.id == estudio_id).with_for_update()
    ).first()
    if estudio is None:
        raise ApiError(404, "ESTUDIO_NO_ENCONTRADO", "El estudio no existe")
    if estudio.estado != EstadoEstudio.en_viaje_a_corea:
        raise ApiError(
            409,
            "ESTADO_INVALIDO",
            "Solo se puede solicitar remuestreo de un estudio que se encuentra en viaje a Corea",
        )

    estudio.lote_id = None
    cambiar_estado_estudio(session, estudio, EstadoEstudio.pagado, usuario_id=administrativo.id)

    usuario_paciente = session.get(Usuario, estudio.paciente_id)
    if usuario_paciente is not None:
        avisos_service.notificar(
            session,
            usuario_paciente,
            TipoAviso.remuestreo,
            "Se requiere una nueva muestra de sangre (extracción sin costo)",
            (
                "La muestra enviada no pudo procesarse."
                "Por esto mismo tu estudio volvió al estado Pagado para que puedas sacar un nuevo turno de extracción sin cargo adicional."
            ),
            estudio_id=estudio.id,
            mail=mail,
        )

    usuario_medico = session.get(Usuario, estudio.medico_id)
    if usuario_medico is not None:
        paciente = session.get(Paciente, estudio.paciente_id)
        nombre_paciente = (
            f"{usuario_paciente.apellido}, {usuario_paciente.nombre}"
            if usuario_paciente is not None
            else "el paciente"
        )
        dni_texto = f" (DNI {paciente.dni})" if paciente is not None else ""
        avisos_service.notificar(
            session,
            usuario_medico,
            TipoAviso.remuestreo,
            f"Remuestreo requerido — {nombre_paciente}",
            (
                f"La muestra del paciente {nombre_paciente} con dni {dni_texto}, estaba enviada a Corea pero no pudo procesarse. "
                "El estudio volvió al estado Pagado y ya se notificó al paciente para que saque un nuevo turno de extracción sin cargo."
            ),
            estudio_id=estudio.id,
            mail=mail,
        )

    session.commit()
    return estudio