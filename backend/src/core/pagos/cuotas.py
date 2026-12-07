"""Pago en cuotas con Mercado Pago (Checkout Pro).

Recorrido:
1. El paciente elige en cuántas cuotas paga (1, 3, 6 o 12) y, si tiene, su cupón: se arma el plan
   (crear_plan). El cupón se usa en ese momento y descuenta del total.
2. Para pagar la próxima cuota se crea una "preferencia" en Mercado Pago y se manda al paciente a pagar
   (iniciar_pago). Las cuotas se pagan en orden.
3. Mercado Pago avisa que se pagó por dos caminos, y los dos terminan en registrar_pago:
   - el paciente vuelve a la app con ?payment_id=... y el front lo manda a confirmar;
   - Mercado Pago llama al webhook del back (solo si el back es público, no con localhost).
   Llegue por donde llegue, se le pregunta a Mercado Pago por el pago (no se confía en la URL) y se registra
   una sola vez.
4. Con la primera cuota el estudio pasa a Pagado y el paciente ya puede sacar turno; el resto de las cuotas
   queda como deuda en el registro financiero del administrativo.

Los montos del estudio están en dólares; Mercado Pago cobra en pesos con una cotización fija (COTIZACION_DOLAR).
"""
import logging
from datetime import datetime, timezone
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.adapters.cupones import Cupones
from src.adapters.mercadopago import MercadoPago, PagoMP, PedidoDePago
from src.core.avisos.mail_service import MailSender
from src.core.avisos.service import notificar
from src.core.common.errors import ApiError, validation_error
from src.core.common.validation import validar_uuid
from src.core.enums import EstadoEstudio, OrigenPago, TipoAviso
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Cuota, Estudio, MovimientoFinanciero, PlanPago, Usuario
from src.core.pagos.cupones import CENTAVOS, canjear_cupon, validar_cupon
from src.core.pagos.service import _a_pagar, obtener_estudio

logger = logging.getLogger(__name__)

COTIZACION_DOLAR = Decimal("1600")  # pesos por dólar, fija
CANTIDADES_DE_CUOTAS = (1, 3, 6, 12)
PENDIENTES_DE_PAGO = (EstadoEstudio.creado, EstadoEstudio.rechazado)


# --- Cuentas ---

def dividir_en_cuotas(total: Decimal, cantidad: int) -> list[Decimal]:
    """Cuotas iguales redondeadas a centavos; la última se lleva lo que sobra: 590 en 3 = 196,66 + 196,66 + 196,68."""
    cuota = (total / cantidad).quantize(CENTAVOS, rounding=ROUND_DOWN)
    return [cuota] * (cantidad - 1) + [total - cuota * (cantidad - 1)]


def en_pesos(dolares: Decimal, cotizacion: Decimal = COTIZACION_DOLAR) -> Decimal:
    return (dolares * cotizacion).quantize(CENTAVOS)


def leer_cantidad(datos) -> int:
    """La cantidad de cuotas que manda el front ({"cantidad_cuotas": 3})."""
    cantidad = datos.get("cantidad_cuotas") if isinstance(datos, dict) else None
    if isinstance(cantidad, bool) or cantidad not in CANTIDADES_DE_CUOTAS:
        opciones = ", ".join(str(c) for c in CANTIDADES_DE_CUOTAS)
        raise validation_error([{"campo": "cantidad_cuotas", "problema": f"Elegí {opciones} cuotas"}])
    return cantidad


# --- Consultas ---

def plan_vigente(session: Session, estudio: Estudio) -> PlanPago | None:
    """El último plan del estudio. Si el estudio volvió a esperar el pago (perdió el pago por las 5
    inasistencias) y ese plan ya tenía cuotas pagas, ese plan se perdió: hay que armar uno nuevo."""
    plan = session.scalars(
        select(PlanPago).where(PlanPago.estudio_id == estudio.id).order_by(PlanPago.created_at.desc())
    ).first()
    if plan is not None and estudio.estado in PENDIENTES_DE_PAGO and cuotas_pagadas(plan) > 0:
        return None
    return plan


def cuotas_pagadas(plan: PlanPago) -> int:
    return sum(1 for c in plan.cuotas if c.pagada_at is not None)


def proxima_cuota(plan: PlanPago) -> Cuota | None:
    """La primera cuota sin pagar (se pagan en orden), o None si ya pagó todo."""
    return next((c for c in plan.cuotas if c.pagada_at is None), None)


def saldo(plan: PlanPago) -> Decimal:
    """Lo que falta pagar del plan, en dólares."""
    return sum((c.monto for c in plan.cuotas if c.pagada_at is None), Decimal("0.00"))


# --- Elegir el plan ---

def crear_plan(session: Session, estudio_id: str, paciente: Usuario, cantidad: int, mail: MailSender,
               codigo_cupon: str | None = None, cupones: Cupones | None = None) -> PlanPago | None:
    """Arma el plan de cuotas sobre lo que le toca pagar (el total o la diferencia) y usa el cupón, si hay.
    Con un cupón del 100 % no hay nada que pagar: el estudio pasa directo a Pagado y devuelve None."""
    estudio = obtener_estudio(session, estudio_id, paciente, bloquear=True)
    if plan_vigente(session, estudio) is not None:
        raise ApiError(409, "PLAN_YA_ELEGIDO", "Ya elegiste en cuántas cuotas pagar este estudio")
    monto, concepto = _a_pagar(session, estudio)

    descuento, cupon = Decimal("0"), None
    if codigo_cupon:
        aplicado = validar_cupon(cupones, paciente, codigo_cupon, monto)
        cupon = canjear_cupon(session, cupones, paciente, estudio, aplicado.codigo)
        monto, descuento = aplicado.monto_a_pagar, aplicado.descuento

    if monto <= 0:  # cupón del 100 %: no entra plata, así que no hay cuotas ni movimiento
        _estudio_pagado(session, estudio, mail, "Con tu cupón el estudio no tiene costo. Ya podés sacar el turno.")
        session.commit()
        return None

    plan = PlanPago(estudio_id=estudio.id, concepto=concepto, cantidad_cuotas=cantidad, monto_total=monto,
                    monto_descuento=descuento, cupon_id=cupon.id if cupon else None, cotizacion=COTIZACION_DOLAR)
    for numero, monto_cuota in enumerate(dividir_en_cuotas(monto, cantidad), start=1):
        plan.cuotas.append(Cuota(numero=numero, monto=monto_cuota, monto_ars=en_pesos(monto_cuota)))
    session.add(plan)
    session.commit()
    return plan


# --- Pagar una cuota ---

def iniciar_pago(session: Session, estudio_id: str, paciente: Usuario, mp: MercadoPago,
                 url_front: str, url_back: str | None) -> str:
    """Crea en Mercado Pago el cobro de la próxima cuota y devuelve la URL a la que hay que mandar al paciente."""
    estudio = obtener_estudio(session, estudio_id, paciente, bloquear=True)
    plan = plan_vigente(session, estudio)
    if plan is None:
        raise ApiError(409, "SIN_PLAN_DE_PAGO", "Primero elegí en cuántas cuotas vas a pagar")
    cuota = proxima_cuota(plan)
    if cuota is None:
        raise ApiError(409, "PLAN_PAGADO", "Ya pagaste todas las cuotas")

    # el webhook solo sirve si Mercado Pago puede llegar al back (https público, no localhost)
    notificacion = f"{url_back.rstrip('/')}/api/pagos/mercadopago/webhook" if url_back and url_back.startswith("https://") else None
    preferencia = mp.crear_preferencia(PedidoDePago(
        referencia=str(cuota.id),
        titulo=f"Exoma clínico - cuota {cuota.numero} de {plan.cantidad_cuotas}",
        monto=cuota.monto_ars,
        url_vuelta=f"{url_front.rstrip('/')}/paciente/pagos",
        url_notificacion=notificacion,
        email=paciente.email,
    ))
    cuota.mp_preferencia_id = preferencia.id
    session.commit()
    return preferencia.url_pago


# --- Registrar el pago (vuelta del paciente o webhook) ---

def registrar_pago(session: Session, pago_id: str, mp: MercadoPago, mail: MailSender) -> tuple[PagoMP | None, Cuota | None]:
    """Le pregunta a Mercado Pago por el pago y, si está aprobado, registra la cuota. Se puede llamar varias
    veces con el mismo pago (vuelta + webhook): la cuota se registra una sola vez.
    Devuelve el pago (None si Mercado Pago no lo conoce) y la cuota (None si no es de una cuota nuestra)."""
    pago = mp.consultar_pago(str(pago_id))
    if pago is None or not pago.referencia or not validar_uuid(pago.referencia):
        return pago, None
    # traba la cuota: si la vuelta y el webhook llegan a la vez, el segundo espera y la encuentra pagada
    cuota = session.scalars(select(Cuota).where(Cuota.id == pago.referencia).with_for_update()).first()
    if cuota is None or not pago.aprobado or cuota.pagada_at is not None:
        session.commit()  # suelta la traba
        return pago, cuota
    if pago.monto < cuota.monto_ars:
        logger.error("[MERCADOPAGO] El pago %s es de $%s y la cuota %s es de $%s: no se registra",
                     pago.id, pago.monto, cuota.id, cuota.monto_ars)
        session.commit()
        return pago, cuota

    plan = cuota.plan
    estudio = obtener_estudio(session, str(plan.estudio_id), plan.estudio.paciente.usuario, bloquear=True)
    cuota.pagada_at = datetime.now(timezone.utc)
    cuota.mp_pago_id = str(pago.id)
    primera = cuota.numero == 1  # el descuento del cupón se registra con la primera cuota
    session.add(MovimientoFinanciero(
        estudio_id=estudio.id, origen=OrigenPago.paciente, concepto=plan.concepto, monto=cuota.monto,
        monto_descuento=plan.monto_descuento if primera else Decimal("0"),
        cupon_id=plan.cupon_id if primera else None, registrado_por_id=estudio.paciente_id, cuota_id=cuota.id,
    ))

    de = f"la cuota {cuota.numero} de {plan.cantidad_cuotas}"
    if estudio.estado in PENDIENTES_DE_PAGO:
        _estudio_pagado(session, estudio, mail, f"Recibimos {de}. Ya podés sacar el turno para la extracción de sangre.")
    else:
        resto = ("Terminaste de pagar el estudio." if proxima_cuota(plan) is None
                 else f"Te quedan {plan.cantidad_cuotas - cuotas_pagadas(plan)} cuotas.")
        notificar(session, estudio.paciente.usuario, TipoAviso.cuota_pagada, "Cuota pagada",
                  f"Recibimos {de}. {resto}", estudio_id=estudio.id, mail=mail)
    session.commit()
    return pago, cuota


def _estudio_pagado(session: Session, estudio: Estudio, mail: MailSender, mensaje: str) -> None:
    paciente = estudio.paciente.usuario
    cambiar_estado_estudio(session, estudio, EstadoEstudio.pagado, paciente.id)
    notificar(session, paciente, TipoAviso.puede_sacar_turno, "Pago registrado", mensaje,
              estudio_id=estudio.id, mail=mail)