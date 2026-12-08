"""Diagnóstico presuntivo con el CDSS (módulo 4).

Con CDSS_MODE=real reemplaza la regla local: cada patología sospechada es válida si está entre las que sugiere
el CDSS (incluye empates). Las patologías fuera de las 5 del catálogo se validan con la regla local. Si el CDSS
no responde, el error del adaptador (503) llega al médico: no se cae en silencio a la regla local."""
from collections.abc import Iterable

from src.adapters.cdss import MENSAJE_NO_COMPATIBLE, SugerenciaCdss, cdss_activo, get_cdss
from src.core.clinico.diagnostico import ResultadoDiagnostico, validar_diagnostico, validar_diagnosticos

CODIGO_CDSS = {"Fabry": "FABRY", "Pompe": "POMPE", "Mucopolisacaridosis 1": "MPS1", "Gaucher": "GAUCHER",
               "ASMD": "ASMD"}


def validar_diagnosticos_presuntivos(patologias, codigos_del_paciente: Iterable[str]) -> list[ResultadoDiagnostico]:
    """Un resultado por patología sospechada, en el mismo orden."""
    codigos, patologias = list(codigos_del_paciente), list(patologias)
    if not cdss_activo():
        return validar_diagnosticos(patologias, codigos)
    sugerencia = get_cdss().sugerir(codigos) if any(p.nombre in CODIGO_CDSS for p in patologias) else None
    return [_resultado(p, sugerencia) if p.nombre in CODIGO_CDSS else validar_diagnostico(p, codigos)
            for p in patologias]


def _resultado(patologia, sugerencia: SugerenciaCdss) -> ResultadoDiagnostico:
    codigo = CODIGO_CDSS[patologia.nombre]
    puntaje = next((r for r in sugerencia.ranking if r.codigo == codigo), None)
    return ResultadoDiagnostico(
        patologia_id=str(patologia.id) if patologia.id else None,
        patologia=patologia.nombre,
        valido=any(p.codigo == codigo for p in sugerencia.patologias),
        motivo=_motivo(patologia.nombre, codigo, sugerencia, puntaje),
        cardinal_presente=bool(puntaje and puntaje.cardinales_coincidentes),
        cardinales_presentes=(),  # el CDSS informa cantidades, no cuáles
        secundarios_presentes=(),
    )


def _motivo(nombre: str, codigo: str, sugerencia: SugerenciaCdss, puntaje) -> str:
    if not sugerencia.compatible or not sugerencia.patologias:
        return (f"El diagnóstico de {nombre} no es consistente: el CDSS indica "
                f"«{sugerencia.mensaje or MENSAJE_NO_COMPATIBLE}».")
    if any(p.codigo == codigo for p in sugerencia.patologias):
        detalle = (f" (síntomas coincidentes: {puntaje.sintomas_coincidentes}, "
                   f"cardinales: {puntaje.cardinales_coincidentes})") if puntaje else ""
        otras = [p.nombre for p in sugerencia.patologias if p.codigo != codigo]
        return f"El CDSS sugiere {nombre}{detalle}." + (f" Empata con {', '.join(otras)}." if otras else "")
    sugeridas = ", ".join(p.nombre for p in sugerencia.patologias)
    return f"El diagnóstico de {nombre} no es consistente: para los síntomas del paciente el CDSS sugiere {sugeridas}."