import re
from dataclasses import dataclass
from typing import Protocol

from src.core.enums import ClasificacionVariante

LIMITE_BUSQUEDA = 20
# Símbolos de genes: letras, números, guion y punto (HLA-A, C9orf72). Sin _ ni %, que son comodines en la API.
_SIMBOLO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,29}$")


def prefijo_valido(texto: str) -> bool:
    return bool(_SIMBOLO_RE.match(texto.strip()))


@dataclass(frozen=True)
class Variante:
    codigo: str  # se guarda en analisis_variante.variante_codigo
    nombre: str  # notación HGVS, la que se muestra
    clasificacion: ClasificacionVariante


class Bioinformatica(Protocol):
    def genes_por_patologia(self, patologia: str) -> list[str]:
        """Símbolos de los genes asociados a la patología (por nombre, como en la tabla patologia).
        Lista vacía si la patología no existe en el módulo."""
        ...

    def genes_hallazgos_secundarios(self) -> list[str]:
        """Símbolos de los genes que se leen cuando el paciente pide hallazgos secundarios."""
        ...

    def variantes_por_gen(self, gen: str) -> list[Variante]:
        """Variantes conocidas del gen (por símbolo). Lista vacía si el gen no existe en el módulo."""
        ...

    def buscar_genes(self, prefijo: str, limite: int = LIMITE_BUSQUEDA) -> list[str]:
        """Símbolos de genes que empiezan con `prefijo` (sin distinguir mayúsculas), ordenados. Lista vacía si
        el prefijo no es válido (ver prefijo_valido)."""
        ...

    def obtener_gen(self, simbolo: str) -> str | None:
        """El símbolo tal como lo guarda el módulo (C9orf72, no C9ORF72), o None si el gen no existe."""
        ...
