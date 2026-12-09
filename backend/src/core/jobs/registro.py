"""Las tareas programadas del sistema y cómo se ejecutan.

Cada tarea es una función (sesión, mail, hoy) -> resumen. `hoy` permite simular la fecha en la demo
("hoy = X") y en los tests; si no se pasa, es el día de hoy en Argentina.

Todas se pueden correr dos veces sin duplicar nada, porque las dispara el scheduler del back y también
un cron externo o el botón "Ejecutar ahora" (ver scheduler.py). Cada ejecución queda en JobRun.
"""
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.adapters.obras_sociales import get_obras_sociales
from src.core.avisos.mail_service import MailSender
from src.core.common.errors import ApiError
from src.core.database import nueva_sesion
from src.core.jobs.recordatorios import enviar_recordatorios
from src.core.logistica.service import generar_ordenes_del_dia
from src.core.logistica.lotes import sincronizar_retiros_fedex_vencidos
from src.core.models import JobRun, OrdenDelDia
from src.core.pagos.cobertura import sincronizar_pendientes
from src.core.turnos.calendario import es_dia_habil, feriados_entre
from src.core.turnos.service import hoy as hoy_en_argentina
from src.core.turnos.service import procesar_inasistencias

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Tarea:
    nombre: str
    titulo: str
    descripcion: str
    cuando: str  # para mostrar en la pantalla
    funcion: Callable[[Session, MailSender | None, date | None], dict]
    # cuándo la corre el scheduler: argumentos de CronTrigger (ej. {"hour": 8}) o de IntervalTrigger ({"minutes": 30})
    cron: dict = field(default_factory=dict)
    intervalo: dict = field(default_factory=dict)


# --- Las tareas ---

def _recordatorios(session, mail, hoy):
    return enviar_recordatorios(session, mail, hoy)


def _inasistencias(session, mail, hoy):
    # marca como ausentes los turnos reservados de antes de hoy que no tuvieron extracción
    return procesar_inasistencias(session, fecha_corte=hoy, mail=mail)


def _orden_del_dia(session, mail, hoy):
    hoy = hoy or hoy_en_argentina()
    if not es_dia_habil(hoy, feriados_entre(session, hoy, hoy)):
        return {"fecha": hoy.isoformat(), "omitida": "no es día hábil"}
    if session.scalar(select(func.count()).select_from(OrdenDelDia).where(OrdenDelDia.fecha == hoy)):
        return {"fecha": hoy.isoformat(), "omitida": "las órdenes de hoy ya estaban generadas"}
    ordenes = generar_ordenes_del_dia(session, fecha=hoy)
    return {"fecha": hoy.isoformat(), "ordenes": len(ordenes)}


def _obras_sociales(session, mail, hoy):
    # sin usuario: lo hace el sistema (en el historial del estudio queda como "sistema")
    return sincronizar_pendientes(session, None, get_obras_sociales(), mail)
def _retiros_fedex(session, mail, hoy):
    actualizados = sincronizar_retiros_fedex_vencidos(session)
    return {"retirados": actualizados}


TAREAS: dict[str, Tarea] = {t.nombre: t for t in [
    Tarea("procesar_inasistencias", "Inasistencias del día anterior",
          "Los turnos reservados que pasaron sin extracción quedan como inasistencia. A la quinta, el paciente "
          "pierde el pago.", "Todos los días a las 00:30", _inasistencias, cron={"hour": 0, "minute": 30}),
    Tarea("orden_del_dia", "Orden del día de los transportistas",
          "Arma el recorrido de cada provincia con las muestras listas para retirar.",
          "De lunes a viernes a las 7:00 (no corre los feriados)", _orden_del_dia,
          cron={"day_of_week": "mon-fri", "hour": 7}),
    Tarea("recordatorios_turno", "Recordatorios de turno",
          "Avisa por mail y en la plataforma a los pacientes con turno el próximo día hábil, con sus inasistencias.",
          "De lunes a viernes a las 8:00", _recordatorios, cron={"day_of_week": "mon-fri", "hour": 8}),
    Tarea("sincronizar_obras_sociales", "Respuestas de las obras sociales",
          "Revisa si las obras sociales ya respondieron las solicitudes de autorización pendientes.",
          "Cada 30 minutos", _obras_sociales, intervalo={"minutes": 30}),
    Tarea("sincronizar_fedex", "Retiros programados de FedEx",
          "Consulta FedEx para los lotes cuya hora de retiro ya pasó y los pasa a En viaje a Corea.",
          "Cada 20 minutos", _retiros_fedex, intervalo={"minutes": 20}),
]}


def obtener_tarea(nombre: str) -> Tarea:
    tarea = TAREAS.get(nombre)
    if tarea is None:
        raise ApiError(404, "TAREA_INEXISTENTE", f"No existe la tarea {nombre}")
    return tarea


# --- Ejecución ---

def ejecutar(nombre: str, *, disparado_por: str, mail: MailSender | None, hoy: date | None = None,
             usuario_id=None) -> JobRun:
    """Corre la tarea en una sesión propia y deja el resultado en JobRun (también si falla).
    Necesita el contexto de la app de Flask (para la conexión a la base)."""
    tarea = obtener_tarea(nombre)
    with nueva_sesion() as registro, nueva_sesion() as session:
        corrida = JobRun(job=nombre, disparado_por=disparado_por, usuario_id=usuario_id, fecha_simulada=hoy)
        registro.add(corrida)
        registro.commit()  # queda anotado que empezó, aunque después falle
        try:
            corrida.resumen = tarea.funcion(session, mail, hoy)
            corrida.ok = True
        except Exception as e:  # noqa: BLE001 — cualquier falla queda registrada, no corta el scheduler
            session.rollback()
            logger.exception("Falló la tarea %s", nombre)
            corrida.ok = False
            corrida.error = e.mensaje if isinstance(e, ApiError) else f"{type(e).__name__}: {e}"
        corrida.terminado_at = datetime.now(timezone.utc)
        registro.commit()
        registro.refresh(corrida)
        registro.expunge(corrida)
        return corrida


def ultimas_ejecuciones(session: Session, limite: int = 20) -> list[JobRun]:
    return list(session.scalars(select(JobRun).order_by(JobRun.iniciado_at.desc()).limit(limite)))


def ultima_de_cada_tarea(session: Session) -> dict[str, JobRun]:
    ultima = (select(JobRun.job, func.max(JobRun.iniciado_at).label("cuando")).group_by(JobRun.job).subquery())
    consulta = select(JobRun).join(ultima, (JobRun.job == ultima.c.job) & (JobRun.iniciado_at == ultima.c.cuando))
    return {corrida.job: corrida for corrida in session.scalars(consulta)}