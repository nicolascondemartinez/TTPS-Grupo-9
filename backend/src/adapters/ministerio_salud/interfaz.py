"""Contrato del adaptador del Ministerio de Salud."""
import uuid
from typing import Protocol


class MinisterioSalud(Protocol):
    def autorizar_lote(self, lote_id: uuid.UUID, csv_contenido: bytes, cantidad_muestras: int) -> bytes:
        """Envía el CSV de pacientes del lote y devuelve los bytes del PDF de autorización."""
        ...