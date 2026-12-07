"""Pago con obra social: el paciente la elige, la obra social responde (a mano, con los links del módulo 6;
acá lo simula el mock) y el sistema consulta en qué quedó. Si la rechazan, el paciente presenta la demanda
o paga de forma particular."""
from decimal import Decimal
from io import BytesIO

import pytest
from sqlalchemy import func, select

from src.adapters.obras_sociales import mock as obras_mock
from src.adapters.obras_sociales.mock import ObrasSocialesMock
from src.core.enums import ConceptoPago, EstadoEstudio, OrigenPago, TipoAviso
from src.core.models import Aviso, Cobertura, DocumentacionJudicial, Estudio, MovimientoFinanciero
from tests.pagos.test_presupuesto_pago import (PACIENTE, admin, codigo_error, crear_estudio,  # noqa: F401
                                               cupon_para, emitir, pagar, pagar_con_cupon, sin_cupones,
                                               tablas_vacias)

IOMA, OSDE, PAMI = (o.id for o in obras_mock.OBRAS_SOCIALES if o.nombre in ("IOMA", "OSDE", "PAMI"))  # 70, 80 y 100 %
PDF = b"%PDF-1.4 demanda de prueba"


@pytest.fixture(autouse=True)
def sin_solicitudes(monkeypatch):
    monkeypatch.setenv("OBRAS_SOCIALES_MODE", "mock")
    obras_mock.reiniciar()
    yield
    obras_mock.reiniciar()


def enviar(api, token, ruta, cuerpo=None):
    return api.client.post(ruta, json=cuerpo, headers={"Authorization": f"Bearer {token}"})


def elegir(api, token, estudio, obra_social_id):
    return enviar(api, token, f"/api/estudios/{estudio.id}/cobertura", {"obra_social_id": obra_social_id})


def consultar(api, token, estudio):
    return enviar(api, token, f"/api/estudios/{estudio.id}/cobertura/consultar")


def obra_social_responde(db, estudio, porcentaje=None, motivo=None):
    """Lo que en la realidad se hace a mano con los links del módulo 6."""
    cobertura = db.scalars(select(Cobertura).where(Cobertura.estudio_id == estudio.id)).one()
    obras = ObrasSocialesMock()
    solicitud = obras.consultar_solicitud(str(cobertura.solicitud_externa_id))
    if motivo:
        obras.simular_rechazo(solicitud, motivo)
    else:
        obras.simular_autorizacion(solicitud, porcentaje)


def demandar(api, token, estudio, contenido=PDF):
    return api.client.post(f"/api/estudios/{estudio.id}/demanda", data={"archivo": (BytesIO(contenido), "demanda.pdf")},
                           headers={"Authorization": f"Bearer {token}"}, content_type="multipart/form-data")


def estado(db, estudio):
    db.expire_all()
    return db.get(Estudio, estudio.id).estado


def mio(api, token):
    return api.get("/api/presupuestos/mios", token).get_json()["estudios"][0]


@pytest.fixture
def pedido(api, admin, crear_estudio):
    """Un estudio de USD 590 (8 genes) con el presupuesto emitido y la obra social ya elegida."""
    def _pedido(obra_social_id=IOMA):
        estudio = crear_estudio(genes=8)
        emitir(api, admin, estudio)
        token = api.token(correo=PACIENTE)
        r = elegir(api, token, estudio, obra_social_id)
        assert r.status_code == 201, r.get_json()
        return estudio, token
    return _pedido


# ---------- Elegir obra social ----------

def test_el_paciente_busca_obras_sociales(api, crear_estudio):
    crear_estudio()
    token = api.token(correo=PACIENTE)
    r = api.get("/api/obras-sociales?buscar=osd", token)
    assert r.status_code == 200
    assert r.get_json()["obras_sociales"] == [
        {"id": OSDE, "nombre": "OSDE", "sigla": "OSDE", "porcentaje_cobertura": "80"}]


def test_elegir_obra_social_pide_la_autorizacion(api, db, pedido):
    estudio, token = pedido(IOMA)

    assert estado(db, estudio) == EstadoEstudio.esperando_autorizacion
    cobertura = db.scalars(select(Cobertura)).one()
    assert cobertura.obra_social_nombre == "IOMA" and cobertura.porcentaje_cobertura is None
    assert ObrasSocialesMock().consultar_solicitud(str(cobertura.solicitud_externa_id)).estado == "pendiente"
    assert mio(api, token)["cobertura"]["estado"] == "pendiente"


def test_no_se_elige_dos_veces(api, pedido):
    estudio, token = pedido()
    r = elegir(api, token, estudio, OSDE)
    assert r.status_code == 409


def test_no_se_elige_obra_social_sin_presupuesto(api, crear_estudio):
    estudio = crear_estudio()
    r = elegir(api, api.token(correo=PACIENTE), estudio, IOMA)
    assert r.status_code == 409
    assert codigo_error(r) == "ESTADO_INVALIDO"


def test_obra_social_inexistente_da_404(api, admin, crear_estudio):
    estudio = crear_estudio()
    emitir(api, admin, estudio)
    r = elegir(api, api.token(correo=PACIENTE), estudio, "0f1e8a52-0000-4000-8000-0000000000ff")
    assert r.status_code == 404
    assert codigo_error(r) == "OBRA_SOCIAL_NO_ENCONTRADA"


def test_obra_social_invalida_da_400(api, admin, crear_estudio):
    estudio = crear_estudio()
    emitir(api, admin, estudio)
    r = elegir(api, api.token(correo=PACIENTE), estudio, "osde")
    assert r.status_code == 400


def test_esperando_autorizacion_no_se_puede_pagar(api, pedido):
    estudio, token = pedido()
    r = pagar(api, token, estudio)
    assert r.status_code == 409


# ---------- Respuesta de la obra social ----------

def test_si_no_respondio_no_cambia_nada(api, pedido):
    estudio, token = pedido()
    r = consultar(api, token, estudio)
    assert r.status_code == 200
    assert r.get_json()["estado_estudio"] == "esperando_autorizacion"


def test_cobertura_total_deja_el_estudio_pagado(api, db, pedido):
    estudio, token = pedido(PAMI)  # 100 %
    obra_social_responde(db, estudio)

    r = consultar(api, token, estudio)
    assert r.get_json()["estado_estudio"] == "pagado"
    movimiento = db.scalars(select(MovimientoFinanciero)).one()
    assert (movimiento.origen, movimiento.concepto, movimiento.monto) == (
        OrigenPago.obra_social, ConceptoPago.cobertura_obra_social, Decimal("590.00"))
    tipos = set(db.scalars(select(Aviso.tipo).where(Aviso.estudio_id == estudio.id)))
    assert TipoAviso.autorizacion_obra_social in tipos


def test_cobertura_parcial_deja_la_diferencia_para_el_paciente(api, db, pedido):
    estudio, token = pedido(IOMA)  # 70 % de 590 = 413
    obra_social_responde(db, estudio)

    consultar(api, token, estudio)
    assert estado(db, estudio) == EstadoEstudio.creado
    item = mio(api, token)
    assert item["cobertura"]["estado"] == "autorizada"
    assert (item["cobertura"]["monto_obra_social"], item["monto_a_pagar"]) == ("413.00", "177.00")

    r = pagar(api, token, estudio)
    assert r.status_code == 201
    assert r.get_json()["monto"] == "177.00"
    assert estado(db, estudio) == EstadoEstudio.pagado
    movimientos = {(m.concepto, m.monto) for m in db.scalars(select(MovimientoFinanciero))}
    assert movimientos == {(ConceptoPago.cobertura_obra_social, Decimal("413.00")),
                           (ConceptoPago.diferencia_cobertura, Decimal("177.00"))}


def test_la_obra_social_puede_cubrir_otro_porcentaje(api, db, pedido):
    estudio, token = pedido(OSDE)  # tiene 80 %, pero para este estudio autoriza 50 %
    obra_social_responde(db, estudio, porcentaje=50)
    consultar(api, token, estudio)
    item = mio(api, token)
    assert (item["cobertura"]["porcentaje"], item["monto_a_pagar"]) == ("50.00", "295.00")


def test_el_cupon_descuenta_sobre_la_diferencia(api, db, pedido):
    estudio, token = pedido(IOMA)
    obra_social_responde(db, estudio)
    consultar(api, token, estudio)
    codigo = cupon_para(estudio, descuento=10)

    r = pagar_con_cupon(api, token, estudio, codigo)
    assert (r.get_json()["monto"], r.get_json()["descuento"]) == ("159.30", "17.70")


def test_rechazo_con_motivo(api, db, pedido):
    estudio, token = pedido()
    obra_social_responde(db, estudio, motivo="No hay evidencia suficiente")

    consultar(api, token, estudio)
    assert estado(db, estudio) == EstadoEstudio.rechazado
    item = mio(api, token)
    assert item["cobertura"]["estado"] == "rechazada"
    assert item["cobertura"]["motivo_rechazo"] == "No hay evidencia suficiente"
    assert item["monto_a_pagar"] == "590.00"
    tipos = set(db.scalars(select(Aviso.tipo).where(Aviso.estudio_id == estudio.id)))
    assert TipoAviso.rechazo_obra_social in tipos


def test_rechazado_puede_pagar_de_forma_particular(api, db, pedido):
    estudio, token = pedido()
    obra_social_responde(db, estudio, motivo="No corresponde")
    consultar(api, token, estudio)

    r = pagar(api, token, estudio)
    assert r.status_code == 201
    assert r.get_json()["monto"] == "590.00"
    assert estado(db, estudio) == EstadoEstudio.pagado


def test_consultar_dos_veces_no_duplica_el_movimiento(api, db, pedido):
    estudio, token = pedido(PAMI)
    obra_social_responde(db, estudio)
    consultar(api, token, estudio)
    consultar(api, token, estudio)
    assert db.scalar(select(func.count()).select_from(MovimientoFinanciero)) == 1


# ---------- Demanda ----------

def test_demanda_vuelve_a_pedir_la_autorizacion(api, db, pedido):
    estudio, token = pedido()
    obra_social_responde(db, estudio, motivo="No hay evidencia suficiente")
    consultar(api, token, estudio)

    r = demandar(api, token, estudio)
    assert r.status_code == 201, r.get_json()
    assert estado(db, estudio) == EstadoEstudio.demanda_en_curso
    assert mio(api, token)["cobertura"]["estado"] == "pendiente"
    assert db.scalar(select(func.count()).select_from(DocumentacionJudicial)) == 1

    # la obra social revisa la demanda y ahora lo autoriza
    obra_social_responde(db, estudio)
    consultar(api, token, estudio)
    assert estado(db, estudio) == EstadoEstudio.creado
    assert mio(api, token)["cobertura"]["estado"] == "autorizada"


def test_demanda_solo_si_fue_rechazada(api, pedido):
    estudio, token = pedido()
    r = demandar(api, token, estudio)
    assert r.status_code == 409


def test_la_demanda_tiene_que_ser_un_pdf(api, db, pedido):
    estudio, token = pedido()
    obra_social_responde(db, estudio, motivo="No corresponde")
    consultar(api, token, estudio)
    r = demandar(api, token, estudio, contenido=b"no soy un pdf")
    assert r.status_code == 400