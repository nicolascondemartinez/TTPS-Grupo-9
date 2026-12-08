"""JSON de centros y turnos. Los horarios van en hora argentina (ej. "2026-11-24T09:15:00-03:00")."""
from src.core.turnos.calendario import ZONA_ARGENTINA
from src.core.turnos.service import MAXIMO_INASISTENCIAS


def _hora_local(momento) -> str:
    return momento.astimezone(ZONA_ARGENTINA).isoformat()


def centro_view(centro, provincia: str | None = None) -> dict:
    return {
        "id": str(centro.id),
        "nombre": centro.nombre,
        "direccion": centro.direccion,
        "provincia": provincia,
        "latitud": str(centro.latitud),
        "longitud": str(centro.longitud),
    }


def centros_view(centros) -> dict:
    """centros: [(centro, nombre de la provincia)]."""
    return {"centros": [centro_view(c, p) for c, p in centros]}


def turnos_libres_view(centro_id: str, dias) -> dict:
    """dias: [(fecha, [horarios libres])]."""
    return {
        "centro_id": centro_id,
        "dias": [{"fecha": d.isoformat(), "franjas": [_hora_local(f) for f in franjas]} for d, franjas in dias],
    }


def turno_view(turno, centro, estudio) -> dict:
    return {
        "id": str(turno.id),
        "estudio_id": str(estudio.id),
        "estado": turno.estado.value,
        "fecha_hora": _hora_local(turno.fecha_hora),
        "centro": centro_view(centro),
        "estado_estudio": estudio.estado.value,
        "inasistencias": estudio.inasistencias,
        "inasistencias_maximas": MAXIMO_INASISTENCIAS,
    }

def inasistencias_procesadas_view(resumen: dict) -> dict:
    return {
        "fecha_corte": resumen["fecha_corte"],
        "procesados": resumen["procesados"],
        "pagos_perdidos": resumen["pagos_perdidos"],
    }


def consentimiento_view(consentimiento) -> dict:
    """Estado del consentimiento firmado del estudio (None = todavía no se cargó)."""
    return {
        "cargado": consentimiento is not None,
        "subido_at": consentimiento.subido_at.isoformat() if consentimiento else None,
    }



def turnos_del_dia_view(dia, filas) -> dict:
    """Para el administrativo. filas: [(turno, centro, provincia, estudio, tiene_consentimiento)]."""
    return {
        "fecha": dia.isoformat(),
        "turnos": [
            {
                "id": str(turno.id),
                "estudio_id": str(estudio.id),
                "fecha_hora": _hora_local(turno.fecha_hora),
                "estado": turno.estado.value,
                "centro": centro.nombre,
                "provincia": provincia,
                "paciente": f"{estudio.paciente.usuario.apellido}, {estudio.paciente.usuario.nombre}",
                "dni": estudio.paciente.dni,
                "estado_estudio": estudio.estado.value,
                "inasistencias": estudio.inasistencias,
                "inasistencias_maximas": MAXIMO_INASISTENCIAS,
                "consentimiento_cargado": tiene_consentimiento,
            }
            for turno, centro, provincia, estudio, tiene_consentimiento in filas
        ],
    }