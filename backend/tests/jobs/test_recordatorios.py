"""Recordatorio de turno: se avisa a los pacientes con turno el próximo día hábil, una sola vez."""
from datetime import date, timedelta

from sqlalchemy import select

from src.core.enums import TipoAviso
from src.core.jobs.recordatorios import dia_a_recordar
from src.core.models import Aviso, Feriado
from tests.turnos.test_turnos import (DIA, PACIENTE, a_las, admin, centro, crear_estudio, post,  # noqa: F401
                                      reservar, tablas_vacias)

VIERNES = date(2026, 12, 11)


def ejecutar(api, token, cuerpo=None):
    r = api.client.post("/api/jobs/recordatorios_turno/ejecutar", json=cuerpo,
                        headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["ok"] is True, r.get_json()
    return r.get_json()["resumen"]


def recordatorios(db):
    return list(db.scalars(select(Aviso).where(Aviso.tipo == TipoAviso.recordatorio_turno)))


def test_recuerda_los_turnos_del_proximo_dia_habil(api, db, mail, admin, centro, crear_estudio):
    estudio = crear_estudio()
    reservar(api, api.token(correo=PACIENTE), estudio, centro, a_las(DIA, 10, 15))

    assert ejecutar(api, admin) == {"dia_recordado": DIA.isoformat(), "enviados": 1}
    [aviso] = recordatorios(db)
    assert aviso.usuario_id == estudio.paciente_id and aviso.turno_id is not None
    assert "10:15" in aviso.mensaje and "Centro La Plata" in aviso.mensaje
    assert "Inasistencias: 0 de 5" in aviso.mensaje
    assert mail.enviados[-1].destino == PACIENTE


def test_no_manda_dos_veces_el_mismo_recordatorio(api, db, admin, centro, crear_estudio):
    estudio = crear_estudio()
    reservar(api, api.token(correo=PACIENTE), estudio, centro, a_las(DIA, 10))

    ejecutar(api, admin)
    assert ejecutar(api, admin)["enviados"] == 0
    assert len(recordatorios(db)) == 1


def test_no_recuerda_turnos_de_otros_dias_ni_cancelados(api, db, admin, centro, crear_estudio):
    otro_dia = crear_estudio()
    token = api.token(correo=PACIENTE)
    reservar(api, token, otro_dia, centro, a_las(DIA + timedelta(days=7), 10))
    cancelado = crear_estudio(correo="otro.paciente@exoma.test", dni="30999888")
    otro_token = api.token(correo="otro.paciente@exoma.test")
    turno_id = reservar(api, otro_token, cancelado, centro, a_las(DIA, 11)).get_json()["id"]
    post(api, f"/api/turnos/{turno_id}/cancelar", otro_token)

    assert ejecutar(api, admin)["enviados"] == 0
    assert recordatorios(db) == []


def test_con_fecha_simulada_recuerda_el_dia_siguiente_a_esa_fecha(api, admin, centro, crear_estudio):
    estudio = crear_estudio()
    reservar(api, api.token(correo=PACIENTE), estudio, centro, a_las(DIA, 10))
    antes = DIA - timedelta(days=7)  # una semana antes: ese día se recuerdan los turnos de otro día
    assert ejecutar(api, admin, {"fecha": antes.isoformat()})["enviados"] == 0


def test_el_viernes_recuerda_los_turnos_del_lunes(db):
    assert dia_a_recordar(db, VIERNES) == date(2026, 12, 14)


def test_saltea_los_feriados(db):
    db.add(Feriado(fecha=date(2026, 12, 14), descripcion="Feriado de prueba"))
    db.commit()
    assert dia_a_recordar(db, VIERNES) == date(2026, 12, 15)