"""Simulación local de FedEx con la misma regla de estado que la API real"""
import uuid
from datetime import datetime, timezone

from src.adapters.fedex.interfaz import RetiroProgramado
from src.core.turnos.calendario import ZONA_ARGENTINA


class FedExMock:
    def programar_retiro(self, lugar: str, fecha_programada: datetime) -> RetiroProgramado:
        retiro_id = str(uuid.uuid4())
        fecha_local = fecha_programada.astimezone(ZONA_ARGENTINA).isoformat(timespec="seconds")
        return RetiroProgramado(
            retiro_id=retiro_id,
            url_seguimiento=f"mock://fedex/retiros/{retiro_id}",
            fecha_programada=fecha_local,
        )

    def consultar_estado(self, url_seguimiento: str, fecha_programada: datetime | None = None) -> str:
        if fecha_programada is not None and datetime.now(timezone.utc) >= fecha_programada:
            return "RETIRADO"
        return "PROGRAMADO"