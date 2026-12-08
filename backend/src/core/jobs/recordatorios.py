"""Recordatorio de turno (escenario "Enviar el recordatorio del turno").

Cada día hábil a la mañana se avisa a los pacientes que tienen turno el día hábil siguiente (el viernes se
avisa a los del lunes). El aviso va por mail y a la lista de avisos, con la advertencia de las 5 inasistencias.

Se puede correr varias veces sin duplicar: si un turno ya tiene su aviso de recordatorio, no se manda otro.
"""
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.avisos.mail_service import MailSender
from src.core.avisos.service import notificar
from src.core.enums import EstadoTurno, TipoAviso
from src.core.models import Aviso, CentroExtraccion, Estudio, Turno, Usuario
from src.core.turnos.calendario import ZONA_ARGENTINA, feriados_entre, proximo_dia_habil
from src.core.turnos.documentos import _fecha_larga
from src.core.turnos.service import MAXIMO_INASISTENCIAS, hoy as hoy_en_argentina


def dia_a_recordar(session: Session, hoy: date) -> date:
    """El próximo día hábil después de hoy (saltea fines de semana y feriados)."""
    return proximo_dia_habil(hoy, feriados_entre(session, hoy, hoy + timedelta(days=15)))


def enviar_recordatorios(session: Session, mail: MailSender | None, hoy: date | None = None) -> dict:
    hoy = hoy or hoy_en_argentina()
    dia = dia_a_recordar(session, hoy)
    desde = datetime.combine(dia, datetime.min.time(), tzinfo=ZONA_ARGENTINA)
    ya_avisados = select(Aviso.turno_id).where(Aviso.tipo == TipoAviso.recordatorio_turno, Aviso.turno_id.is_not(None))
    consulta = (
        select(Turno, CentroExtraccion, Estudio)
        .join(CentroExtraccion, CentroExtraccion.id == Turno.centro_id)
        .join(Estudio, Estudio.id == Turno.estudio_id)
        .where(Turno.estado == EstadoTurno.reservado,
               Turno.fecha_hora >= desde, Turno.fecha_hora < desde + timedelta(days=1),
               Turno.id.not_in(ya_avisados))
        .order_by(Turno.fecha_hora)
    )
    enviados = 0
    for turno, centro, estudio in session.execute(consulta):
        paciente = session.get(Usuario, estudio.paciente_id)
        notificar(
            session, paciente, TipoAviso.recordatorio_turno, "Recordatorio de tu turno de extracción",
            f"Tu turno es el {_fecha_larga(turno.fecha_hora)} en {centro.nombre} ({centro.direccion}). "
            "No requiere preparación. Llevá la orden de extracción y el consentimiento informado firmado. "
            f"Inasistencias: {estudio.inasistencias} de {MAXIMO_INASISTENCIAS}. "
            f"Si llegás a {MAXIMO_INASISTENCIAS}, perdés el pago del estudio.",
            estudio_id=estudio.id, turno_id=turno.id, mail=mail,
        )
        enviados += 1
    session.commit()
    return {"dia_recordado": dia.isoformat(), "enviados": enviados}