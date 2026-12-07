"""Turnos desde el administrativo: los turnos del día y la inasistencia que avisa el centro."""
from datetime import date, datetime, timedelta

from sqlalchemy import select

from src.core.enums import EstadoEstudio, EstadoTurno, TipoAviso
from src.core.models import Aviso, Estudio, EstudioHistorialEstado, Turno
from src.core.turnos.calendario import ZONA_ARGENTINA
from tests.turnos.test_turnos import (DIA, PACIENTE, a_las, admin, centro,  # noqa: F401
                                      codigo_error, crear_estudio, post, reservar, subir_consentimiento,
                                      tablas_vacias)

AYER = datetime.now(ZONA_ARGENTINA).date() - timedelta(days=1)


def turno_vencido(db, centro, estudio, inasistencias=0):
    """Un turno reservado para ayer a las 10, que el paciente no usó."""
    estudio = db.get(Estudio, estudio.id)
    estudio.estado = EstadoEstudio.turno_sacado
    estudio.inasistencias = inasistencias
    turno = Turno(estudio_id=estudio.id, centro_id=centro.id,
                  fecha_hora=datetime(AYER.year, AYER.month, AYER.day, 10, tzinfo=ZONA_ARGENTINA))
    db.add(turno)
    db.commit()
    return turno


def turnos_de(api, token, dia: date):
    r = api.get(f"/api/turnos?fecha={dia}", token)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["turnos"]


# ---------- Turnos del día ----------

def test_el_administrativo_ve_los_turnos_del_dia(api, admin, centro, crear_estudio):
    estudio = crear_estudio()
    reservar(api, api.token(correo=PACIENTE), estudio, centro, a_las(DIA, 9, 30))

    [t] = turnos_de(api, admin, DIA)
    assert t["estudio_id"] == str(estudio.id)
    assert t["fecha_hora"] == a_las(DIA, 9, 30)
    assert (t["centro"], t["provincia"], t["dni"]) == ("Centro La Plata", "Buenos Aires", "30111222")
    assert (t["estado"], t["inasistencias"], t["inasistencias_maximas"]) == ("reservado", 0, 5)
    assert t["consentimiento_cargado"] is False
    assert turnos_de(api, admin, DIA + timedelta(days=1)) == []


def test_muestra_si_cargo_el_consentimiento(api, admin, centro, crear_estudio):
    estudio = crear_estudio()
    token = api.token(correo=PACIENTE)
    reservar(api, token, estudio, centro, a_las(DIA, 10))
    subir_consentimiento(api, token, estudio)
    assert turnos_de(api, admin, DIA)[0]["consentimiento_cargado"] is True


def test_el_paciente_no_ve_los_turnos_de_todos(api, crear_estudio):
    crear_estudio()
    assert api.get("/api/turnos", api.token(correo=PACIENTE)).status_code == 403


def test_fecha_mal_escrita_da_400(api, admin):
    assert api.get("/api/turnos?fecha=07-12-2026", admin).status_code == 400


# ---------- Inasistencia ----------

def test_la_inasistencia_vuelve_a_pagado_y_suma_una(api, db, admin, centro, crear_estudio):
    estudio = crear_estudio()
    turno = turno_vencido(db, centro, estudio)

    r = post(api, f"/api/turnos/{turno.id}/inasistencia", admin)
    assert r.status_code == 200, r.get_json()
    assert (r.get_json()["estado"], r.get_json()["inasistencias"]) == ("ausente", 1)

    db.expire_all()
    assert db.get(Turno, turno.id).estado == EstadoTurno.ausente
    assert db.get(Estudio, estudio.id).estado == EstadoEstudio.pagado
    historial = db.scalars(select(EstudioHistorialEstado).where(EstudioHistorialEstado.estudio_id == estudio.id)
                           .order_by(EstudioHistorialEstado.created_at.desc())).first()
    assert historial.estado_nuevo == EstadoEstudio.pagado
    assert historial.usuario_id is not None  # quedó el administrativo que la registró
    aviso = db.scalars(select(Aviso).where(Aviso.estudio_id == estudio.id)).one()
    assert aviso.tipo == TipoAviso.puede_sacar_turno and "1 de 5" in aviso.mensaje


def test_la_quinta_inasistencia_pierde_el_pago(api, db, admin, centro, crear_estudio):
    estudio = crear_estudio()
    turno = turno_vencido(db, centro, estudio, inasistencias=4)

    r = post(api, f"/api/turnos/{turno.id}/inasistencia", admin)
    assert r.status_code == 200, r.get_json()
    db.expire_all()
    estudio = db.get(Estudio, estudio.id)
    assert (estudio.estado, estudio.inasistencias) == (EstadoEstudio.creado, 0)
    aviso = db.scalars(select(Aviso).where(Aviso.estudio_id == estudio.id)).one()
    assert aviso.tipo == TipoAviso.pago_perdido


def test_no_se_registra_antes_del_horario(api, admin, centro, crear_estudio):
    estudio = crear_estudio()
    turno_id = reservar(api, api.token(correo=PACIENTE), estudio, centro, a_las(DIA, 10)).get_json()["id"]
    r = post(api, f"/api/turnos/{turno_id}/inasistencia", admin)
    assert r.status_code == 409
    assert codigo_error(r) == "TURNO_NO_PASO"


def test_no_se_registra_dos_veces(api, db, admin, centro, crear_estudio):
    turno = turno_vencido(db, centro, crear_estudio())
    post(api, f"/api/turnos/{turno.id}/inasistencia", admin)
    r = post(api, f"/api/turnos/{turno.id}/inasistencia", admin)
    assert r.status_code == 409
    assert codigo_error(r) == "TURNO_NO_VIGENTE"


def test_el_proceso_automatico_sigue_funcionando(api, db, monkeypatch, centro, crear_estudio):
    """El proceso de Carlo usa la misma regla que la inasistencia manual."""
    monkeypatch.setenv("INTERNAL_JOBS_TOKEN", "token-de-prueba")
    estudio = crear_estudio()
    turno_vencido(db, centro, estudio, inasistencias=2)

    r = api.client.post("/api/turnos/procesar-inasistencias", headers={"X-Internal-Token": "token-de-prueba"})
    assert r.status_code == 200, r.get_json()
    assert (r.get_json()["procesados"], r.get_json()["pagos_perdidos"]) == (1, 0)
    db.expire_all()
    estudio = db.get(Estudio, estudio.id)
    assert (estudio.estado, estudio.inasistencias) == (EstadoEstudio.pagado, 3)
    assert db.scalars(select(EstudioHistorialEstado.usuario_id)
                      .where(EstudioHistorialEstado.estudio_id == estudio.id)).one() is None  # lo hizo el sistema