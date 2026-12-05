"""Adaptador real para la API FedEx"""
from datetime import datetime

from src.adapters import HttpClient, RespuestaInvalida
from src.adapters.fedex.interfaz import RetiroProgramado
from src.core.turnos.calendario import ZONA_ARGENTINA

MODULO = "FEDEX"


class FedExReal:
    def __init__(self, http: HttpClient):
        self._http = http

    def programar_retiro(self, lugar: str, fecha_programada: datetime) -> RetiroProgramado:
        # Regla estricta de la API FedEx (Slides 6 y 13): hora argentina SIN sufijo de zona horaria.
        fecha_sin_zona = fecha_programada.astimezone(ZONA_ARGENTINA).strftime("%Y-%m-%dT%H:%M:%S")
        datos = self._http.post(
            "/retiros",
            {"lugar": lugar, "fecha_programada": fecha_sin_zona},
        )
        retiro = datos.get("retiro") if isinstance(datos, dict) else None
        if not isinstance(retiro, dict) or not retiro.get("id") or not retiro.get("url_seguimiento"):
            raise RespuestaInvalida(MODULO, {"motivo": "faltan 'id' o 'url_seguimiento' en la respuesta de FedEx"})

        return RetiroProgramado(
            retiro_id=str(retiro["id"]),
            url_seguimiento=str(retiro["url_seguimiento"]),
            fecha_programada=str(retiro.get("fecha_programada", fecha_sin_zona)),
        )

    def consultar_estado(self, url_seguimiento: str, fecha_programada: datetime | None = None) -> str:
        # Extrae el UUID final de url_seguimiento y consulta GET /retiros/{uuid} (Slide 8).
        retiro_uuid = url_seguimiento.rstrip("/").split("/")[-1]
        datos = self._http.get(f"/retiros/{retiro_uuid}")
        estado = datos.get("estado") if isinstance(datos, dict) else None
        if estado not in ("PROGRAMADO", "RETIRADO"):
            raise RespuestaInvalida(MODULO, {"motivo": "estado inesperado en seguimiento de FedEx", "estado": estado})
        return estado