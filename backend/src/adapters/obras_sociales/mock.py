"""Obras sociales simuladas, con las solicitudes EN MEMORIA y las mismas reglas que la API real.
Las solicitudes se pierden al reiniciar el backend."""
import threading
import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal

from src.adapters.obras_sociales.interfaz import (EstadoSolicitud, ObraSocial, ObraSocialInexistente,
                                                  SolicitudEnOtroEstado, SolicitudInexistente, Solicitud)

# ids fijos para que no cambien entre reinicios
OBRAS_SOCIALES = [
    ObraSocial("0f1e8a52-0000-4000-8000-000000000001", "IOMA", "IOMA", "DEMO-001", Decimal("70")),
    ObraSocial("0f1e8a52-0000-4000-8000-000000000002", "OSDE", "OSDE", "DEMO-002", Decimal("80")),
    ObraSocial("0f1e8a52-0000-4000-8000-000000000003", "OSECAC", "OSECAC", "DEMO-003", Decimal("50")),
    ObraSocial("0f1e8a52-0000-4000-8000-000000000004", "PAMI", "PAMI", "DEMO-004", Decimal("100")),
    ObraSocial("0f1e8a52-0000-4000-8000-000000000005", "Swiss Medical", None, "DEMO-005", Decimal("60")),
]
URL_SIMULACION = "mock://obras-sociales/simulacion"
POR_RESOLVER = (EstadoSolicitud.pendiente, EstadoSolicitud.demanda_en_curso)

_solicitudes: dict[str, Solicitud] = {}
_lock = threading.Lock()


def reiniciar() -> None:
    """Borra las solicitudes simuladas (para los tests)."""
    with _lock:
        _solicitudes.clear()


class ObrasSocialesMock:
    def buscar_obras_sociales(self, texto: str = "") -> list[ObraSocial]:
        texto = (texto or "").strip().lower()
        return [o for o in OBRAS_SOCIALES
                if texto in o.nombre.lower() or texto in (o.sigla or "").lower() or texto in o.rnos_codigo.lower()]

    def crear_solicitud(self, obra_social_id: str, paciente_nombre: str, fecha: date, referencia: str) -> Solicitud:
        obra = next((o for o in OBRAS_SOCIALES if o.id == str(obra_social_id)), None)
        if obra is None:
            raise ObraSocialInexistente()
        token = uuid.uuid4().hex
        solicitud = Solicitud(str(uuid.uuid4()), EstadoSolicitud.pendiente, obra.id, obra.nombre, None, None,
                              f"{URL_SIMULACION}/{token}/autorizar", f"{URL_SIMULACION}/{token}/rechazar")
        with _lock:
            _solicitudes[solicitud.id] = solicitud
        return solicitud

    def consultar_solicitud(self, solicitud_id: str) -> Solicitud:
        with _lock:
            solicitud = _solicitudes.get(str(solicitud_id))
        if solicitud is None:
            raise SolicitudInexistente()
        return solicitud

    def presentar_demanda(self, solicitud_id: str, pdf: bytes) -> Solicitud:
        return self._resolver(solicitud_id, (EstadoSolicitud.rechazada,), estado=EstadoSolicitud.demanda_en_curso)

    # En la API real esto lo hace alguien a mano con los links de la solicitud. Acá queda para los tests.
    def simular_autorizacion(self, solicitud: Solicitud, porcentaje: Decimal | None = None) -> Solicitud:
        if porcentaje is None:
            porcentaje = next(o.porcentaje_cobertura for o in OBRAS_SOCIALES if o.id == solicitud.obra_social_id)
        return self._resolver(solicitud.id, POR_RESOLVER, estado=EstadoSolicitud.autorizada,
                              porcentaje_cobertura=Decimal(porcentaje), motivo_rechazo=None)

    def simular_rechazo(self, solicitud: Solicitud, motivo: str) -> Solicitud:
        return self._resolver(solicitud.id, POR_RESOLVER, estado=EstadoSolicitud.rechazada,
                              porcentaje_cobertura=None, motivo_rechazo=motivo)

    def _resolver(self, solicitud_id: str, estados_validos, **cambios) -> Solicitud:
        with _lock:
            solicitud = _solicitudes.get(str(solicitud_id))
            if solicitud is None:
                raise SolicitudInexistente()
            if solicitud.estado not in estados_validos:
                raise SolicitudEnOtroEstado(f"La solicitud está {solicitud.estado.value}")
            _solicitudes[solicitud.id] = replace(solicitud, **cambios)
            return _solicitudes[solicitud.id]