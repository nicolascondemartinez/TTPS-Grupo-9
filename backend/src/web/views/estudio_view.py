"""JSON del alta de estudio: la vista previa de genes y el estudio creado."""


def _monto(monto) -> str | None:
    return str(monto) if monto is not None else None  # mismo formato que el presupuesto ("590.00")


def genes_view(pedidos, pompe_urgente: str | None = None) -> dict:
    vista = {
        "patologias": [{"id": str(p.id), "nombre": p.nombre, "genes": lista} for p, lista in pedidos.por_patologia.items()],
        "hallazgos_secundarios": pedidos.hallazgos_secundarios,
        "genes_manuales": pedidos.manuales,
        "genes": [{"simbolo": s, "origen": o.value} for s, o in pedidos.genes.items()],
        "cantidad_genes": len(pedidos.genes),
        "monto_estimado": _monto(pedidos.monto_estimado),  # USD, como el presupuesto
    }
    if pompe_urgente is not None:
        vista["pompe_urgente"] = pompe_urgente  # automatico | opcional | no
    return vista


def estudio_creado_view(estudio) -> dict:
    [analisis] = [a for a in estudio.analisis if a.numero == 1]
    return {
        "id": str(estudio.id),
        "paciente_id": str(estudio.paciente_id),
        "estado": estudio.estado.value,
        "es_pompe_urgente": estudio.es_pompe_urgente,
        "incluye_hallazgos_secundarios": analisis.incluye_hallazgos_secundarios,
        "patologias": sorted(ap.patologia.nombre for ap in analisis.patologias),
        "genes": sorted(({"simbolo": ag.gen.simbolo, "origen": ag.origen.value} for ag in analisis.genes),
                        key=lambda g: g["simbolo"]),
        "cantidad_genes": len(analisis.genes),
        "fecha_alta": estudio.created_at.isoformat() if estudio.created_at else None,
    }
