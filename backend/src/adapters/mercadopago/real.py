"""Mercado Pago de verdad (API REST de Checkout Pro). Documentación:
https://www.mercadopago.com.ar/developers/es/docs/checkout-pro/landing"""
from decimal import Decimal

from src.adapters import HttpClient, RespuestaInvalida, SolicitudRechazada
from src.adapters.mercadopago.interfaz import PagoMP, PedidoDePago, Preferencia


class MercadoPagoReal:
    def __init__(self, http: HttpClient, prueba: bool):
        self.http = http
        self.prueba = prueba  # con credenciales de prueba (TEST-...) se usa la página de pago de prueba

    def crear_preferencia(self, pedido: PedidoDePago) -> Preferencia:
        cuerpo = {
            "items": [{
                "id": pedido.referencia,
                "title": pedido.titulo,
                "quantity": 1,
                "currency_id": "ARS",
                "unit_price": float(pedido.monto),
            }],
            "external_reference": pedido.referencia,
            "back_urls": {"success": pedido.url_vuelta, "failure": pedido.url_vuelta, "pending": pedido.url_vuelta},
            # las cuotas las maneja nuestro plan: cada cuota se paga en un solo pago
            "payment_methods": {"installments": 1},
        }
        # Mercado Pago solo vuelve solo (sin que el paciente toque "Volver al sitio") a una URL https
        if pedido.url_vuelta.startswith("https://"):
            cuerpo["auto_return"] = "approved"
        if pedido.url_notificacion:
            cuerpo["notification_url"] = pedido.url_notificacion
        if pedido.email:
            cuerpo["payer"] = {"email": pedido.email}

        respuesta = self.http.post("/checkout/preferences", cuerpo)
        try:
            url = respuesta["sandbox_init_point"] if self.prueba else respuesta["init_point"]
            return Preferencia(id=str(respuesta["id"]), url_pago=url)
        except (KeyError, TypeError):
            raise RespuestaInvalida(self.http.modulo, {"motivo": "preferencia"})

    def consultar_pago(self, pago_id: str) -> PagoMP | None:
        try:
            pago = self.http.get(f"/v1/payments/{pago_id}")
        except SolicitudRechazada as e:
            if e.status_externo in (400, 404):  # id inexistente (por ejemplo, la notificación de prueba del panel)
                return None
            raise
        try:
            return PagoMP(
                id=str(pago["id"]),
                estado=pago["status"],
                referencia=pago.get("external_reference"),
                monto=Decimal(str(pago["transaction_amount"])),
            )
        except (KeyError, TypeError):
            raise RespuestaInvalida(self.http.modulo, {"motivo": "pago"})