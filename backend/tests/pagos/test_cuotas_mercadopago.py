"""Pago en cuotas con Mercado Pago (simulado con el mock: la "página de pago" vuelve directo con el pago
aprobado). El paciente elige 1, 3, 6 o 12 cuotas; con la primera el estudio queda Pagado y el resto queda
como deuda para el administrativo."""
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from src.adapters.mercadopago.interfaz import PagoMP
from src.adapters.mercadopago.mock import MercadoPagoMock
from src.core.enums import EstadoEstudio, TipoAviso
from src.core.models import Aviso, Cuota, MovimientoFinanciero
from src.core.pagos.cuotas import dividir_en_cuotas, en_pesos
from tests.pagos.test_cobertura import IOMA, consultar, elegir, estado, obra_social_responde, sin_solicitudes  # noqa: F401
from tests.pagos.test_presupuesto_pago import (PACIENTE, admin, codigo_error, crear_estudio, cupon_para,  # noqa: F401
                                               emitir, sin_cupones, tablas_vacias)


@pytest.fixture(autouse=True)
def mercadopago_simulado(monkeypatch):
    monkeypatch.setenv("MERCADOPAGO_MODE", "mock")


def enviar(api, token, ruta, cuerpo=None):
    return api.client.post(ruta, json=cuerpo, headers={"Authorization": f"Bearer {token}"})


def elegir_plan(api, token, estudio, cuotas, cupon=None):
    cuerpo = {"cantidad_cuotas": cuotas, **({"codigo_cupon": cupon} if cupon else {})}
    return enviar(api, token, f"/api/estudios/{estudio.id}/plan-pago", cuerpo)


def pagar_proxima(api, token, estudio):
    """Lo que hace el front: pide la URL de pago, el paciente "paga" y vuelve con el payment_id."""
    r = enviar(api, token, f"/api/estudios/{estudio.id}/cuotas/pagar")
    assert r.status_code == 200, r.get_json()
    vuelta = parse_qs(urlparse(r.get_json()["url_pago"]).query)
    return enviar(api, token, "/api/pagos/mercadopago/confirmar", {"payment_id": vuelta["payment_id"][0]})


@pytest.fixture
def presupuestado(api, admin, crear_estudio):
    """Estudio de USD 590 (8 genes) con el presupuesto emitido, y el token del paciente."""
    estudio = crear_estudio(genes=8)
    emitir(api, admin, estudio)
    return estudio, api.token(correo=PACIENTE)


def test_divide_en_cuotas_sin_perder_centavos():
    assert dividir_en_cuotas(Decimal("590.00"), 3) == [Decimal("196.66"), Decimal("196.66"), Decimal("196.68")]
    assert sum(dividir_en_cuotas(Decimal("177.00"), 12)) == Decimal("177.00")
    assert en_pesos(Decimal("196.66")) == Decimal("314656.00")


def test_elegir_el_plan_arma_las_cuotas_en_dolares_y_pesos(api, presupuestado):
    estudio, token = presupuestado
    r = elegir_plan(api, token, estudio, 3)
    assert r.status_code == 201, r.get_json()
    plan = r.get_json()["plan"]
    assert (plan["cantidad_cuotas"], plan["monto_total"], plan["proxima_cuota"]) == (3, "590.00", 1)
    assert [c["monto_ars"] for c in plan["cuotas"]] == ["314656.00", "314656.00", "314688.00"]

    mio = api.get("/api/presupuestos/mios", token).get_json()
    assert mio["cantidades_de_cuotas"] == [1, 3, 6, 12] and mio["cotizacion_dolar"] == "1600"
    assert mio["estudios"][0]["plan"]["id"] == plan["id"]


def test_cantidad_de_cuotas_invalida_o_plan_repetido(api, presupuestado):
    estudio, token = presupuestado
    assert elegir_plan(api, token, estudio, 4).status_code == 400
    assert elegir_plan(api, token, estudio, True).status_code == 400
    elegir_plan(api, token, estudio, 6)
    r = elegir_plan(api, token, estudio, 3)
    assert (r.status_code, codigo_error(r)) == (409, "PLAN_YA_ELEGIDO")


def test_la_primera_cuota_deja_el_estudio_pagado_y_el_resto_queda_como_deuda(api, db, admin, presupuestado):
    estudio, token = presupuestado
    elegir_plan(api, token, estudio, 3)
    r = pagar_proxima(api, token, estudio)
    assert r.status_code == 200, r.get_json()
    assert r.get_json() | {"estudio_id": None} == {
        "estudio_id": None, "estado_pago": "approved", "cuota_registrada": True, "cuota": 1, "cantidad_cuotas": 3}
    assert estado(db, estudio) == EstadoEstudio.pagado

    [movimiento] = movimientos(api, admin)
    assert (movimiento["monto"], movimiento["cuota"]) == ("196.66", {"numero": 1, "de": 3})
    [deuda] = api.get("/api/movimientos/resumen", admin).get_json()["deuda_por_paciente"]
    assert (deuda["monto"], deuda["cuotas"]) == ("393.34", {"pagadas": 1, "de": 3})

    pagar_proxima(api, token, estudio)
    pagar_proxima(api, token, estudio)
    assert [m["cuota"]["numero"] for m in movimientos(api, admin)] == [3, 2, 1]
    assert api.get("/api/movimientos/resumen", admin).get_json()["deuda_por_paciente"] == []
    assert api.get("/api/movimientos.csv", admin).data.decode("utf-8-sig").count(" de 3;") == 3
    avisos = db.scalars(select(Aviso.tipo).where(Aviso.estudio_id == estudio.id)).all()
    assert avisos.count(TipoAviso.cuota_pagada) == 2

    r = enviar(api, token, f"/api/estudios/{estudio.id}/cuotas/pagar")
    assert (r.status_code, codigo_error(r)) == (409, "PLAN_PAGADO")


def test_el_mismo_pago_se_registra_una_sola_vez(api, db, presupuestado):
    """La vuelta del paciente y el webhook de Mercado Pago llegan los dos."""
    estudio, token = presupuestado
    elegir_plan(api, token, estudio, 1)
    r = enviar(api, token, f"/api/estudios/{estudio.id}/cuotas/pagar")
    pago_id = parse_qs(urlparse(r.get_json()["url_pago"]).query)["payment_id"][0]

    assert enviar(api, token, "/api/pagos/mercadopago/confirmar", {"payment_id": pago_id}).status_code == 200
    assert api.client.post(f"/api/pagos/mercadopago/webhook?type=payment&data.id={pago_id}").status_code == 200
    assert api.client.post("/api/pagos/mercadopago/webhook", json={"type": "payment", "data": {"id": pago_id}}).status_code == 200
    assert len(db.scalars(select(MovimientoFinanciero)).all()) == 1


def test_el_webhook_solo_registra_pagos_que_mercado_pago_confirma(api, db, presupuestado, monkeypatch):
    estudio, token = presupuestado
    elegir_plan(api, token, estudio, 1)
    cuota = db.scalars(select(Cuota)).one()
    # un pago rechazado, y uno aprobado pero por menos plata que la cuota
    for pago in (PagoMP("1", "rejected", str(cuota.id), cuota.monto_ars),
                 PagoMP("2", "approved", str(cuota.id), Decimal("10"))):
        monkeypatch.setattr(MercadoPagoMock, "consultar_pago", lambda self, _id, pago=pago: pago)
        assert api.client.post(f"/api/pagos/mercadopago/webhook?type=payment&data.id={pago.id}").status_code == 200
    # la notificación de prueba del panel de Mercado Pago (un id que no existe) y otros tipos de aviso
    monkeypatch.undo()
    assert api.client.post("/api/pagos/mercadopago/webhook?type=payment&data.id=123456").status_code == 200
    assert api.client.post("/api/pagos/mercadopago/webhook?topic=merchant_order&id=1").status_code == 200
    assert db.scalars(select(MovimientoFinanciero)).all() == []
    assert estado(db, estudio) == EstadoEstudio.creado


def test_confirmar_un_pago_ajeno_da_404(api, crear_usuario, presupuestado):
    from src.core.enums import RolUsuario
    estudio, token = presupuestado
    elegir_plan(api, token, estudio, 1)
    r = enviar(api, token, f"/api/estudios/{estudio.id}/cuotas/pagar")
    pago_id = parse_qs(urlparse(r.get_json()["url_pago"]).query)["payment_id"][0]
    crear_usuario(rol=RolUsuario.paciente, correo="otro@exoma.test")
    r = enviar(api, api.token(correo="otro@exoma.test"), "/api/pagos/mercadopago/confirmar", {"payment_id": pago_id})
    assert r.status_code == 404
    assert enviar(api, token, "/api/pagos/mercadopago/confirmar", {"payment_id": "null"}).status_code == 400


def test_con_cupon_las_cuotas_salen_del_total_con_descuento(api, admin, presupuestado):
    estudio, token = presupuestado
    codigo = cupon_para(estudio, descuento=50)
    plan = elegir_plan(api, token, estudio, 3, cupon=codigo).get_json()["plan"]
    assert (plan["monto_total"], plan["descuento"]) == ("295.00", "295.00")
    pagar_proxima(api, token, estudio)
    [movimiento] = movimientos(api, admin)
    assert (movimiento["descuento"], movimiento["monto"]) == ("295.00", "98.33")


def test_con_cupon_del_100_no_hay_cuotas(api, db, presupuestado):
    estudio, token = presupuestado
    r = elegir_plan(api, token, estudio, 6, cupon=cupon_para(estudio, descuento=100))
    assert (r.status_code, r.get_json()) == (201, {"plan": None})
    assert estado(db, estudio) == EstadoEstudio.pagado


def test_con_obra_social_parcial_se_paga_la_diferencia_en_cuotas(api, db, presupuestado):
    estudio, token = presupuestado
    elegir(api, token, estudio, IOMA)  # cubre 70 %: el paciente debe 177
    obra_social_responde(db, estudio)
    consultar(api, token, estudio)
    plan = elegir_plan(api, token, estudio, 3).get_json()["plan"]
    assert plan["monto_total"] == "177.00"
    assert pagar_proxima(api, token, estudio).status_code == 200
    assert estado(db, estudio) == EstadoEstudio.pagado


def test_con_el_plan_elegido_no_se_puede_pedir_la_obra_social(api, presupuestado):
    estudio, token = presupuestado
    elegir_plan(api, token, estudio, 3)
    r = elegir(api, token, estudio, IOMA)
    assert (r.status_code, codigo_error(r)) == (409, "PLAN_YA_ELEGIDO")


def movimientos(api, admin):
    return api.get("/api/movimientos", admin).get_json()["movimientos"]
