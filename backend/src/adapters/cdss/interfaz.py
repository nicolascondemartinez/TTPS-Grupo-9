from dataclasses import dataclass
from typing import Protocol

MENSAJE_NO_COMPATIBLE = "no compatible con patologías lisosomales"


@dataclass(frozen=True)
class PatologiaSugerida:
    codigo: str  # FABRY | POMPE | MPS1 | GAUCHER | ASMD
    nombre: str


@dataclass(frozen=True)
class PuntajePatologia:
    codigo: str
    puntaje: float
    cardinales_coincidentes: int
    sintomas_coincidentes: int


@dataclass(frozen=True)
class SugerenciaCdss:
    compatible: bool
    estrategia: str | None
    patologias: tuple[PatologiaSugerida, ...]  # la sugerida (varias si empatan)
    ranking: tuple[PuntajePatologia, ...]  # las 3 que más coinciden
    mensaje: str | None


def sin_sintomas() -> SugerenciaCdss:
    return SugerenciaCdss(False, None, (), (), MENSAJE_NO_COMPATIBLE)


class Cdss(Protocol):
    def sugerir(self, codigos_snomed: list[str]) -> SugerenciaCdss:
        """Sugerencia, no diagnóstico. Errores: AdaptadorNoDisponible (503), AdaptadorNoAutorizado (502)."""
        ...