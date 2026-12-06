"""JSON del alta de estudio y del re-análisis: la vista previa de genes y lo creado."""


def _monto(monto) -> str | None:
    return str(monto) if monto is not None else None  # mismo formato que el presupuesto ("590.00")


def genes_view(pedidos, pompe_urgente: str | None = None, con_monto: bool = True) -> dict:
    vista = {
        "patologias": [{"id": str(p.id), "nombre": p.nombre, "genes": lista} for p, lista in pedidos.por_patologia.items()],
        "hallazgos_secundarios": pedidos.hallazgos_secundarios,
        "genes_manuales": pedidos.manuales,
        "genes": [{"simbolo": s, "origen": o.value} for s, o in pedidos.genes.items()],
        "cantidad_genes": len(pedidos.genes),
    }
    if con_monto:
        vista["monto_estimado"] = _monto(pedidos.monto_estimado)  # USD, como el presupuesto
    if pompe_urgente is not None:
        vista["pompe_urgente"] = pompe_urgente  # automatico | opcional | no
    return vista


def _genes_del_analisis(analisis) -> list[dict]:
    return sorted(({"simbolo": ag.gen.simbolo, "origen": ag.origen.value} for ag in analisis.genes),
                  key=lambda g: g["simbolo"])


def estudio_creado_view(estudio) -> dict:
    [analisis] = [a for a in estudio.analisis if a.numero == 1]
    return {
        "id": str(estudio.id),
        "paciente_id": str(estudio.paciente_id),
        "estado": estudio.estado.value,
        "es_pompe_urgente": estudio.es_pompe_urgente,
        "incluye_hallazgos_secundarios": analisis.incluye_hallazgos_secundarios,
        "patologias": sorted(ap.patologia.nombre for ap in analisis.patologias),
        "genes": _genes_del_analisis(analisis),
        "cantidad_genes": len(analisis.genes),
        "fecha_alta": estudio.created_at.isoformat() if estudio.created_at else None,
    }


def _fecha(valor) -> str | None:
    return valor.isoformat() if valor else None


def analisis_view(analisis) -> dict:
    return {
        "id": str(analisis.id),
        "numero": analisis.numero,
        "incluye_hallazgos_secundarios": analisis.incluye_hallazgos_secundarios,
        "patologias": sorted(ap.patologia.nombre for ap in analisis.patologias),
        "genes": _genes_del_analisis(analisis),
        "cantidad_genes": len(analisis.genes),
        "resultado": analisis.resultado.value if analisis.resultado else None,
        "solicitado_at": _fecha(analisis.solicitado_at),
        "finalizado_at": _fecha(analisis.finalizado_at),
    }


def reanalisis_contexto_view(estudio, paciente, patologias_analizadas, genes_analizados, hallazgos_ya_pedidos) -> dict:
    """El estudio sobre el que se pide el re-análisis: qué se analizó y si todavía se puede pedir."""
    return {
        "id": str(estudio.id),
        "estado": estudio.estado.value,
        "puede_pedir_reanalisis": estudio.estado.value == "finalizado",
        "paciente": {
            "id": str(paciente.usuario_id),
            "nombre": paciente.usuario.nombre,
            "apellido": paciente.usuario.apellido,
            "dni": paciente.dni,
            "fecha_nacimiento": paciente.fecha_nacimiento.isoformat(),
        },
        "analisis": [analisis_view(a) for a in estudio.analisis],
        "patologias_analizadas": [{"id": str(p.id), "nombre": p.nombre} for p in patologias_analizadas],
        "genes_analizados": genes_analizados,
        "hallazgos_ya_pedidos": hallazgos_ya_pedidos,
    }


def reanalisis_genes_view(pedido) -> dict:
    """Vista previa del re-análisis: los genes nuevos, los que no se vuelven a pedir y la regla del Pompe urgente.
    Sin monto: por ahora el re-análisis no se cobra."""
    vista = genes_view(pedido.pedidos, pedido.pompe_urgente, con_monto=False)
    vista["ya_analizados"] = pedido.ya_analizados
    return vista


def reanalisis_creado_view(analisis) -> dict:
    estudio = analisis.estudio
    return {**analisis_view(analisis), "estudio_id": str(estudio.id), "estado": estudio.estado.value,
            "es_pompe_urgente": estudio.es_pompe_urgente}
