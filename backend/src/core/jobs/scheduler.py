"""Scheduler dentro del back (APScheduler): corre las tareas de registro.py en su horario (hora argentina).

Se prende solo con SCHEDULER_ENABLED=true. En un host gratuito que se "duerme" no es confiable, por eso
las mismas tareas también se pueden disparar desde afuera con POST /api/internal/jobs/<nombre>/run
(cron externo, con el token INTERNAL_JOBS_TOKEN) o con el botón "Ejecutar ahora" del administrativo.
Como todas las tareas se pueden correr dos veces sin duplicar nada, no pasa nada si se disparan por los dos lados.
"""
import logging
import os
import sys

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from flask.helpers import get_debug_flag

from src.core.jobs.registro import TAREAS, ejecutar
from src.core.turnos.calendario import ZONA_ARGENTINA

logger = logging.getLogger(__name__)


def iniciar_scheduler(app) -> BackgroundScheduler | None:
    if not app.config.get("SCHEDULER_ENABLED"):
        return None
    # los comandos de consola (flask seed-db, flask ejecutar-tarea, ...) también crean la app: ahí no se prende
    if os.path.basename(sys.argv[0]) == "flask" and "run" not in sys.argv[1:]:
        return None
    # con `flask run --debug` el back arranca dos procesos (el que recarga y el que atiende): solo en el segundo
    if get_debug_flag() and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return None

    scheduler = BackgroundScheduler(timezone=ZONA_ARGENTINA)
    for tarea in TAREAS.values():
        disparador = (CronTrigger(timezone=ZONA_ARGENTINA, **tarea.cron) if tarea.cron
                      else IntervalTrigger(timezone=ZONA_ARGENTINA, **tarea.intervalo))
        scheduler.add_job(_correr, disparador, args=[app, tarea.nombre], id=tarea.nombre,
                          max_instances=1, coalesce=True, misfire_grace_time=600)
    scheduler.start()
    logger.warning("[SCHEDULER] Tareas programadas: %s", ", ".join(TAREAS))
    return scheduler


def _correr(app, nombre: str) -> None:
    from src.core.avisos.mail_service import get_mail_sender

    with app.app_context():  # el scheduler corre en otro hilo, fuera de los requests
        ejecutar(nombre, disparado_por="scheduler", mail=get_mail_sender())