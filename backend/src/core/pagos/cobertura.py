"""Pago con obra social (módulo 6, la API de la Tarea 1).

Recorrido:
1. El paciente elige su obra social: se crea la solicitud en el módulo 6 y el estudio pasa a Esperando autorización.
2. La obra social responde. Eso NO pasa en este sistema: se hace a mano con los links de la solicitud
   (como si fuéramos la obra social). Los links se muestran en la terminal del back al crear la solicitud.
3. El sistema le pregunta al módulo 6 en qué quedó (consultar_respuesta) y actualiza el estudio:
   - Cubre el 100 %: queda Pagado.
   - Cubre una parte: se registra lo que paga la obra social y vuelve a Creado para que el paciente
     pague la diferencia (ver pagar_particular).
   - Rechaza: queda Rechazado. El paciente puede presentar una demanda (pasa a Demanda en curso, y la
     obra social vuelve a responder) o pagar el estudio completo de forma particular.
"""
import logging
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.adapters.obras_sociales import EstadoSolicitud, ObraSocial, ObrasSociales, Solicitud
from src.core.almacenamiento import service as almacenamiento
from src.core.avisos.mail_service import MailSender
from src.core.avisos.service import notificar
from src.core.common.errors import ApiError, validation_error
from src.core.common.validation import validar_uuid
from src.core.enums import ConceptoPago, EstadoEstudio, OrigenPago, TipoAviso
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Cobertura, DocumentacionJudicial, Estudio, MovimientoFinanciero, Usuario
from src.core.pagos.cuotas import plan_vigente
from src.core.pagos.cupones import CENTAVOS, calcular_descuento
from src.core.pagos.service import _presupuesto_de, cobertura_de, obtener_estudio

logger = logging.getLogger(__name__)

# estados en los que se espera la respuesta de la obra social
ESPERANDO_RESPUESTA = (EstadoEstudio.esperando_autorizacion, EstadoEstudio.demanda_en_curso)
MAXIMO_MB = 5  # lo mismo que acepta el módulo 6
MAXIMO_BYTES = MAXIMO_MB * 1024 * 1024


def buscar_obras_sociales(obras: ObrasSociales, texto: str = "") -> list[ObraSocial]:
    return obras.buscar_obras_sociales(texto)


def elegir_obra_social(session: Session, estudio_id: str, paciente: Usuario, obra_social_id, obras: ObrasSociales) -> Cobertura:
    estudio = obtener_estudio(session, estudio_id, paciente, bloquear=True)
    if estudio.estado != EstadoEstudio.creado or _presupuesto_de(session, estudio) is None:
        raise ApiError(409, "ESTADO_INVALIDO", "La obra social se elige con el presupuesto emitido y antes de pagar")
    if cobertura_de(session, estudio.id) is not None:
        raise ApiError(409, "COBERTURA_YA_ELEGIDA", "Este estudio ya pasó por la obra social")
    if plan_vigente(session, estudio) is not None:
        raise ApiError(409, "PLAN_YA_ELEGIDO", "Ya elegiste pagar este estudio en cuotas de forma particular")
    if not isinstance(obra_social_id, str) or not validar_uuid(obra_social_id):
        raise validation_error([{"campo": "obra_social_id", "problema": "Elegí una obra social de la lista"}])

    nombre = f"{paciente.apellido}, {paciente.nombre}"
    solicitud = obras.crear_solicitud(obra_social_id, nombre, date.today(), str(estudio.id))
    session.add(Cobertura(
        estudio_id=estudio.id, obra_social_externa_id=uuid.UUID(solicitud.obra_social_id),
        obra_social_nombre=solicitud.obra_social_nombre, solicitud_externa_id=uuid.UUID(solicitud.id),
    ))
    cambiar_estado_estudio(session, estudio, EstadoEstudio.esperando_autorizacion, paciente.id)
    session.commit()
    _mostrar_links(solicitud, nombre)
    return cobertura_de(session, estudio.id)


def consultar_respuesta(session: Session, estudio_id: str, paciente: Usuario, obras: ObrasSociales, mail: MailSender) -> Estudio:
    """Le pregunta al módulo 6 si la obra social ya respondió y, si respondió, actualiza el estudio."""
    estudio = obtener_estudio(session, estudio_id, paciente, bloquear=True)
    cobertura = cobertura_de(session, estudio.id)
    if estudio.estado not in ESPERANDO_RESPUESTA or cobertura is None:
        return estudio  # no hay nada que consultar
    solicitud = obras.consultar_solicitud(str(cobertura.solicitud_externa_id))
    if solicitud.estado == EstadoSolicitud.autorizada:
        _autorizada(session, estudio, cobertura, solicitud, mail)
    elif solicitud.estado == EstadoSolicitud.rechazada:
        _rechazada(session, estudio, cobertura, solicitud, mail)
    session.commit()  # si sigue pendiente no cambió nada; se suelta la traba de la fila
    return estudio


def presentar_demanda(session: Session, estudio_id: str, paciente: Usuario, contenido: bytes | None,
                      obras: ObrasSociales) -> Estudio:
    """Con la obra social rechazada: manda el PDF al módulo 6 y la solicitud vuelve a revisión."""
    estudio = obtener_estudio(session, estudio_id, paciente, bloquear=True)
    cobertura = cobertura_de(session, estudio.id)
    if estudio.estado != EstadoEstudio.rechazado or cobertura is None:
        raise ApiError(409, "ESTADO_INVALIDO", "Solo se presenta una demanda si la obra social rechazó el estudio")
    if not contenido:
        raise validation_error([{"campo": "archivo", "problema": "Elegí el PDF de la demanda"}])
    if len(contenido) > MAXIMO_BYTES:
        raise ApiError(413, "ARCHIVO_DEMASIADO_GRANDE", f"El archivo supera los {MAXIMO_MB} MB")
    if not contenido.startswith(b"%PDF"):  # se mira el contenido, no la extensión del nombre
        raise validation_error([{"campo": "archivo", "problema": "La demanda tiene que ser un PDF"}])

    solicitud = obras.presentar_demanda(str(cobertura.solicitud_externa_id), contenido)
    ruta = almacenamiento.guardar(session, contenido, "application/pdf", "demanda.pdf")
    session.add(DocumentacionJudicial(estudio_id=estudio.id, archivo_url=ruta))
    cambiar_estado_estudio(session, estudio, EstadoEstudio.demanda_en_curso, paciente.id)
    session.commit()
    _mostrar_links(solicitud, f"{paciente.apellido}, {paciente.nombre} (demanda)")
    return estudio


def _autorizada(session, estudio, cobertura, solicitud: Solicitud, mail) -> None:
    total = _presupuesto_de(session, estudio).monto_total
    cobertura.porcentaje_cobertura = solicitud.porcentaje_cobertura.quantize(CENTAVOS)
    # mismo cálculo que el cupón: el porcentaje del total, redondeado a centavos
    cobertura.monto_obra_social = calcular_descuento(total, cobertura.porcentaje_cobertura)
    cobertura.monto_paciente = total - cobertura.monto_obra_social
    cobertura.motivo_rechazo = None
    if cobertura.monto_obra_social > 0:  # con 0 % no entra plata de la obra social
        session.add(MovimientoFinanciero(
            estudio_id=estudio.id, origen=OrigenPago.obra_social, concepto=ConceptoPago.cobertura_obra_social,
            monto=cobertura.monto_obra_social,
        ))
    paciente = estudio.paciente.usuario
    porcentaje = f"{cobertura.porcentaje_cobertura.normalize():f} %"
    # usuario None en el historial: el cambio lo hizo la obra social, no un usuario del sistema
    if cobertura.monto_paciente == 0:
        cambiar_estado_estudio(session, estudio, EstadoEstudio.pagado, None)
        notificar(session, paciente, TipoAviso.autorizacion_obra_social, "Tu obra social autorizó el estudio",
                  f"{cobertura.obra_social_nombre} cubre el {porcentaje}. Ya podés sacar el turno.",
                  estudio_id=estudio.id, mail=mail)
    else:
        cambiar_estado_estudio(session, estudio, EstadoEstudio.creado, None)
        notificar(session, paciente, TipoAviso.diferencia_a_abonar, "Tu obra social cubre una parte",
                  f"{cobertura.obra_social_nombre} cubre el {porcentaje}. Te queda abonar USD {cobertura.monto_paciente}.",
                  estudio_id=estudio.id, mail=mail)


def _rechazada(session, estudio, cobertura, solicitud: Solicitud, mail) -> None:
    cobertura.porcentaje_cobertura = cobertura.monto_obra_social = cobertura.monto_paciente = None
    cobertura.motivo_rechazo = solicitud.motivo_rechazo
    cambiar_estado_estudio(session, estudio, EstadoEstudio.rechazado, None)
    notificar(session, estudio.paciente.usuario, TipoAviso.rechazo_obra_social, "Tu obra social rechazó el estudio",
              f"Motivo: {solicitud.motivo_rechazo}. Podés presentar una demanda o pagarlo de forma particular.",
              estudio_id=estudio.id, mail=mail)


def _mostrar_links(solicitud: Solicitud, paciente: str) -> None:
    # WARNING para que se vea en la terminal, como el mail simulado. Con estos links se responde a mano.
    logger.warning("[OBRA SOCIAL] Solicitud de %s a %s. Para responder como la obra social (POST):\n"
                   "  autorizar: %s\n  rechazar:  %s", paciente, solicitud.obra_social_nombre,
                   solicitud.url_autorizar, solicitud.url_rechazar)




# --- Administrativo: seguimiento de las obras sociales ---

def listar_coberturas(session: Session) -> list[tuple[Estudio, Cobertura, bool]]:
    """Todos los estudios que pasaron por una obra social (el más reciente primero), cada uno con su cobertura
    y si tiene una demanda judicial cargada. El filtro por estado lo hace la pantalla."""
    consulta = (
        select(Estudio, Cobertura)
        .join(Cobertura, Cobertura.estudio_id == Estudio.id)
        .order_by(Cobertura.created_at.desc())
    )
    filas = [tuple(fila) for fila in session.execute(consulta)]
    con_demanda = set(session.scalars(select(DocumentacionJudicial.estudio_id).distinct()))
    return [(estudio, cobertura, estudio.id in con_demanda) for estudio, cobertura in filas]


def sincronizar_pendientes(session: Session, usuario: Usuario, obras: ObrasSociales, mail: MailSender) -> dict:
    """Consulta al módulo 6 todas las solicitudes que esperan respuesta. Si el módulo falla con una,
    sigue con las demás y la cuenta como error. Más adelante lo puede correr el scheduler."""
    ids = list(session.scalars(select(Estudio.id).where(Estudio.estado.in_(ESPERANDO_RESPUESTA))))
    resumen = {"consultadas": 0, "respondidas": 0, "errores": 0}
    for estudio_id in ids:
        try:
            estudio = consultar_respuesta(session, str(estudio_id), usuario, obras, mail)
        except ApiError:  # el módulo 6 no responde o no encuentra la solicitud
            session.rollback()
            resumen["errores"] += 1
            continue
        resumen["consultadas"] += 1
        if estudio.estado not in ESPERANDO_RESPUESTA:
            resumen["respondidas"] += 1
    return resumen


def leer_demanda(session: Session, estudio_id: str, usuario: Usuario) -> almacenamiento.ArchivoLeido:
    """La última demanda judicial que subió el paciente, para que la revise el administrativo."""
    estudio = obtener_estudio(session, estudio_id, usuario)
    demanda = session.scalars(
        select(DocumentacionJudicial)
        .where(DocumentacionJudicial.estudio_id == estudio.id)
        .order_by(DocumentacionJudicial.subido_at.desc())
    ).first()
    if demanda is None:
        raise ApiError(404, "DEMANDA_NO_CARGADA", "El paciente no presentó una demanda para este estudio")
    return almacenamiento.leer(session, demanda.archivo_url)