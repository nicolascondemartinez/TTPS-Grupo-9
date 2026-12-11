from dataclasses import dataclass
from typing import Protocol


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
    mensaje: str | None  # la API manda un texto genérico cuando no es compatible: la app no lo muestra


@dataclass(frozen=True)
class SintomaCatalogo:
    snomed_code: str
    termino: str
    es_cardinal: bool


@dataclass(frozen=True)
class PatologiaCatalogo:
    codigo: str
    nombre: str
    sintomas: tuple[SintomaCatalogo, ...]


def sin_sintomas() -> SugerenciaCdss:
    return SugerenciaCdss(False, None, (), (), None)


class Cdss(Protocol):
    def sugerir(self, codigos_snomed: list[str]) -> SugerenciaCdss:
        """Sugerencia, no diagnóstico. Errores: AdaptadorNoDisponible (503), AdaptadorNoAutorizado (502)."""
        ...

    def catalogo(self) -> tuple[PatologiaCatalogo, ...]:
        """Las 5 patologías con sus síntomas y cuáles son cardinales (GET /patologias). Mismos errores."""
        ...