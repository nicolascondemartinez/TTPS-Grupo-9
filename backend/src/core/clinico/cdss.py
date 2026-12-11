"""Orientación con el CDSS (módulo 4) mientras el médico elige los síntomas del alta.

Recomienda, no decide ni bloquea. Los síntomas de las 5 patologías salen del catálogo del CDSS (con CDSS_MODE=mock,
del mock del adaptador) y la sugerencia de patología sale de su diagnóstico. Las patologías fuera de las 5 usan los
síntomas de la tabla local. Si el CDSS no responde no se rompe nada: se devuelve un aviso y lo que se pueda orientar."""
import time
from collections.abc import Iterable
from dataclasses import dataclass

from src.adapters import AdaptadorError
from src.adapters.cdss import PatologiaCatalogo, SugerenciaCdss, get_cdss
from src.core.clinico.diagnostico import Orientacion, PatologiaOrientable, Sintoma, desde_patologia, orientar

CODIGO_CDSS = {"Fabry": "FABRY", "Pompe": "POMPE", "Mucopolisacaridosis 1": "MPS1", "Gaucher": "GAUCHER",
               "ASMD": "ASMD"}
AVISO_CDSS = "No pudimos consultar al CDSS en este momento. Podés seguir cargando el alta con normalidad."
TTL_CATALOGO_SEGUNDOS = 3600  # el catálogo casi no cambia y el servicio de Render tarda en despertar
_cache = {"catalogo": None, "vence": 0.0}


@dataclass(frozen=True)
class OrientacionCdss:
    orientacion: Orientacion
    sugerencia: SugerenciaCdss | None  # None: sin síntomas cargados o CDSS sin respuesta
    aviso: str | None


def limpiar_cache() -> None:
    _cache.update(catalogo=None, vence=0.0)


def _catalogo() -> dict[str, PatologiaCatalogo]:
    if _cache["catalogo"] is None or time.monotonic() >= _cache["vence"]:
        _cache["catalogo"] = {p.codigo: p for p in get_cdss().catalogo()}
        _cache["vence"] = time.monotonic() + TTL_CATALOGO_SEGUNDOS
    return _cache["catalogo"]


def _orientable_cdss(patologia, del_cdss: PatologiaCatalogo) -> PatologiaOrientable:
    def sintomas(cardinal: bool) -> tuple[Sintoma, ...]:
        # El buscador de SNOMED devuelve los términos en minúscula: se alinean para que el síntoma agregado
        # desde una recomendación quede igual al elegido con el buscador.
        return tuple(Sintoma(s.snomed_code, s.termino.lower()) for s in del_cdss.sintomas if s.es_cardinal == cardinal)
    return PatologiaOrientable(str(patologia.id) if patologia.id else None, patologia.nombre,
                               sintomas(True), sintomas(False))


def orientar_sintomas(patologias, codigos_del_paciente: Iterable[str]) -> OrientacionCdss:
    """Un solo cálculo para todas las patologías sospechadas, en el mismo orden."""
    patologias, codigos = list(patologias), list(dict.fromkeys(codigos_del_paciente))
    aviso, catalogo, sugerencia = None, {}, None
    if any(p.nombre in CODIGO_CDSS for p in patologias):
        try:
            catalogo = _catalogo()
        except AdaptadorError:
            aviso = AVISO_CDSS
    if codigos and aviso is None:  # si el catálogo no respondió, no se espera otro timeout
        try:
            sugerencia = get_cdss().sugerir(codigos)
        except AdaptadorError:
            aviso = AVISO_CDSS

    orientables = []
    for p in patologias:
        if p.nombre not in CODIGO_CDSS:
            orientables.append(desde_patologia(p))
        elif CODIGO_CDSS[p.nombre] in catalogo:
            orientables.append(_orientable_cdss(p, catalogo[CODIGO_CDSS[p.nombre]]))
    orientacion = orientar(orientables, codigos)
    if len(orientables) < len(patologias):  # sin el catálogo de alguna no se puede decir qué es ajeno
        orientacion = Orientacion(orientacion.patologias, ())
    return OrientacionCdss(orientacion, sugerencia, aviso)