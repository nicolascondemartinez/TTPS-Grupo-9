"""Cupones de descuento: el gerente médico los genera y se los asigna a los médicos; el médico se los asigna a sus
pacientes. Validarlos y usarlos al pagar está en pagos."""
from flask import Blueprint, Response, g, request

from src.adapters.cupones import get_cupones
from src.core.avisos.mail_service import get_mail_sender
from src.core.cupones import pdf as cupon_pdf
from src.core.cupones import service as cupones_service
from src.core.cupones.validation import validar_codigo, validar_generacion, validar_id
from src.core.database import get_db
from src.web.security import require_permission
from src.web.views.cupon_view import cupones_generados_view, cupones_view

bp = Blueprint("cupones", __name__)


@bp.get("/cupones")
@require_permission("cupon_listar")
def listar():
    """El gerente ve todos los cupones; el médico, los suyos. Con el estado y el vencimiento del módulo 3."""
    return cupones_view(cupones_service.listar(get_db(), g.usuario, get_cupones()))


@bp.post("/cupones")
@require_permission("cupon_crear")
def generar():
    """{"descuento_porcentaje": 15, "cantidad": 10}: el módulo 3 genera los cupones (vencen a los 30 días).
    400 por campo; 409 SIN_PERFIL_GERENTE o CUPONES_OTRO_GERENTE; 503 si el módulo no responde."""
    cupones = cupones_service.generar(get_db(), g.usuario, validar_generacion(request.get_json(silent=True)),
                                      get_cupones())
    return cupones_generados_view(cupones), 201


@bp.post("/cupones/<codigo>/medico")
@require_permission("cupon_emitir")
def asignar_a_medico(codigo):
    """{"medico_id": "<uuid>"}: el gerente le asigna el cupón a un médico. 404 CUPON_INEXISTENTE o
    MEDICO_NO_ENCONTRADO; 409 CUPON_YA_ASIGNADO; 400 CUPON_NO_HABILITADO si venció."""
    cupones_service.asignar_a_medico(get_db(), validar_codigo(codigo),
                                     validar_id(request.get_json(silent=True), "medico_id"), get_cupones())
    return {"asignado": True}


@bp.post("/cupones/<codigo>/paciente")
@require_permission("cupon_asignar")
def asignar_a_paciente(codigo):
    """{"paciente_id": "<uuid>"}: el médico le asigna uno de sus cupones a uno de sus pacientes, que recibe un aviso
    y un mail con el código. 404 CUPON_INEXISTENTE o PACIENTE_NO_ENCONTRADO; 409 CUPON_YA_ASIGNADO o
    PACIENTE_CON_CUPON; 400 CUPON_NO_HABILITADO si venció."""
    cupones_service.asignar_a_paciente(get_db(), validar_codigo(codigo),
                                       validar_id(request.get_json(silent=True), "paciente_id"), g.usuario,
                                       get_cupones(), get_mail_sender())
    return {"asignado": True}


@bp.get("/cupones/<codigo>/cupon.pdf")
@require_permission("cupon_listar")
def descargar_pdf(codigo):
    """El PDF para darle al paciente (solo con el código). 404 si no es del médico o el módulo no lo tiene; 409 si ya
    se usó; 400 si venció."""
    codigo = validar_codigo(codigo)
    item = cupones_service.para_imprimir(get_db(), codigo, g.usuario, get_cupones())
    medico, paciente = item.medico, item.paciente
    contenido = cupon_pdf.cupon_pdf(cupon_pdf.DatosCupon(
        codigo=item.cupon.codigo_externo,
        descuento_porcentaje=item.cupon.descuento_porcentaje,
        vencimiento=item.modulo.fecha_vencimiento,
        medico=f"{medico.nombre} {medico.apellido}" if medico else None,
        paciente=f"{paciente.apellido}, {paciente.nombre}" if paciente else None,
    ))
    return Response(contenido, mimetype="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{cupon_pdf.nombre_del_archivo(codigo)}"'})
