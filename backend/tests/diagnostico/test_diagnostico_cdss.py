import uuid

import pytest

from src.adapters import AdaptadorNoDisponible
from src.adapters.cdss.mock import CdssMock
from src.core.clinico import cdss as cdss_service
from src.core.clinico.cdss import AVISO_CDSS, orientar_sintomas
from src.core.models import Patologia, PatologiaSintoma, Sintoma

DOLOR, ESPLENOMEGALIA, PROTEINURIA, FIEBRE = "247398009", "16294009", "29738008", "386661006"


class CdssFalso(CdssMock):
    def __init__(self, error_catalogo=None, error_sugerir=None):
        self.error_catalogo, self.error_sugerir = error_catalogo, error_sugerir
        self.sugeridas, self.catalogos = [], 0

    def catalogo(self):
        self.catalogos += 1
        if self.error_catalogo:
            raise self.error_catalogo
        return super().catalogo()

    def sugerir(self, codigos):
        self.sugeridas.append(list(codigos))
        if self.error_sugerir:
            raise self.error_sugerir
        return super().sugerir(codigos)


def patologia(nombre, sintomas=()):
    return Patologia(id=uuid.uuid4(), nombre=nombre, sintomas=list(sintomas))


@pytest.fixture(autouse=True)
def cdss(monkeypatch):
    cdss_service.limpiar_cache()
    falso = CdssFalso()
    monkeypatch.setattr(cdss_service, "get_cdss", lambda: falso)
    yield falso
    cdss_service.limpiar_cache()


def usar(monkeypatch, **errores):
    falso = CdssFalso(**errores)
    monkeypatch.setattr(cdss_service, "get_cdss", lambda: falso)
    return falso


def test_los_sintomas_de_las_5_salen_del_catalogo_del_cdss(cdss):
    r = orientar_sintomas([patologia("Fabry")], [DOLOR])  # la patología local no tiene síntomas cargados
    [fabry] = r.orientacion.patologias
    assert [x.termino for x in fabry.cardinales_presentes] == ["dolor neuropático"]
    assert len(fabry.secundarios_faltantes) == 7
    assert r.aviso is None and [p.codigo for p in r.sugerencia.patologias] == ["FABRY"]


def test_sin_cardinal_el_cdss_no_sugiere_pero_se_sigue_orientando(cdss):
    r = orientar_sintomas([patologia("Fabry")], [PROTEINURIA])
    assert r.sugerencia.compatible is False and r.sugerencia.patologias == ()
    [fabry] = r.orientacion.patologias
    assert len(fabry.cardinales_faltantes) == 1 and len(fabry.secundarios_presentes) == 1


def test_los_ajenos_son_los_que_no_estan_en_ninguna_marcada(cdss):
    r = orientar_sintomas([patologia("Fabry")], [DOLOR, ESPLENOMEGALIA, FIEBRE])
    assert r.orientacion.sintomas_ajenos == (ESPLENOMEGALIA, FIEBRE)


def test_sin_sintomas_no_consulta_la_sugerencia(cdss):
    r = orientar_sintomas([patologia("Fabry")], [])
    assert r.sugerencia is None and cdss.sugeridas == []


def test_el_catalogo_se_pide_una_sola_vez(cdss):
    orientar_sintomas([patologia("Fabry")], [DOLOR])
    orientar_sintomas([patologia("Gaucher")], [ESPLENOMEGALIA])
    assert cdss.catalogos == 1


def test_patologia_fuera_de_las_5_usa_la_tabla_local_sin_consultar_el_catalogo(cdss):
    otra = patologia("Otra", [PatologiaSintoma(sintoma=Sintoma(snomed_code=PROTEINURIA, termino="proteinuria"),
                                               es_cardinal=True)])
    r = orientar_sintomas([otra], [PROTEINURIA])
    assert cdss.catalogos == 0
    assert [x.termino for x in r.orientacion.patologias[0].cardinales_presentes] == ["proteinuria"]


def test_si_el_catalogo_no_responde_hay_aviso_y_no_se_pide_la_sugerencia(monkeypatch):
    falso = usar(monkeypatch, error_catalogo=AdaptadorNoDisponible("CDSS"))
    r = orientar_sintomas([patologia("Fabry")], [DOLOR, FIEBRE])
    assert r.aviso == AVISO_CDSS and r.sugerencia is None
    assert r.orientacion.patologias == () and r.orientacion.sintomas_ajenos == () and falso.sugeridas == []


def test_si_solo_falla_la_sugerencia_se_sigue_orientando_con_aviso(monkeypatch):
    usar(monkeypatch, error_sugerir=AdaptadorNoDisponible("CDSS"))
    r = orientar_sintomas([patologia("Fabry")], [DOLOR])
    assert r.aviso == AVISO_CDSS and r.sugerencia is None and len(r.orientacion.patologias) == 1