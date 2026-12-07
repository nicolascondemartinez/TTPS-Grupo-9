"""Presupuesto (lo emite el administrativo) y pago particular (lo hace el paciente)."""
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from src.core.enums import ConceptoPago, EstadoEstudio, OrigenGen, OrigenPago, RolUsuario, TipoAviso, TipoSospecha
from src.core.models import (Analisis, AnalisisGen, Aviso, Cupon, Estudio, EstudioHistorialEstado, Gen,
                             GerenteMedico, Medico, MovimientoFinanciero, Paciente, Patologia)
from src.adapters.cupones import mock as cupones_mock
from src.adapters.cupones.mock import CuponesMock

ADMINISTRATIVO = "admin@exoma.test"
PACIENTE = "paciente@exoma.test"
OTRO_PACIENTE = "otro.paciente@exoma.test"


@pytest.fixture(autouse=True)
def tablas_vacias(app, db):
    db.execute(text("TRUNCATE estudio, patologia, gen CASCADE"))
    db.commit()

@pytest.fixture(autouse=True)
def sin_cupones(monkeypatch):
    # los cupones del módulo 3 se simulan en memoria: se arranca cada test sin ninguno
    monkeypatch.setenv("CUPONES_MODE", "mock")
    cupones_mock.reiniciar()
    yield
    cupones_mock.reiniciar()

@pytest.fixture
def crear_estudio(db, crear_usuario):
    """Crea un paciente con un estudio en estado Creado y `genes` genes pedidos en el análisis original."""
    medico = crear_usuario(rol=RolUsuario.medico, correo="medico@exoma.test")
    db.add(Medico(usuario_id=medico.id, matricula="MP-0001"))
    patologia = Patologia(nombre="Fabry")
    db.add(patologia)
    db.commit()

    def _crear(correo=PACIENTE, dni="30111222", genes=8):
        usuario = crear_usuario(rol=RolUsuario.paciente, correo=correo)
        db.add(Paciente(
            usuario_id=usuario.id, dni=dni, fecha_nacimiento=date(1990, 1, 1), medico_alta_id=medico.id,
            diagnostico_presuntivo=[patologia], tipo_sospecha=TipoSospecha.clinica, historia_clinica="Resumen",
        ))
        db.flush()
        estudio = Estudio(paciente_id=usuario.id, medico_id=medico.id)
        db.add(estudio)
        db.flush()
        analisis = Analisis(estudio_id=estudio.id, numero=1)
        db.add(analisis)
        db.flush()
        for i in range(genes):
            gen = Gen(simbolo=f"{dni}-GEN{i}")
            db.add(gen)
            db.flush()
            db.add(AnalisisGen(analisis_id=analisis.id, gen_id=gen.id, origen=OrigenGen.patologia))
        db.commit()
        return estudio

    return _crear


@pytest.fixture
def admin(api, crear_usuario):
    crear_usuario(rol=RolUsuario.administrativo, correo=ADMINISTRATIVO)
    return api.token(correo=ADMINISTRATIVO)


def post(api, ruta, token):
    return api.client.post(ruta, headers={"Authorization": f"Bearer {token}"})


def emitir(api, admin, estudio):
    return post(api, f"/api/estudios/{estudio.id}/presupuesto", admin)


def pagar(api, token, estudio):
    return post(api, f"/api/estudios/{estudio.id}/pagos", token)


def codigo_error(respuesta):
    return respuesta.get_json()["error"]["codigo"]


# ---------- Presupuesto ----------

def test_el_administrativo_ve_los_estudios_pendientes_de_presupuesto(api, admin, crear_estudio):
    estudio = crear_estudio(genes=8)
    r = api.get("/api/presupuestos/pendientes", admin)
    assert r.status_code == 200
    [pendiente] = r.get_json()["estudios"]
    assert pendiente["estudio_id"] == str(estudio.id)
    assert pendiente["cantidad_genes"] == 8
    assert pendiente["monto_estimado"] == "590.00"


def test_emitir_presupuesto_calcula_el_precio_y_avisa_al_paciente(api, db, mail, admin, crear_estudio):
    estudio = crear_estudio(genes=8)
    r = emitir(api, admin, estudio)
    assert r.status_code == 201, r.get_json()
    cuerpo = r.get_json()
    assert cuerpo["cantidad_genes"] == 8
    assert cuerpo["genes_adicionales"] == 3
    assert cuerpo["monto_total"] == "590.00"
    assert cuerpo["moneda"] == "USD"

    aviso = db.scalars(select(Aviso).where(Aviso.estudio_id == estudio.id)).one()
    assert aviso.tipo == TipoAviso.presupuesto_emitido
    assert aviso.usuario_id == estudio.paciente_id
    assert mail.enviados[-1].destino == PACIENTE

    # ya no figura entre los pendientes
    assert api.get("/api/presupuestos/pendientes", admin).get_json()["estudios"] == []


def test_no_se_emite_dos_veces(api, admin, crear_estudio):
    estudio = crear_estudio()
    emitir(api, admin, estudio)
    r = emitir(api, admin, estudio)
    assert r.status_code == 409
    assert codigo_error(r) == "PRESUPUESTO_YA_EMITIDO"


def test_el_paciente_no_puede_emitir_presupuestos(api, crear_estudio):
    estudio = crear_estudio()
    token = api.token(correo=PACIENTE)
    r = emitir(api, token, estudio)
    assert r.status_code == 403


def test_el_paciente_ve_su_presupuesto(api, admin, crear_estudio):
    estudio = crear_estudio(genes=5)
    token = api.token(correo=PACIENTE)
    r = api.get(f"/api/estudios/{estudio.id}/presupuesto", token)
    assert r.status_code == 404
    assert codigo_error(r) == "PRESUPUESTO_NO_EMITIDO"

    emitir(api, admin, estudio)
    r = api.get(f"/api/estudios/{estudio.id}/presupuesto", token)
    assert r.status_code == 200
    assert r.get_json()["monto_total"] == "500.00"


def test_un_paciente_no_ve_el_estudio_de_otro(api, admin, crear_estudio):
    estudio_ajeno = crear_estudio(correo=OTRO_PACIENTE, dni="30999888")
    crear_estudio(correo=PACIENTE, dni="30111222")
    emitir(api, admin, estudio_ajeno)
    token = api.token(correo=PACIENTE)
    r = api.get(f"/api/estudios/{estudio_ajeno.id}/presupuesto", token)
    assert r.status_code == 404
    assert codigo_error(r) == "ESTUDIO_NO_ENCONTRADO"


@pytest.mark.parametrize("estudio_id", ["no-es-un-uuid", str(uuid.uuid4())])
def test_estudio_inexistente_da_404(api, admin, estudio_id):
    r = post(api, f"/api/estudios/{estudio_id}/presupuesto", admin)
    assert r.status_code == 404
    assert codigo_error(r) == "ESTUDIO_NO_ENCONTRADO"


# ---------- Pago particular ----------

def test_pagar_registra_el_movimiento_y_pasa_el_estudio_a_pagado(api, db, admin, crear_estudio):
    estudio = crear_estudio(genes=8)
    emitir(api, admin, estudio)
    token = api.token(correo=PACIENTE)

    r = pagar(api, token, estudio)
    assert r.status_code == 201, r.get_json()
    assert r.get_json()["monto"] == "590.00"
    assert r.get_json()["estado_estudio"] == "pagado"

    db.expire_all()
    assert db.get(Estudio, estudio.id).estado == EstadoEstudio.pagado
    movimiento = db.scalars(select(MovimientoFinanciero).where(MovimientoFinanciero.estudio_id == estudio.id)).one()
    assert (movimiento.origen, movimiento.concepto) == (OrigenPago.paciente, ConceptoPago.estudio)
    assert str(movimiento.monto) == "590.00"

    # auditoría: el cambio de estado quedó con el usuario que pagó
    historial = db.scalars(select(EstudioHistorialEstado).where(EstudioHistorialEstado.estudio_id == estudio.id)).one()
    assert (historial.estado_anterior, historial.estado_nuevo) == (EstadoEstudio.creado, EstadoEstudio.pagado)
    assert historial.usuario_id == estudio.paciente_id

    tipos = set(db.scalars(select(Aviso.tipo).where(Aviso.estudio_id == estudio.id)))
    assert TipoAviso.puede_sacar_turno in tipos


def test_no_se_paga_sin_presupuesto(api, crear_estudio):
    estudio = crear_estudio()
    r = pagar(api, api.token(correo=PACIENTE), estudio)
    assert r.status_code == 409
    assert codigo_error(r) == "PRESUPUESTO_NO_EMITIDO"


def test_no_se_paga_dos_veces(api, db, admin, crear_estudio):
    estudio = crear_estudio()
    emitir(api, admin, estudio)
    token = api.token(correo=PACIENTE)
    pagar(api, token, estudio)

    r = pagar(api, token, estudio)
    assert r.status_code == 409
    assert codigo_error(r) == "ESTADO_INVALIDO"
    total = db.scalar(select(func.count()).select_from(MovimientoFinanciero).where(
        MovimientoFinanciero.estudio_id == estudio.id))
    assert total == 1


def test_un_paciente_no_paga_el_estudio_de_otro(api, admin, crear_estudio):
    estudio_ajeno = crear_estudio(correo=OTRO_PACIENTE, dni="30999888")
    crear_estudio(correo=PACIENTE, dni="30111222")
    emitir(api, admin, estudio_ajeno)
    r = pagar(api, api.token(correo=PACIENTE), estudio_ajeno)
    assert r.status_code == 404


def test_el_administrativo_no_puede_pagar(api, admin, crear_estudio):
    estudio = crear_estudio()
    emitir(api, admin, estudio)
    r = pagar(api, admin, estudio)
    assert r.status_code == 403



# ---------- Estudios del paciente (pantalla "Presupuesto y pago") ----------

def test_el_paciente_ve_sus_estudios_con_su_presupuesto(api, admin, crear_estudio):
    estudio = crear_estudio(genes=6)
    crear_estudio(correo=OTRO_PACIENTE, dni="30999888")  # no tiene que aparecer
    token = api.token(correo=PACIENTE)

    [item] = api.get("/api/presupuestos/mios", token).get_json()["estudios"]
    assert item["estudio_id"] == str(estudio.id)
    assert item["estado"] == "creado"
    assert item["presupuesto"] is None

    emitir(api, admin, estudio)
    [item] = api.get("/api/presupuestos/mios", token).get_json()["estudios"]
    assert item["presupuesto"]["monto_total"] == "530.00"


def test_mios_es_solo_para_pacientes(api, admin):
    r = api.get("/api/presupuestos/mios", admin)
    assert r.status_code == 403
    assert codigo_error(r) == "SOLO_PACIENTES"



# ---------- Cupón de descuento ----------

def cupon_para(estudio, descuento=15) -> str:
    """Un cupón del módulo 3 ya asignado al paciente del estudio (lo que hacen el gerente y el médico)."""
    cupones = CuponesMock()
    [cupon] = cupones.generar_cupones(descuento)
    cupones.asignar_a_medico(estudio.medico_id, cupon.codigo)
    cupones.asignar_a_paciente(estudio.medico_id, estudio.paciente_id, cupon.codigo)
    return cupon.codigo


def validar_cupon(api, token, estudio, codigo):
    return api.client.post(f"/api/estudios/{estudio.id}/cupon/validar", json={"codigo_cupon": codigo},
                           headers={"Authorization": f"Bearer {token}"})


def pagar_con_cupon(api, token, estudio, codigo):
    return api.client.post(f"/api/estudios/{estudio.id}/pagos", json={"codigo_cupon": codigo},
                           headers={"Authorization": f"Bearer {token}"})


def test_validar_el_cupon_muestra_el_descuento_sin_usarlo(api, admin, crear_estudio):
    estudio = crear_estudio(genes=8)  # USD 590
    emitir(api, admin, estudio)
    codigo = cupon_para(estudio, descuento=15)

    r = validar_cupon(api, api.token(correo=PACIENTE), estudio, codigo)
    assert r.status_code == 200, r.get_json()
    assert r.get_json() == {"codigo": codigo, "descuento_porcentaje": "15", "monto_total": "590.00",
                            "descuento": "88.50", "monto_a_pagar": "501.50"}
    assert CuponesMock().consultar_cupon(codigo).estado == "paciente"  # todavía no se usó


def test_pagar_con_cupon_registra_el_descuento_y_lo_marca_usado(api, db, admin, crear_estudio):
    estudio = crear_estudio(genes=8)
    emitir(api, admin, estudio)
    codigo = cupon_para(estudio, descuento=12.5)

    r = pagar_con_cupon(api, api.token(correo=PACIENTE), estudio, codigo)
    assert r.status_code == 201, r.get_json()
    assert (r.get_json()["monto"], r.get_json()["descuento"]) == ("516.25", "73.75")

    db.expire_all()
    assert db.get(Estudio, estudio.id).estado == EstadoEstudio.pagado
    movimiento = db.scalars(select(MovimientoFinanciero).where(MovimientoFinanciero.estudio_id == estudio.id)).one()
    assert (movimiento.monto, movimiento.monto_descuento) == (Decimal("516.25"), Decimal("73.75"))
    assert CuponesMock().consultar_cupon(codigo).estado == "usado"


def test_el_cupon_se_puede_escribir_con_guiones_y_espacios(api, admin, crear_estudio):
    estudio = crear_estudio(genes=5)
    emitir(api, admin, estudio)
    codigo = cupon_para(estudio)
    escrito = f" {codigo[:4]}-{codigo[4:]} "

    r = validar_cupon(api, api.token(correo=PACIENTE), estudio, escrito)
    assert r.status_code == 200
    assert r.get_json()["codigo"] == codigo


def test_un_cupon_usado_no_sirve_y_no_se_registra_el_pago(api, db, admin, crear_estudio):
    estudio = crear_estudio()
    emitir(api, admin, estudio)
    codigo = cupon_para(estudio)
    CuponesMock().canjear_cupon(estudio.paciente_id, codigo)  # ya lo usó antes

    r = pagar_con_cupon(api, api.token(correo=PACIENTE), estudio, codigo)
    assert r.status_code == 409
    assert codigo_error(r) == "CUPON_NO_DISPONIBLE"
    db.expire_all()
    assert db.get(Estudio, estudio.id).estado == EstadoEstudio.creado
    assert db.scalar(select(func.count()).select_from(MovimientoFinanciero)) == 0


def test_no_se_puede_usar_el_cupon_de_otro_paciente(api, admin, crear_estudio):
    ajeno = crear_estudio(correo=OTRO_PACIENTE, dni="30999888")
    estudio = crear_estudio(correo=PACIENTE, dni="30111222")
    emitir(api, admin, estudio)
    codigo = cupon_para(ajeno)

    r = validar_cupon(api, api.token(correo=PACIENTE), estudio, codigo)
    assert r.status_code == 404
    assert codigo_error(r) == "CUPON_INEXISTENTE"


def test_cupon_sin_codigo_da_400(api, admin, crear_estudio):
    estudio = crear_estudio()
    emitir(api, admin, estudio)
    r = validar_cupon(api, api.token(correo=PACIENTE), estudio, "  ")
    assert r.status_code == 400
    assert codigo_error(r) == "VALIDACION"


def test_con_un_cupon_del_100_no_hay_movimiento(api, db, admin, crear_estudio):
    estudio = crear_estudio()
    emitir(api, admin, estudio)
    codigo = cupon_para(estudio, descuento=100)

    r = pagar_con_cupon(api, api.token(correo=PACIENTE), estudio, codigo)
    assert r.status_code == 201
    assert r.get_json()["monto"] == "0.00"
    db.expire_all()
    assert db.get(Estudio, estudio.id).estado == EstadoEstudio.pagado
    assert db.scalar(select(func.count()).select_from(MovimientoFinanciero)) == 0


def test_la_copia_local_del_cupon_queda_usada_en_el_estudio(api, db, admin, crear_usuario, crear_estudio):
    estudio = crear_estudio()
    emitir(api, admin, estudio)
    codigo = cupon_para(estudio)
    gerente = crear_usuario(rol=RolUsuario.gerente_medico, correo="gerente@exoma.test")
    db.add(GerenteMedico(usuario_id=gerente.id, matricula="MP-0002"))
    db.add(Cupon(codigo_externo=codigo, descuento_porcentaje=15, gerente_id=gerente.id,
                 medico_id=estudio.medico_id, paciente_id=estudio.paciente_id))
    db.commit()

    pagar_con_cupon(api, api.token(correo=PACIENTE), estudio, codigo)

    db.expire_all()
    cupon = db.scalars(select(Cupon).where(Cupon.codigo_externo == codigo)).one()
    assert cupon.estudio_id == estudio.id and cupon.usado_at is not None
    movimiento = db.scalars(select(MovimientoFinanciero)).one()
    assert movimiento.cupon_id == cupon.id


def test_el_administrativo_no_puede_validar_cupones(api, admin, crear_estudio):
    estudio = crear_estudio()
    emitir(api, admin, estudio)
    r = validar_cupon(api, admin, estudio, "abcd1234")
    assert r.status_code == 403