"""JSON de las tareas programadas y sus ejecuciones."""


def corrida_view(corrida) -> dict | None:
    if corrida is None:
        return None
    return {
        "id": str(corrida.id),
        "tarea": corrida.job,
        "disparado_por": corrida.disparado_por,
        "fecha_simulada": corrida.fecha_simulada.isoformat() if corrida.fecha_simulada else None,
        "iniciado_at": corrida.iniciado_at.isoformat(),
        "terminado_at": corrida.terminado_at.isoformat() if corrida.terminado_at else None,
        "ok": corrida.ok,
        "resumen": corrida.resumen,
        "error": corrida.error,
    }


def tareas_view(tareas, ultimas: dict, historial) -> dict:
    """tareas: las de registro.TAREAS. ultimas: {nombre: última ejecución}. historial: las últimas ejecuciones."""
    return {
        "tareas": [
            {
                "nombre": t.nombre,
                "titulo": t.titulo,
                "descripcion": t.descripcion,
                "cuando": t.cuando,
                "ultima": corrida_view(ultimas.get(t.nombre)),
            }
            for t in tareas
        ],
        "historial": [corrida_view(c) for c in historial],
    }