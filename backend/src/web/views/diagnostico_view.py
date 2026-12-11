"""JSON de la orientación sobre los síntomas: recomendaciones para el médico, no un veredicto."""


def sintoma_view(s) -> dict:
    return {"snomed_code": s.snomed_code, "termino": s.termino}


def orientacion_patologia_view(o) -> dict:
    return {
        "patologia_id": o.patologia_id,
        "patologia": o.patologia,
        "cardinales_presentes": [sintoma_view(s) for s in o.cardinales_presentes],
        "secundarios_presentes": [sintoma_view(s) for s in o.secundarios_presentes],
        "cardinales_faltantes": [sintoma_view(s) for s in o.cardinales_faltantes],
        "secundarios_faltantes": [sintoma_view(s) for s in o.secundarios_faltantes],
    }


def orientacion_view(r) -> dict:
    sugerencia = r.sugerencia
    return {
        "patologias": [orientacion_patologia_view(o) for o in r.orientacion.patologias],
        "sintomas_ajenos": list(r.orientacion.sintomas_ajenos),  # códigos SNOMED
        "sugerencia": None if sugerencia is None else {
            "compatible": sugerencia.compatible,
            "patologias": [{"codigo": p.codigo, "nombre": p.nombre} for p in sugerencia.patologias],
        },
        "aviso": r.aviso,
    }