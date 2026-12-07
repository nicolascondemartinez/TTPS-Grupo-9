"""#23: el paciente autoriza a otros médicos a ver su historia clínica. El autorizado ve (ficha, familiograma,
estudios) pero no hace cambios (alta de estudio, re-análisis, cupones, credenciales): 403. Un médico ajeno, 404."""
from datetime import date

import pytest
from sqlalchemy import func, select, text

from src.core.avisos.models import Aviso
from src.core.clinico.models import PacienteMedicoAutorizado
from src.core.common.errors import ApiError
from src.core.cupones import service as cupones_service
from src.core.enums import EstadoEstudio, ResultadoAnalisis, RolUsuario, TipoAviso
from src.core.estudios import alta as alta_service
from src.core.models import Cupon, GerenteMedico, Medico

AUTORIZADO = "autorizado@exoma.test"
AJENO = "ajeno@exoma.test"


@pytest.fixture(autouse=True)
def tablas_vacias(app, db):
    db.execute(text("TRUNCATE estudio, patologia, gen, aviso, cupon, paciente_medico_autorizado CASCADE"))
    db.commit()


def _medico(db, crear_usuario, correo, matricula, apellido):
    usuario = crear_usuario(rol=RolUsuario.medico, correo=correo)
    usuario.apellido = apellido
    db.add(Medico(usuario_id=usuario.id, matricula=matricula))
    db.commit()
    return usuario


@pytest.fixture
def autorizado(db, crear_usuario):
    return _medico(db, crear_usuario, AUTORIZADO, "MP-0002", "Autorizado")


@pytest.fixture
def ajeno(db, crear_usuario):
    return _medico(db, crear_usuario, AJENO, "MP-0003", "Ajeno")


@pytest.fixture
def paciente(crear_paciente):
    return crear_paciente()


@pytest.fixture
def token_paciente(api, paciente):
    return api.token(correo=paciente.email)


@pytest.fixture
def autorizar(db, paciente, autorizado):
    """El paciente ya autorizó al médico `autorizado` (directo en la base)."""
    db.add(PacienteMedicoAutorizado(paciente_id=paciente.id, medico_id=autorizado.id))
    db.commit()


@pytest.fixture
def estudio(db, medico, paciente, patologias):
    """Un estudio de Fabry del paciente, ya Finalizado (se le puede pedir re-análisis)."""
    datos = {"paciente_id": str(paciente.id), "patologia_ids": [str(patologias["Fabry"].id)],
             "pompe_urgente": False, "hallazgos_secundarios": False, "genes_manuales": []}
    estudio = alta_service.dar_de_alta(db, datos, medico, hoy=date(2026, 1, 1))
    estudio.estado = EstadoEstudio.finalizado
    estudio.analisis[0].resultado = ResultadoAnalisis.negativo
    db.commit()
    return estudio


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def codigo(r):
    return r.get_json()["error"]["codigo"]


def medicos_autorizados(api, token, paciente):
    return api.client.get(f"/api/pacientes/{paciente.id}/medicos-autorizados", headers=auth(token))


def autorizar_por_api(api, token, paciente, medico_id):
    return api.client.post(f"/api/pacientes/{paciente.id}/medicos-autorizados", json={"medico_id": str(medico_id)},
                           headers=auth(token))


# ---------- El paciente autoriza ----------

def test_el_paciente_ve_su_medico_y_los_que_puede_autorizar(api, token_paciente, paciente, medico, autorizado, ajeno):
    datos = medicos_autorizados(api, token_paciente, paciente).get_json()
    assert datos["medico_alta"]["id"] == str(medico.id)
    assert datos["autorizados"] == []
    assert [m["apellido"] for m in datos["disponibles"]] == ["Ajeno", "Autorizado"]  # sin su médico, por apellido


def test_autorizar_crea_la_autorizacion_y_avisa_al_medico(api, db, mail, token_paciente, paciente, autorizado):
    r = autorizar_por_api(api, token_paciente, paciente, autorizado.id)
    assert r.status_code == 201
    assert r.get_json()["id"] == str(autorizado.id) and r.get_json()["autorizado_at"]
    aviso = db.scalar(select(Aviso).where(Aviso.usuario_id == autorizado.id))
    assert aviso.tipo == TipoAviso.medico_autorizado and paciente.apellido in aviso.mensaje
    assert mail.enviados[-1].destino == AUTORIZADO

    datos = medicos_autorizados(api, token_paciente, paciente).get_json()
    assert [m["id"] for m in datos["autorizados"]] == [str(autorizado.id)]
    assert str(autorizado.id) not in [m["id"] for m in datos["disponibles"]]


def test_autorizar_dos_veces_no_duplica_ni_vuelve_a_avisar(api, db, token_paciente, paciente, autorizado):
    assert autorizar_por_api(api, token_paciente, paciente, autorizado.id).status_code == 201
    assert autorizar_por_api(api, token_paciente, paciente, autorizado.id).status_code == 200
    assert db.scalar(select(func.count()).select_from(PacienteMedicoAutorizado)) == 1
    assert db.scalar(select(func.count()).select_from(Aviso).where(Aviso.usuario_id == autorizado.id)) == 1


def test_no_se_autoriza_al_medico_que_ya_lo_atiende(api, token_paciente, paciente, medico):
    r = autorizar_por_api(api, token_paciente, paciente, medico.id)
    assert r.status_code == 409 and codigo(r) == "MEDICO_DEL_ALTA"


def test_no_se_autoriza_a_un_medico_inexistente_o_inactivo(api, db, token_paciente, paciente, autorizado,
                                                           crear_usuario):
    otro_rol = crear_usuario(rol=RolUsuario.administrativo, correo="admin@exoma.test")
    assert codigo(autorizar_por_api(api, token_paciente, paciente, otro_rol.id)) == "MEDICO_NO_ENCONTRADO"
    autorizado.activo = False
    db.commit()
    r = autorizar_por_api(api, token_paciente, paciente, autorizado.id)
    assert r.status_code == 404 and codigo(r) == "MEDICO_NO_ENCONTRADO"


@pytest.mark.parametrize("cuerpo", [{}, {"medico_id": "x"}, {"medico_id": 5}])
def test_valida_el_medico(api, token_paciente, paciente, cuerpo):
    r = api.client.post(f"/api/pacientes/{paciente.id}/medicos-autorizados", json=cuerpo, headers=auth(token_paciente))
    assert r.status_code == 400
    assert r.get_json()["error"]["detalle"]["campos"][0]["campo"] == "medico_id"


def test_un_paciente_no_ve_ni_autoriza_por_otro(api, crear_paciente, paciente, autorizado):
    otro = crear_paciente()
    token = api.token(correo=otro.email)
    assert medicos_autorizados(api, token, paciente).status_code == 404
    assert autorizar_por_api(api, token, paciente, autorizado.id).status_code == 404


def test_solo_el_paciente_autoriza(api, token, paciente, autorizado):
    r = autorizar_por_api(api, token, paciente, autorizado.id)  # token del médico del alta
    assert r.status_code == 403 and r.get_json()["error"]["detalle"] == {"permiso": "medico_autorizar"}


# ---------- El médico autorizado ve ----------

def test_el_autorizado_ve_al_paciente_en_su_lista_marcado(api, paciente, autorizado, autorizar):
    r = api.get("/api/pacientes", api.token(correo=AUTORIZADO))
    [fila] = r.get_json()["pacientes"]
    assert fila["id"] == str(paciente.id) and fila["a_cargo"] is False


def test_el_medico_del_alta_lo_ve_a_cargo(api, token, paciente, autorizado, autorizar):
    [fila] = api.get("/api/pacientes", token).get_json()["pacientes"]
    assert fila["a_cargo"] is True


def test_la_ficha_trae_la_historia_clinica_y_el_medico_tratante(api, paciente, medico, autorizado, autorizar):
    r = api.get(f"/api/pacientes/{paciente.id}", api.token(correo=AUTORIZADO))
    assert r.status_code == 200
    ficha = r.get_json()
    assert ficha["historia_clinica"] == "Resumen" and ficha["sintomas"] == []
    assert ficha["medico_alta"]["id"] == str(medico.id) and ficha["a_cargo"] is False
    assert ficha["correo"] == paciente.email and ficha["patologias"] == ["Fabry"]
    assert "familiares" not in ficha  # se ven en el familiograma


def test_el_medico_del_alta_ve_la_ficha_a_cargo(api, token, paciente):
    assert api.get(f"/api/pacientes/{paciente.id}", token).get_json()["a_cargo"] is True


def test_el_autorizado_llega_al_familiograma(api, paciente, autorizado, autorizar):
    r = api.get(f"/api/pacientes/{paciente.id}/familiograma", api.token(correo=AUTORIZADO))
    assert codigo(r) == "SIN_FAMILIOGRAMA"  # pasó el control de acceso: el paciente no tiene familiograma


def test_el_autorizado_ve_los_estudios_sin_la_opcion_de_reanalisis(api, paciente, estudio, autorizado, autorizar):
    token = api.token(correo=AUTORIZADO)
    [fila] = api.get("/api/estudios", token).get_json()["estudios"]
    assert fila["id"] == str(estudio.id) and fila["a_cargo"] is False
    detalle = api.get(f"/api/estudios/{estudio.id}", token).get_json()
    assert detalle["puede_pedir_reanalisis"] is False and "genes" in detalle["analisis"][0]
    [del_historial] = api.get(f"/api/pacientes/{paciente.id}/estudios", token).get_json()["estudios"]
    assert del_historial["puede_pedir_reanalisis"] is False


def test_el_medico_del_alta_conserva_la_opcion_de_reanalisis(api, token, estudio):
    assert api.get(f"/api/estudios/{estudio.id}", token).get_json()["puede_pedir_reanalisis"] is True
    assert api.get("/api/estudios", token).get_json()["estudios"][0]["a_cargo"] is True


def test_un_medico_ajeno_no_ve_nada(api, paciente, estudio, ajeno, autorizado, autorizar):
    token = api.token(correo=AJENO)
    assert api.get("/api/pacientes", token).get_json()["pacientes"] == []
    assert codigo(api.get(f"/api/pacientes/{paciente.id}", token)) == "PACIENTE_NO_ENCONTRADO"
    assert codigo(api.get(f"/api/estudios/{estudio.id}", token)) == "ESTUDIO_NO_ENCONTRADO"
    assert api.get("/api/estudios", token).get_json()["estudios"] == []


# ---------- El médico autorizado no hace cambios ----------

def test_el_autorizado_no_da_de_alta_un_estudio(api, paciente, patologias, autorizado, autorizar):
    r = api.client.post("/api/estudios", json={"paciente_id": str(paciente.id),
                                               "patologia_ids": [str(patologias["Fabry"].id)]},
                        headers=auth(api.token(correo=AUTORIZADO)))
    assert r.status_code == 403 and codigo(r) == "PACIENTE_DE_OTRO_MEDICO"


def test_el_autorizado_no_ve_la_regla_del_pompe_en_la_vista_previa(api, paciente, patologias, autorizado, autorizar):
    r = api.get(f"/api/estudios/genes?patologias={patologias['Pompe'].id}&paciente={paciente.id}",
                api.token(correo=AUTORIZADO))
    assert r.status_code == 403 and codigo(r) == "PACIENTE_DE_OTRO_MEDICO"


@pytest.mark.parametrize("metodo, sufijo", [("get", ""), ("get", "/genes"), ("post", "")])
def test_el_autorizado_no_pide_reanalisis(api, estudio, patologias, autorizado, autorizar, metodo, sufijo):
    ruta = f"/api/estudios/{estudio.id}/reanalisis{sufijo}"
    headers = auth(api.token(correo=AUTORIZADO))
    if metodo == "post":
        r = api.client.post(ruta, json={"genes_manuales": ["CFTR"]}, headers=headers)
    else:
        r = api.client.get(f"{ruta}?patologias={patologias['Pompe'].id}", headers=headers)
    assert r.status_code == 403 and codigo(r) == "PACIENTE_DE_OTRO_MEDICO"


def test_el_autorizado_no_reenvia_credenciales(api, paciente, autorizado, autorizar):
    r = api.client.post(f"/api/pacientes/{paciente.id}/credenciales", headers=auth(api.token(correo=AUTORIZADO)))
    assert r.status_code == 403 and codigo(r) == "PACIENTE_DE_OTRO_MEDICO"


def test_el_autorizado_no_le_asigna_un_cupon(db, crear_usuario, paciente, autorizado, autorizar):
    gerente = crear_usuario(rol=RolUsuario.gerente_medico, correo="gerente@exoma.test")
    db.add(GerenteMedico(usuario_id=gerente.id, matricula="MG-0001"))
    db.add(Cupon(codigo_externo="ABCD1234", descuento_porcentaje=10, gerente_id=gerente.id, medico_id=autorizado.id))
    db.commit()
    with pytest.raises(ApiError) as e:
        cupones_service.asignar_a_paciente(db, "ABCD1234", str(paciente.id), autorizado, cupones=None)
    assert e.value.status == 403 and e.value.codigo == "PACIENTE_DE_OTRO_MEDICO"
