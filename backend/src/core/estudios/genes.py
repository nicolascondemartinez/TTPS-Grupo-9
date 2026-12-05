"""Armado de la lista de genes de un análisis. No conoce la base."""
from src.core.enums import OrigenGen

# Si un gen llega por más de un lado, queda con el origen de mayor prioridad (el primero de la tupla).
PRIORIDAD_ORIGEN: tuple[OrigenGen, ...] = (OrigenGen.patologia, OrigenGen.hallazgo_secundario, OrigenGen.manual)


def normalizar_simbolo(simbolo: str) -> str:
    """Los símbolos de genes son en mayúsculas (GLA, GAA); se comparan sin espacios ni diferencias de mayúsculas."""
    return simbolo.strip().upper()


def unificar_genes(
    por_patologia: list[str] = (),
    hallazgos_secundarios: list[str] = (),
    manuales: list[str] = (),
    excluir: list[str] = (),
) -> dict[str, OrigenGen]:
    """Junta los genes de cada origen sin repetir ninguno: {símbolo: origen}.

    Un gen que viene de dos orígenes queda una sola vez, con el de mayor prioridad (PRIORIDAD_ORIGEN).
    `excluir` son genes que no se vuelven a pedir (por ejemplo, los ya pedidos en análisis anteriores del estudio).
    El orden del resultado sigue el de PRIORIDAD_ORIGEN y, dentro de cada origen, el de llegada.
    """
    excluidos = {normalizar_simbolo(s) for s in excluir}
    listas = {
        OrigenGen.patologia: por_patologia,
        OrigenGen.hallazgo_secundario: hallazgos_secundarios,
        OrigenGen.manual: manuales,
    }
    genes: dict[str, OrigenGen] = {}
    for origen in PRIORIDAD_ORIGEN:
        for simbolo in listas[origen]:
            simbolo = normalizar_simbolo(simbolo)
            if simbolo and simbolo not in excluidos and simbolo not in genes:
                genes[simbolo] = origen
    return genes
