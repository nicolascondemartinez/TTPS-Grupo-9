"""Estudios: alta y re-análisis por el médico tratante, vista previa de los genes que trae bioinformática y búsqueda
de genes."""
from flask import Blueprint, g, request

from src.adapters.bioinformatica import get_bioinformatica
from src.core.avisos.mail_service import get_mail_sender
from src.core.database import get_db
from src.core.estudios import alta as alta_service
from src.core.estudios import reanalisis as reanalisis_service
from src.core.estudios.validation import (validar_alta_estudio, validar_busqueda_de_genes, validar_consulta_de_genes,
                                          validar_consulta_de_reanalisis, validar_reanalisis)
from src.core.models import Paciente
from src.web.security import require_permission
from src.web.views.estudio_view import (estudio_creado_view, genes_view, reanalisis_contexto_view,
                                        reanalisis_creado_view, reanalisis_genes_view)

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


@bp.get("/estudios/<estudio_id>/reanalisis")
@require_permission("estudio_reanalizar")
def reanalisis_contexto(estudio_id):
    """Lo ya analizado en el estudio (análisis, patologías, genes, hallazgos) y si se puede pedir el re-análisis
    (solo Finalizado). 404 ESTUDIO_NO_ENCONTRADO si no existe o el médico no ve al paciente."""
    db = get_db()
    estudio = reanalisis_service.obtener_estudio_visible(db, estudio_id, g.usuario)
    return reanalisis_contexto_view(
        estudio, db.get(Paciente, estudio.paciente_id), reanalisis_service.patologias_analizadas(estudio),
        reanalisis_service.genes_analizados(estudio), reanalisis_service.hallazgos_ya_pedidos(estudio))


@bp.get("/estudios/<estudio_id>/reanalisis/genes")
@require_permission("estudio_reanalizar")
def reanalisis_genes(estudio_id):
    """?patologias=<id>,<id>&hallazgos=true&manuales=GEN,GEN (todo opcional): los genes nuevos, los ya analizados
    que no se vuelven a pedir y la regla del Pompe urgente. 400 por una patología ya analizada o un gen que no existe;
    409 ESTADO_INVALIDO si el estudio no está Finalizado; 503 si bioinformática no responde."""
    pedido = reanalisis_service.vista_previa(get_db(), estudio_id, validar_consulta_de_reanalisis(request.args),
                                             g.usuario)
    return reanalisis_genes_view(pedido)


@bp.post("/estudios/<estudio_id>/reanalisis")
@require_permission("estudio_reanalizar")
def reanalisis(estudio_id):
    """Pide el re-análisis: análisis nuevo en el mismo estudio, que pasa a En análisis por bioinformática, y aviso a
    los bioinformáticos. Errores: 400 por campo, 404 ESTUDIO_NO_ENCONTRADO o PATOLOGIA_NO_ENCONTRADA, 409
    ESTADO_INVALIDO o SIN_GENES_NUEVOS, 503 si bioinformática no responde."""
    db = get_db()
    analisis = reanalisis_service.pedir_reanalisis(db, estudio_id, validar_reanalisis(request.get_json(silent=True)),
                                                   g.usuario, get_mail_sender())
    db.refresh(analisis)
    return reanalisis_creado_view(analisis), 201
