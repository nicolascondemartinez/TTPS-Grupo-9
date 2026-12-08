"""POST /api/chatbot: el paciente le pregunta al chatbot (con el módulo 8 simulado)."""
import pytest

from src.adapters import AdaptadorNoDisponible
from src.adapters.chatbot import DemasiadasConsultas, mock as chatbot_mock
from src.core.chatbot import service as chatbot_service
from src.core.enums import RolUsuario

PACIENTE = "paciente@exoma.test"


@pytest.fixture(autouse=True)
def chatbot_simulado(monkeypatch):
    monkeypatch.setenv("CHATBOT_MODE", "mock")
    chatbot_mock.reiniciar()
    yield
    chatbot_mock.reiniciar()


@pytest.fixture
def token_paciente(api, crear_usuario):
    crear_usuario(rol=RolUsuario.paciente, correo=PACIENTE)
    return api.token(correo=PACIENTE)


def preguntar(api, token, **cuerpo):
    return api.client.post("/api/chatbot", json=cuerpo, headers={"Authorization": f"Bearer {token}"})


def test_el_paciente_pregunta_y_recibe_la_respuesta_con_su_conversacion(api, token_paciente):
    r = preguntar(api, token_paciente, pregunta="¿Qué es la enfermedad de Pompe?")
    assert r.status_code == 200
    datos = r.get_json()
    assert set(datos) == {"respuesta", "conversacion_id", "tipo"}
    assert "GAA" in datos["respuesta"] and datos["tipo"] == "respuesta" and datos["conversacion_id"]


def test_la_conversacion_sigue_con_el_mismo_id(api, token_paciente):
    primera = preguntar(api, token_paciente, pregunta="Contame de Gaucher").get_json()
    siguiente = preguntar(api, token_paciente, pregunta="¿y cómo se hereda?",
                          conversacion_id=primera["conversacion_id"]).get_json()
    assert siguiente["conversacion_id"] == primera["conversacion_id"]
    assert "GBA1" in siguiente["respuesta"]


@pytest.mark.parametrize("pregunta, tipo", [
    ("¿Qué tratamiento me conviene?", "derivar_medico"),
    ("¿Quién ganó el partido?", "fuera_de_alcance"),
])
def test_devuelve_el_tipo_para_que_la_pantalla_lo_distinga(api, token_paciente, pregunta, tipo):
    assert preguntar(api, token_paciente, pregunta=pregunta).get_json()["tipo"] == tipo


@pytest.mark.parametrize("cuerpo, campo", [
    ({}, "pregunta"),
    ({"pregunta": "   "}, "pregunta"),
    ({"pregunta": "x" * 1001}, "pregunta"),
    ({"pregunta": 123}, "pregunta"),
    ({"pregunta": "Hola", "conversacion_id": 5}, "conversacion_id"),
])
def test_valida_la_pregunta(api, token_paciente, cuerpo, campo):
    r = preguntar(api, token_paciente, **cuerpo)
    assert r.status_code == 400
    assert [c["campo"] for c in r.get_json()["error"]["detalle"]["campos"]] == [campo]


def test_sin_cuerpo_json_da_400(api, token_paciente):
    r = api.client.post("/api/chatbot", data="hola", headers={"Authorization": f"Bearer {token_paciente}"})
    assert r.status_code == 400


@pytest.mark.parametrize("rol", [RolUsuario.medico, RolUsuario.gerente_medico, RolUsuario.administrativo,
                                 RolUsuario.bioinformatico])
def test_solo_el_paciente_consulta(api, crear_usuario, rol):
    crear_usuario(rol=rol, correo="otro@exoma.test")
    r = preguntar(api, api.token(correo="otro@exoma.test"), pregunta="Hola")
    assert r.status_code == 403
    assert r.get_json()["error"]["detalle"] == {"permiso": "chatbot_consultar"}


def test_sin_sesion_da_401(api):
    assert api.client.post("/api/chatbot", json={"pregunta": "Hola"}).status_code == 401


def _chatbot_que_falla(error):
    class Falla:
        def preguntar(self, pregunta, conversacion_id=None):
            raise error
    return lambda: Falla()


def test_muchas_consultas_seguidas_da_429_con_los_segundos(api, token_paciente, monkeypatch):
    monkeypatch.setattr(chatbot_service, "get_chatbot", _chatbot_que_falla(DemasiadasConsultas(12)))
    r = preguntar(api, token_paciente, pregunta="Hola")
    assert r.status_code == 429
    error = r.get_json()["error"]
    assert error["codigo"] == "DEMASIADAS_CONSULTAS" and error["detalle"] == {"reintentar_en": 12}
    assert "12 segundos" in error["mensaje"]


def test_si_el_chatbot_esta_caido_da_503_con_su_mensaje(api, token_paciente, monkeypatch):
    caido = AdaptadorNoDisponible("CHATBOT", status_externo=503)
    caido.mensaje = "El asistente está en mantenimiento."
    monkeypatch.setattr(chatbot_service, "get_chatbot", _chatbot_que_falla(caido))
    r = preguntar(api, token_paciente, pregunta="Hola")
    assert r.status_code == 503
    assert r.get_json()["error"]["mensaje"] == "El asistente está en mantenimiento."
