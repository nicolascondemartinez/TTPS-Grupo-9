"""Contrato del adaptador de FedEx"""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class RetiroProgramado:
    retiro_id: str
    url_seguimiento: str
    fecha_programada: str


class FedEx(Protocol):
    def programar_retiro(self, lugar: str, fecha_programada: datetime) -> RetiroProgramado:
        """Programa un retiro en FedEx y devuelve el UUID y la URL de seguimiento."""
        ...

    def consultar_estado(self, url_seguimiento: str, fecha_programada: datetime | None = None) -> str:
        """Consulta el estado del retiro en FedEx: 'PROGRAMADO' o 'RETIRADO'."""
        ...