"""Cupones de descuento: el gerente los genera y se los asigna a los médicos; el médico se los asigna a sus pacientes.
El módulo 3 es el simulado (en memoria), con las mismas reglas que la API real."""
from dataclasses import replace
from datetime import date, timedelta

from sqlalchemy import select

from src.adapters.cupones import mock as cupones_mock
from src.adapters.cupones.mock import CuponesMock
from src.core.cupones.pdf import codigo_legible
from src.core.enums import RolUsuario, TipoAviso
from src.core.models import Aviso, Cupon
from tests.cupones.conftest import OTRO_MEDICO


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def generar(api, token, descuento=15, cantidad=1):
    return api.client.post("/api/cupones", json={"descuento_porcentaje": descuento, "cantidad": cantidad},
                           headers=_auth(token))


def asignar_a_medico(api, token, codigo, medico_id):
    return api.client.post(f"/api/cupones/{codigo}/medico", json={"medico_id": str(medico_id)}, headers=_auth(token))


def asignar_a_paciente(api, token, codigo, paciente_id):
    return api.client.post(f"/api/cupones/{codigo}/paciente", json={"paciente_id": str(paciente_id)},
                           headers=_auth(token))


def cupon_del_medico(api, token_gerente, medico, descuento=15) -> str:
    [cupon] = generar(api, token_gerente, descuento).get_json()["cupones"]
    assert asignar_a_medico(api, token_gerente, cupon["codigo"], medico.id).status_code == 200
    return cupon["codigo"]


def vencer(codigo):
    """Deja el cupón simulado vencido desde ayer."""
    with cupones_mock._lock:
        cupon = cupones_mock._cupones[codigo]
        cupones_mock._cupones[codigo] = replace(cupon, fecha_vencimiento=date.today() - timedelta(days=1))


# --- Generar ---

def test_el_gerente_genera_cupones_en_el_modulo_y_guarda_la_copia(api, db, gerente, token_gerente):
    r = generar(api, token_gerente, descuento=12.5, cantidad=3)

    assert r.status_code == 201, r.get_json()
    codigos = [c["codigo"] for c in r.get_json()["cupones"]]
    assert len(codigos) == 3
    assert all(CuponesMock().consultar_cupon(c).estado == "disponible" for c in codigos)
    locales = db.scalars(select(Cupon)).all()
    assert {c.codigo_externo for c in locales} == set(codigos)
    assert all(c.gerente_id == gerente.id and float(c.descuento_porcentaje) == 12.5 and c.emitido_at for c in locales)


def test_generar_valida_descuento_y_cantidad(api, token_gerente):
    r = generar(api, token_gerente, descuento=0, cantidad=0)

    assert r.status_code == 400
    assert {c["campo"] for c in r.get_json()["error"]["detalle"]["campos"]} == {"descuento_porcentaje", "cantidad"}
    assert CuponesMock().listar_cupones() == []


def test_el_medico_no_genera_cupones(api, token_medico):
    assert generar(api, token_medico).status_code == 403


def test_un_gerente_sin_perfil_no_genera(api, crear_usuario):
    crear_usuario(rol=RolUsuario.gerente_medico, correo="sinperfil@exoma.test")

    r = generar(api, api.token(correo="sinperfil@exoma.test"))

    assert r.status_code == 409
    assert r.get_json()["error"]["codigo"] == "SIN_PERFIL_GERENTE"
    assert CuponesMock().listar_cupones() == []


# --- Asignar a un médico ---

def test_el_gerente_asigna_un_cupon_a_un_medico(api, db, token_gerente, medico):
    [cupon] = generar(api, token_gerente).get_json()["cupones"]

    r = asignar_a_medico(api, token_gerente, cupon["codigo"], medico.id)

    assert r.status_code == 200, r.get_json()
    info = CuponesMock().consultar_cupon(cupon["codigo"])
    assert info.estado == "medico" and info.medico_id == str(medico.id)
    local = db.scalars(select(Cupon)).one()
    assert local.medico_id == medico.id and local.asignado_medico_at is not None


def test_un_cupon_no_se_asigna_dos_veces_a_un_medico(api, token_gerente, medico, otro_medico):
    codigo = cupon_del_medico(api, token_gerente, medico)

    r = asignar_a_medico(api, token_gerente, codigo, otro_medico.id)

    assert r.status_code == 409
    assert r.get_json()["error"]["codigo"] == "CUPON_YA_ASIGNADO"
    assert CuponesMock().consultar_cupon(codigo).medico_id == str(medico.id)


def test_asignar_a_un_medico_que_no_existe_da_404(api, token_gerente):
    [cupon] = generar(api, token_gerente).get_json()["cupones"]

    r = asignar_a_medico(api, token_gerente, cupon["codigo"], "00000000-0000-0000-0000-000000000000")

    assert r.status_code == 404
    assert r.get_json()["error"]["codigo"] == "MEDICO_NO_ENCONTRADO"
    assert CuponesMock().consultar_cupon(cupon["codigo"]).estado == "disponible"


def test_asignar_un_codigo_que_no_existe_da_404(api, token_gerente, medico):
    r = asignar_a_medico(api, token_gerente, "noexiste", medico.id)

    assert r.status_code == 404
    assert r.get_json()["error"]["codigo"] == "CUPON_INEXISTENTE"


def test_un_cupon_vencido_no_se_asigna(api, db, token_gerente, medico):
    [cupon] = generar(api, token_gerente).get_json()["cupones"]
    vencer(cupon["codigo"])

    r = asignar_a_medico(api, token_gerente, cupon["codigo"], medico.id)

    assert r.status_code == 400
    assert r.get_json()["error"]["codigo"] == "CUPON_NO_HABILITADO"
    assert db.scalars(select(Cupon)).one().medico_id is None


def test_el_medico_no_asigna_cupones_a_medicos(api, token_gerente, token_medico, medico, otro_medico):
    codigo = cupon_del_medico(api, token_gerente, medico)

    assert asignar_a_medico(api, token_medico, codigo, otro_medico.id).status_code == 403


def test_el_gerente_lista_los_medicos_activos(api, token_gerente, medico, otro_medico):
    r = api.get("/api/medicos", token_gerente)

    assert r.status_code == 200
    assert [(m["apellido"], m["matricula"]) for m in r.get_json()["medicos"]] == [("Paz", "MP-0002"),
                                                                                  ("Suárez", "MP-0001")]


def test_el_medico_no_lista_medicos(api, token_medico):
    assert api.get("/api/medicos", token_medico).status_code == 403


# --- Asignar a un paciente ---

def test_el_medico_asigna_un_cupon_a_su_paciente_y_le_avisa(api, db, mail, token_gerente, token_medico, medico,
                                                            crear_paciente):
    paciente = crear_paciente(medico)
    codigo = cupon_del_medico(api, token_gerente, medico, descuento=20)

    r = asignar_a_paciente(api, token_medico, codigo, paciente.id)

    assert r.status_code == 200, r.get_json()
    info = CuponesMock().consultar_cupon(codigo)
    assert info.estado == "paciente" and info.paciente_id == str(paciente.id)
    # el mismo id que usa pagos al validar y canjear
    assert CuponesMock().validar_cupon(paciente.id, codigo).codigo == codigo
    local = db.scalars(select(Cupon)).one()
    assert local.paciente_id == paciente.id and local.asignado_paciente_at is not None
    aviso = db.scalars(select(Aviso).where(Aviso.usuario_id == paciente.id)).one()
    assert aviso.tipo == TipoAviso.cupon_asignado and codigo in aviso.mensaje and "20 %" in aviso.mensaje
    assert mail.enviados[-1].destino == paciente.email and codigo in mail.enviados[-1].cuerpo


def test_el_medico_no_asigna_a_un_paciente_de_otro_medico(api, token_gerente, token_medico, medico, otro_medico,
                                                          crear_paciente):
    ajeno = crear_paciente(otro_medico)
    codigo = cupon_del_medico(api, token_gerente, medico)

    r = asignar_a_paciente(api, token_medico, codigo, ajeno.id)

    assert r.status_code == 404
    assert r.get_json()["error"]["codigo"] == "PACIENTE_NO_ENCONTRADO"
    assert CuponesMock().consultar_cupon(codigo).estado == "medico"


def test_el_medico_no_asigna_un_cupon_de_otro_medico(api, token_gerente, medico, otro_medico, crear_paciente):
    paciente = crear_paciente(otro_medico)
    codigo = cupon_del_medico(api, token_gerente, medico)

    r = asignar_a_paciente(api, api.token(correo=OTRO_MEDICO), codigo, paciente.id)

    assert r.status_code == 404
    assert r.get_json()["error"]["codigo"] == "CUPON_INEXISTENTE"


def test_un_paciente_recibe_un_solo_cupon(api, token_gerente, token_medico, medico, crear_paciente):
    paciente = crear_paciente(medico)
    primero = cupon_del_medico(api, token_gerente, medico)
    segundo = cupon_del_medico(api, token_gerente, medico)
    assert asignar_a_paciente(api, token_medico, primero, paciente.id).status_code == 200

    r = asignar_a_paciente(api, token_medico, segundo, paciente.id)

    assert r.status_code == 409
    assert r.get_json()["error"]["codigo"] == "PACIENTE_CON_CUPON"
    assert CuponesMock().consultar_cupon(segundo).estado == "medico"  # el segundo sigue disponible para otro


def test_un_cupon_no_se_asigna_a_dos_pacientes(api, token_gerente, token_medico, medico, crear_paciente):
    lucia, juan = crear_paciente(medico), crear_paciente(medico, nombre="Juan")
    codigo = cupon_del_medico(api, token_gerente, medico)
    assert asignar_a_paciente(api, token_medico, codigo, lucia.id).status_code == 200

    r = asignar_a_paciente(api, token_medico, codigo, juan.id)

    assert r.status_code == 409
    assert r.get_json()["error"]["codigo"] == "CUPON_YA_ASIGNADO"


def test_el_gerente_no_asigna_cupones_a_pacientes(api, token_gerente, medico, crear_paciente):
    paciente = crear_paciente(medico)
    codigo = cupon_del_medico(api, token_gerente, medico)

    r = asignar_a_paciente(api, token_gerente, codigo, paciente.id)

    assert r.status_code == 404
    assert CuponesMock().consultar_cupon(codigo).estado == "medico"


# --- Listar ---

def test_el_gerente_ve_todos_los_cupones_con_el_estado_del_modulo(api, token_gerente, token_medico, medico,
                                                                  crear_paciente):
    paciente = crear_paciente(medico)
    asignado = cupon_del_medico(api, token_gerente, medico)
    asignar_a_paciente(api, token_medico, asignado, paciente.id)
    [libre] = generar(api, token_gerente, descuento=10).get_json()["cupones"]

    r = api.get("/api/cupones", token_gerente)

    assert r.status_code == 200
    cupones = {c["codigo"]: c for c in r.get_json()["cupones"]}
    assert cupones[libre["codigo"]]["estado"] == "disponible" and cupones[libre["codigo"]]["medico"] is None
    assert cupones[asignado]["estado"] == "paciente"
    assert cupones[asignado]["medico"]["apellido"] == "Suárez"
    assert cupones[asignado]["paciente"]["nombre"] == "Lucía"
    assert cupones[asignado]["fecha_vencimiento"] == (date.today() + timedelta(days=30)).isoformat()


def test_el_medico_ve_solo_sus_cupones(api, token_gerente, token_medico, medico, otro_medico):
    mio = cupon_del_medico(api, token_gerente, medico)
    cupon_del_medico(api, token_gerente, otro_medico)
    generar(api, token_gerente)

    r = api.get("/api/cupones", token_medico)

    assert [c["codigo"] for c in r.get_json()["cupones"]] == [mio]


def test_el_paciente_no_lista_cupones(api, token_gerente, medico, crear_paciente):
    paciente = crear_paciente(medico)
    assert api.get("/api/cupones", api.token(correo=paciente.email)).status_code == 403


def test_el_listado_marca_vencidos_y_los_que_el_modulo_no_tiene(api, token_gerente):
    viejo, perdido = [c["codigo"] for c in generar(api, token_gerente, cantidad=2).get_json()["cupones"]]
    vencer(viejo)
    with cupones_mock._lock:
        del cupones_mock._cupones[perdido]  # como si el módulo simulado se hubiera reiniciado

    cupones = {c["codigo"]: c for c in api.get("/api/cupones", token_gerente).get_json()["cupones"]}

    assert cupones[viejo]["estado"] == "vencido"
    assert cupones[perdido]["estado"] == "sin_datos" and cupones[perdido]["fecha_vencimiento"] is None


# --- PDF ---

def test_el_medico_descarga_el_pdf_de_su_cupon(api, token_gerente, token_medico, medico):
    codigo = cupon_del_medico(api, token_gerente, medico)

    r = api.get(f"/api/cupones/{codigo}/cupon.pdf", token_medico)

    assert r.status_code == 200
    assert r.mimetype == "application/pdf" and r.data.startswith(b"%PDF")
    assert f'filename="cupon-{codigo}.pdf"' in r.headers["Content-Disposition"]


def test_el_gerente_descarga_cualquier_pdf(api, token_gerente, medico):
    codigo = cupon_del_medico(api, token_gerente, medico)
    assert api.get(f"/api/cupones/{codigo}/cupon.pdf", token_gerente).status_code == 200


def test_un_medico_no_descarga_el_pdf_de_otro(api, token_gerente, medico, otro_medico):
    codigo = cupon_del_medico(api, token_gerente, medico)

    r = api.get(f"/api/cupones/{codigo}/cupon.pdf", api.token(correo=OTRO_MEDICO))

    assert r.status_code == 404


def test_no_hay_pdf_de_un_cupon_usado_o_vencido(api, token_gerente, token_medico, medico, crear_paciente):
    paciente = crear_paciente(medico)
    usado = cupon_del_medico(api, token_gerente, medico)
    asignar_a_paciente(api, token_medico, usado, paciente.id)
    CuponesMock().canjear_cupon(paciente.id, usado)
    vencido = cupon_del_medico(api, token_gerente, medico)
    vencer(vencido)

    assert api.get(f"/api/cupones/{usado}/cupon.pdf", token_medico).status_code == 409
    assert api.get(f"/api/cupones/{vencido}/cupon.pdf", token_medico).status_code == 400


def test_el_codigo_se_muestra_de_a_cuatro():
    assert codigo_legible("2ded2dc3") == "2ded 2dc3"
    assert codigo_legible("abc") == "abc"
