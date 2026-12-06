"""JSON de obras sociales. Los porcentajes van como texto, igual que los montos en pago_view."""


def obras_sociales_view(obras) -> dict:
    return {
        "obras_sociales": [
            {"id": o.id, "nombre": o.nombre, "sigla": o.sigla, "porcentaje_cobertura": str(o.porcentaje_cobertura)}
            for o in obras
        ]
    }


def estado_view(estudio_id, estado: str) -> dict:
    return {"estudio_id": str(estudio_id), "estado_estudio": estado}