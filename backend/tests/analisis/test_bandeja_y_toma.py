"""Bandeja del bioinformático: orden, toma del análisis y descarga de los datos crudos."""
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.enums import EstadoEstudio, RolUsuario
from src.core.models import Analisis, Estudio, EstudioHistorialEstado, Usuario

EN_BANDEJA = EstadoEstudio.en_analisis_bioinformatica
DATOS = b"ACGTTGCA\nTTAGCGCG\n"


def tomar(api, token, analisis_id):
    return api.client.post(f"/api/analisis/{analisis_id}/tomar", headers={"Authorization": f"Bearer {token}"})


def disponibles(api, token):
    return [a["estudio_id"] for a in api.get("/api/analisis/disponibles", token).get_json()["analisis"]]


def codigo_error(respuesta):
    return respuesta.get_json()["error"]["codigo"]


def analisis_de(estudio):
    return estudio.analisis[0].id


def test_la_bandeja_pone_primero_a_los_pompe_urgentes_y_despues_al_mas_viejo(api, bio, crear_estudio_en):
    reciente = crear_estudio_en(EN_BANDEJA, entro_hace=timedelta(days=1))
    viejo = crear_estudio_en(EN_BANDEJA, entro_hace=timedelta(days=5))
    urgente_reciente = crear_estudio_en(EN_BANDEJA, urgente=True, entro_hace=timedelta(hours=12))
    urgente_viejo = crear_estudio_en(EN_BANDEJA, urgente=True, entro_hace=timedelta(days=3))
    esperado = [urgente_viejo, urgente_reciente, viejo, reciente]
    assert disponibles(api, bio) == [str(e.id) for e in esperado]


def test_la_bandeja_no_incluye_estudios_en_otros_estados(api, bio, crear_estudio_en):
    esta = crear_estudio_en(EN_BANDEJA)
    crear_estudio_en(EstadoEstudio.en_viaje_a_corea)
    crear_estudio_en(EstadoEstudio.en_analisis_de_un_bioinformatico)
    crear_estudio_en(EstadoEstudio.finalizado)
    assert disponibles(api, bio) == [str(esta.id)]


def test_la_bandeja_muestra_lo_necesario_para_elegir_sin_datos_del_paciente(api, bio, crear_estudio_en):
    estudio = crear_estudio_en(EN_BANDEJA, urgente=True)
    [item] = api.get("/api/analisis/disponibles", bio).get_json()["analisis"]
    assert item["analisis_id"] == str(analisis_de(estudio))
    assert (item["numero"], item["es_reanalisis"], item["es_pompe_urgente"]) == (1, False, True)
    assert item["patologias"] == ["Fabry"] and item["cantidad_genes"] == 1
    assert "paciente" not in item and "dni" not in item


def test_tomar_asigna_el_analisis_cambia_el_estado_y_lo_saca_de_la_bandeja(api, db, bio, crear_estudio_en):
    estudio = crear_estudio_en(EN_BANDEJA)
    r = tomar(api, bio, analisis_de(estudio))
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["estado"] == "en_analisis_de_un_bioinformatico"

    db.expire_all()
    bio_id = db.scalar(select(Usuario.id).where(Usuario.email == "bio@exoma.test"))
    analisis = db.get(Analisis, analisis_de(estudio))
    assert analisis.bioinformatico_id == bio_id and analisis.tomado_at is not None
    assert db.get(Estudio, estudio.id).estado == EstadoEstudio.en_analisis_de_un_bioinformatico
    historial = db.scalars(select(EstudioHistorialEstado).where(
        EstudioHistorialEstado.estudio_id == estudio.id,
        EstudioHistorialEstado.estado_nuevo == EstadoEstudio.en_analisis_de_un_bioinformatico)).one()
    assert (historial.estado_anterior, historial.usuario_id) == (EN_BANDEJA, bio_id)

    assert disponibles(api, bio) == []
    [mio] = api.get("/api/analisis/mios", bio).get_json()["analisis"]
    assert mio["estudio_id"] == str(estudio.id)


def test_el_bioinformatico_elige_cual_analisis_tomar(api, bio, crear_estudio_en):
    primero = crear_estudio_en(EN_BANDEJA, entro_hace=timedelta(days=5))
    segundo = crear_estudio_en(EN_BANDEJA, entro_hace=timedelta(days=1))
    assert tomar(api, bio, analisis_de(segundo)).status_code == 200
    assert disponibles(api, bio) == [str(primero.id)]


def test_un_analisis_tomado_no_lo_puede_tomar_otro(api, db, bio, otro_bio, crear_estudio_en):
    estudio = crear_estudio_en(EN_BANDEJA)
    tomar(api, bio, analisis_de(estudio))
    r = tomar(api, otro_bio, analisis_de(estudio))
    assert r.status_code == 409
    assert codigo_error(r) == "ANALISIS_YA_TOMADO"
    db.expire_all()
    bio_id = db.scalar(select(Usuario.id).where(Usuario.email == "bio@exoma.test"))
    assert db.get(Analisis, analisis_de(estudio)).bioinformatico_id == bio_id
    assert api.get("/api/analisis/mios", otro_bio).get_json()["analisis"] == []


def test_no_se_puede_tomar_si_el_estudio_no_esta_en_la_bandeja(api, bio, crear_estudio_en):
    estudio = crear_estudio_en(EstadoEstudio.en_viaje_a_corea)
    r = tomar(api, bio, analisis_de(estudio))
    assert r.status_code == 409
    assert codigo_error(r) == "ESTADO_INVALIDO"


@pytest.mark.parametrize("analisis_id", ["no-es-un-uuid", str(uuid.uuid4())])
def test_analisis_inexistente_da_404(api, bio, analisis_id):
    r = tomar(api, bio, analisis_id)
    assert r.status_code == 404
    assert codigo_error(r) == "ANALISIS_NO_ENCONTRADO"


def test_solo_el_bioinformatico_usa_la_bandeja(api, admin, crear_estudio_en):
    estudio = crear_estudio_en(EN_BANDEJA)
    assert api.get("/api/analisis/disponibles", admin).status_code == 403
    assert api.get("/api/analisis/mios", admin).status_code == 403
    assert tomar(api, admin, analisis_de(estudio)).status_code == 403


def test_los_datos_crudos_solo_los_descarga_quien_tomo_el_analisis(api, bio, otro_bio, crear_estudio_en):
    estudio = crear_estudio_en(EN_BANDEJA)
    url = f"/api/estudios/{estudio.id}/datos-crudos"
    assert api.get(url, bio).status_code == 404  # todavía no lo tomó

    tomar(api, bio, analisis_de(estudio))
    r = api.get(url, bio)
    assert r.status_code == 200
    assert r.data == DATOS
    assert "attachment" in r.headers["Content-Disposition"]

    assert api.get(url, otro_bio).status_code == 404


def test_los_datos_crudos_necesitan_permiso(api, admin, crear_estudio_en):
    estudio = crear_estudio_en(EN_BANDEJA)
    assert api.get(f"/api/estudios/{estudio.id}/datos-crudos", admin).status_code == 403
