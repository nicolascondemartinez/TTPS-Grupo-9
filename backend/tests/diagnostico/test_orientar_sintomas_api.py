"""POST /api/patologias/orientar-sintomas: el formulario del médico pide recomendaciones sobre los síntomas."""
import uuid

import pytest
from sqlalchemy import select, text

from src.adapters import AdaptadorNoDisponible
from src.adapters.cdss.mock import CdssMock
from src.adapters.snomed import mock as s
from src.core.clinico import cdss as cdss_service
from src.core.enums import RolUsuario
from src.core.models import Patologia
from src.core.seeds.seed_catalogos import PATOLOGIAS
from src.core.seeds.seed_patologias import cargar_sintomas_de_patologias

RUTA = "/api/patologias/orientar-sintomas"


@pytest.fixture(autouse=True)
def las_5_patologias(app, db, monkeypatch):
    monkeypatch.setenv("CDSS_MODE", "mock")
    cdss_service.limpiar_cache()
    db.execute(text("TRUNCATE patologia, sintoma CASCADE"))
    db.add_all(Patologia(nombre=n) for n in PATOLOGIAS)
    db.commit()
    cargar_sintomas_de_patologias(db)
    db.commit()
    yield
    cdss_service.limpiar_cache()


@pytest.fixture
def ids(db):
    return {p.nombre: str(p.id) for p in db.scalars(select(Patologia))}


@pytest.fixture
def medico(api, crear_usuario):
    crear_usuario(rol=RolUsuario.medico)
    return api.token()


def orientar(api, token, cuerpo):
    return api.client.post(RUTA, json=cuerpo, headers={"Authorization": f"Bearer {token}"} if token else {})


def test_devuelve_la_orientacion_por_patologia_y_la_sugerencia(api, medico, ids):
    r = orientar(api, medico, {"patologia_ids": [ids["Fabry"], ids["Pompe"]],
                               "sintomas": [s.DOLOR_NEUROPATICO.snomed_code, s.HEPATOMEGALIA.snomed_code]})
    assert r.status_code == 200
    cuerpo = r.get_json()
    fabry, pompe = cuerpo["patologias"]
    assert fabry["patologia_id"] == ids["Fabry"]
    assert fabry["cardinales_presentes"] == [{"snomed_code": s.DOLOR_NEUROPATICO.snomed_code, "termino": "dolor neuropático"}]
    assert [x["termino"] for x in pompe["secundarios_presentes"]] == ["hepatomegalia"]
    assert {x["termino"] for x in pompe["cardinales_faltantes"]} == {"miocardiopatía hipertrófica", "hipotonía"}
    assert cuerpo["sintomas_ajenos"] == [] and cuerpo["aviso"] is None
    assert cuerpo["sugerencia"] == {"compatible": True, "patologias": [{"codigo": "FABRY", "nombre": "Enfermedad de Fabry"}]}
    assert "valido" not in cuerpo and "motivo" not in fabry


def test_sin_sintomas_solo_recomienda(api, medico, ids):
    r = orientar(api, medico, {"patologia_ids": [ids["Fabry"]], "sintomas": []})
    cuerpo = r.get_json()
    assert r.status_code == 200 and cuerpo["sugerencia"] is None
    assert len(cuerpo["patologias"][0]["cardinales_faltantes"]) == 1


def test_sin_cardinal_no_hay_sugerencia_pero_no_es_un_error(api, medico, ids):
    r = orientar(api, medico, {"patologia_ids": [ids["Fabry"]], "sintomas": [s.PROTEINURIA.snomed_code]})
    assert r.status_code == 200
    assert r.get_json()["sugerencia"] == {"compatible": False, "patologias": []}


def test_un_sintoma_fuera_de_la_patologia_marcada_se_informa_como_ajeno(api, medico, ids):
    codigo = s.OTROS_SINTOMAS[0].snomed_code
    r = orientar(api, medico, {"patologia_ids": [ids["Fabry"]], "sintomas": [codigo]})
    assert r.get_json()["sintomas_ajenos"] == [codigo]


def test_si_el_cdss_cae_responde_200_con_aviso(api, medico, ids, monkeypatch):
    class Caido(CdssMock):
        def catalogo(self):
            raise AdaptadorNoDisponible("CDSS")
    monkeypatch.setattr(cdss_service, "get_cdss", Caido)
    r = orientar(api, medico, {"patologia_ids": [ids["Fabry"]], "sintomas": [s.DOLOR_NEUROPATICO.snomed_code]})
    assert r.status_code == 200 and r.get_json()["aviso"] and r.get_json()["patologias"] == []


def test_el_gerente_tambien_puede_consultar(api, crear_usuario, ids):
    crear_usuario(rol=RolUsuario.gerente_medico, correo="g@exoma.test")
    token = api.token(correo="g@exoma.test")
    assert orientar(api, token, {"patologia_ids": [ids["Fabry"]], "sintomas": []}).status_code == 200


def test_paciente_recibe_403_y_sin_token_401(api, crear_usuario, ids):
    crear_usuario(rol=RolUsuario.paciente, correo="p@exoma.test")
    cuerpo = {"patologia_ids": [ids["Fabry"]], "sintomas": []}
    assert orientar(api, api.token(correo="p@exoma.test"), cuerpo).status_code == 403
    assert orientar(api, None, cuerpo).status_code == 401


def test_patologia_inexistente_da_404(api, medico):
    r = orientar(api, medico, {"patologia_ids": [str(uuid.uuid4())], "sintomas": []})
    assert r.status_code == 404 and r.get_json()["error"]["codigo"] == "PATOLOGIA_NO_ENCONTRADA"


@pytest.mark.parametrize("cuerpo, campo", [
    ({"sintomas": []}, "patologia_ids"),
    ({"patologia_ids": [], "sintomas": []}, "patologia_ids"),
    ({"patologia_ids": ["no-es-uuid"], "sintomas": []}, "patologia_ids[0]"),
    ({"patologia_ids": [str(uuid.uuid4())], "sintomas": ["fiebre"]}, "sintomas[0]"),
    ({"patologia_ids": [str(uuid.uuid4())], "sintomas": "386661006"}, "sintomas"),
])
def test_pedido_invalido_da_400(api, medico, cuerpo, campo):
    r = orientar(api, medico, cuerpo)
    assert r.status_code == 400
    assert campo in [c["campo"] for c in r.get_json()["error"]["detalle"]["campos"]]


def test_patologias_repetidas_se_orientan_una_vez(api, medico, ids):
    r = orientar(api, medico, {"patologia_ids": [ids["Fabry"], ids["Fabry"]], "sintomas": []})
    assert len(r.get_json()["patologias"]) == 1