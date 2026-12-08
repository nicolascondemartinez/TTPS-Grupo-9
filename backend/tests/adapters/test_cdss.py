import json

import pytest
import requests

from src.adapters import AdaptadorNoAutorizado, AdaptadorNoDisponible, HttpClient, RespuestaInvalida
from src.adapters.cdss import MENSAJE_NO_COMPATIBLE, cdss_activo, get_cdss
from src.adapters.cdss.mock import CdssMock
from src.adapters.cdss.real import CdssReal

URL = "https://cdss.test/api/v1"
EMPATE = {
    "compatible": True, "estrategia": "MAYOR_CANTIDAD_CARDINALES",
    "patologias": [{"codigo": "FABRY", "nombre": "Enfermedad de Fabry"},
                   {"codigo": "GAUCHER", "nombre": "Enfermedad de Gaucher"}],
    "ranking": [{"codigo": "FABRY", "puntaje": 1, "cardinales_coincidentes": 1, "sintomas_coincidentes": 1},
                {"codigo": "GAUCHER", "puntaje": 1, "cardinales_coincidentes": 1, "sintomas_coincidentes": 1}],
    "mensaje": None,
}
NO_COMPATIBLE = {"compatible": False, "estrategia": "MAYOR_CANTIDAD_CARDINALES", "patologias": [],
                 "ranking": [], "mensaje": MENSAJE_NO_COMPATIBLE}
DOLOR, ESPLENOMEGALIA, PROTEINURIA = "247398009", "16294009", "29738008"


class Api(requests.Session):
    def __init__(self, status=200, cuerpo=EMPATE):
        super().__init__()
        self.status, self.cuerpo, self.pedidos = status, cuerpo, []

    def request(self, method, url, **kwargs):
        self.pedidos.append((method, url, kwargs))
        response = requests.Response()
        response.status_code = self.status
        response._content = json.dumps(self.cuerpo).encode()
        return response


def real(**kwargs) -> tuple[CdssReal, Api]:
    sesion = Api(**kwargs)
    return CdssReal(HttpClient("CDSS", URL, "clave", session=sesion)), sesion


@pytest.fixture(autouse=True)
def entorno_limpio(monkeypatch):
    for var in ("ADAPTERS_MODE", "CDSS_MODE", "CDSS_API_URL", "CDSS_API_KEY", "CDSS_TIMEOUT"):
        monkeypatch.delenv(var, raising=False)


def test_por_defecto_es_mock_y_no_esta_activo():
    assert isinstance(get_cdss(), CdssMock) and not cdss_activo()


def test_modo_real_esta_activo_con_timeout_largo(monkeypatch):
    monkeypatch.setenv("CDSS_MODE", "real")
    monkeypatch.setenv("CDSS_API_URL", URL)
    monkeypatch.setenv("CDSS_API_KEY", "clave")
    cdss = get_cdss()
    assert cdss_activo() and isinstance(cdss, CdssReal) and cdss.http.timeout == 60
    assert cdss.http.session.headers["X-API-Key"] == "clave"


def test_real_devuelve_las_patologias_empatadas():
    cdss, sesion = real()
    r = cdss.sugerir([DOLOR, ESPLENOMEGALIA, DOLOR])
    assert r.compatible and [p.codigo for p in r.patologias] == ["FABRY", "GAUCHER"]
    assert r.ranking[0].cardinales_coincidentes == 1 and r.mensaje is None
    method, url, kwargs = sesion.pedidos[0]
    assert (method, url) == ("POST", f"{URL}/diagnostico") and kwargs["json"] == {"sintomas": [DOLOR, ESPLENOMEGALIA]}


def test_real_no_compatible():
    cdss, _ = real(cuerpo=NO_COMPATIBLE)
    r = cdss.sugerir([PROTEINURIA])
    assert not r.compatible and r.patologias == () and r.mensaje == MENSAJE_NO_COMPATIBLE


def test_real_sin_sintomas_no_llama():
    cdss, sesion = real()
    assert not cdss.sugerir([]).compatible and sesion.pedidos == []


def test_real_5xx_es_503():
    cdss, _ = real(status=500, cuerpo={"detail": "x"})
    with pytest.raises(AdaptadorNoDisponible) as e:
        cdss.sugerir([DOLOR])
    assert e.value.status == 503


def test_real_clave_invalida():
    cdss, _ = real(status=401, cuerpo={"codigo": "API_KEY_INVALIDA"})
    with pytest.raises(AdaptadorNoAutorizado):
        cdss.sugerir([DOLOR])


def test_real_respuesta_sin_campos():
    cdss, _ = real(cuerpo={"otra": 1})
    with pytest.raises(RespuestaInvalida):
        cdss.sugerir([DOLOR])


def test_mock_empata_por_cardinales():
    r = CdssMock().sugerir([DOLOR, ESPLENOMEGALIA, PROTEINURIA])
    assert [p.codigo for p in r.patologias] == ["FABRY", "GAUCHER"]


def test_mock_sin_cardinal_no_es_compatible():
    r = CdssMock().sugerir([PROTEINURIA])
    assert not r.compatible and r.mensaje == MENSAJE_NO_COMPATIBLE