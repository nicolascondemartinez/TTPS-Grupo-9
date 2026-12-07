"""Adaptador real del módulo 6 (API de Obras Sociales de la Tarea 1).
Contrato: OBRAS_SOCIALES_API_URL/openapi.json. La API key va en el header x-api-key."""
from datetime import date
from decimal import Decimal

from src.adapters import HttpClient, RespuestaInvalida, SolicitudRechazada
from src.adapters.obras_sociales.interfaz import (EstadoSolicitud, ObraSocial, ObraSocialInexistente,
                                                  SolicitudEnOtroEstado, SolicitudInexistente, Solicitud)
from src.core.common.errors import ApiError

POR_PAGINA = 20


class ObrasSocialesReal:
    def __init__(self, http: HttpClient):
        self.http = http

    def buscar_obras_sociales(self, texto: str = "") -> list[ObraSocial]:
        params = {"por_pagina": POR_PAGINA}
        if texto and texto.strip():
            params["buscar"] = texto.strip()[:100]  # la API admite hasta 100 caracteres
        pagina = self.http.get("/obras-sociales", params=params)
        try:
            return [_obra_social(o) for o in pagina["datos"]]
        except (KeyError, TypeError, ValueError):
            raise RespuestaInvalida(self.http.modulo, {"motivo": "obras_sociales"})

    def crear_solicitud(self, obra_social_id: str, paciente_nombre: str, fecha: date, referencia: str) -> Solicitud:
        cuerpo = {"obra_social_id": str(obra_social_id), "paciente_nombre": paciente_nombre,
                  "fecha": fecha.isoformat(), "referencia_externa": referencia}
        return self._solicitud(lambda: self.http.post("/solicitudes", cuerpo), no_existe=ObraSocialInexistente)

    def consultar_solicitud(self, solicitud_id: str) -> Solicitud:
        return self._solicitud(lambda: self.http.get(f"/solicitudes/{solicitud_id}"))

    def presentar_demanda(self, solicitud_id: str, pdf: bytes) -> Solicitud:
        archivo = {"archivo": ("demanda.pdf", pdf, "application/pdf")}
        return self._solicitud(lambda: self.http.request("POST", f"/solicitudes/{solicitud_id}/demanda", files=archivo))

    def _solicitud(self, pedido, no_existe=SolicitudInexistente) -> Solicitud:
        """Hace el pedido y traduce los errores de la API a los nuestros."""
        try:
            datos = pedido()
        except SolicitudRechazada as e:
            error = e.cuerpo.get("error", {}) if isinstance(e.cuerpo, dict) else {}
            mensaje = error.get("mensaje")
            if e.status_externo == 404:
                raise no_existe()
            if e.status_externo == 409:
                raise SolicitudEnOtroEstado(mensaje or "La solicitud no admite esta acción en su estado actual")
            if e.status_externo == 413:
                raise ApiError(413, "ARCHIVO_DEMASIADO_GRANDE", mensaje or "El archivo es demasiado grande")
            if e.status_externo == 400:
                raise ApiError(400, "VALIDACION", mensaje or "Los datos enviados no son válidos", error.get("detalle"))
            raise
        try:
            return _solicitud(datos)
        except (KeyError, TypeError, ValueError):
            raise RespuestaInvalida(self.http.modulo, {"motivo": "solicitud"})


def _decimal(valor) -> Decimal | None:
    return Decimal(str(valor)) if valor is not None else None


def _obra_social(o: dict) -> ObraSocial:
    return ObraSocial(o["id"], o["nombre"], o.get("sigla"), o["rnos_codigo"], _decimal(o["porcentaje_cobertura"]))


def _solicitud(s: dict) -> Solicitud:
    return Solicitud(
        id=s["id"],
        estado=EstadoSolicitud(s["estado"]),
        obra_social_id=s["obra_social"]["id"],
        obra_social_nombre=s["obra_social"]["nombre"],
        porcentaje_cobertura=_decimal(s.get("porcentaje_cobertura")),
        motivo_rechazo=s.get("motivo_rechazo"),
        url_autorizar=s["urls_simulacion"]["autorizar"],
        url_rechazar=s["urls_simulacion"]["rechazar"],
    )