"""Adaptador real por si se implementa la API del Ministerio de Salud"""
import uuid
import requests

from src.adapters import (
    AdaptadorNoAutorizado,
    AdaptadorNoDisponible,
    HttpClient,
    RespuestaInvalida,
    SolicitudRechazada,
)

MODULO = "MINISTERIO_SALUD"

class MinisterioSaludReal:
    def __init__(self, http: HttpClient):
        self._http = http

    def autorizar_lote(self, lote_id: uuid.UUID, csv_contenido: bytes, cantidad_muestras: int) -> bytes:
        url = f"{self._http.base_url}/autorizaciones"
        try:
            response = self._http.session.post(
                url,
                files={"archivo": (f"lote-{lote_id}.csv", csv_contenido, "text/csv")},
                timeout=self._http.timeout,
            )
        except requests.Timeout:
            raise AdaptadorNoDisponible(MODULO, {"motivo": "timeout"})
        except requests.RequestException:
            raise AdaptadorNoDisponible(MODULO, {"motivo": "conexion"})

        if response.status_code in (401, 403):
            raise AdaptadorNoAutorizado(MODULO, status_externo=response.status_code)
        if response.status_code >= 500:
            raise AdaptadorNoDisponible(MODULO, {"status_externo": response.status_code})
        if response.status_code >= 400:
            raise SolicitudRechazada(MODULO, response.status_code, response.text)
        if not response.content.startswith(b"%PDF"):
            raise RespuestaInvalida(MODULO, {"motivo": "la respuesta no es un PDF válido"})
        return response.content