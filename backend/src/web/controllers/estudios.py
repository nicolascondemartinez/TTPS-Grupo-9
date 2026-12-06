"""Estudios: alta por el médico tratante, vista previa de los genes que trae bioinformática y búsqueda de genes."""
from flask import Blueprint, g, request

from src.adapters.bioinformatica import get_bioinformatica
from src.core.database import get_db
from src.core.estudios import alta as alta_service
from src.core.estudios.validation import (validar_alta_estudio, validar_busqueda_de_genes,
                                          validar_consulta_de_genes)
from src.web.security import require_permission
from src.web.views.estudio_view import estudio_creado_view, genes_view

bp = Blueprint("estudios", __name__)


@bp.get("/genes")
@require_permission("estudio_crear")
def buscar_genes():
    """?q=GA: genes de bioinformática que empiezan así (desde 2 caracteres; con menos, lista vacía).
    503 si bioinformática no responde."""
    prefijo = validar_busqueda_de_genes(request.args.get("q"))
    return {"genes": get_bioinformatica().buscar_genes(prefijo) if prefijo else []}


@bp.get("/estudios/genes")
@require_permission("estudio_crear")
def genes():
    """?patologias=<id>,<id>[&paciente=<id>][&hallazgos=true][&manuales=GEN,GEN]: los genes por origen, el total sin
    repetidos y el monto estimado, para mostrarlos antes de confirmar; con el paciente, la regla del Pompe urgente.
    400 si un gen manual no existe en bioinformática; 503 si bioinformática no responde."""
    pedidos, regla = alta_service.vista_previa(get_db(), validar_consulta_de_genes(request.args), g.usuario)
    return genes_view(pedidos, regla)


@bp.post("/estudios")
@require_permission("estudio_crear")
def alta():
    """Alta del estudio en estado Creado. Errores: 400 por campo (también un gen manual que no existe), 404
    PACIENTE_NO_ENCONTRADO o PATOLOGIA_NO_ENCONTRADA, 409 ESTUDIO_EN_CURSO, SIN_GENES o SIN_PERFIL_MEDICO,
    503 si bioinformática no responde."""
    db = get_db()
    estudio = alta_service.dar_de_alta(db, validar_alta_estudio(request.get_json(silent=True)), g.usuario)
    db.refresh(estudio)
    return estudio_creado_view(estudio), 201
