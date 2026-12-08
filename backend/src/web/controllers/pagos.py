"""Presupuesto y pago particular. El administrativo emite el presupuesto; el paciente lo ve y lo paga."""
from flask import Blueprint, g, request

from src.adapters.cupones import get_cupones
from src.core.avisos.mail_service import get_mail_sender
from src.core.database import get_db
from src.core.pagos import cuotas as cuotas_service
from src.core.pagos import service as pagos_service
from src.core.pagos.cupones import leer_codigo
from src.web.security import require_permission
from src.web.views.pago_view import (cupon_view, estudios_del_paciente_view, pago_view,
                                    pendientes_de_presupuesto_view, presupuesto_view)

bp = Blueprint("pagos", __name__)


@bp.get("/presupuestos/pendientes")
@require_permission("presupuesto_emitir")
def pendientes():
    pendientes = pagos_service.listar_pendientes_de_presupuesto(get_db())
    return pendientes_de_presupuesto_view(pendientes, pagos_service.precio)


@bp.get("/presupuestos/mios")
@require_permission("presupuesto_ver")
def mios():
    """Para la pantalla "Presupuesto y pago" del paciente: sus estudios con su situación de pago."""
    db = get_db()
    estudios = pagos_service.listar_estudios_del_paciente(db, g.usuario)
    planes = {estudio.id: cuotas_service.plan_vigente(db, estudio) for estudio, _, _ in estudios}
    return estudios_del_paciente_view(estudios, planes)


@bp.post("/estudios/<estudio_id>/presupuesto")
@require_permission("presupuesto_emitir")
def emitir(estudio_id):
    presupuesto = pagos_service.emitir_presupuesto(get_db(), estudio_id, g.usuario, get_mail_sender())
    return presupuesto_view(presupuesto), 201


@bp.get("/estudios/<estudio_id>/presupuesto")
@require_permission("presupuesto_ver")
def ver(estudio_id):
    return presupuesto_view(pagos_service.obtener_presupuesto(get_db(), estudio_id, g.usuario))


@bp.post("/estudios/<estudio_id>/cupon/validar")
@require_permission("cupon_aplicar")
def validar_cupon(estudio_id):
    """Antes de pagar: el paciente ve cuánto le descuenta el cupón."""
    codigo = leer_codigo(request.get_json(silent=True))
    aplicado = pagos_service.ver_descuento(get_db(), estudio_id, g.usuario, codigo, get_cupones())
    return cupon_view(aplicado)


@bp.post("/estudios/<estudio_id>/pagos")
@require_permission("pago_realizar")
def pagar(estudio_id):
    # el cupón es opcional: {"codigo_cupon": "..."}
    codigo = leer_codigo(request.get_json(silent=True), obligatorio=False)
    estudio, monto, descuento = pagos_service.pagar_particular(
        get_db(), estudio_id, g.usuario, get_mail_sender(), codigo_cupon=codigo, cupones=get_cupones())
    return pago_view(estudio, monto, descuento), 201