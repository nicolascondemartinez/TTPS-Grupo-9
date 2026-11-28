"""JSON de análisis y resultados que va a recibir el front."""


def pendientes_de_resultado_view(estudios) -> dict:
    return {
        "estudios": [
            {
                "estudio_id": str(estudio.id),
                "paciente": f"{estudio.paciente.usuario.apellido}, {estudio.paciente.usuario.nombre}",
                "dni": estudio.paciente.dni,
                "creado_at": estudio.created_at.isoformat(),
            }
            for estudio in estudios
        ]
    }


def resultado_cargado_view(estudio) -> dict:
    return {"estudio_id": str(estudio.id), "estado": estudio.estado.value}
