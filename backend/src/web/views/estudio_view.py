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
        "tiene_informe": analisis.informe_url is not None,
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


def _recorrido(estudio) -> list[dict]:
    """Cada estado por el que pasó el estudio, con su fecha. Arranca en Creado (el alta no deja una fila en el
    historial de estados; si alguna la dejó, no se repite)."""
    cambios = [h for h in sorted(estudio.historial, key=lambda h: h.created_at) if h.estado_anterior is not None]
    return [{"estado": "creado", "fecha": _fecha(estudio.created_at)}] + [
        {"estado": h.estado_nuevo.value, "fecha": _fecha(h.created_at)} for h in cambios]


def _patologias_del_estudio(estudio) -> list[str]:
    """Las patologías pedidas en todos sus análisis (original y re-análisis), sin repetir y en el orden en que se pidieron."""
    return list(dict.fromkeys(ap.patologia.nombre for a in estudio.analisis for ap in a.patologias))


def _paciente_resumen(paciente) -> dict:
    return {"id": str(paciente.usuario_id), "nombre": paciente.usuario.nombre,
            "apellido": paciente.usuario.apellido, "dni": paciente.dni}


def _historial_de_estudio(estudio, con_genes: bool, puede_reanalizar: bool) -> dict:
    patologias = _patologias_del_estudio(estudio)
    analisis = [analisis_view(a) for a in estudio.analisis]
    if not con_genes:
        for a in analisis:
            del a["genes"]
    medico = estudio.medico.usuario
    return {
        "id": str(estudio.id),
        "fecha_alta": _fecha(estudio.created_at),
        "estado": estudio.estado.value,
        "es_pompe_urgente": estudio.es_pompe_urgente,
        "medico": {"nombre": medico.nombre, "apellido": medico.apellido},
        "patologias": patologias,
        "analisis": analisis,
        "recorrido": _recorrido(estudio),
        "puede_pedir_reanalisis": puede_reanalizar and estudio.estado.value == "finalizado",
    }


def historial_view(paciente, estudios, con_genes: bool, puede_reanalizar: bool) -> dict:
    """Historial de estudios del paciente. El paciente no recibe la lista de genes (solo la cantidad) ni la opción
    de re-análisis, que es del médico."""
    return {
        "paciente": _paciente_resumen(paciente),
        "estudios": [_historial_de_estudio(e, con_genes, puede_reanalizar) for e in estudios],
    }


def estudios_view(estudios, usuario_id=None) -> dict:
    """Listado de la pantalla Estudios del médico: una fila por estudio. `a_cargo` = el paciente lo dio de alta el
    usuario (si no, lo ve como médico autorizado)."""
    return {"estudios": [{
        "id": str(e.id),
        "paciente": _paciente_resumen(e.paciente),
        "patologias": _patologias_del_estudio(e),
        "estado": e.estado.value,
        "es_pompe_urgente": e.es_pompe_urgente,
        "cantidad_reanalisis": len(e.analisis) - 1,
        "fecha_alta": _fecha(e.created_at),
        "a_cargo": e.paciente.medico_alta_id == usuario_id,
    } for e in estudios]}


def estudio_detalle_view(estudio, paciente, con_genes: bool, puede_reanalizar: bool) -> dict:
    """Detalle de un estudio: lo mismo que una entrada del historial, con su paciente."""
    return {**_historial_de_estudio(estudio, con_genes, puede_reanalizar), "paciente": _paciente_resumen(paciente)}
