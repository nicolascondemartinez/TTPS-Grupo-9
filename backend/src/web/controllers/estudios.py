"""Estudios: alta por el médico tratante y vista previa de los genes que trae bioinformática."""
from flask import Blueprint, g, request

from src.core.database import get_db
from src.core.estudios import alta as alta_service
from src.core.estudios.validation import validar_alta_estudio, validar_consulta_de_genes
from src.web.security import require_permission
from src.web.views.estudio_view import estudio_creado_view, genes_view

bp = Blueprint("estudios", __name__)


@bp.get("/estudios/genes")
@require_permission("estudio_crear")
def genes():
    """?patologias=<id>,<id>[&paciente=<id>]: los genes de cada patología según bioinformática, para mostrarlos antes
    de confirmar, y con el paciente, la regla del Pompe urgente. 503 si bioinformática no responde."""
    ids, paciente_id = validar_consulta_de_genes(request.args.get("patologias"), request.args.get("paciente"))
    por_patologia, unificados, regla = alta_service.vista_previa(get_db(), ids, g.usuario, paciente_id)
    return genes_view(por_patologia, unificados, regla)


@bp.post("/estudios")
@require_permission("estudio_crear")
def alta():
    """Alta del estudio en estado Creado. Errores: 400 por campo, 404 PACIENTE_NO_ENCONTRADO o
    PATOLOGIA_NO_ENCONTRADA, 409 ESTUDIO_EN_CURSO, SIN_GENES o SIN_PERFIL_MEDICO, 503 si bioinformática no responde."""
    db = get_db()
    estudio = alta_service.dar_de_alta(db, validar_alta_estudio(request.get_json(silent=True)), g.usuario)
    db.refresh(estudio)
    return estudio_creado_view(estudio), 201
