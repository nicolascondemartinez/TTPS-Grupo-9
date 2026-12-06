"""Módulo 6 (Obras Sociales). Recorrido: crear la solicitud (pendiente) -> la obra social autoriza (con un %)
o rechaza (con un motivo) -> si rechaza, se puede presentar una demanda (demanda_en_curso) y se vuelve a resolver.
Autorizar o rechazar NO es parte del sistema: se hace a mano con los links de la solicitud (url_autorizar y
url_rechazar), como si fuéramos la obra social. El sistema solo consulta en qué quedó.

    from src.adapters.obras_sociales import get_obras_sociales

    obras = get_obras_sociales()
    obras.buscar_obras_sociales("osde")
    solicitud = obras.crear_solicitud(obra_social_id, "Pérez, Ana", date.today(), str(estudio.id))
    obras.consultar_solicitud(solicitud.id)   # en qué quedó
    obras.presentar_demanda(solicitud.id, pdf)  # solo si fue rechazada
"""
from src.adapters import crear_adaptador
from src.adapters.obras_sociales.interfaz import (EstadoSolicitud, ObraSocial, ObraSocialInexistente, ObrasSociales,
                                                  SolicitudEnOtroEstado, SolicitudInexistente, Solicitud)
from src.adapters.obras_sociales.mock import ObrasSocialesMock
from src.adapters.obras_sociales.real import ObrasSocialesReal


def get_obras_sociales() -> ObrasSociales:
    # la API del módulo 6 espera la clave en "x-api-key"
    return crear_adaptador("OBRAS_SOCIALES", mock=ObrasSocialesMock, real=ObrasSocialesReal, header_api_key="x-api-key")


__all__ = ["EstadoSolicitud", "ObraSocial", "ObraSocialInexistente", "ObrasSociales", "SolicitudEnOtroEstado",
           "SolicitudInexistente", "Solicitud", "get_obras_sociales"]