"""Tests de armado automático de lotes (10 muestras / Pompe urgente), CSV/PDF del Ministerio y retiro con FedEx."""
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, text

from src.core.enums import EstadoEstudio, EstadoLote, RolUsuario, TipoSospecha
from src.core.logistica.lotes import intentar_armar_lotes
from src.core.models import (
    Estudio,
    EstudioHistorialEstado,
    Feriado,
    Lote,
    Medico,
    Paciente,
    Patologia,
)
from src.core.turnos.calendario import ZONA_ARGENTINA, proximo_dia_habil

ADMIN = "admin.lotes@exoma.test"
DIA_HABIL = proximo_dia_habil(datetime.now(ZONA_ARGENTINA).date(), set())


def a_las(dia: date, hora: int, minuto: int = 0) -> str:
    return datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=ZONA_ARGENTINA).isoformat()


def post(api, ruta, token, cuerpo=None):
    return api.client.post(ruta, json=cuerpo, headers={"Authorization": f"Bearer {token}"})


def codigo_error(respuesta) -> str:
    return respuesta.get_json()["error"]["codigo"]


@pytest.fixture(autouse=True)
def entorno_aislado(app, db, monkeypatch):
    monkeypatch.setenv("MINISTERIO_SALUD_MODE", "mock")
    monkeypatch.setenv("FEDEX_MODE", "mock")
    db.execute(text("TRUNCATE lote, estudio, patologia, feriado, archivo CASCADE"))
    db.commit()


@pytest.fixture
def admin_token(api, crear_usuario):
    crear_usuario(rol=RolUsuario.administrativo, correo=ADMIN)
    return api.token(correo=ADMIN)


@pytest.fixture
def crear_muestra_en_central(db, crear_usuario):
    """Crea un estudio en estado `esperando_armado_lote` listo para ser agrupado en un lote."""
    medico = crear_usuario(rol=RolUsuario.medico, correo="medico.lotes@exoma.test")
    db.add(Medico(usuario_id=medico.id, matricula="MP-LOTES-1"))
    patologia = Patologia(nombre="Pompe")
    db.add(patologia)
    db.commit()
    contador = {"n": 0}

    def _crear(*, es_pompe_urgente: bool = False) -> Estudio:
        contador["n"] += 1
        n = contador["n"]
        usuario = crear_usuario(rol=RolUsuario.paciente, correo=f"pac{n}@exoma.test")
        db.add(
            Paciente(
                usuario_id=usuario.id,
                dni=f"300000{n:02d}",
                fecha_nacimiento=date(2026, 9, 1) if es_pompe_urgente else date(1990, 5, 10),
                medico_alta_id=medico.id,
                diagnostico_presuntivo=[patologia],
                tipo_sospecha=TipoSospecha.clinica,
                historia_clinica="Resumen de prueba",
            )
        )
        db.flush()
        estudio = Estudio(
            paciente_id=usuario.id,
            medico_id=medico.id,
            estado=EstadoEstudio.esperando_armado_lote,
            es_pompe_urgente=es_pompe_urgente,
        )
        db.add(estudio)
        db.commit()
        return estudio

    return _crear


# ---------- 1. Armado automático: 9 vs 10 muestras ----------

def test_nueve_muestras_no_arman_lote_y_la_decima_arma_y_sella(api, db, admin_token, crear_muestra_en_central):
    for _ in range(9):
        crear_muestra_en_central()

    assert intentar_armar_lotes(db, hacer_commit=True) == []
    listado = api.get("/api/lotes", admin_token).get_json()
    assert listado["muestras_esperando"] == 9
    assert listado["lotes"] == []

    # Llega la décima muestra -> arma y sella automáticamente
    crear_muestra_en_central()
    lotes = intentar_armar_lotes(db, hacer_commit=True)
    assert len(lotes) == 1
    lote = lotes[0]
    assert lote.es_urgente is False
    assert lote.estado == EstadoLote.esperando_retiro
    assert lote.sellado_at is not None
    assert lote.csv_url is not None
    assert lote.autorizacion_pdf_url is not None

    listado = api.get("/api/lotes", admin_token).get_json()
    assert listado["muestras_esperando"] == 0
    assert len(listado["lotes"]) == 1
    assert listado["lotes"][0]["cantidad_muestras"] == 10


# ---------- 2. Lote urgente de Pompe (< 4 meses) ----------

def test_pompe_urgente_arma_lote_incompleto_de_inmediato(api, db, admin_token, crear_muestra_en_central):
    crear_muestra_en_central(es_pompe_urgente=False)
    crear_muestra_en_central(es_pompe_urgente=True)

    lotes = intentar_armar_lotes(db, hacer_commit=True)
    assert len(lotes) == 1
    assert lotes[0].es_urgente is True
    assert lotes[0].estado == EstadoLote.esperando_retiro

    listado = api.get("/api/lotes", admin_token).get_json()
    assert listado["lotes"][0]["es_urgente"] is True
    assert listado["lotes"][0]["cantidad_muestras"] == 2


# ---------- 3. Descarga de CSV y PDF del Ministerio ----------

def test_descarga_csv_y_pdf_del_ministerio(api, db, admin_token, crear_muestra_en_central):
    crear_muestra_en_central(es_pompe_urgente=True)
    [lote] = intentar_armar_lotes(db, hacer_commit=True)

    r_csv = api.get(f"/api/lotes/{lote.id}/csv", admin_token)
    assert r_csv.status_code == 200
    assert "text/csv" in r_csv.mimetype
    texto_csv = r_csv.data.decode("utf-8")
    assert "estudio_id,dni,apellido,nombre,fecha_nacimiento,es_pompe_urgente" in texto_csv
    assert "30000001" in texto_csv

    r_pdf = api.get(f"/api/lotes/{lote.id}/autorizacion.pdf", admin_token)
    assert r_pdf.status_code == 200
    assert r_pdf.mimetype == "application/pdf"
    assert r_pdf.data.startswith(b"%PDF")


# ---------- 4. Validaciones de días y horarios de FedEx ----------

def test_programar_retiro_fedex_valida_fecha_dia_feriado_y_horario(api, db, admin_token, crear_muestra_en_central):
    crear_muestra_en_central(es_pompe_urgente=True)
    [lote] = intentar_armar_lotes(db, hacer_commit=True)
    ruta = f"/api/lotes/{lote.id}/programar-retiro"

    # Fecha pasada
    ayer = datetime.now(ZONA_ARGENTINA).date() - timedelta(days=1)
    r = post(api, ruta, admin_token, {"fecha_hora": a_las(ayer, 12)})
    assert r.status_code == 409
    assert codigo_error(r) == "FECHA_PASADA"

    # Fin de semana (próximo sábado futuro)
    sabado = DIA_HABIL + timedelta(days=(5 - DIA_HABIL.weekday()) % 7)
    r = post(api, ruta, admin_token, {"fecha_hora": a_las(sabado, 12)})
    assert r.status_code == 409
    assert codigo_error(r) == "DIA_NO_HABIL"

    # Feriado cargado en la base
    dia_feriado = proximo_dia_habil(DIA_HABIL, set())
    db.add(Feriado(fecha=dia_feriado, descripcion="Feriado de prueba"))
    db.commit()
    r = post(api, ruta, admin_token, {"fecha_hora": a_las(dia_feriado, 12)})
    assert r.status_code == 409
    assert codigo_error(r) == "DIA_NO_HABIL"

    # Día hábil pero fuera del horario 09:00-18:00
    r = post(api, ruta, admin_token, {"fecha_hora": a_las(DIA_HABIL, 20)})
    assert r.status_code == 409
    assert codigo_error(r) == "HORARIO_INVALIDO"

    # Día hábil futuro en horario válido -> éxito
    r = post(api, ruta, admin_token, {"fecha_hora": a_las(DIA_HABIL, 15)})
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["retiro_programado_at"] is not None
    assert body["fedex_url_seguimiento"].startswith("mock://fedex/retiros/")
    assert body["estado_fedex"] == "PROGRAMADO"

    # No permite reprogramar un lote que ya tiene retiro programado
    r_dup = post(api, ruta, admin_token, {"fecha_hora": a_las(DIA_HABIL, 16)})
    assert r_dup.status_code == 409
    assert codigo_error(r_dup) == "RETIRO_YA_PROGRAMADO"


# ---------- 5. Sincronización con FedEx y paso a en_viaje_a_corea ----------

def test_sincronizar_fedex_programado_y_luego_retirado(api, db, admin_token, crear_muestra_en_central):
    estudio = crear_muestra_en_central(es_pompe_urgente=True)
    [lote] = intentar_armar_lotes(db, hacer_commit=True)

    r_prog = post(api, f"/api/lotes/{lote.id}/programar-retiro", admin_token, {"fecha_hora": a_las(DIA_HABIL, 15)})
    assert r_prog.status_code == 200

    # Antes de la fecha programada: sigue PROGRAMADO
    r_antes = post(api, f"/api/lotes/{lote.id}/sincronizar-fedex", admin_token, {"forzar_mock": False})
    assert r_antes.status_code == 200
    assert r_antes.get_json()["estado"] == "esperando_retiro"
    assert r_antes.get_json()["estado_fedex"] == "PROGRAMADO"

    # Simulando retiro (forzar_mock=True): lote y estudios pasan a en_viaje_a_corea + historial
    r_ret = post(api, f"/api/lotes/{lote.id}/sincronizar-fedex", admin_token, {"forzar_mock": True})
    assert r_ret.status_code == 200
    assert r_ret.get_json()["estado"] == "en_viaje_a_corea"
    assert r_ret.get_json()["estado_fedex"] == "RETIRADO"

    db.expire_all()
    estudio_actualizado = db.get(Estudio, estudio.id)
    assert estudio_actualizado.estado == EstadoEstudio.en_viaje_a_corea

    historial = db.scalars(
        select(EstudioHistorialEstado).where(EstudioHistorialEstado.estudio_id == estudio.id)
    ).all()
    assert any(h.estado_nuevo == EstadoEstudio.en_viaje_a_corea for h in historial)