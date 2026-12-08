"""Tareas programadas: el administrativo las ve y las ejecuta; un cron externo las dispara con el token.
Cada ejecución queda registrada, también si falla."""
from sqlalchemy import select

from src.core.enums import EstadoEstudio
from src.core.jobs import registro
from src.core.models import JobRun
from tests.pagos.test_cobertura import PAMI, estado, obra_social_responde, pedido, sin_solicitudes  # noqa: F401
from tests.pagos.test_presupuesto_pago import (PACIENTE, admin, codigo_error, crear_estudio, post,  # noqa: F401
                                               sin_cupones, tablas_vacias)

TOKEN = "token-de-prueba"


def ejecutar(api, token, nombre, cuerpo=None):
    return api.client.post(f"/api/jobs/{nombre}/ejecutar", json=cuerpo, headers={"Authorization": f"Bearer {token}"})


def desde_cron(api, nombre, token=TOKEN):
    return api.client.post(f"/api/internal/jobs/{nombre}/run", headers={"X-Internal-Token": token})


def test_el_administrativo_ve_las_tareas(api, admin):
    r = api.get("/api/jobs", admin)
    assert r.status_code == 200
    tareas = r.get_json()["tareas"]
    assert [t["nombre"] for t in tareas] == list(registro.TAREAS)
    assert all(t["ultima"] is None and t["cuando"] for t in tareas)


def test_ejecutar_ahora_queda_registrado(api, db, admin):
    r = ejecutar(api, admin, "recordatorios_turno")
    assert r.status_code == 200, r.get_json()
    assert (r.get_json()["ok"], r.get_json()["disparado_por"]) == (True, "usuario")

    corrida = db.scalars(select(JobRun)).one()
    assert (corrida.job, corrida.ok) == ("recordatorios_turno", True)
    assert corrida.usuario_id is not None and corrida.terminado_at is not None
    ultima = next(t for t in api.get("/api/jobs", admin).get_json()["tareas"] if t["nombre"] == "recordatorios_turno")
    assert ultima["ultima"]["ok"] is True


def test_la_orden_del_dia_no_corre_un_sabado(api, admin):
    r = ejecutar(api, admin, "orden_del_dia", {"fecha": "2026-12-12"})
    assert r.get_json()["ok"] is True
    assert r.get_json()["resumen"] == {"fecha": "2026-12-12", "omitida": "no es día hábil"}
    assert r.get_json()["fecha_simulada"] == "2026-12-12"


def test_sincroniza_las_obras_sociales_sin_usuario(api, db, admin, pedido):
    estudio, _ = pedido(PAMI)
    obra_social_responde(db, estudio)
    r = ejecutar(api, admin, "sincronizar_obras_sociales")
    assert r.get_json()["resumen"] == {"consultadas": 1, "respondidas": 1, "errores": 0}
    assert estado(db, estudio) == EstadoEstudio.pagado


def test_una_tarea_que_falla_queda_registrada(api, db, monkeypatch, admin):
    def explota(session, mail, hoy):
        raise RuntimeError("se cayó la base")

    tarea = registro.TAREAS["recordatorios_turno"]
    monkeypatch.setitem(registro.TAREAS, "recordatorios_turno",
                        registro.Tarea(tarea.nombre, tarea.titulo, tarea.descripcion, tarea.cuando, explota))
    monkeypatch.setenv("INTERNAL_JOBS_TOKEN", TOKEN)

    r = ejecutar(api, admin, "recordatorios_turno")
    assert r.status_code == 200
    assert (r.get_json()["ok"], r.get_json()["error"]) == (False, "RuntimeError: se cayó la base")
    assert desde_cron(api, "recordatorios_turno").status_code == 500  # el cron lo marca como error
    assert [c.ok for c in db.scalars(select(JobRun))] == [False, False]


def test_tarea_inexistente_da_404(api, admin):
    r = ejecutar(api, admin, "lavar_los_platos")
    assert r.status_code == 404
    assert codigo_error(r) == "TAREA_INEXISTENTE"


def test_fecha_mal_escrita_da_400(api, admin):
    assert ejecutar(api, admin, "orden_del_dia", {"fecha": "12/12/2026"}).status_code == 400


def test_el_paciente_no_ejecuta_tareas(api, crear_estudio):
    crear_estudio()
    token = api.token(correo=PACIENTE)
    assert ejecutar(api, token, "recordatorios_turno").status_code == 403
    assert api.get("/api/jobs", token).status_code == 403


def test_el_cron_necesita_el_token(api, db, monkeypatch):
    monkeypatch.setenv("INTERNAL_JOBS_TOKEN", TOKEN)
    assert desde_cron(api, "recordatorios_turno", token="otro").status_code == 401
    r = desde_cron(api, "recordatorios_turno")
    assert r.status_code == 200, r.get_json()
    assert db.scalars(select(JobRun.disparado_por)).one() == "cron"