from src.adapters.cdss.interfaz import (PatologiaCatalogo, PatologiaSugerida, PuntajePatologia, SintomaCatalogo,
                                        SugerenciaCdss)

ESTRATEGIA = "MAYOR_CANTIDAD_CARDINALES"


def _p(codigo, nombre, *sintomas):
    return PatologiaCatalogo(codigo, nombre, tuple(SintomaCatalogo(*s) for s in sintomas))


# Copia del catálogo que devuelve la API real (GET /patologias): (código SNOMED, término, es_cardinal).
CATALOGO = (
    _p("ASMD", "Deficiencia de esfingomielinasa ácida (ASMD)",
       ("16294009", "Esplenomegalia", False), ("233703007", "Enfermedad pulmonar intersticial", False),
       ("237837007", "Talla baja", False), ("302215000", "Trombocitopenia", False),
       ("36760000", "Hepatoesplenomegalia", True), ("80515008", "Hepatomegalia", False)),
    _p("FABRY", "Enfermedad de Fabry",
       ("21522001", "Dolor abdominal", False), ("230690007", "Accidente cerebrovascular", False),
       ("247398009", "Dolor neuropático", True), ("29738008", "Proteinuria", False),
       ("55827005", "Hipertrofia ventricular izquierda", False), ("60862001", "Acúfenos", False),
       ("62315008", "Diarrea", False), ("64634000", "Opacidad corneal", False)),
    _p("GAUCHER", "Enfermedad de Gaucher",
       ("12584003", "Dolor óseo", False), ("16294009", "Esplenomegalia", True), ("271737000", "Anemia", False),
       ("302215000", "Trombocitopenia", False), ("80515008", "Hepatomegalia", False), ("84229001", "Fatiga", False)),
    _p("MPS1", "Mucopolisacaridosis tipo I",
       ("237837007", "Talla baja", False), ("248290002", "Retraso del desarrollo", False),
       ("36760000", "Hepatoesplenomegalia", False), ("396232000", "Hernia inguinal", False),
       ("396347007", "Hernia umbilical", False), ("64634000", "Opacidad corneal", True),
       ("65363002", "Otitis media", False), ("84445001", "Rigidez articular", False)),
    _p("POMPE", "Enfermedad de Pompe",
       ("233873004", "Miocardiopatía hipertrófica", True), ("25273001", "Macroglosia", False),
       ("26544005", "Debilidad muscular", False), ("398152000", "Hipotonía", True),
       ("409623005", "Insuficiencia respiratoria", False), ("78164000", "Dificultad para alimentarse", False),
       ("80515008", "Hepatomegalia", False), ("8186001", "Cardiomegalia", False)),
)


class CdssMock:
    def catalogo(self) -> tuple[PatologiaCatalogo, ...]:
        return CATALOGO

    def sugerir(self, codigos_snomed: list[str]) -> SugerenciaCdss:
        codigos = set(codigos_snomed)
        cuenta = {}  # codigo: (cardinales en común, síntomas en común)
        for p in CATALOGO:
            en_comun = [s for s in p.sintomas if s.snomed_code in codigos]
            cuenta[p.codigo] = (sum(s.es_cardinal for s in en_comun), len(en_comun))
        mejor = max(c for c, _ in cuenta.values())
        if mejor == 0:
            return SugerenciaCdss(False, ESTRATEGIA, (), (), None)
        nombres = {p.codigo: p.nombre for p in CATALOGO}
        ranking = sorted(((c, n, t) for c, (n, t) in cuenta.items() if n), key=lambda x: (-x[1], x[0]))[:3]
        return SugerenciaCdss(
            True, ESTRATEGIA,
            tuple(PatologiaSugerida(c, nombres[c]) for c, n, _ in ranking if n == mejor),
            tuple(PuntajePatologia(c, n, n, t) for c, n, t in ranking),
            None,
        )