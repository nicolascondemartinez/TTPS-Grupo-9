import uuid

import pytest

from src.adapters import AdaptadorNoDisponible
from src.adapters.cdss import MENSAJE_NO_COMPATIBLE, PatologiaSugerida, PuntajePatologia, SugerenciaCdss
from src.core.clinico import cdss as cdss_service
from src.core.clinico.cdss import validar_diagnosticos_presuntivos
from src.core.models import Patologia, PatologiaSintoma, Sintoma

DOLOR, ESPLENOMEGALIA = "247398009", "16294009"
EMPATE = SugerenciaCdss(
    True, "MAYOR_CANTIDAD_CARDINALES",
    (PatologiaSugerida("FABRY", "Enfermedad de Fabry"), PatologiaSugerida("GAUCHER", "Enfermedad de Gaucher")),
    (PuntajePatologia("FABRY", 1, 1, 1), PuntajePatologia("GAUCHER", 1, 1, 1)), None)
NO_COMPATIBLE = SugerenciaCdss(False, "MAYOR_CANTIDAD_CARDINALES", (), (), MENSAJE_NO_COMPATIBLE)


class CdssFalso:
    def __init__(self, sugerencia=None, error=None):
        self.sugerencia, self.error, self.llamadas = sugerencia, error, []

    def sugerir(self, codigos):
        self.llamadas.append(list(codigos))
        if self.error:
            raise self.error
        return self.sugerencia


def patologia(nombre, sintomas=()):
    return Patologia(id=uuid.uuid4(), nombre=nombre, sintomas=list(sintomas))


@pytest.fixture(autouse=True)
def entorno_limpio(monkeypatch):
    monkeypatch.delenv("ADAPTERS_MODE", raising=False)
    monkeypatch.delenv("CDSS_MODE", raising=False)


@pytest.fixture
def cdss(monkeypatch):
    """Activa el CDSS (modo real) con un adaptador falso y devuelve el falso."""
    monkeypatch.setenv("CDSS_MODE", "real")

    def fijar(sugerencia=None, error=None):
        falso = CdssFalso(sugerencia, error)
        monkeypatch.setattr(cdss_service, "get_cdss", lambda: falso)
        return falso
    return fijar


def test_en_modo_mock_usa_la_regla_local(monkeypatch):
    monkeypatch.setattr(cdss_service, "get_cdss", lambda: pytest.fail("no debía consultar el CDSS"))
    [r] = validar_diagnosticos_presuntivos([patologia("Fabry")], [DOLOR])
    assert not r.valido and "no es consistente" in r.motivo


def test_la_sugerida_es_valida_y_la_que_no_coincide_no(cdss):
    falso = cdss(EMPATE)
    fabry, pompe = validar_diagnosticos_presuntivos([patologia("Fabry"), patologia("Pompe")], [DOLOR, ESPLENOMEGALIA])
    assert fabry.valido and fabry.cardinal_presente
    assert "sugiere Fabry" in fabry.motivo and "Empata con Enfermedad de Gaucher" in fabry.motivo
    assert not pompe.valido and "Enfermedad de Fabry, Enfermedad de Gaucher" in pompe.motivo
    assert falso.llamadas == [[DOLOR, ESPLENOMEGALIA]]  # una sola consulta para todas las patologías


def test_no_compatible_invalida_todas(cdss):
    cdss(NO_COMPATIBLE)
    resultados = validar_diagnosticos_presuntivos([patologia("Fabry"), patologia("Gaucher")], [DOLOR])
    assert [r.valido for r in resultados] == [False, False]
    assert all(MENSAJE_NO_COMPATIBLE in r.motivo for r in resultados)


def test_patologia_fuera_del_catalogo_usa_la_regla_local_sin_consultar(cdss):
    falso = cdss(EMPATE)
    otra = patologia("Otra", [PatologiaSintoma(sintoma=Sintoma(snomed_code=DOLOR, termino="dolor neuropático"),
                                               es_cardinal=True)])
    [r] = validar_diagnosticos_presuntivos([otra], [DOLOR])
    assert r.valido and falso.llamadas == []


def test_si_el_cdss_no_responde_el_error_llega(cdss):
    cdss(error=AdaptadorNoDisponible("CDSS"))
    with pytest.raises(AdaptadorNoDisponible):
        validar_diagnosticos_presuntivos([patologia("Fabry")], [DOLOR])