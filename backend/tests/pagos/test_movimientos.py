"""Registro financiero: el administrativo ve los movimientos, los filtra, los exporta a CSV y ve los
totales para el tablero (caja por día, cobrado por obra social y deuda de los pacientes)."""
from datetime import datetime, timedelta

from src.core.turnos.calendario import ZONA_ARGENTINA
from tests.pagos.test_cobertura import IOMA, consultar, obra_social_responde, pedido, sin_solicitudes  # noqa: F401
from tests.pagos.test_presupuesto_pago import (OTRO_PACIENTE, PACIENTE, admin, crear_estudio, emitir,  # noqa: F401
                                               pagar, sin_cupones, tablas_vacias)

HOY = datetime.now(ZONA_ARGENTINA).date()


def movimientos(api, token, filtros=""):
    r = api.get(f"/api/movimientos{filtros}", token)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["movimientos"]


def resumen(api, token, filtros=""):
    r = api.get(f"/api/movimientos/resumen{filtros}", token)
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def un_pago_particular(api, admin, crear_estudio):
    """USD 590 (8 genes) que paga el paciente OTRO_PACIENTE."""
    estudio = crear_estudio(correo=OTRO_PACIENTE, dni="30999888", genes=8)
    emitir(api, admin, estudio)
    assert pagar(api, api.token(correo=OTRO_PACIENTE), estudio).status_code == 201
    return estudio


def una_cobertura_parcial(api, db, pedido):
    """IOMA cubre el 70 % de USD 590: entran 413 de la obra social y el paciente debe 177."""
    estudio, token = pedido(IOMA)
    obra_social_responde(db, estudio)
    consultar(api, token, estudio)
    return estudio


def test_lista_los_movimientos_con_su_detalle(api, db, admin, crear_estudio, pedido):
    particular = un_pago_particular(api, admin, crear_estudio)
    cubierto = una_cobertura_parcial(api, db, pedido)

    lista = movimientos(api, admin)
    assert len(lista) == 2
    de_os = next(m for m in lista if m["estudio_id"] == str(cubierto.id))
    assert (de_os["origen"], de_os["concepto"], de_os["obra_social"], de_os["monto"]) == (
        "obra_social", "cobertura_obra_social", "IOMA", "413.00")
    del_paciente = next(m for m in lista if m["estudio_id"] == str(particular.id))
    assert (del_paciente["origen"], del_paciente["monto"], del_paciente["dni"]) == ("paciente", "590.00", "30999888")
    assert del_paciente["concepto_texto"] == "Pago del estudio"


def test_filtra_por_origen_y_por_fecha(api, db, admin, crear_estudio, pedido):
    un_pago_particular(api, admin, crear_estudio)
    una_cobertura_parcial(api, db, pedido)

    assert [m["origen"] for m in movimientos(api, admin, "?origen=obra_social")] == ["obra_social"]
    assert len(movimientos(api, admin, f"?desde={HOY}&hasta={HOY}")) == 2
    assert movimientos(api, admin, f"?desde={HOY + timedelta(days=1)}") == []


def test_filtros_invalidos_dan_400(api, admin):
    assert api.get("/api/movimientos?origen=banco", admin).status_code == 400
    assert api.get("/api/movimientos?desde=2026-12-10&hasta=2026-12-01", admin).status_code == 400
    assert api.get("/api/movimientos?desde=10/12/2026", admin).status_code == 400


def test_exporta_a_csv(api, admin, crear_estudio):
    un_pago_particular(api, admin, crear_estudio)
    r = api.get("/api/movimientos.csv", admin)
    assert r.status_code == 200
    assert r.mimetype == "text/csv"
    lineas = r.data.decode("utf-8-sig").strip().splitlines()
    assert lineas[0].startswith("Fecha;Paciente;DNI")
    assert len(lineas) == 2
    assert ";30999888;" in lineas[1] and lineas[1].endswith(";590.00;USD")


def test_resumen_para_el_tablero(api, db, admin, crear_estudio, pedido):
    un_pago_particular(api, admin, crear_estudio)
    cubierto = una_cobertura_parcial(api, db, pedido)

    r = resumen(api, admin)
    assert (r["total"], r["de_pacientes"], r["de_obras_sociales"]) == ("1003.00", "590.00", "413.00")
    assert r["caja_por_dia"] == [{"fecha": HOY.isoformat(), "total": "1003.00"}]
    assert r["por_obra_social"] == [{"obra_social": "IOMA", "total": "413.00", "cantidad": 1}]
    # el paciente de la cobertura parcial todavía debe la diferencia
    assert r["deuda_por_paciente"] == [
        {"estudio_id": str(cubierto.id), "paciente": "Apellido, Nombre", "dni": "30111222", "monto": "177.00",
         "cuotas": None}]


def test_solo_el_administrativo_ve_los_movimientos(api, crear_estudio):
    crear_estudio()
    token = api.token(correo=PACIENTE)
    assert api.get("/api/movimientos", token).status_code == 403
    assert api.get("/api/movimientos.csv", token).status_code == 403