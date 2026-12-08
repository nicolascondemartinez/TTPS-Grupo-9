"""Tareas programadas: el administrativo las ve y las ejecuta a mano ("Ejecutar ahora"), y un cron externo
las dispara con el token interno por si el scheduler del back no corrió (host dormido)."""
import hmac
import os
from datetime import date

from flask import Blueprint, g, request

from src.core.avisos.mail_service import get_mail_sender
from src.core.common.errors import ApiError, validation_error
from src.core.database import get_db
from src.core.jobs import registro
from src.web.security import require_permission
from src.web.views.jobs_view import corrida_view, tareas_view

bp = Blueprint("jobs", __name__)


def _fecha_simulada() -> date | None:
    """{"fecha": "AAAA-MM-DD"} opcional: hace de cuenta que hoy es ese día (para la demo)."""
    datos = request.get_json(silent=True)
    texto = datos.get("fecha") if isinstance(datos, dict) else None
    if not texto:
        return None
    try:
        return date.fromisoformat(str(texto))
    except ValueError:
        raise validation_error([{"campo": "fecha", "problema": "La fecha tiene que tener el formato AAAA-MM-DD"}])


@bp.get("/jobs")
@require_permission("job_listar")
def listar():
    db = get_db()
    return tareas_view(registro.TAREAS.values(), registro.ultima_de_cada_tarea(db), registro.ultimas_ejecuciones(db))


@bp.post("/jobs/<nombre>/ejecutar")
@require_permission("job_ejecutar")
def ejecutar_ahora(nombre):
    """Botón "Ejecutar ahora". Siempre 200: si la tarea falló, lo dice la respuesta (ok: false)."""
    registro.obtener_tarea(nombre)  # 404 si no existe, antes de leer el cuerpo
    corrida = registro.ejecutar(nombre, disparado_por="usuario", mail=get_mail_sender(), hoy=_fecha_simulada(),
                                usuario_id=g.usuario.id)
    return corrida_view(corrida)


@bp.post("/internal/jobs/<nombre>/run")
def ejecutar_desde_cron(nombre):
    """Para un cron externo (GitHub Actions, cron-job.org): cabecera X-Internal-Token = INTERNAL_JOBS_TOKEN.
    Responde 500 si la tarea falló, así el cron lo marca como error."""
    esperado = os.environ.get("INTERNAL_JOBS_TOKEN", "").strip()
    recibido = request.headers.get("X-Internal-Token", "").strip()
    if not esperado or not recibido or not hmac.compare_digest(esperado, recibido):
        raise ApiError(401, "TOKEN_INTERNO_INVALIDO", "Token interno inválido o faltante")
    registro.obtener_tarea(nombre)
    corrida = registro.ejecutar(nombre, disparado_por="cron", mail=get_mail_sender(), hoy=_fecha_simulada())
    return corrida_view(corrida), (200 if corrida.ok else 500)