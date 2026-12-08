"""JSON de obras sociales. Los porcentajes van como texto, igual que los montos en pago_view."""
from src.web.views.pago_view import cobertura_view  # mismo cálculo del estado que ve el paciente


def obras_sociales_view(obras) -> dict:
    return {
        "obras_sociales": [
            {"id": o.id, "nombre": o.nombre, "sigla": o.sigla, "porcentaje_cobertura": str(o.porcentaje_cobertura)}
            for o in obras
        ]
    }


def estado_view(estudio_id, estado: str) -> dict:
    return {"estudio_id": str(estudio_id), "estado_estudio": estado}


def coberturas_view(filas) -> dict:
    """Para el administrativo. filas: [(estudio, cobertura, tiene_demanda)]."""
    return {
        "coberturas": [
            {
                "estudio_id": str(estudio.id),
                "paciente": f"{estudio.paciente.usuario.apellido}, {estudio.paciente.usuario.nombre}",
                "dni": estudio.paciente.dni,
                "estado_estudio": estudio.estado.value,
                "solicitada_at": cobertura.created_at.isoformat(),
                "tiene_demanda": tiene_demanda,
                **cobertura_view(cobertura, estudio),
            }
            for estudio, cobertura, tiene_demanda in filas
        ]
    }