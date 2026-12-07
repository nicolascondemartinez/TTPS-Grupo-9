"""Pago en cuotas con Mercado Pago. El paciente elige el plan y paga cada cuota en Mercado Pago; al volver
(o por el webhook, si el back es público) se registra la cuota. Ver src/core/pagos/cuotas.py."""
from flask import Blueprint, current_app, g, request

from src.adapters.cupones import get_cupones
from src.adapters.mercadopago import get_mercadopago
from src.core.avisos.mail_service import get_mail_sender
from src.core.common.errors import ApiError, validation_error
from src.core.database import get_db
from src.core.pagos import cuotas as cuotas_service
from src.core.pagos.cupones import leer_codigo
from src.web.security import require_permission
from src.web.views.pago_view import plan_view

bp = Blueprint("cuotas", __name__)


@bp.post("/estudios/<estudio_id>/plan-pago")
@require_permission("pago_realizar")
def elegir_plan(estudio_id):
    """{"cantidad_cuotas": 1 | 3 | 6 | 12, "codigo_cupon": "..." (opcional)}"""
    datos = request.get_json(silent=True)
    cantidad = cuotas_service.leer_cantidad(datos)
    codigo = leer_codigo(datos, obligatorio=False)
    plan = cuotas_service.crear_plan(get_db(), estudio_id, g.usuario, cantidad, get_mail_sender(),
                                     codigo_cupon=codigo, cupones=get_cupones())
    # plan None: el cupón cubrió todo y el estudio ya quedó pagado
    return {"plan": plan_view(plan) if plan else None}, 201


@bp.post("/estudios/<estudio_id>/cuotas/pagar")
@require_permission("pago_realizar")
def pagar_cuota(estudio_id):
    """Crea el cobro de la próxima cuota en Mercado Pago. El front manda al paciente a `url_pago`."""
    url = cuotas_service.iniciar_pago(get_db(), estudio_id, g.usuario, get_mercadopago(),
                                      current_app.config["FRONTEND_URL"], current_app.config["BACKEND_URL"])
    return {"url_pago": url}


@bp.post("/pagos/mercadopago/confirmar")
@require_permission("pago_realizar")
def confirmar():
    """Al volver de Mercado Pago el front manda el payment_id que vino en la URL: {"payment_id": "..."}."""
    datos = request.get_json(silent=True)
    pago_id = str(datos.get("payment_id") or "").strip() if isinstance(datos, dict) else ""
    if not pago_id or pago_id == "null":  # "null": el paciente volvió sin pagar
        raise validation_error([{"campo": "payment_id", "problema": "es obligatorio"}])
    pago, cuota = cuotas_service.registrar_pago(get_db(), pago_id, get_mercadopago(), get_mail_sender())
    if pago is None or cuota is None or cuota.plan.estudio.paciente_id != g.usuario.id:
        raise ApiError(404, "PAGO_NO_ENCONTRADO", "No encontramos ese pago")
    return {
        "estudio_id": str(cuota.plan.estudio_id),
        "estado_pago": pago.estado,
        "cuota_registrada": cuota.pagada_at is not None,
        "cuota": cuota.numero,
        "cantidad_cuotas": cuota.plan.cantidad_cuotas,
    }


@bp.post("/pagos/mercadopago/webhook")
def webhook():
    """Mercado Pago avisa acá cuando cambia un pago. No lleva sesión: cualquiera podría llamarlo, por eso no se
    confía en lo que manda: solo se usa el id para preguntarle a Mercado Pago por el pago, con nuestro token.
    Llega como ?type=payment&data.id=123 (o el formato viejo ?topic=payment&id=123) y en el JSON."""
    datos = request.get_json(silent=True)
    datos = datos if isinstance(datos, dict) else {}
    data = datos.get("data") if isinstance(datos.get("data"), dict) else {}
    tipo = request.args.get("type") or request.args.get("topic") or datos.get("type") or datos.get("topic")
    pago_id = request.args.get("data.id") or request.args.get("id") or data.get("id")
    if tipo == "payment" and pago_id:
        # si Mercado Pago no responde sale un 5xx y Mercado Pago vuelve a avisar más tarde
        cuotas_service.registrar_pago(get_db(), str(pago_id), get_mercadopago(), get_mail_sender())
    return "", 200  # cualquier otro aviso (merchant_order, etc.) se ignora