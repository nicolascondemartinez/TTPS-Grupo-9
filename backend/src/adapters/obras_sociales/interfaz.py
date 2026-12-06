from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Protocol

from src.core.common.errors import ApiError


class EstadoSolicitud(str, Enum):
    pendiente = "pendiente"
    autorizada = "autorizada"
    rechazada = "rechazada"
    demanda_en_curso = "demanda_en_curso"  # se presentó la demanda y espera otra respuesta


@dataclass(frozen=True)
class ObraSocial:
    id: str
    nombre: str
    sigla: str | None
    rnos_codigo: str
    porcentaje_cobertura: Decimal


@dataclass(frozen=True)
class Solicitud:
    id: str  # se guarda en cobertura.solicitud_externa_id
    estado: EstadoSolicitud
    obra_social_id: str
    obra_social_nombre: str
    porcentaje_cobertura: Decimal | None  # solo si está autorizada
    motivo_rechazo: str | None  # si está rechazada (o en demanda)
    url_autorizar: str  # links para responder como si fuéramos la obra social (se usan a mano, fuera del sistema)
    url_rechazar: str


class ObraSocialInexistente(ApiError):
    def __init__(self):
        super().__init__(404, "OBRA_SOCIAL_NO_ENCONTRADA", "La obra social elegida no existe")


class SolicitudInexistente(ApiError):
    def __init__(self):
        super().__init__(404, "SOLICITUD_NO_ENCONTRADA", "La solicitud de autorización no existe")


class SolicitudEnOtroEstado(ApiError):
    """Por ejemplo: demandar una solicitud que no fue rechazada."""

    def __init__(self, mensaje: str = "La solicitud no admite esta acción en su estado actual"):
        super().__init__(409, "SOLICITUD_ESTADO_INVALIDO", mensaje)


class ObrasSociales(Protocol):
    def buscar_obras_sociales(self, texto: str = "") -> list[ObraSocial]:
        """Hasta 20, por nombre, sigla o código RNOS."""
        ...

    def crear_solicitud(self, obra_social_id: str, paciente_nombre: str, fecha: date, referencia: str) -> Solicitud: ...

    def consultar_solicitud(self, solicitud_id: str) -> Solicitud: ...

    def presentar_demanda(self, solicitud_id: str, pdf: bytes) -> Solicitud:
        """Solo si está rechazada: pasa a demanda_en_curso."""
        ...