"""PDF del informe (parte E): funciones puras, sin base de datos ni API."""
import re
from datetime import datetime, timezone

import pytest
from reportlab import rl_config

from src.core.analisis.informe import DatosInforme, GenInforme, VarianteInforme, generar_informe
from src.core.enums import ClasificacionVariante as C
from src.core.enums import OrigenGen, ResultadoAnalisis


@pytest.fixture(autouse=True)
def pdf_sin_comprimir(monkeypatch):
    """Sin compresión el texto queda legible dentro de los bytes y se puede buscar."""
    monkeypatch.setattr(rl_config, "pageCompression", 0)


def datos(**cambios) -> DatosInforme:
    base = dict(
        estudio_id="abcdef12-0000-0000-0000-000000000000", numero_analisis=1, paciente="Pérez, Juan",
        dni="30000001", medico="Gómez, Ana", matricula="MP-0001", fecha=datetime(2026, 12, 4, tzinfo=timezone.utc),
        resultado=ResultadoAnalisis.negativo, patologias=["Fabry"],
        genes=[GenInforme("GLA", OrigenGen.patologia, [])],
    )
    return DatosInforme(**{**base, **cambios})


def test_genera_un_pdf():
    assert generar_informe(datos()).startswith(b"%PDF-")


def test_el_resultado_positivo_se_ve_en_el_pdf():
    pdf = generar_informe(datos(resultado=ResultadoAnalisis.positivo))
    assert b"POSITIVO" in pdf and b"NEGATIVO" not in pdf


def test_el_resultado_negativo_se_ve_en_el_pdf():
    pdf = generar_informe(datos(resultado=ResultadoAnalisis.negativo))
    assert b"NEGATIVO" in pdf and b"POSITIVO" not in pdf


def test_trae_el_codigo_del_estudio():
    assert b"EST-ABCDEF12" in generar_informe(datos())


def test_lista_las_variantes_y_los_genes_sin_variantes():
    genes = [
        GenInforme("GLA", OrigenGen.patologia, [VarianteInforme("GLA:c.427G>A", C.vus),
                                                VarianteInforme("GLA:c.644A>G", C.patogenica)]),
        GenInforme("BRCA1", OrigenGen.hallazgo_secundario, []),
    ]
    pdf = generar_informe(datos(resultado=ResultadoAnalisis.positivo, genes=genes))
    assert b"GLA:c.427G" in pdf and b"GLA:c.644A" in pdf
    assert b"BRCA1" in pdf and b"Sin variantes" in pdf


def test_los_caracteres_especiales_no_rompen_el_pdf():
    pdf = generar_informe(datos(paciente="O'Brien <Juan> & Hijos", genes=[
        GenInforme("X<1>", OrigenGen.manual, [VarianteInforme("X<1>:c.1A>T & más", C.benigna)])]))
    assert pdf.startswith(b"%PDF-")


def test_un_reanalisis_se_rotula_como_tal():
    assert b"original" in generar_informe(datos(numero_analisis=1))
    assert b"re-an" in generar_informe(datos(numero_analisis=2))
    assert b"original" not in generar_informe(datos(numero_analisis=2))


def test_muchos_genes_pasan_a_una_segunda_pagina_sin_romperse():
    genes = [GenInforme(f"GEN{i}", OrigenGen.hallazgo_secundario,
                        [VarianteInforme(f"GEN{i}:c.{i}A>G", C.vus)]) for i in range(80)]
    pdf = generar_informe(datos(genes=genes))
    assert len(re.findall(rb"/Type /Page(?![s\w])", pdf)) >= 2