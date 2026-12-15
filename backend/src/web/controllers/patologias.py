"""Patologías: las define y modifica el gerente médico (no hay baja); el médico las lista."""
from flask import Blueprint, request

from src.web.security import require_permission
from src.core.database import get_db
from src.core.clinico import service as clinico_service
from src.core.clinico.validation import (
    validar_alta_patologia,
    validar_modificacion_patologia,
    validar_pedido_diagnostico,
)
from src.web.views.diagnostico_view import orientacion_view
from src.web.views.patologia_view import patologia_view, patologias_view

bp = Blueprint("patologias", __name__)


@bp.get("/patologias")
@require_permission("patologia_listar")
def listar():
    return patologias_view(clinico_service.listar_patologias(get_db()))


@bp.get("/patologias/<patologia_id>")
@require_permission("patologia_listar")
def ver(patologia_id):
    return patologia_view(clinico_service.obtener_patologia(get_db(), patologia_id))


@bp.post("/patologias")
@require_permission("patologia_crear")
def crear():
    nombre, cardinales, secundarios = validar_alta_patologia(request.get_json(silent=True))
    return patologia_view(clinico_service.crear_patologia(get_db(), nombre, cardinales, secundarios)), 201


@bp.post("/patologias/orientar-sintomas")
@require_permission("patologia_listar")
def orientar_sintomas():
    """Recomendaciones para el formulario del médico al elegir síntomas: orienta, no valida ni bloquea el alta."""
    patologia_ids, codigos = validar_pedido_diagnostico(request.get_json(silent=True))
    return orientacion_view(clinico_service.orientar_sintomas_presuntivos(get_db(), patologia_ids, codigos))


@bp.put("/patologias/<patologia_id>")
@require_permission("patologia_editar")
def modificar(patologia_id):
    cardinales, secundarios = validar_modificacion_patologia(request.get_json(silent=True))
    return patologia_view(clinico_service.modificar_patologia(get_db(), patologia_id, cardinales, secundarios))
