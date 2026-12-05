"""Carga de variantes por gen y confirmación del análisis (parte D)."""
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from src.adapters import RespuestaInvalida
from src.core.enums import ClasificacionVariante as C
from src.core.enums import EstadoEstudio, OrigenGen, ResultadoAnalisis
from src.core.models import Analisis, AnalisisGen, AnalisisVariante, Estudio, Gen

EN_BANDEJA = EstadoEstudio.en_analisis_bioinformatica
EN_ANALISIS = EstadoEstudio.en_analisis_de_un_bioinformatico

# Códigos del mock de Apigen
GLA_PATOGENICA = "GLA:c.644A>G"
GLA_VUS = "GLA:c.427G>A"
GLA_BENIGNA = "GLA:c.937G>T"
BRCA1_PATOGENICA = "BRCA1:c.68_69del"


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def codigo_error(respuesta):
    return respuesta.get_json()["error"]["codigo"]


def agregar_gen(db, analisis_id, simbolo, origen=OrigenGen.patologia) -> str:
    gen = db.scalar(select(Gen).where(Gen.simbolo == simbolo))
    if gen is None:
        gen = Gen(simbolo=simbolo)
        db.add(gen)
        db.flush()
    db.add(AnalisisGen(analisis_id=analisis_id, gen_id=gen.id, origen=origen))
    db.commit()
    return str(gen.id)


@pytest.fixture
def caso(api, db, bio, crear_estudio_en):
    """Análisis tomado por `bio`, con el gen GLA pedido."""
    estudio = crear_estudio_en(EN_BANDEJA)
    analisis_id = estudio.analisis[0].id
    gla = agregar_gen(db, analisis_id, "GLA")
    r = api.client.post(f"/api/analisis/{analisis_id}/tomar", headers=auth(bio))
    assert r.status_code == 200, r.get_json()
    return SimpleNamespace(estudio_id=estudio.id, analisis_id=str(analisis_id), gla=gla)


def registrar(api, token, analisis_id, gen_id, codigos):
    return api.client.put(f"/api/analisis/{analisis_id}/genes/{gen_id}/variantes",
                          json={"variantes": codigos}, headers=auth(token))


def confirmar(api, token, analisis_id):
    return api.client.post(f"/api/analisis/{analisis_id}/confirmar", headers=auth(token))


def guardadas(db, analisis_id, gen_id) -> dict[str, C]:
    db.expire_all()
    filas = db.scalars(select(AnalisisVariante).where(
        AnalisisVariante.analisis_id == uuid.UUID(analisis_id), AnalisisVariante.gen_id == uuid.UUID(gen_id)))
    return {v.variante_codigo: v.clasificacion for v in filas}


# --- Registrar variantes ---

def test_registrar_guarda_las_variantes_con_la_clasificacion_del_modulo(api, db, bio, caso):
    r = registrar(api, bio, caso.analisis_id, caso.gla, [GLA_PATOGENICA, GLA_VUS])
    assert r.status_code == 204
    assert guardadas(db, caso.analisis_id, caso.gla) == {GLA_PATOGENICA: C.patogenica, GLA_VUS: C.vus}


def test_registrar_de_nuevo_reemplaza_lo_anterior_de_ese_gen(api, db, bio, caso):
    registrar(api, bio, caso.analisis_id, caso.gla, [GLA_PATOGENICA, GLA_VUS])
    registrar(api, bio, caso.analisis_id, caso.gla, [GLA_BENIGNA])
    assert guardadas(db, caso.analisis_id, caso.gla) == {GLA_BENIGNA: C.benigna}


def test_registrar_un_gen_no_toca_las_variantes_de_los_otros(api, db, bio, caso):
    brca1 = agregar_gen(db, uuid.UUID(caso.analisis_id), "BRCA1", OrigenGen.hallazgo_secundario)
    registrar(api, bio, caso.analisis_id, brca1, [BRCA1_PATOGENICA])
    registrar(api, bio, caso.analisis_id, caso.gla, [GLA_VUS])
    assert guardadas(db, caso.analisis_id, brca1) == {BRCA1_PATOGENICA: C.patogenica}


def test_lista_vacia_deja_el_gen_sin_variantes(api, db, bio, caso):
    registrar(api, bio, caso.analisis_id, caso.gla, [GLA_PATOGENICA])
    assert registrar(api, bio, caso.analisis_id, caso.gla, []).status_code == 204
    assert guardadas(db, caso.analisis_id, caso.gla) == {}


def test_los_codigos_repetidos_se_guardan_una_sola_vez(api, db, bio, caso):
    assert registrar(api, bio, caso.analisis_id, caso.gla, [GLA_VUS, GLA_VUS]).status_code == 204
    assert guardadas(db, caso.analisis_id, caso.gla) == {GLA_VUS: C.vus}


def test_una_variante_que_no_existe_para_el_gen_da_400_y_no_guarda_nada(api, db, bio, caso):
    r = registrar(api, bio, caso.analisis_id, caso.gla, [GLA_PATOGENICA, "GLA:c.999A>T"])
    assert r.status_code == 400
    assert guardadas(db, caso.analisis_id, caso.gla) == {}


def test_una_variante_de_otro_gen_no_vale(api, bio, caso):
    assert registrar(api, bio, caso.analisis_id, caso.gla, [BRCA1_PATOGENICA]).status_code == 400


def test_un_gen_que_no_se_pidio_en_el_analisis_da_404(api, bio, caso):
    r = registrar(api, bio, caso.analisis_id, str(uuid.uuid4()), [GLA_VUS])
    assert r.status_code == 404
    assert codigo_error(r) == "GEN_NO_ENCONTRADO"


@pytest.mark.parametrize("cuerpo", [{}, {"variantes": "GLA"}, {"variantes": [1, 2]}])
def test_el_cuerpo_invalido_da_400(api, bio, caso, cuerpo):
    r = api.client.put(f"/api/analisis/{caso.analisis_id}/genes/{caso.gla}/variantes",
                       json=cuerpo, headers=auth(bio))
    assert r.status_code == 400
    assert codigo_error(r) == "DATOS_INVALIDOS"


def test_el_analisis_de_otro_bioinformatico_da_404(api, otro_bio, caso):
    r = registrar(api, otro_bio, caso.analisis_id, caso.gla, [GLA_VUS])
    assert r.status_code == 404
    assert codigo_error(r) == "ANALISIS_NO_ENCONTRADO"


def test_no_se_registra_si_el_estudio_ya_no_esta_en_analisis(api, db, bio, caso):
    db.get(Estudio, caso.estudio_id).estado = EstadoEstudio.finalizado
    db.commit()
    r = registrar(api, bio, caso.analisis_id, caso.gla, [GLA_VUS])
    assert r.status_code == 409
    assert codigo_error(r) == "ESTADO_INVALIDO"


def test_si_el_modulo_esta_caido_da_503_y_no_cambia_nada(api, db, bio, caso, monkeypatch):
    registrar(api, bio, caso.analisis_id, caso.gla, [GLA_PATOGENICA])

    class ModuloCaido:
        def variantes_por_gen(self, gen):
            raise RespuestaInvalida("BIOINFORMATICA", {"motivo": "prueba"})

    monkeypatch.setattr("src.core.analisis.service.get_bioinformatica", lambda: ModuloCaido())
    r = registrar(api, bio, caso.analisis_id, caso.gla, [])
    assert r.status_code == 503
    assert codigo_error(r) == "BIOINFORMATICA_NO_DISPONIBLE"
    assert guardadas(db, caso.analisis_id, caso.gla) == {GLA_PATOGENICA: C.patogenica}


# --- Listar variantes del gen ---

def test_listar_marca_las_variantes_ya_registradas(api, bio, caso):
    registrar(api, bio, caso.analisis_id, caso.gla, [GLA_VUS])
    r = api.get(f"/api/analisis/{caso.analisis_id}/genes/{caso.gla}/variantes", bio)
    assert r.status_code == 200
    por_codigo = {v["codigo"]: v for v in r.get_json()["variantes"]}
    assert set(por_codigo) == {GLA_PATOGENICA, GLA_VUS, GLA_BENIGNA}
    assert por_codigo[GLA_VUS]["registrada"] is True
    assert por_codigo[GLA_PATOGENICA]["registrada"] is False
    assert por_codigo[GLA_PATOGENICA]["clasificacion"] == "patogenica"


def test_mios_trae_los_genes_con_su_cantidad_de_variantes(api, bio, caso):
    registrar(api, bio, caso.analisis_id, caso.gla, [GLA_PATOGENICA, GLA_VUS])
    [mio] = api.get("/api/analisis/mios", bio).get_json()["analisis"]
    gla = next(g for g in mio["genes"] if g["simbolo"] == "GLA")
    assert (gla["gen_id"], gla["origen"], gla["variantes_registradas"]) == (caso.gla, "patologia", 2)


# --- Confirmar ---

def resultado(db, analisis_id):
    db.expire_all()
    return db.get(Analisis, uuid.UUID(analisis_id)).resultado


def test_con_una_patogenica_el_resultado_es_positivo(api, db, bio, caso):
    registrar(api, bio, caso.analisis_id, caso.gla, [GLA_PATOGENICA, GLA_BENIGNA])
    r = confirmar(api, bio, caso.analisis_id)
    assert r.status_code == 200
    assert r.get_json()["resultado"] == "positivo"
    assert resultado(db, caso.analisis_id) == ResultadoAnalisis.positivo


def test_la_patogenica_cuenta_aunque_este_en_un_hallazgo_secundario(api, db, bio, caso):
    brca1 = agregar_gen(db, uuid.UUID(caso.analisis_id), "BRCA1", OrigenGen.hallazgo_secundario)
    registrar(api, bio, caso.analisis_id, brca1, [BRCA1_PATOGENICA])
    assert confirmar(api, bio, caso.analisis_id).get_json()["resultado"] == "positivo"


def test_sin_patogenicas_el_resultado_es_negativo(api, db, bio, caso):
    registrar(api, bio, caso.analisis_id, caso.gla, [GLA_VUS, GLA_BENIGNA])
    assert confirmar(api, bio, caso.analisis_id).get_json()["resultado"] == "negativo"
    assert resultado(db, caso.analisis_id) == ResultadoAnalisis.negativo


def test_sin_ninguna_variante_registrada_el_resultado_es_negativo(api, bio, caso):
    assert confirmar(api, bio, caso.analisis_id).get_json()["resultado"] == "negativo"


def test_confirmar_finaliza_el_estudio(api, db, bio, caso):
    confirmar(api, bio, caso.analisis_id)
    db.expire_all()
    assert db.get(Estudio, caso.estudio_id).estado == EstadoEstudio.finalizado


def test_confirmar_dos_veces_da_409(api, bio, caso):
    confirmar(api, bio, caso.analisis_id)
    r = confirmar(api, bio, caso.analisis_id)
    assert r.status_code == 409
    assert codigo_error(r) == "ANALISIS_YA_CONFIRMADO"


def test_despues_de_confirmar_no_se_pueden_registrar_variantes(api, bio, caso):
    confirmar(api, bio, caso.analisis_id)
    r = registrar(api, bio, caso.analisis_id, caso.gla, [GLA_PATOGENICA])
    assert r.status_code == 409
    assert codigo_error(r) == "ANALISIS_YA_CONFIRMADO"


def test_confirmar_el_analisis_de_otro_da_404_y_no_lo_cierra(api, db, bio, otro_bio, caso):
    r = confirmar(api, otro_bio, caso.analisis_id)
    assert r.status_code == 404
    assert resultado(db, caso.analisis_id) is None


def test_un_analisis_confirmado_sale_de_mis_analisis(api, bio, caso):
    confirmar(api, bio, caso.analisis_id)
    assert api.get("/api/analisis/mios", bio).get_json()["analisis"] == []


# --- Permisos ---

def test_solo_el_bioinformatico_carga_y_confirma(api, admin, caso):
    assert registrar(api, admin, caso.analisis_id, caso.gla, [GLA_VUS]).status_code == 403
    assert confirmar(api, admin, caso.analisis_id).status_code == 403
    assert api.get(f"/api/analisis/{caso.analisis_id}/genes/{caso.gla}/variantes", admin).status_code == 403