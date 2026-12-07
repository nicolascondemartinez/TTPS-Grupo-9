from src.adapters import crear_adaptador
from src.adapters.ministerio_salud.interfaz import MinisterioSalud
from src.adapters.ministerio_salud.mock import MinisterioSaludMock
from src.adapters.ministerio_salud.real import MinisterioSaludReal


def get_ministerio_salud() -> MinisterioSalud:
    return crear_adaptador("MINISTERIO_SALUD", mock=MinisterioSaludMock, real=MinisterioSaludReal)