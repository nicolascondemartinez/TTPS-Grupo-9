"""Obras sociales desde el administrativo: ve todas las solicitudes, le pregunta al módulo 6 si ya
respondieron (una o todas juntas) y descarga la demanda judicial que subió el paciente."""
from sqlalchemy import select

from src.adapters.obras_sociales import SolicitudInexistente
from src.adapters.obras_sociales.mock import ObrasSocialesMock
from src.core.enums import EstadoEstudio
from src.core.models import Cobertura
from tests.pagos.test_cobertura import (IOMA, PAMI, PDF, demandar, elegir, estado,  # noqa: F401
                                        obra_social_responde, pedido, sin_solicitudes)
from tests.pagos.test_presupuesto_pago import (OTRO_PACIENTE, PACIENTE, admin, codigo_error,  # noqa: F401
                                               crear_estudio, emitir, post, sin_cupones, tablas_vacias)


def coberturas(api, token):
    r = api.get("/api/coberturas", token)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["coberturas"]


def test_el_administrativo_ve_las_solicitudes(api, admin, pedido):
    estudio, _ = pedido(IOMA)
    [c] = coberturas(api, admin)
    assert c["estudio_id"] == str(estudio.id)
    assert c["dni"] == "30111222"
    assert (c["obra_social"], c["estado"], c["estado_estudio"]) == ("IOMA", "pendiente", "esperando_autorizacion")
    assert c["tiene_demanda"] is False


def test_el_paciente_no_ve_las_solicitudes_de_todos(api, pedido):
    _, token = pedido()
    r = api.get("/api/coberturas", token)
    assert r.status_code == 403


def test_el_administrativo_consulta_una_solicitud(api, db, admin, pedido):
    estudio, _ = pedido(PAMI)
    obra_social_responde(db, estudio)  # PAMI cubre el 100 %

    r = post(api, f"/api/coberturas/{estudio.id}/consultar", admin)
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["estado_estudio"] == "pagado"
    assert estado(db, estudio) == EstadoEstudio.pagado
    [c] = coberturas(api, admin)
    assert (c["estado"], c["porcentaje"]) == ("autorizada", "100.00")


def test_consultar_todas_actualiza_solo_las_que_respondieron(api, db, admin, crear_estudio, pedido):
    respondida, _ = pedido(PAMI)
    obra_social_responde(db, respondida)
    sin_respuesta = crear_estudio(correo=OTRO_PACIENTE, dni="30999888")
    emitir(api, admin, sin_respuesta)
    assert elegir(api, api.token(correo=OTRO_PACIENTE), sin_respuesta, IOMA).status_code == 201

    r = post(api, "/api/coberturas/consultar", admin)
    assert r.status_code == 200, r.get_json()
    assert r.get_json() == {"consultadas": 2, "respondidas": 1, "errores": 0}
    assert estado(db, respondida) == EstadoEstudio.pagado
    assert estado(db, sin_respuesta) == EstadoEstudio.esperando_autorizacion


def test_el_administrativo_descarga_la_demanda(api, db, admin, pedido):
    estudio, token = pedido()
    obra_social_responde(db, estudio, motivo="No cubre estudios genéticos")
    post(api, f"/api/estudios/{estudio.id}/cobertura/consultar", token)
    assert demandar(api, token, estudio).status_code == 201

    [c] = coberturas(api, admin)
    assert (c["estado"], c["tiene_demanda"]) == ("pendiente", True)
    r = api.get(f"/api/coberturas/{estudio.id}/demanda.pdf", admin)
    assert r.status_code == 200
    assert r.mimetype == "application/pdf"
    assert r.data == PDF


def test_sin_demanda_no_hay_pdf(api, admin, pedido):
    estudio, _ = pedido()
    r = api.get(f"/api/coberturas/{estudio.id}/demanda.pdf", admin)
    assert r.status_code == 404
    assert codigo_error(r) == "DEMANDA_NO_CARGADA"


def test_si_una_solicitud_falla_sigue_con_las_demas(api, db, monkeypatch, admin, crear_estudio, pedido):
    respondida, _ = pedido(PAMI)
    obra_social_responde(db, respondida)
    perdida = crear_estudio(correo=OTRO_PACIENTE, dni="30999888")
    emitir(api, admin, perdida)
    assert elegir(api, api.token(correo=OTRO_PACIENTE), perdida, IOMA).status_code == 201
    id_perdida = str(db.scalars(select(Cobertura.solicitud_externa_id).where(Cobertura.estudio_id == perdida.id)).one())

    original = ObrasSocialesMock.consultar_solicitud

    def consultar(self, solicitud_id):  # el módulo 6 no encuentra una de las dos solicitudes
        if str(solicitud_id) == id_perdida:
            raise SolicitudInexistente()
        return original(self, solicitud_id)

    monkeypatch.setattr(ObrasSocialesMock, "consultar_solicitud", consultar)
    r = post(api, "/api/coberturas/consultar", admin)
    assert r.status_code == 200, r.get_json()
    assert r.get_json() == {"consultadas": 1, "respondidas": 1, "errores": 1}
    assert estado(db, respondida) == EstadoEstudio.pagado
    assert estado(db, perdida) == EstadoEstudio.esperando_autorizacion