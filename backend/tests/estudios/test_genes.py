"""Tests unitarios del armado de la lista de genes de un análisis (sin base de datos)."""
from src.core.enums import OrigenGen
from src.core.estudios.genes import unificar_genes


def test_cada_gen_queda_con_su_origen():
    genes = unificar_genes(por_patologia=["GLA"], hallazgos_secundarios=["BRCA1"], manuales=["TP53"])
    assert genes == {"GLA": OrigenGen.patologia, "BRCA1": OrigenGen.hallazgo_secundario, "TP53": OrigenGen.manual}


def test_un_gen_de_dos_origenes_no_se_repite_y_queda_el_de_mayor_prioridad():
    genes = unificar_genes(por_patologia=["GLA"], hallazgos_secundarios=["GLA", "BRCA1"], manuales=["GLA", "BRCA1"])
    assert genes == {"GLA": OrigenGen.patologia, "BRCA1": OrigenGen.hallazgo_secundario}


def test_un_gen_repetido_en_el_mismo_origen_queda_una_vez():
    # Dos patologías sospechadas pueden compartir genes.
    assert unificar_genes(por_patologia=["GBA", "SMPD1", "GBA"]) == {"GBA": OrigenGen.patologia, "SMPD1": OrigenGen.patologia}


def test_compara_sin_mayusculas_ni_espacios_y_descarta_vacios():
    genes = unificar_genes(por_patologia=["GLA"], manuales=[" gla ", "TP53", "  "])
    assert genes == {"GLA": OrigenGen.patologia, "TP53": OrigenGen.manual}


def test_conserva_el_simbolo_como_llega():
    # Hay genes con minúsculas en su símbolo oficial: no se pasan a mayúsculas.
    assert unificar_genes(manuales=["C9orf72", "C9ORF72"]) == {"C9orf72": OrigenGen.manual}


def test_excluir_saca_los_genes_ya_pedidos():
    # Re-análisis: los genes de análisis anteriores no se vuelven a pedir.
    genes = unificar_genes(por_patologia=["GAA", "GLA"], manuales=["TP53"], excluir=["gla"])
    assert genes == {"GAA": OrigenGen.patologia, "TP53": OrigenGen.manual}


def test_sin_genes_devuelve_vacio():
    assert unificar_genes() == {}


def test_el_orden_sigue_la_prioridad_y_la_llegada():
    genes = unificar_genes(por_patologia=["B", "A"], hallazgos_secundarios=["C"], manuales=["D"])
    assert list(genes) == ["B", "A", "C", "D"]
