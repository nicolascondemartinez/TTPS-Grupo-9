from src.adapters.cdss.interfaz import (MENSAJE_NO_COMPATIBLE, PatologiaSugerida, PuntajePatologia,
                                        SugerenciaCdss)

ESTRATEGIA = "MAYOR_CANTIDAD_CARDINALES"
CATALOGO = {  # codigo: (nombre, snomed de sus cardinales)
    "ASMD": ("Deficiencia de esfingomielinasa ácida (ASMD)", {"36760000"}),
    "FABRY": ("Enfermedad de Fabry", {"247398009"}),
    "GAUCHER": ("Enfermedad de Gaucher", {"16294009"}),
    "MPS1": ("Mucopolisacaridosis tipo I", {"64634000"}),
    "POMPE": ("Enfermedad de Pompe", {"233873004", "398152000"}),
}


class CdssMock:
    def sugerir(self, codigos_snomed: list[str]) -> SugerenciaCdss:
        codigos = set(codigos_snomed)
        cuenta = {c: len(cardinales & codigos) for c, (_, cardinales) in CATALOGO.items()}
        mejor = max(cuenta.values())
        if mejor == 0:
            return SugerenciaCdss(False, ESTRATEGIA, (), (), MENSAJE_NO_COMPATIBLE)
        ranking = sorted(((c, n) for c, n in cuenta.items() if n), key=lambda x: (-x[1], x[0]))[:3]
        return SugerenciaCdss(
            True, ESTRATEGIA,
            tuple(PatologiaSugerida(c, CATALOGO[c][0]) for c, n in ranking if n == mejor),
            tuple(PuntajePatologia(c, n, n, n) for c, n in ranking),  # simplificado: solo cuenta cardinales
            None,
        )