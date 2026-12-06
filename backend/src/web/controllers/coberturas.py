"""Pago con obra social: el paciente la elige, consulta si ya respondió y, si la rechazan, presenta la demanda.
La respuesta de la obra social no pasa por acá: se hace a mano con los links del módulo 6."""
from flask import Blueprint, g, request

from src.adapters.obras_sociales import get_obras_sociales
from src.core.avisos.mail_service import get_mail_sender
from src.core.common.errors import ApiError
from src.core.database import get_db
from src.core.pagos import cobertura as cobertura_service
from src.web.security import require_permission
from src.web.views.cobertura_view import estado_view, obras_sociales_view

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
    return estado_view(estudio_id, "esperando_autorizacion"), 201