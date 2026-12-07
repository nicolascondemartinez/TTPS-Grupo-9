"""Pago con obra social: el paciente la elige, consulta si ya respondió y, si la rechazan, presenta la demanda.
El administrativo sigue todas las solicitudes y le pregunta al módulo 6 si ya respondieron.
La respuesta de la obra social no pasa por acá: se hace a mano con los links del módulo 6."""
from flask import Blueprint, Response, g, request

from src.adapters.obras_sociales import get_obras_sociales
from src.core.avisos.mail_service import get_mail_sender
from src.core.common.errors import ApiError
from src.core.database import get_db
from src.core.pagos import cobertura as cobertura_service
from src.web.security import require_permission
from src.web.views.cobertura_view import coberturas_view, estado_view, obras_sociales_view

bp = Blueprint("coberturas", __name__)

_MARGEN_MULTIPART = 64 * 1024  # encabezados del formulario, además del archivo


@bp.get("/obras-sociales")
@require_permission("cobertura_elegir")
def obras_sociales():
    """?buscar=texto (nombre, sigla o código RNOS)."""
    texto = request.args.get("buscar", "")
    return obras_sociales_view(cobertura_service.buscar_obras_sociales(get_obras_sociales(), texto))


@bp.post("/estudios/<estudio_id>/cobertura")
@require_permission("cobertura_elegir")
def elegir(estudio_id):
    """{"obra_social_id": "..."}: le pide la autorización a la obra social."""
    datos = request.get_json(silent=True)
    obra_social_id = datos.get("obra_social_id") if isinstance(datos, dict) else None
    cobertura_service.elegir_obra_social(get_db(), estudio_id, g.usuario, obra_social_id, get_obras_sociales())
    return estado_view(estudio_id, "esperando_autorizacion"), 201


@bp.post("/estudios/<estudio_id>/cobertura/consultar")
@require_permission("cobertura_elegir")
def consultar(estudio_id):
    """Pregunta si la obra social ya respondió. Devuelve el estado del estudio (cambia si respondió)."""
    estudio = cobertura_service.consultar_respuesta(get_db(), estudio_id, g.usuario, get_obras_sociales(),
                                                    get_mail_sender())
    return estado_view(estudio_id, estudio.estado.value)


@bp.post("/estudios/<estudio_id>/demanda")
@require_permission("demanda_presentar")
def demanda(estudio_id):
    """multipart/form-data con el PDF de la demanda en el campo "archivo"."""
    if (request.content_length or 0) > cobertura_service.MAXIMO_BYTES + _MARGEN_MULTIPART:  # antes de leerlo
        raise ApiError(413, "ARCHIVO_DEMASIADO_GRANDE", f"El archivo supera los {cobertura_service.MAXIMO_MB} MB")
    archivo = request.files.get("archivo")
    contenido = archivo.read() if archivo else None
    cobertura_service.presentar_demanda(get_db(), estudio_id, g.usuario, contenido, get_obras_sociales())
    return estado_view(estudio_id, "demanda_en_curso"), 201


# --- Administrativo ---

@bp.get("/coberturas")
@require_permission("obra_social_listar")
def listar():
    """Todos los estudios que pasaron por una obra social, con el estado de su solicitud."""
    return coberturas_view(cobertura_service.listar_coberturas(get_db()))


@bp.post("/coberturas/consultar")
@require_permission("cobertura_autorizar")
def consultar_todas():
    """Le pregunta al módulo 6 por todas las solicitudes que esperan respuesta."""
    resumen = cobertura_service.sincronizar_pendientes(get_db(), g.usuario, get_obras_sociales(), get_mail_sender())
    return resumen  # {"consultadas", "respondidas", "errores"}


@bp.post("/coberturas/<estudio_id>/consultar")
@require_permission("cobertura_autorizar")
def consultar_una(estudio_id):
    """Lo mismo que hace el paciente, pero desde la pantalla del administrativo."""
    estudio = cobertura_service.consultar_respuesta(get_db(), estudio_id, g.usuario, get_obras_sociales(),
                                                    get_mail_sender())
    return estado_view(estudio_id, estudio.estado.value)


@bp.get("/coberturas/<estudio_id>/demanda.pdf")
@require_permission("obra_social_listar")
def descargar_demanda(estudio_id):
    archivo = cobertura_service.leer_demanda(get_db(), estudio_id, g.usuario)
    return Response(archivo.contenido, mimetype="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="demanda.pdf"'})