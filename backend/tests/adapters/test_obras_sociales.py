"""Adaptador del módulo 6: el mock directo y el real con una API falsa (nunca contra la de verdad)."""
import json
from datetime import date
from decimal import Decimal

import pytest
import requests

from src.adapters import HttpClient, RespuestaInvalida
from src.adapters.obras_sociales import (EstadoSolicitud, ObraSocialInexistente, SolicitudEnOtroEstado,
                                         SolicitudInexistente, get_obras_sociales)
from src.adapters.obras_sociales import mock as obras_mock
from src.adapters.obras_sociales.mock import ObrasSocialesMock
from src.adapters.obras_sociales.real import ObrasSocialesReal

BASE = "https://modulo6.test/functions/v1/api"
OS_ID = "3f6c1d52-6d0a-4a39-9a77-7c1b2f3e8a10"
SOL_ID = "b1f0c0aa-5e34-4f0a-9c1e-2d6f7a8b9c01"
TOKEN = "9a8b7c6d-1111-4222-8333-444455556666"


def solicitud(estado="pendiente", porcentaje=None, motivo=None):
    return {"id": SOL_ID, "estado": estado, "obra_social": {"id": OS_ID, "rnos_codigo": "DEMO-001", "nombre": "OSDE"},
            "paciente_nombre": "Pérez, Ana", "fecha": "2026-12-05", "referencia_externa": "estudio-1",
            "porcentaje_cobertura": porcentaje, "motivo_rechazo": motivo, "resuelta_at": None,
            "creada_at": "2026-12-05T14:03:21.000Z", "demandas_presentadas": 0,
            "urls_simulacion": {"autorizar": f"{BASE}/simulacion/{TOKEN}/autorizar",
                                "rechazar": f"{BASE}/simulacion/{TOKEN}/rechazar"}}


def error(status, codigo, mensaje="error"):
    return status, {"error": {"codigo": codigo, "mensaje": mensaje, "detalle": {}}}


class Api(requests.Session):
    """`respuestas` mapea (método, ruta) a (status, cuerpo) y guarda cada pedido."""

    def __init__(self, respuestas):
        super().__init__()
        self.respuestas, self.pedidos = respuestas, []

    def request(self, method, url, **kwargs):
        ruta = url.removeprefix(BASE)
        self.pedidos.append((method, ruta, kwargs))
        status, cuerpo = self.respuestas[(method, ruta)]
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(cuerpo).encode()
        return response


def real(respuestas) -> tuple[ObrasSocialesReal, Api]:
    sesion = Api(respuestas)
    return ObrasSocialesReal(HttpClient("OBRAS_SOCIALES", BASE, "clave", header_api_key="x-api-key", session=sesion)), sesion


# ---------- Mock ----------

@pytest.fixture(autouse=True)
def sin_solicitudes():
    obras_mock.reiniciar()
    yield
    obras_mock.reiniciar()


def test_get_obras_sociales_usa_el_mock_por_defecto(monkeypatch):
    monkeypatch.delenv("OBRAS_SOCIALES_MODE", raising=False)
    monkeypatch.delenv("ADAPTERS_MODE", raising=False)
    assert isinstance(get_obras_sociales(), ObrasSocialesMock)


def test_get_obras_sociales_real_manda_la_clave_en_x_api_key(monkeypatch):
    monkeypatch.setenv("OBRAS_SOCIALES_MODE", "real")
    monkeypatch.setenv("OBRAS_SOCIALES_API_URL", BASE)
    monkeypatch.setenv("OBRAS_SOCIALES_API_KEY", "clave-del-grupo")
    obras = get_obras_sociales()
    assert isinstance(obras, ObrasSocialesReal)
    assert obras.http.session.headers["x-api-key"] == "clave-del-grupo"


def test_mock_busca_por_nombre():
    assert [o.nombre for o in ObrasSocialesMock().buscar_obras_sociales("osde")] == ["OSDE"]
    assert len(ObrasSocialesMock().buscar_obras_sociales("")) == len(obras_mock.OBRAS_SOCIALES)


def test_mock_recorrido_completo():
    obras = ObrasSocialesMock()
    osde = obras.buscar_obras_sociales("osde")[0]
    s = obras.crear_solicitud(osde.id, "Pérez, Ana", None, "estudio-1")
    assert s.estado == EstadoSolicitud.pendiente

    s = obras.simular_rechazo(s, "No corresponde")
    assert (s.estado, s.motivo_rechazo) == (EstadoSolicitud.rechazada, "No corresponde")
    with pytest.raises(SolicitudEnOtroEstado):
        obras.simular_autorizacion(s)  # rechazada: primero hay que demandar

    s = obras.presentar_demanda(s.id, b"%PDF")
    assert s.estado == EstadoSolicitud.demanda_en_curso
    s = obras.simular_autorizacion(s)
    assert (s.estado, s.porcentaje_cobertura) == (EstadoSolicitud.autorizada, Decimal("80"))


def test_mock_obra_social_inexistente():
    with pytest.raises(ObraSocialInexistente):
        ObrasSocialesMock().crear_solicitud("no-existe", "Pérez, Ana", None, "estudio-1")


# ---------- Real ----------

def test_real_busca_obras_sociales():
    obras, sesion = real({("GET", "/obras-sociales"): (200, {"datos": [
        {"id": OS_ID, "rnos_codigo": "DEMO-001", "nombre": "OSDE", "sigla": "OSDE", "porcentaje_cobertura": 80}],
        "pagina": 1, "por_pagina": 20, "total": 1, "total_paginas": 1})})

    [osde] = obras.buscar_obras_sociales("osde")
    assert (osde.nombre, osde.porcentaje_cobertura) == ("OSDE", Decimal("80"))
    assert sesion.pedidos[0][2]["params"] == {"por_pagina": 20, "buscar": "osde"}


def test_real_crea_la_solicitud():
    obras, sesion = real({("POST", "/solicitudes"): (201, solicitud())})

    s = obras.crear_solicitud(OS_ID, "Pérez, Ana", date(2026, 12, 5), "estudio-1")
    assert (s.id, s.estado, s.obra_social_nombre) == (SOL_ID, EstadoSolicitud.pendiente, "OSDE")
    assert sesion.pedidos[0][2]["json"] == {"obra_social_id": OS_ID, "paciente_nombre": "Pérez, Ana",
                                            "fecha": "2026-12-05", "referencia_externa": "estudio-1"}


def test_real_obra_social_inexistente():
    obras, _ = real({("POST", "/solicitudes"): error(404, "NO_ENCONTRADO")})
    with pytest.raises(ObraSocialInexistente):
        obras.crear_solicitud(OS_ID, "Pérez, Ana", date(2026, 12, 5), "estudio-1")


def test_real_solicitud_inexistente():
    obras, _ = real({("GET", f"/solicitudes/{SOL_ID}"): error(404, "NO_ENCONTRADO")})
    with pytest.raises(SolicitudInexistente):
        obras.consultar_solicitud(SOL_ID)


def test_real_demandar_una_no_rechazada_da_409():
    obras, _ = real({("POST", f"/solicitudes/{SOL_ID}/demanda"): error(409, "ESTADO_INVALIDO", "La solicitud no fue rechazada")})
    with pytest.raises(SolicitudEnOtroEstado) as e:
        obras.presentar_demanda(SOL_ID, b"%PDF-1.4")
    assert e.value.mensaje == "La solicitud no fue rechazada"


def test_real_presenta_la_demanda_como_archivo():
    obras, sesion = real({("POST", f"/solicitudes/{SOL_ID}/demanda"): (201, solicitud("demanda_en_curso", motivo="x"))})
    s = obras.presentar_demanda(SOL_ID, b"%PDF-1.4")
    assert s.estado == EstadoSolicitud.demanda_en_curso
    assert sesion.pedidos[0][2]["files"]["archivo"][1] == b"%PDF-1.4"


def test_real_respuesta_rara():
    obras, _ = real({("GET", f"/solicitudes/{SOL_ID}"): (200, {"id": SOL_ID})})
    with pytest.raises(RespuestaInvalida):
        obras.consultar_solicitud(SOL_ID)