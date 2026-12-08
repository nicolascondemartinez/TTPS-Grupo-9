"""Módulo 4 (CDSS): sugiere la patología lisosomal a partir de los síntomas (códigos SNOMED)."""
from src.adapters import crear_adaptador, leer_config
from src.adapters.cdss.interfaz import (MENSAJE_NO_COMPATIBLE, Cdss, PatologiaSugerida, PuntajePatologia,
                                       SugerenciaCdss)
from src.adapters.cdss.mock import CdssMock
from src.adapters.cdss.real import CdssReal

TIMEOUT_SEGUNDOS = 60  # Render duerme el servicio: la primera consulta puede tardar cerca de un minuto


def get_cdss() -> Cdss:
    return crear_adaptador("CDSS", mock=CdssMock, real=CdssReal, timeout=TIMEOUT_SEGUNDOS)


def cdss_activo() -> bool:
    """True si CDSS_MODE (o ADAPTERS_MODE) es real: ahí el CDSS reemplaza la regla local del diagnóstico."""
    return leer_config("CDSS").modo == "real"


__all__ = ["MENSAJE_NO_COMPATIBLE", "Cdss", "PatologiaSugerida", "PuntajePatologia", "SugerenciaCdss",
           "cdss_activo", "get_cdss"]