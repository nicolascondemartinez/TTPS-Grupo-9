"""Pacientes: alta, listado y ficha del médico, catálogo de parentescos, descarga del familiograma y médicos que
autoriza el paciente a ver su historia clínica."""
from datetime import date

from flask import Blueprint, Response, current_app, g, request

from src.core.avisos.mail_service import get_mail_sender
from src.core.clinico import autorizaciones as autorizaciones_service
from src.core.clinico import credenciales as credenciales_service
from src.core.clinico import familiares as familiares_service
from src.core.clinico import pacientes as pacientes_service
from src.core.clinico.validation import validar_alta_paciente
from src.core.database import get_db
from src.core.estudios.alta import pacientes_con_estudio_en_curso
from src.web.security import require_auth, require_permission
from src.web.views.paciente_view import (autorizacion_view, ficha_paciente_view, medicos_del_paciente_view,
                                        paciente_resumen_view, pacientes_view)

bp = Blueprint("pacientes", __name__)


@bp.post("/pacientes")
@require_permission("paciente_crear")
def alta():
    """Alta del paciente por su médico tratante. Errores: 400 por campo, 409 DNI_DUPLICADO, MAIL_EN_USO o
    DIAGNOSTICO_INCONSISTENTE (con el motivo), 503 FAMILIOGRAMA_NO_DISPONIBLE (reenviar con "sin_familiograma": true).
    "credenciales_enviadas": false si no salió el mail (el alta queda igual; se reenvía con /credenciales)."""
    datos = validar_alta_paciente(request.get_json(silent=True), date.today())
    paciente, enviado = pacientes_service.dar_de_alta(get_db(), datos, g.usuario, get_mail_sender(), _url_ingreso())
    return {**paciente_resumen_view(paciente), "credenciales_enviadas": enviado}, 201


@bp.post("/pacientes/<paciente_id>/credenciales")
@require_permission("paciente_crear")
def reenviar_credenciales(paciente_id):
    """Contraseña temporal nueva y mail de nuevo, mientras el paciente no haya ingresado (si ya ingresó, 409)."""
    enviado = credenciales_service.reenviar_credenciales(get_db(), paciente_id, g.usuario, get_mail_sender(), _url_ingreso())
    return {"credenciales_enviadas": enviado}


def _url_ingreso() -> str:
    return f"{current_app.config['FRONTEND_URL'].rstrip('/')}/ingreso"


@bp.get("/pacientes")
@require_permission("paciente_listar")
def listar():
    """Los pacientes que dio de alta el médico logueado y los que lo autorizaron (`a_cargo: false`), con si tienen un
    estudio sin finalizar."""
    db = get_db()
    pacientes = pacientes_service.listar_pacientes(db, g.usuario)
    return pacientes_view(pacientes, pacientes_con_estudio_en_curso(db, [p.usuario_id for p in pacientes]),
                          g.usuario.id)


@bp.get("/pacientes/<paciente_id>")
@require_permission("paciente_ver")
def ficha(paciente_id):
    """Ficha del paciente (solo lectura): datos, diagnóstico presuntivo, síntomas, historia clínica y médico tratante.
    La ven el médico que lo dio de alta y los médicos autorizados. 404 PACIENTE_NO_ENCONTRADO si no lo puede ver."""
    db = get_db()
    paciente, medico_alta, a_cargo = pacientes_service.ficha_del_paciente(db, paciente_id, g.usuario)
    en_curso = paciente.usuario_id in pacientes_con_estudio_en_curso(db, [paciente.usuario_id])
    return ficha_paciente_view(paciente, medico_alta, en_curso, a_cargo)


@bp.get("/pacientes/<paciente_id>/medicos-autorizados")
@require_permission("medico_autorizar")
def medicos_autorizados(paciente_id):
    """Para el propio paciente: su médico tratante, los médicos que autorizó y los que puede autorizar."""
    return medicos_del_paciente_view(autorizaciones_service.medicos_del_paciente(get_db(), paciente_id, g.usuario))


@bp.post("/pacientes/<paciente_id>/medicos-autorizados")
@require_permission("medico_autorizar")
def autorizar_medico(paciente_id):
    """El paciente autoriza a un médico a ver su historia clínica: 201 si es nuevo, 200 si ya estaba autorizado.
    404 MEDICO_NO_ENCONTRADO; 409 MEDICO_DEL_ALTA. Al médico le llega un aviso y un mail."""
    medico_id = autorizaciones_service.validar_autorizacion(request.get_json(silent=True))
    autorizacion, nueva = autorizaciones_service.autorizar_medico(get_db(), paciente_id, medico_id, g.usuario,
                                                                  get_mail_sender())
    return autorizacion_view(autorizacion), 201 if nueva else 200


@bp.get("/parentescos")
@require_permission("familiar_crear")
def parentescos():
    """Catálogo del módulo 1 (Familiograma) para el selector de parentesco."""
    return {"parentescos": [{"id": p.id, "nombre": p.nombre} for p in familiares_service.parentescos()]}


@bp.get("/pacientes/<paciente_id>/familiograma")
@require_auth
def familiograma(paciente_id):
    """Lo descargan el médico que dio de alta al paciente, los médicos autorizados y el propio paciente (si no, 404)."""
    archivo = familiares_service.familiograma_del_paciente(get_db(), paciente_id, g.usuario)
    # Siempre como descarga: un SVG puede traer scripts y este viene de un módulo externo.
    return Response(archivo.contenido, mimetype=archivo.tipo, headers={
        "Content-Disposition": f'attachment; filename="{archivo.nombre}"',
        "X-Content-Type-Options": "nosniff",
    })
