"""Mercado Pago (Checkout Pro), para cobrar las cuotas del estudio.

Variables de entorno:
    MERCADOPAGO_MODE          mock | real (vacía: ADAPTERS_MODE, y si no, mock)
    MERCADOPAGO_ACCESS_TOKEN  el Access Token de la aplicación (secreto: solo en el .env del back)

    from src.adapters.mercadopago import get_mercadopago

    mp = get_mercadopago()
    preferencia = mp.crear_preferencia(PedidoDePago(...))   # preferencia.url_pago: a donde mandar al paciente
    pago = mp.consultar_pago(payment_id)                     # pago.aprobado, pago.referencia, pago.monto
"""
import os

from src.adapters import HttpClient, leer_config
from src.adapters.mercadopago.interfaz import APROBADO, MercadoPago, PagoMP, PedidoDePago, Preferencia
from src.adapters.mercadopago.mock import MercadoPagoMock
from src.adapters.mercadopago.real import MercadoPagoReal

URL_API = "https://api.mercadopago.com"


def get_mercadopago() -> MercadoPago:
    config = leer_config("MERCADOPAGO", timeout_por_defecto=15)
    if config.modo == "mock":
        return MercadoPagoMock()
    token = os.environ.get("MERCADOPAGO_ACCESS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("MERCADOPAGO_MODE=real requiere MERCADOPAGO_ACCESS_TOKEN")
    http = HttpClient("MERCADOPAGO", config.url or URL_API, f"Bearer {token}", config.timeout,
                      header_api_key="Authorization")
    return MercadoPagoReal(http, prueba=token.startswith("TEST-"))


__all__ = ["APROBADO", "MercadoPago", "PagoMP", "PedidoDePago", "Preferencia", "get_mercadopago"]