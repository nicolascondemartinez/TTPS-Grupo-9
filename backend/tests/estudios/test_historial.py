"""Historial de estudios de un paciente (escenario "Consultar el historial de estudios")."""
from datetime import date

import pytest
from sqlalchemy import text

from src.core.enums import EstadoEstudio, ResultadoAnalisis, RolUsuario
from src.core.estudios import alta as alta_service
from src.core.estudios import reanalisis as reanalisis_service
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Medico

OTRO_MEDICO = "otro.medico@exoma.test"
ADMINISTRATIVO = "admin@exoma.test"


@pytest.fixture(autouse=True)
def tablas_vacias(app, db):
    db.execute(text("TRUNCATE estudio, patologia, gen CASCADE"))
    db.commit()


@pytest.fixture
def estudio(db, medico, patologias):
    """Da de alta un estudio (Fabry) y opcionalmente lo deja Finalizado con resultado e informe."""
    def _crear(paciente, nombres=("Fabry",), finalizado=False):
        datos = {"paciente_id": str(paciente.id), "patologia_ids": [str(patologias[n].id) for n in nombres],
                 "pompe_urgente": False, "hallazgos_secundarios": False, "genes_manuales": []}
        e = alta_service.dar_de_alta(db, datos, medico, hoy=date(2026, 1, 1))
        if finalizado:
            cambiar_estado_estudio(db, e, EstadoEstudio.finalizado)
            e.analisis[0].resultado = ResultadoAnalisis.negativo
            e.analisis[0].informe_url = "informe-1.pdf"
            db.commit()
        return e

    return _crear


def historial(api, token, paciente):
    return api.get(f"/api/pacientes/{paciente.id}/estudios", token)


def test_el_medico_ve_los_estudios_de_su_paciente_del_mas_nuevo_al_mas_viejo(api, token, crear_paciente, estudio):
    paciente = crear_paciente()
    viejo = estudio(paciente, finalizado=True)
    nuevo = estudio(paciente, nombres=("Gaucher",))
    r = historial(api, token, paciente)
    assert r.status_code == 200
    datos = r.get_json()
    assert datos["paciente"]["id"] == str(paciente.id)
    assert [e["id"] for e in datos["estudios"]] == [str(nuevo.id), str(viejo.id)]
    ultimo, anterior = datos["estudios"]
    assert ultimo["estado"] == "creado" and ultimo["patologias"] == ["Gaucher"] and ultimo["fecha_alta"]
    assert ultimo["medico"]["apellido"]
    assert anterior["puede_pedir_reanalisis"] is True and ultimo["puede_pedir_reanalisis"] is False


def test_cada_estudio_trae_sus_analisis_con_genes_resultado_e_informe(api, token, crear_paciente, estudio):
    paciente = crear_paciente()
    estudio(paciente, finalizado=True)
    [e] = historial(api, token, paciente).get_json()["estudios"]
    [analisis] = e["analisis"]
    assert analisis["numero"] == 1 and analisis["patologias"] == ["Fabry"]
    assert analisis["genes"] == [{"simbolo": "GLA", "origen": "patologia"}] and analisis["cantidad_genes"] == 1
    assert analisis["resultado"] == "negativo" and analisis["tiene_informe"] is True


def test_un_estudio_con_reanalisis_muestra_los_dos_analisis_y_todas_sus_patologias(api, db, token, medico,
                                                                                   crear_paciente, estudio, patologias):
    paciente = crear_paciente()
    e = estudio(paciente, finalizado=True)
    reanalisis_service.pedir_reanalisis(db, str(e.id), {"patologia_ids": [str(patologias["Gaucher"].id)],
                                                         "pompe_urgente": False, "hallazgos_secundarios": False,
                                                         "genes_manuales": []}, medico)
    [datos] = historial(api, token, paciente).get_json()["estudios"]
    assert datos["patologias"] == ["Fabry", "Gaucher"]
    assert [(a["numero"], a["patologias"], a["resultado"]) for a in datos["analisis"]] == [
        (1, ["Fabry"], "negativo"), (2, ["Gaucher"], None)]
    assert datos["estado"] == "en_analisis_bioinformatica" and datos["puede_pedir_reanalisis"] is False


def test_el_recorrido_muestra_cada_cambio_de_estado_en_orden(api, db, token, crear_paciente, estudio):
    paciente = crear_paciente()
    e = estudio(paciente)
    for estado in (EstadoEstudio.pagado, EstadoEstudio.turno_sacado, EstadoEstudio.pagado):  # inasistencia: vuelve
        cambiar_estado_estudio(db, e, estado)
    db.commit()
    [datos] = historial(api, token, paciente).get_json()["estudios"]
    assert [p["estado"] for p in datos["recorrido"]] == ["creado", "pagado", "turno_sacado", "pagado"]
    assert all(p["fecha"] for p in datos["recorrido"])


def test_sin_estudios_devuelve_la_lista_vacia(api, token, crear_paciente):
    assert historial(api, token, crear_paciente()).get_json()["estudios"] == []


def test_el_paciente_ve_su_historial_sin_genes_ni_reanalisis(api, db, crear_usuario, crear_paciente, estudio):
    paciente = crear_paciente()
    estudio(paciente, finalizado=True)
    r = historial(api, api.token(correo=paciente.email), paciente)
    assert r.status_code == 200
    [e] = r.get_json()["estudios"]
    assert e["puede_pedir_reanalisis"] is False
    [analisis] = e["analisis"]
    assert "genes" not in analisis and analisis["cantidad_genes"] == 1


def test_un_paciente_no_ve_el_historial_de_otro(api, crear_paciente, estudio):
    paciente, otro = crear_paciente(), crear_paciente()
    estudio(otro)
    r = historial(api, api.token(correo=paciente.email), otro)
    assert r.status_code == 404


def test_un_medico_no_ve_los_estudios_de_pacientes_ajenos(api, db, crear_usuario, crear_paciente, estudio):
    otro = crear_usuario(rol=RolUsuario.medico, correo=OTRO_MEDICO)
    db.add(Medico(usuario_id=otro.id, matricula="MP-0002"))
    db.commit()
    paciente = crear_paciente()
    estudio(paciente)
    r = historial(api, api.token(correo=OTRO_MEDICO), paciente)
    assert r.status_code == 404 and r.get_json()["error"]["codigo"] == "PACIENTE_NO_ENCONTRADO"


def test_otros_roles_no_ven_historiales(api, crear_usuario, crear_paciente):
    crear_usuario(rol=RolUsuario.administrativo, correo=ADMINISTRATIVO)
    assert historial(api, api.token(correo=ADMINISTRATIVO), crear_paciente()).status_code == 404


@pytest.mark.parametrize("paciente_id", ["no-es-un-id", "8b0f7d3e-1111-4222-8333-944455556666"])
def test_paciente_inexistente_da_404(api, token, paciente_id):
    assert api.get(f"/api/pacientes/{paciente_id}/estudios", token).status_code == 404


# ---------- Pantalla Estudios: listado y detalle ----------

def test_el_listado_trae_los_estudios_de_sus_pacientes_del_mas_nuevo_al_mas_viejo(api, db, token, crear_usuario,
                                                                                   crear_paciente, estudio):
    lucia, ana = crear_paciente(), crear_paciente()
    viejo = estudio(lucia, finalizado=True)
    nuevo = estudio(ana, nombres=("Gaucher", "ASMD"))
    otro = crear_usuario(rol=RolUsuario.medico, correo=OTRO_MEDICO)
    db.add(Medico(usuario_id=otro.id, matricula="MP-0002"))
    db.commit()
    r = api.get("/api/estudios", token)
    assert r.status_code == 200
    filas = r.get_json()["estudios"]
    assert [f["id"] for f in filas] == [str(nuevo.id), str(viejo.id)]
    assert filas[0]["paciente"]["id"] == str(ana.id) and filas[0]["patologias"] == ["Gaucher", "ASMD"]
    assert filas[0]["estado"] == "creado" and filas[1]["estado"] == "finalizado"
    assert filas[0]["cantidad_reanalisis"] == 0
    assert api.get("/api/estudios", api.token(correo=OTRO_MEDICO)).get_json()["estudios"] == []


def test_el_listado_suma_las_patologias_del_reanalisis(api, db, token, medico, crear_paciente, estudio, patologias):
    e = estudio(crear_paciente(), finalizado=True)
    reanalisis_service.pedir_reanalisis(db, str(e.id), {"patologia_ids": [str(patologias["Gaucher"].id)],
                                                         "pompe_urgente": False, "hallazgos_secundarios": False,
                                                         "genes_manuales": []}, medico)
    [fila] = api.get("/api/estudios", token).get_json()["estudios"]
    assert fila["patologias"] == ["Fabry", "Gaucher"] and fila["cantidad_reanalisis"] == 1


def test_el_paciente_solo_lista_sus_estudios(api, crear_paciente, estudio):
    paciente, otro = crear_paciente(), crear_paciente()
    propio = estudio(paciente)
    estudio(otro)
    filas = api.get("/api/estudios", api.token(correo=paciente.email)).get_json()["estudios"]
    assert [f["id"] for f in filas] == [str(propio.id)]


def test_el_detalle_trae_paciente_analisis_recorrido_y_reanalisis(api, token, crear_paciente, estudio):
    paciente = crear_paciente()
    e = estudio(paciente, finalizado=True)
    r = api.get(f"/api/estudios/{e.id}", token)
    assert r.status_code == 200
    datos = r.get_json()
    assert datos["id"] == str(e.id) and datos["paciente"]["dni"]
    assert datos["analisis"][0]["genes"] == [{"simbolo": "GLA", "origen": "patologia"}]
    assert [p["estado"] for p in datos["recorrido"]] == ["creado", "finalizado"]
    assert datos["puede_pedir_reanalisis"] is True


def test_el_paciente_ve_el_detalle_de_su_estudio_sin_genes(api, crear_paciente, estudio):
    paciente = crear_paciente()
    e = estudio(paciente, finalizado=True)
    datos = api.get(f"/api/estudios/{e.id}", api.token(correo=paciente.email)).get_json()
    assert "genes" not in datos["analisis"][0] and datos["puede_pedir_reanalisis"] is False


def test_el_detalle_de_un_estudio_ajeno_da_404(api, db, crear_usuario, crear_paciente, estudio):
    paciente, otro = crear_paciente(), crear_paciente()
    e = estudio(otro)
    r = api.get(f"/api/estudios/{e.id}", api.token(correo=paciente.email))
    assert r.status_code == 404 and r.get_json()["error"]["codigo"] == "ESTUDIO_NO_ENCONTRADO"


@pytest.mark.parametrize("estudio_id", ["no-es-un-id", "8b0f7d3e-1111-4222-8333-944455556666"])
def test_el_detalle_de_un_estudio_inexistente_da_404(api, token, estudio_id):
    assert api.get(f"/api/estudios/{estudio_id}", token).status_code == 404
