"""Mercado Pago simulado: no sale de la app. La "página de pago" es directamente la URL de vuelta con el pago
aprobado, así se puede probar todo el recorrido sin credenciales. No guarda nada en memoria: el id del pago
simulado lleva adentro la cuota y el monto, así sobrevive a que se reinicie el back."""
import secrets
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from src.adapters.mercadopago.interfaz import APROBADO, PagoMP, PedidoDePago, Preferencia

PREFIJO = "mock"


class MercadoPagoMock:
    def crear_preferencia(self, pedido: PedidoDePago) -> Preferencia:
        pago_id = f"{PREFIJO}_{pedido.referencia}_{pedido.monto}"
        parametros = urlencode({"payment_id": pago_id, "status": APROBADO, "external_reference": pedido.referencia})
        return Preferencia(id=f"{PREFIJO}-pref-{secrets.token_hex(4)}", url_pago=f"{pedido.url_vuelta}?{parametros}")

    def consultar_pago(self, pago_id: str) -> PagoMP | None:
        partes = str(pago_id).split("_")
        if len(partes) != 3 or partes[0] != PREFIJO:
            return None
        try:
            monto = Decimal(partes[2])
        except InvalidOperation:
            return None
        return PagoMP(id=str(pago_id), estado=APROBADO, referencia=partes[1], monto=monto)