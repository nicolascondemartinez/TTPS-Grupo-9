"""JSON del registro financiero. Los montos van como texto ("590.00"), igual que en pago_view."""
from src.core.pagos.movimientos import CONCEPTOS
from src.core.turnos.calendario import ZONA_ARGENTINA


def _paciente(estudio) -> str:
    return f"{estudio.paciente.usuario.apellido}, {estudio.paciente.usuario.nombre}"


def movimientos_view(filas) -> dict:
    """filas: [(movimiento, estudio, obra social o None, código del cupón o None)]."""
    return {
        "movimientos": [
            {
                "id": str(movimiento.id),
                "fecha": movimiento.created_at.astimezone(ZONA_ARGENTINA).isoformat(),
                "estudio_id": str(estudio.id),
                "paciente": _paciente(estudio),
                "dni": estudio.paciente.dni,
                "origen": movimiento.origen.value,
                "concepto": movimiento.concepto.value,
                "concepto_texto": CONCEPTOS[movimiento.concepto],
                "obra_social": obra_social,
                "cupon": cupon,
                "descuento": str(movimiento.monto_descuento),
                "monto": str(movimiento.monto),
                "moneda": movimiento.moneda,
            }
            for movimiento, estudio, obra_social, cupon in filas
        ]
    }


def resumen_view(resumen: dict) -> dict:
    return {
        "total": str(resumen["total"]),
        "de_pacientes": str(resumen["de_pacientes"]),
        "de_obras_sociales": str(resumen["de_obras_sociales"]),
        "descuentos": str(resumen["descuentos"]),
        "caja_por_dia": [{"fecha": dia.isoformat(), "total": str(total)} for dia, total in resumen["caja_por_dia"]],
        "por_obra_social": [
            {"obra_social": nombre, "total": str(total), "cantidad": cantidad}
            for nombre, total, cantidad in resumen["por_obra_social"]
        ],
        "deuda_por_paciente": [
            {"estudio_id": str(estudio.id), "paciente": _paciente(estudio), "dni": estudio.paciente.dni,
             "monto": str(monto)}
            for estudio, monto in resumen["deuda_por_paciente"]
        ],
    }