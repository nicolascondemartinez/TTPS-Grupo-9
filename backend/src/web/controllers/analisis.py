"""Análisis y resultados: el administrativo carga los datos crudos de Corea y el bioinformático toma un análisis."""
import io

from flask import Blueprint, g, request, send_file

from src.core.analisis import service as analisis_service
from src.core.avisos.mail_service import get_mail_sender
from src.core.common.errors import ApiError
from src.core.database import get_db
from src.web.security import require_permission
from src.web.views.analisis_view import (confirmado_view, disponibles_view, historial_view, mios_view,
                                         pendientes_de_resultado_view, resultado_cargado_view, tomado_view,
                                         variantes_del_gen_view)

bp = Blueprint("analisis", __name__)


@bp.get("/resultados/pendientes")
@require_permission("resultado_cargar")
def pendientes_de_resultado():
    return pendientes_de_resultado_view(analisis_service.listar_pendientes_de_resultado(get_db()))


@bp.post("/estudios/<estudio_id>/resultado")
@require_permission("resultado_cargar")
def cargar_resultado(estudio_id):
    """Multipart con el campo "archivo" (.txt con los datos crudos)."""
    archivo = request.files.get("archivo")
    if archivo is None:
        raise ApiError(400, "ARCHIVO_REQUERIDO", "Falta el archivo con los datos crudos")
    contenido = archivo.read(analisis_service.TOPE_DATOS_CRUDOS + 1)  # uno de más para detectar que se pasó
    estudio = analisis_service.cargar_resultado(get_db(), estudio_id, g.usuario, contenido, get_mail_sender())
    return resultado_cargado_view(estudio), 201


@bp.get("/analisis/disponibles")
@require_permission("analisis_listar")
def disponibles():
    return disponibles_view(analisis_service.listar_disponibles(get_db()))


@bp.get("/analisis/mios")
@require_permission("analisis_listar")
def mios():
    return mios_view(analisis_service.listar_mios(get_db(), g.usuario))


@bp.post("/analisis/<analisis_id>/tomar")
@require_permission("analisis_tomar")
def tomar(analisis_id):
    return tomado_view(analisis_service.tomar_analisis(get_db(), analisis_id, g.usuario))


@bp.get("/estudios/<estudio_id>/datos-crudos")
@require_permission("datos_crudos_descargar")
def datos_crudos(estudio_id):
    archivo = analisis_service.obtener_datos_crudos(get_db(), estudio_id, g.usuario)
    return send_file(io.BytesIO(archivo.contenido), mimetype=archivo.tipo, as_attachment=True,
                     download_name=archivo.nombre)


@bp.get("/analisis/<analisis_id>/genes/<gen_id>/variantes")
@require_permission("analisis_cargar")
def variantes_del_gen(analisis_id, gen_id):
    variantes, registradas = analisis_service.listar_variantes_del_gen(get_db(), analisis_id, gen_id, g.usuario)
    return variantes_del_gen_view(variantes, registradas)


@bp.put("/analisis/<analisis_id>/genes/<gen_id>/variantes")
@require_permission("analisis_cargar")
def registrar_variantes(analisis_id, gen_id):
    """Body: {"variantes": ["GLA:c.644A>G", ...]}. Lista vacía = el gen no tiene variantes."""
    datos = request.get_json(silent=True) or {}
    codigos = datos.get("variantes")
    if not isinstance(codigos, list) or not all(isinstance(c, str) for c in codigos):
        raise ApiError(400, "DATOS_INVALIDOS", "variantes debe ser una lista de códigos")
    analisis_service.registrar_variantes_de_gen(get_db(), analisis_id, gen_id, codigos, g.usuario)
    return "", 204


@bp.post("/analisis/<analisis_id>/confirmar")
@require_permission("analisis_cargar")
def confirmar(analisis_id):
    return confirmado_view(analisis_service.confirmar_analisis(get_db(), analisis_id, g.usuario, get_mail_sender()))


@bp.get("/estudios/<estudio_id>/informe.pdf")
@require_permission("informe_descargar")
def informe_del_estudio(estudio_id):
    archivo = analisis_service.obtener_informe_del_estudio(get_db(), estudio_id, g.usuario)
    return send_file(io.BytesIO(archivo.contenido), mimetype=archivo.tipo, as_attachment=True,
                     download_name=archivo.nombre)


@bp.get("/analisis/<analisis_id>/informe.pdf")
@require_permission("informe_descargar")
def informe_del_analisis(analisis_id):
    archivo = analisis_service.obtener_informe_del_analisis(get_db(), analisis_id, g.usuario)
    return send_file(io.BytesIO(archivo.contenido), mimetype=archivo.tipo, as_attachment=True,
                     download_name=archivo.nombre)


@bp.get("/estudios/historial")
@require_permission("informe_descargar")
def historial():
    """Estudios del paciente logueado, o de los pacientes del médico, con sus informes por versión."""
    return historial_view(analisis_service.listar_historial(get_db(), g.usuario))