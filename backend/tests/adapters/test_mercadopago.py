"""Adaptador de Mercado Pago: el real se prueba con un cliente HTTP falso (sin salir a internet)."""
from decimal import Decimal

import pytest

from src.adapters import SolicitudRechazada
from src.adapters.mercadopago import PedidoDePago, get_mercadopago
from src.adapters.mercadopago.mock import MercadoPagoMock
from src.adapters.mercadopago.real import MercadoPagoReal

PEDIDO = PedidoDePago(referencia="cuota-1", titulo="Exoma - cuota 1 de 3", monto=Decimal("314656.00"),
                      url_vuelta="https://exoma.vercel.app/paciente/pagos",
                      url_notificacion="https://api.exoma.com/api/pagos/mercadopago/webhook", email="p@x.com")


class HttpFalso:
    modulo = "MERCADOPAGO"

    def __init__(self, respuesta=None, error=None):
        self.respuesta, self.error, self.pedidos = respuesta, error, []

    def post(self, ruta, cuerpo):
        self.pedidos.append((ruta, cuerpo))
        return self.respuesta

    def get(self, ruta):
        self.pedidos.append((ruta, None))
        if self.error:
            raise self.error
        return self.respuesta


def test_crea_la_preferencia_con_la_vuelta_y_el_webhook():
    http = HttpFalso({"id": "pref-1", "init_point": "https://mp/pagar", "sandbox_init_point": "https://sandbox/pagar"})
    preferencia = MercadoPagoReal(http, prueba=False).crear_preferencia(PEDIDO)
    assert (preferencia.id, preferencia.url_pago) == ("pref-1", "https://mp/pagar")
    ruta, cuerpo = http.pedidos[0]
    assert ruta == "/checkout/preferences"
    assert cuerpo["items"][0]["unit_price"] == 314656.0 and cuerpo["items"][0]["currency_id"] == "ARS"
    assert cuerpo["external_reference"] == "cuota-1"
    assert cuerpo["auto_return"] == "approved"
    assert cuerpo["notification_url"].endswith("/webhook")
    assert cuerpo["payment_methods"] == {"installments": 1}
    # con credenciales de prueba, la página de pago de prueba
    assert MercadoPagoReal(http, prueba=True).crear_preferencia(PEDIDO).url_pago == "https://sandbox/pagar"


def test_sin_https_no_pide_volver_solo():
    http = HttpFalso({"id": "p", "init_point": "u"})
    local = PedidoDePago("c", "t", Decimal("1"), "http://localhost:5173/paciente/pagos")
    MercadoPagoReal(http, prueba=False).crear_preferencia(local)
    assert "auto_return" not in http.pedidos[0][1] and "notification_url" not in http.pedidos[0][1]


def test_consulta_el_pago():
    http = HttpFalso({"id": 123, "status": "approved", "external_reference": "cuota-1", "transaction_amount": 314656})
    pago = MercadoPagoReal(http, prueba=False).consultar_pago("123")
    assert (pago.id, pago.aprobado, pago.referencia, pago.monto) == ("123", True, "cuota-1", Decimal("314656"))
    assert http.pedidos[0][0] == "/v1/payments/123"


def test_un_pago_que_no_existe_da_none():
    http = HttpFalso(error=SolicitudRechazada("MERCADOPAGO", 404, {}))
    assert MercadoPagoReal(http, prueba=False).consultar_pago("123456") is None


def test_el_mock_vuelve_aprobado():
    mock = MercadoPagoMock()
    url = mock.crear_preferencia(PEDIDO).url_pago
    assert url.startswith(PEDIDO.url_vuelta + "?") and "status=approved" in url
    pago = mock.consultar_pago("mock_cuota-1_314656.00")
    assert (pago.aprobado, pago.referencia, pago.monto) == (True, "cuota-1", Decimal("314656.00"))
    assert mock.consultar_pago("123") is None


def test_modo_real_sin_token_falla(monkeypatch):
    monkeypatch.setenv("MERCADOPAGO_MODE", "real")
    monkeypatch.delenv("MERCADOPAGO_ACCESS_TOKEN", raising=False)
    with pytest.raises(RuntimeError):
        get_mercadopago()
