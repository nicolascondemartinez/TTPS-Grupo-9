"""Orientación sobre los síntomas (sin base de datos): qué presenta el paciente de cada patología marcada, qué
podría evaluar y qué síntomas no figuran en ninguna. Nunca decide: no hay "válido" ni "inválido"."""
import uuid

import pytest

from src.adapters.snomed import mock as s
from src.adapters.snomed.mock import SINTOMAS_POR_PATOLOGIA
from src.core.clinico.diagnostico import desde_patologia, orientar
from src.core.models import Patologia, PatologiaSintoma, Sintoma


def patologia(nombre: str) -> Patologia:
    definicion = SINTOMAS_POR_PATOLOGIA[nombre]
    sintomas = [(x, True) for x in definicion["cardinales"]] + [(x, False) for x in definicion["secundarios"]]
    return Patologia(id=uuid.uuid4(), nombre=nombre, sintomas=[
        PatologiaSintoma(sintoma=Sintoma(snomed_code=x.snomed_code, termino=x.termino), es_cardinal=c)
        for x, c in sintomas])


def codigos(*sintomas) -> list[str]:
    return [x.snomed_code for x in sintomas]


def terminos(sintomas) -> tuple[str, ...]:
    return tuple(x.termino for x in sintomas)


def orientar_en(nombres, *sintomas):
    return orientar([desde_patologia(patologia(n)) for n in nombres], codigos(*sintomas))


def test_cardinal_presente_y_secundarios_por_evaluar():
    [fabry] = orientar_en(["Fabry"], s.DOLOR_NEUROPATICO).patologias
    assert terminos(fabry.cardinales_presentes) == ("dolor neuropático",)
    assert fabry.cardinales_faltantes == () and fabry.secundarios_presentes == ()
    assert len(fabry.secundarios_faltantes) == 5


def test_secundarios_presentes_y_los_que_faltan():
    [fabry] = orientar_en(["Fabry"], s.PROTEINURIA, s.HIPOHIDROSIS).patologias
    assert terminos(fabry.secundarios_presentes) == ("hipohidrosis", "proteinuria")
    assert terminos(fabry.secundarios_faltantes) == ("angioqueratoma cutáneo", "audición disminuida", "opacidad corneal")
    assert terminos(fabry.cardinales_faltantes) == ("dolor neuropático",)


def test_sin_sintomas_todo_son_recomendaciones():
    o = orientar_en(["Fabry"])
    [fabry] = o.patologias
    assert fabry.cardinales_presentes == () and fabry.secundarios_presentes == () and o.sintomas_ajenos == ()
    assert len(fabry.cardinales_faltantes) == 1 and len(fabry.secundarios_faltantes) == 5


def test_un_sintoma_de_ninguna_patologia_marcada_es_ajeno():
    # La esplenomegalia es de Gaucher, pero Gaucher no está marcada.
    o = orientar_en(["Fabry"], s.DOLOR_NEUROPATICO, s.ESPLENOMEGALIA, s.OTROS_SINTOMAS[0])
    assert o.sintomas_ajenos == (s.ESPLENOMEGALIA.snomed_code, s.OTROS_SINTOMAS[0].snomed_code)


def test_con_varias_patologias_un_sintoma_de_alguna_no_es_ajeno():
    o = orientar_en(["Fabry", "Gaucher"], s.DOLOR_NEUROPATICO, s.ESPLENOMEGALIA)
    assert o.sintomas_ajenos == ()
    fabry, gaucher = o.patologias
    assert terminos(fabry.cardinales_presentes) == ("dolor neuropático",)
    assert terminos(gaucher.cardinales_presentes) == ("esplenomegalia",)


def test_un_codigo_repetido_no_cuenta_dos_veces():
    [fabry] = orientar_en(["Fabry"], s.PROTEINURIA, s.PROTEINURIA).patologias
    assert terminos(fabry.secundarios_presentes) == ("proteinuria",)


def test_un_sintoma_compartido_cuenta_para_cada_patologia():
    fabry, mps1 = orientar_en(["Fabry", "Mucopolisacaridosis 1"], s.OPACIDAD_CORNEAL).patologias
    assert terminos(fabry.secundarios_presentes) == terminos(mps1.secundarios_presentes) == ("opacidad corneal",)


def test_patologia_sin_cardinal_definido_no_rompe():
    sin_cardinal = Patologia(nombre="Incompleta", sintomas=[
        PatologiaSintoma(sintoma=Sintoma(snomed_code="29738008", termino="proteinuria"), es_cardinal=False)])
    [o] = orientar([desde_patologia(sin_cardinal)], ["29738008"]).patologias
    assert o.patologia_id is None and o.cardinales_faltantes == () and terminos(o.secundarios_presentes) == ("proteinuria",)


@pytest.mark.parametrize("nombre", list(SINTOMAS_POR_PATOLOGIA))
def test_las_5_patologias_se_orientan_con_la_tabla_local(nombre):
    d = SINTOMAS_POR_PATOLOGIA[nombre]
    [o] = orientar_en([nombre], *d["cardinales"]).patologias
    assert len(o.cardinales_presentes) == len(d["cardinales"]) and len(o.secundarios_faltantes) == len(d["secundarios"])