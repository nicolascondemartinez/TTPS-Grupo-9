"""Módulo 4 (CDSS): sugiere la patología lisosomal a partir de los síntomas (códigos SNOMED)."""
from src.adapters import crear_adaptador, leer_config
from src.adapters.cdss.interfaz import (Cdss, PatologiaCatalogo, PatologiaSugerida, PuntajePatologia,
                                        SintomaCatalogo, SugerenciaCdss)
from src.adapters.cdss.mock import CdssMock
from src.adapters.cdss.real import CdssReal

TIMEOUT_SEGUNDOS = 60  # Render duerme el servicio: la primera consulta puede tardar cerca de un minuto


def get_cdss() -> Cdss:
    return crear_adaptador("CDSS", mock=CdssMock, real=CdssReal, timeout=TIMEOUT_SEGUNDOS)


__all__ = ["Cdss", "PatologiaCatalogo", "PatologiaSugerida", "PuntajePatologia", "SintomaCatalogo",
           "SugerenciaCdss", "cdss_activo", "get_cdss"]