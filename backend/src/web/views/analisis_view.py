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


def _genes_view(analisis) -> list[dict]:
    """Genes pedidos en el análisis y cuántas variantes lleva registradas cada uno (0 = sin variantes)."""
    registradas: dict = {}
    for v in analisis.variantes:
        registradas[v.gen_id] = registradas.get(v.gen_id, 0) + 1
    return [
        {
            "gen_id": str(ag.gen_id),
            "simbolo": ag.gen.simbolo,
            "origen": ag.origen.value,
            "variantes_registradas": registradas.get(ag.gen_id, 0),
        }
        for ag in sorted(analisis.genes, key=lambda ag: ag.gen.simbolo)
    ]


def mios_view(analisis_tomados) -> dict:
    return {"analisis": [{**_analisis_view(a), "tomado_at": a.tomado_at.isoformat(), "genes": _genes_view(a)}
                         for a in analisis_tomados]}


def tomado_view(analisis) -> dict:
    return {
        "analisis_id": str(analisis.id),
        "estudio_id": str(analisis.estudio_id),
        "estado": analisis.estudio.estado.value,
        "tomado_at": analisis.tomado_at.isoformat(),
    }


def variantes_del_gen_view(variantes, registradas) -> dict:
    """variantes: las del módulo 5; registradas: códigos ya guardados en este análisis."""
    return {
        "variantes": [
            {
                "codigo": str(v.codigo),
                "nombre": v.nombre,
                "clasificacion": v.clasificacion.value,
                "registrada": str(v.codigo) in registradas,
            }
            for v in variantes
        ]
    }


def confirmado_view(analisis) -> dict:
    return {
        "analisis_id": str(analisis.id),
        "estudio_id": str(analisis.estudio_id),
        "resultado": analisis.resultado.value,
        "estado": analisis.estudio.estado.value,
    }


def historial_view(filas) -> dict:
    """filas: [(estudio, [analisis con informe])]. No lleva el resultado (positivo o negativo): eso va
    solo dentro del PDF, igual que en el mail y el aviso."""
    return {
        "estudios": [
            {
                "estudio_id": str(estudio.id),
                "paciente": f"{estudio.paciente.usuario.apellido}, {estudio.paciente.usuario.nombre}",
                "dni": estudio.paciente.dni,
                "estado": estudio.estado.value,
                "creado_at": estudio.created_at.isoformat(),
                "informes": [
                    {
                        "analisis_id": str(a.id),
                        "numero": a.numero,
                        "es_reanalisis": a.numero > 1,
                        "generado_at": a.informe_generado_at.isoformat() if a.informe_generado_at else None,
                    }
                    for a in informes
                ],
            }
            for estudio, informes in filas
        ]
    }
