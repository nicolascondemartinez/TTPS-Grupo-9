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


def _analisis_view(analisis) -> dict:
    """Lo necesario para elegir un análisis. A propósito no lleva nombre ni DNI del paciente (dato sensible)."""
    return {
        "analisis_id": str(analisis.id),
        "estudio_id": str(analisis.estudio_id),
        "numero": analisis.numero,
        "es_reanalisis": analisis.numero > 1,
        "es_pompe_urgente": analisis.estudio.es_pompe_urgente,
        "patologias": [ap.patologia.nombre for ap in analisis.patologias],
        "cantidad_genes": len(analisis.genes),
    }


def disponibles_view(filas) -> dict:
    """filas: [(analisis, disponible_desde)]."""
    return {"analisis": [{**_analisis_view(a), "disponible_desde": desde.isoformat()} for a, desde in filas]}


def mios_view(analisis_tomados) -> dict:
    return {"analisis": [{**_analisis_view(a), "tomado_at": a.tomado_at.isoformat()} for a in analisis_tomados]}


def tomado_view(analisis) -> dict:
    return {
        "analisis_id": str(analisis.id),
        "estudio_id": str(analisis.estudio_id),
        "estado": analisis.estudio.estado.value,
        "tomado_at": analisis.tomado_at.isoformat(),
    }
