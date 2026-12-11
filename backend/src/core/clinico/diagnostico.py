"""Orientación sobre los síntomas del paciente según las patologías sospechadas (escenario "Validar el diagnóstico
presuntivo", que deja de ser una regla).

No decide ni bloquea el alta: dice qué síntomas cardinales y secundarios de cada patología marcada ya presenta el
paciente, cuáles podría evaluar y cuáles de los cargados no figuran en ninguna de las patologías marcadas.
La decisión es del médico. Es una función pura (no consulta la base ni APIs)."""
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Sintoma:
    snomed_code: str
    termino: str


@dataclass(frozen=True)
class PatologiaOrientable:
    patologia_id: str | None
    patologia: str  # nombre
    cardinales: tuple[Sintoma, ...]
    secundarios: tuple[Sintoma, ...]


@dataclass(frozen=True)
class OrientacionPatologia:
    patologia_id: str | None
    patologia: str
    cardinales_presentes: tuple[Sintoma, ...]
    secundarios_presentes: tuple[Sintoma, ...]
    cardinales_faltantes: tuple[Sintoma, ...]
    secundarios_faltantes: tuple[Sintoma, ...]


@dataclass(frozen=True)
class Orientacion:
    patologias: tuple[OrientacionPatologia, ...]
    sintomas_ajenos: tuple[str, ...]  # códigos cargados que no están en ninguna de las patologías marcadas


def desde_patologia(patologia) -> PatologiaOrientable:
    """`patologia` es un modelo Patologia con `sintomas` (PatologiaSintoma) cargados."""
    def sintomas(cardinal: bool) -> tuple[Sintoma, ...]:
        return tuple(Sintoma(ps.sintoma.snomed_code, ps.sintoma.termino)
                     for ps in patologia.sintomas if ps.es_cardinal == cardinal)
    return PatologiaOrientable(str(patologia.id) if patologia.id else None, patologia.nombre,
                               sintomas(True), sintomas(False))


def _por_termino(sintomas: Iterable[Sintoma]) -> tuple[Sintoma, ...]:
    return tuple(sorted(sintomas, key=lambda s: s.termino))


def orientar(patologias: Iterable[PatologiaOrientable], codigos_del_paciente: Iterable[str]) -> Orientacion:
    codigos = list(dict.fromkeys(codigos_del_paciente))
    tiene = set(codigos)
    patologias = list(patologias)
    resultados = tuple(
        OrientacionPatologia(
            p.patologia_id, p.patologia,
            cardinales_presentes=_por_termino(s for s in p.cardinales if s.snomed_code in tiene),
            secundarios_presentes=_por_termino(s for s in p.secundarios if s.snomed_code in tiene),
            cardinales_faltantes=_por_termino(s for s in p.cardinales if s.snomed_code not in tiene),
            secundarios_faltantes=_por_termino(s for s in p.secundarios if s.snomed_code not in tiene),
        )
        for p in patologias
    )
    conocidos = {s.snomed_code for p in patologias for s in (*p.cardinales, *p.secundarios)}
    return Orientacion(resultados, tuple(c for c in codigos if c not in conocidos))