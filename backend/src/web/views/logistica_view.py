"""Vistas en JSOn de: orden del día, paradas y ubicación de muestras."""
from src.core.models import OrdenDelDia, OrdenParada


def orden_generada_view(ordenes: list[OrdenDelDia]) -> dict:
    """Devuelve el resumen de las órdenes del día generadas."""
    return {
        "ordenes": [
            {
                "id": str(o.id),
                "fecha": o.fecha.isoformat(),
                "transportista_id": str(o.transportista_id),
            }
            for o in ordenes
        ]
    }


def orden_del_dia_view(data: dict | None) -> dict:
    """Devuelve la orden del día del transportista con sus paradas para la vista móvil y el mapa."""
    if data is None:
        return {"orden": None}

    orden: OrdenDelDia = data["orden"]
    return {
        "orden": {
            "id": str(orden.id),
            "fecha": orden.fecha.isoformat(),
            "llegada_central_at": orden.llegada_central_at.isoformat() if orden.llegada_central_at else None,
            "destino_central": data.get("destino_central"),
            "paradas": [
                {
                    "id": str(p["id"]),
                    "posicion": p["posicion"],
                    "recogido": p["recogido"],
                    "recogida_at": p["recogida_at"].isoformat() if p["recogida_at"] else None,
                    "cantidad_muestras": p["cantidad_muestras"],
                    "centro": {
                        "id": str(p["centro"].id),
                        "nombre": p["centro"].nombre,
                        "direccion": p["centro"].direccion,
                        "latitud": float(p["centro"].latitud),
                        "longitud": float(p["centro"].longitud),
                    },
                }
                for p in data["paradas"]
            ],
        }
    }


def parada_recogida_view(parada: OrdenParada) -> dict:
    """Devuelve la confirmación de una parada marcada como recogida."""
    return {
        "parada": {
            "id": str(parada.id),
            "posicion": parada.posicion,
            "recogida_at": parada.recogida_at.isoformat() if parada.recogida_at else None,
        }
    }


def orden_entregada_view(orden: OrdenDelDia) -> dict:
    """Devuelve la confirmación de llegada de la orden al laboratorio central."""
    return {
        "orden": {
            "id": str(orden.id),
            "llegada_central_at": orden.llegada_central_at.isoformat() if orden.llegada_central_at else None,
        }
    }

def ubicacion_muestra_view(data: dict) -> dict:
    """Devuelve la ubicación simulada del transportista, las paradas (incluyendo el Lab Central) y si ya llegó."""
    return {
        "estudio_id": str(data["estudio_id"]),
        "llego_al_laboratorio_central": data["llego_al_laboratorio_central"],
        "llegada_central_at": data["llegada_central_at"].isoformat() if data["llegada_central_at"] else None,
        "transportista": data["transportista"],
        "paradas": [
            {
                "id": str(p["id"]),
                "posicion": p["posicion"],
                "nombre": p["nombre"],
                "direccion": p["direccion"],
                "latitud": p["latitud"],
                "longitud": p["longitud"],
                "recogido": p["recogido"],
                "es_central": p.get("es_central", False),
            }
            for p in data["paradas"]
        ],
    }

def lote_view(lote, estado_fedex: str | None = None) -> dict:
    return {
        "id": str(lote.id),
        "estado": lote.estado.value,
        "es_urgente": lote.es_urgente,
        "cantidad_muestras": len(lote.estudios),
        "estudio_ids": [str(e.id) for e in lote.estudios],
        "tiene_csv": bool(lote.csv_url),
        "tiene_autorizacion_pdf": bool(lote.autorizacion_pdf_url),
        "sellado_at": lote.sellado_at.isoformat() if lote.sellado_at else None,
        "retiro_programado_at": lote.retiro_programado_at.isoformat() if lote.retiro_programado_at else None,
        "fedex_url_seguimiento": lote.fedex_url_seguimiento,
        "es_mock_fedex": bool(lote.fedex_url_seguimiento and lote.fedex_url_seguimiento.startswith("mock://")),
        "estado_fedex": estado_fedex,
        "created_at": lote.created_at.isoformat() if lote.created_at else None,
    }

def lotes_listado_view(data: dict) -> dict:
    return {
        "muestras_esperando": data["muestras_esperando"],
        "tamano_lote": data["tamano_lote"],
        "lotes": [lote_view(lote) for lote in data["lotes"]],
    }

def panel_logistica_view(data: dict) -> dict:
    return {
        "fecha": data["fecha"].isoformat(),
        "listos_para_retirar": data["listos_para_retirar"],
        "ordenes_del_dia": [
            {
                "id": str(o["id"]),
                "fecha": o["fecha"].isoformat(),
                "provincia": o["provincia"],
                "transportista": o["transportista"],
                "paradas_totales": o["paradas_totales"],
                "paradas_recogidas": o["paradas_recogidas"],
                "llegada_central_at": o["llegada_central_at"].isoformat() if o["llegada_central_at"] else None,
            }
            for o in data["ordenes_del_dia"]
        ],
        "estudios_en_transito": [
            {
                "estudio_id": str(e["estudio_id"]),
                "paciente": e["paciente"],
                "dni": e["dni"],
                "es_pompe_urgente": e["es_pompe_urgente"],
                "centro": e["centro"],
                "provincia": e["provincia"],
                "transportista": e["transportista"],
            }
            for e in data["estudios_en_transito"]
        ],
    }

def remuestreo_view(estudio) -> dict:
    return {
        "estudio_id": str(estudio.id),
        "estado": estudio.estado.value,
        "lote_id": str(estudio.lote_id) if estudio.lote_id else None,
    }