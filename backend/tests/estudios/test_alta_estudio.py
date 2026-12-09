"""Alta del estudio por el médico tratante (escenario "Dar de alta el estudio"), con bioinformática en mock."""
from datetime import date

import pytest
from sqlalchemy import func, select, text

from src.adapters.errors import AdaptadorNoDisponible
from src.core.enums import EstadoEstudio, OrigenGen, RolUsuario
from src.core.estudios import alta as alta_service
from src.core.models import Analisis, Estudio, Gen, Medico, Paciente

OTRO_MEDICO = "otro.medico@exoma.test"
ADMINISTRATIVO = "admin@exoma.test"


@pytest.fixture(autouse=True)
def tablas_vacias(app, db):
    db.execute(text("TRUNCATE estudio, patologia, gen CASCADE"))
    db.commit()


def alta(api, token, paciente, *nombres, patologias):
    cuerpo = {"paciente_id": str(paciente.id), "patologia_ids": [str(patologias[n].id) for n in nombres]}
    return api.client.post("/api/estudios", json=cuerpo, headers={"Authorization": f"Bearer {token}"})


def codigo(r):
    return r.get_json()["error"]["codigo"]


# ---------- Vista previa de genes ----------

def test_la_vista_previa_trae_los_genes_de_cada_patologia_desde_bioinformatica(api, token, patologias):
    ids = f"{patologias['Fabry'].id},{patologias['Gaucher'].id}"
    r = api.get(f"/api/estudios/genes?patologias={ids}", token)
    assert r.status_code == 200
    datos = r.get_json()
    assert [(p["nombre"], p["genes"]) for p in datos["patologias"]] == [("Fabry", ["GLA"]), ("Gaucher", ["GBA1"])]
    assert datos["genes"] == [{"simbolo": "GLA", "origen": "patologia"}, {"simbolo": "GBA1", "origen": "patologia"}]
    assert datos["cantidad_genes"] == 2


@pytest.mark.parametrize("consulta", ["", "?patologias=", "?patologias=no-es-un-id"])
def test_la_vista_previa_pide_patologias_validas(api, token, consulta):
    r = api.get(f"/api/estudios/genes{consulta}", token)
    assert r.status_code == 400


# ---------- Alta ----------

def test_el_estudio_queda_creado_con_su_analisis_patologias_y_genes(api, db, token, crear_paciente, patologias):
    paciente = crear_paciente()
    r = alta(api, token, paciente, "Fabry", "Pompe", patologias=patologias)
    assert r.status_code == 201, r.get_json()
    datos = r.get_json()
    assert datos["estado"] == "creado"
    assert datos["patologias"] == ["Fabry", "Pompe"]
    assert datos["genes"] == [{"simbolo": "GAA", "origen": "patologia"}, {"simbolo": "GLA", "origen": "patologia"}]
    assert datos["cantidad_genes"] == 2

    estudio = db.get(Estudio, datos["id"])
    assert estudio.estado == EstadoEstudio.creado
    assert estudio.paciente_id == paciente.id
    [analisis] = estudio.analisis
    assert analisis.numero == 1 and not analisis.incluye_hallazgos_secundarios
    assert {ag.origen for ag in analisis.genes} == {OrigenGen.patologia}


def test_los_genes_se_traen_del_modulo_y_no_del_pedido(api, token, crear_paciente, patologias):
    paciente = crear_paciente()
    r = api.client.post("/api/estudios", json={
        "paciente_id": str(paciente.id), "patologia_ids": [str(patologias["Fabry"].id)], "genes": ["INVENTADO"],
    }, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201
    assert [g["simbolo"] for g in r.get_json()["genes"]] == ["GLA"]


def test_un_gen_compartido_por_dos_patologias_no_se_repite(api, db, token, crear_paciente, patologias, monkeypatch):
    class Compartido:
        def genes_por_patologia(self, patologia):
            return {"Fabry": ["GLA", "COMUN"], "Pompe": ["GAA", "COMUN"]}[patologia]

    monkeypatch.setattr(alta_service, "get_bioinformatica", Compartido)
    r = alta(api, token, crear_paciente(), "Fabry", "Pompe", patologias=patologias)
    assert r.status_code == 201
    assert [g["simbolo"] for g in r.get_json()["genes"]] == ["COMUN", "GAA", "GLA"]


def test_los_genes_quedan_en_la_cache_local_sin_duplicarse(api, db, token, crear_paciente, patologias):
    alta(api, token, crear_paciente(), "Fabry", patologias=patologias)
    db.execute(text("UPDATE estudio SET estado = 'finalizado'"))
    db.commit()
    otro = crear_paciente()
    assert alta(api, token, otro, "Fabry", patologias=patologias).status_code == 201
    assert db.scalar(select(func.count()).select_from(Gen).where(Gen.simbolo == "GLA")) == 1


def test_el_estudio_aparece_pendiente_de_presupuesto_para_el_administrativo(api, crear_usuario, token, crear_paciente,
                                                                           patologias):
    r = alta(api, token, crear_paciente(), "Fabry", patologias=patologias)
    crear_usuario(rol=RolUsuario.administrativo, correo=ADMINISTRATIVO)
    pendientes = api.get("/api/presupuestos/pendientes", api.token(correo=ADMINISTRATIVO)).get_json()["estudios"]
    assert [p["estudio_id"] for p in pendientes] == [r.get_json()["id"]]


# ---------- Reglas ----------

def test_no_se_da_de_alta_si_el_paciente_tiene_un_estudio_sin_finalizar(api, db, token, crear_paciente, patologias):
    paciente = crear_paciente()
    assert alta(api, token, paciente, "Fabry", patologias=patologias).status_code == 201
    r = alta(api, token, paciente, "Pompe", patologias=patologias)
    assert r.status_code == 409 and codigo(r) == "ESTUDIO_EN_CURSO"
    assert db.scalar(select(func.count()).select_from(Estudio)) == 1


def test_con_el_estudio_anterior_finalizado_se_puede_dar_de_alta_otro(api, db, token, crear_paciente, patologias):
    paciente = crear_paciente()
    alta(api, token, paciente, "Fabry", patologias=patologias)
    db.execute(text("UPDATE estudio SET estado = 'finalizado'"))
    db.commit()
    assert alta(api, token, paciente, "Pompe", patologias=patologias).status_code == 201


def test_un_medico_no_da_de_alta_estudios_de_pacientes_ajenos(api, db, crear_usuario, token, crear_paciente,
                                                              patologias):
    otro = crear_usuario(rol=RolUsuario.medico, correo=OTRO_MEDICO)
    db.add(Medico(usuario_id=otro.id, matricula="MP-0002"))
    db.commit()
    ajeno = crear_paciente(medico_alta=otro)
    r = alta(api, token, ajeno, "Fabry", patologias=patologias)
    assert r.status_code == 404 and codigo(r) == "PACIENTE_NO_ENCONTRADO"


def test_solo_el_medico_tratante_accede(api, crear_usuario, crear_paciente, patologias):
    paciente = crear_paciente()
    crear_usuario(rol=RolUsuario.administrativo, correo=ADMINISTRATIVO)
    admin = api.token(correo=ADMINISTRATIVO)
    assert alta(api, admin, paciente, "Fabry", patologias=patologias).status_code == 403
    assert api.get(f"/api/estudios/genes?patologias={patologias['Fabry'].id}", admin).status_code == 403


@pytest.mark.parametrize("cuerpo,campo", [
    ({"patologia_ids": []}, "paciente_id"),
    ({"paciente_id": "no-es-un-id", "patologia_ids": ["x"]}, "paciente_id"),
    ({"paciente_id": "00000000-0000-0000-0000-000000000000"}, "patologia_ids"),
])
def test_valida_los_datos(api, token, cuerpo, campo):
    r = api.client.post("/api/estudios", json=cuerpo, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 400
    assert campo in [c["campo"] for c in r.get_json()["error"]["detalle"]["campos"]]


def test_patologia_inexistente_da_404(api, token, crear_paciente):
    r = api.client.post("/api/estudios", json={
        "paciente_id": str(crear_paciente().id), "patologia_ids": ["00000000-0000-0000-0000-000000000000"],
    }, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 404 and codigo(r) == "PATOLOGIA_NO_ENCONTRADA"


def test_sin_genes_en_bioinformatica_no_se_crea(api, db, token, crear_paciente, patologias, monkeypatch):
    class SinGenes:
        def genes_por_patologia(self, patologia):
            return []

    monkeypatch.setattr(alta_service, "get_bioinformatica", SinGenes)
    r = alta(api, token, crear_paciente(), "Fabry", patologias=patologias)
    assert r.status_code == 409 and codigo(r) == "SIN_GENES"
    assert db.scalar(select(func.count()).select_from(Estudio)) == 0


def test_si_bioinformatica_no_responde_da_503_y_no_queda_nada(api, db, token, crear_paciente, patologias, monkeypatch):
    class Caido:
        def genes_por_patologia(self, patologia):
            raise AdaptadorNoDisponible("bioinformatica")

    monkeypatch.setattr(alta_service, "get_bioinformatica", Caido)
    r = alta(api, token, crear_paciente(), "Fabry", patologias=patologias)
    assert r.status_code == 503
    assert db.scalar(select(func.count()).select_from(Estudio)) == 0
    assert db.scalar(select(func.count()).select_from(Analisis)) == 0


# ---------- Pompe urgente ----------
# Alta el 5/12/2026: menor de 4 meses = nacido después del 5/8; menor de 5 = después del 5/7.
HOY = date(2026, 12, 5)


def alta_directa(db, medico, paciente, nombres, patologias, pompe_urgente=False):
    datos = {"paciente_id": str(paciente.id), "patologia_ids": [str(patologias[n].id) for n in nombres],
             "pompe_urgente": pompe_urgente, "hallazgos_secundarios": [], "genes_manuales": []}
    return alta_service.dar_de_alta(db, datos, medico, hoy=HOY)


@pytest.mark.parametrize("nacimiento,nombres,regla", [
    (date(2026, 9, 1), ["Pompe"], "automatico"),          # 3 meses
    (date(2026, 8, 6), ["Pompe", "Fabry"], "automatico"),  # un día antes de cumplir 4
    (date(2026, 8, 5), ["Pompe"], "opcional"),            # cumple 4 meses justo hoy
    (date(2026, 7, 6), ["Pompe"], "opcional"),            # un día antes de cumplir 5
    (date(2026, 7, 5), ["Pompe"], "no"),                  # cumple 5 meses hoy
    (date(1990, 1, 1), ["Pompe"], "no"),                  # adulto
    (date(2026, 9, 1), ["Fabry"], "no"),                  # bebé sin sospecha de Pompe
])
def test_regla_del_pompe_urgente(db, crear_paciente, patologias, medico, nacimiento, nombres, regla):
    paciente = db.get(Paciente, crear_paciente(nacimiento=nacimiento).id)
    assert alta_service.regla_pompe_urgente([patologias[n] for n in nombres], paciente, HOY) == regla


def test_menor_de_4_meses_es_urgente_aunque_el_medico_no_lo_marque(db, medico, crear_paciente, patologias):
    bebe = crear_paciente(nacimiento=date(2026, 9, 1))
    assert alta_directa(db, medico, bebe, ["Pompe"], patologias, pompe_urgente=False).es_pompe_urgente


@pytest.mark.parametrize("elige", [True, False])
def test_entre_4_y_5_meses_decide_el_medico(db, medico, crear_paciente, patologias, elige):
    bebe = crear_paciente(nacimiento=date(2026, 8, 5))
    assert alta_directa(db, medico, bebe, ["Pompe"], patologias, pompe_urgente=elige).es_pompe_urgente is elige


@pytest.mark.parametrize("nacimiento,nombres", [(date(2026, 7, 5), ["Pompe"]), (date(2026, 9, 1), ["Fabry"])])
def test_marcarlo_cuando_no_corresponde_da_400_y_no_crea_nada(api, db, token, crear_paciente, patologias,
                                                             nacimiento, nombres):
    paciente = crear_paciente(nacimiento=nacimiento)
    r = api.client.post("/api/estudios", json={
        "paciente_id": str(paciente.id), "patologia_ids": [str(patologias[n].id) for n in nombres], "pompe_urgente": True,
    }, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 400
    assert [c["campo"] for c in r.get_json()["error"]["detalle"]["campos"]] == ["pompe_urgente"]
    assert db.scalar(select(func.count()).select_from(Estudio)) == 0


def test_pompe_urgente_tiene_que_ser_booleano(api, token, crear_paciente, patologias):
    r = api.client.post("/api/estudios", json={
        "paciente_id": str(crear_paciente().id), "patologia_ids": [str(patologias["Pompe"].id)], "pompe_urgente": "si",
    }, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 400


def test_la_vista_previa_con_paciente_indica_la_regla(api, token, crear_paciente, patologias):
    adulto = crear_paciente()
    r = api.get(f"/api/estudios/genes?patologias={patologias['Pompe'].id}&paciente={adulto.id}", token)
    assert r.status_code == 200 and r.get_json()["pompe_urgente"] == "no"
    sin_paciente = api.get(f"/api/estudios/genes?patologias={patologias['Pompe'].id}", token).get_json()
    assert "pompe_urgente" not in sin_paciente


def test_la_vista_previa_no_muestra_pacientes_ajenos(api, db, crear_usuario, token, crear_paciente, patologias):
    otro = crear_usuario(rol=RolUsuario.medico, correo=OTRO_MEDICO)
    db.add(Medico(usuario_id=otro.id, matricula="MP-0002"))
    db.commit()
    ajeno = crear_paciente(medico_alta=otro)
    r = api.get(f"/api/estudios/genes?patologias={patologias['Pompe'].id}&paciente={ajeno.id}", token)
    assert r.status_code == 404


# ---------- Listado de pacientes ----------

def test_el_listado_indica_que_pacientes_tienen_un_estudio_en_curso(api, db, token, crear_paciente, patologias):
    con, sin, finalizado = crear_paciente(), crear_paciente(), crear_paciente()
    alta(api, token, con, "Fabry", patologias=patologias)
    alta(api, token, finalizado, "Fabry", patologias=patologias)
    db.execute(text("UPDATE estudio SET estado = 'finalizado' WHERE paciente_id = :id"), {"id": finalizado.id})
    db.commit()
    pacientes = {p["id"]: p["tiene_estudio_en_curso"] for p in api.get("/api/pacientes", token).get_json()["pacientes"]}
    assert pacientes == {str(con.id): True, str(sin.id): False, str(finalizado.id): False}


# ---------- Hallazgos secundarios y genes manuales (#18) ----------

def alta_con(api, token, paciente, patologias, nombres=("Fabry",), **extra):
    cuerpo = {"paciente_id": str(paciente.id), "patologia_ids": [str(patologias[n].id) for n in nombres], **extra}
    return api.client.post("/api/estudios", json=cuerpo, headers={"Authorization": f"Bearer {token}"})


def test_se_suman_solo_los_genes_de_hallazgos_elegidos_y_queda_marcado(api, db, token, crear_paciente, patologias):
    r = alta_con(api, token, crear_paciente(), patologias, hallazgos_secundarios=["brca1", "TP53"])
    assert r.status_code == 201, r.get_json()
    datos = r.get_json()
    assert datos["incluye_hallazgos_secundarios"] is True
    assert datos["genes"] == [
        {"simbolo": "BRCA1", "origen": "hallazgo_secundario"}, {"simbolo": "GLA", "origen": "patologia"},
        {"simbolo": "TP53", "origen": "hallazgo_secundario"},
    ]
    assert db.get(Estudio, datos["id"]).analisis[0].incluye_hallazgos_secundarios


def test_sin_hallazgos_no_se_suman(api, token, crear_paciente, patologias):
    datos = alta_con(api, token, crear_paciente(), patologias, hallazgos_secundarios=[]).get_json()
    assert datos["incluye_hallazgos_secundarios"] is False
    assert [g["simbolo"] for g in datos["genes"]] == ["GLA"]


def test_un_gen_que_no_es_de_hallazgos_secundarios_da_400_y_no_crea_nada(api, db, token, crear_paciente, patologias):
    r = alta_con(api, token, crear_paciente(), patologias, hallazgos_secundarios=["BRCA1", "CFTR"])
    assert r.status_code == 400
    [campo] = r.get_json()["error"]["detalle"]["campos"]
    assert campo["campo"] == "hallazgos_secundarios[1]" and "CFTR" in campo["problema"]
    assert db.scalar(select(func.count()).select_from(Estudio)) == 0


def test_un_gen_de_hallazgos_secundarios_no_se_puede_agregar_a_mano(api, db, token, crear_paciente, patologias):
    r = alta_con(api, token, crear_paciente(), patologias, genes_manuales=["CFTR", "brca2"])
    assert r.status_code == 400
    [campo] = r.get_json()["error"]["detalle"]["campos"]
    assert campo["campo"] == "genes_manuales[1]" and "hallazgos secundarios" in campo["problema"]
    assert db.scalar(select(func.count()).select_from(Estudio)) == 0


def test_lista_de_genes_de_hallazgos_secundarios(api, token, crear_usuario):
    from src.adapters.bioinformatica.mock import GENES_HALLAZGOS_SECUNDARIOS
    r = api.get("/api/genes/hallazgos-secundarios", token)
    assert r.status_code == 200 and r.get_json()["genes"] == list(GENES_HALLAZGOS_SECUNDARIOS)
    crear_usuario(rol=RolUsuario.administrativo, correo=ADMINISTRATIVO)
    assert api.get("/api/genes/hallazgos-secundarios", api.token(correo=ADMINISTRATIVO)).status_code == 403


def test_los_genes_manuales_quedan_como_manuales_y_escritos_como_en_bioinformatica(api, token, crear_paciente,
                                                                                  patologias):
    r = alta_con(api, token, crear_paciente(), patologias, genes_manuales=["cftr", "C9ORF72"])
    assert r.status_code == 201, r.get_json()
    assert r.get_json()["genes"] == [
        {"simbolo": "C9orf72", "origen": "manual"}, {"simbolo": "CFTR", "origen": "manual"},
        {"simbolo": "GLA", "origen": "patologia"},
    ]


def test_un_gen_manual_que_ya_viene_por_la_patologia_no_se_repite(api, token, crear_paciente, patologias):
    datos = alta_con(api, token, crear_paciente(), patologias, genes_manuales=["gla"]).get_json()
    assert datos["genes"] == [{"simbolo": "GLA", "origen": "patologia"}]


def test_un_gen_manual_que_no_existe_da_400_y_no_crea_nada(api, db, token, crear_paciente, patologias):
    r = alta_con(api, token, crear_paciente(), patologias, genes_manuales=["CFTR", "NOEXISTE"])
    assert r.status_code == 400
    [campo] = r.get_json()["error"]["detalle"]["campos"]
    assert campo["campo"] == "genes_manuales[1]" and "NOEXISTE" in campo["problema"]
    assert db.scalar(select(func.count()).select_from(Estudio)) == 0


@pytest.mark.parametrize("extra,campo", [
    ({"genes_manuales": "CFTR"}, "genes_manuales"),
    ({"genes_manuales": ["GL_A"]}, "genes_manuales[0]"),
    ({"genes_manuales": [f"G{i}" for i in range(51)]}, "genes_manuales"),
    ({"hallazgos_secundarios": True}, "hallazgos_secundarios"),
    ({"hallazgos_secundarios": ["BR CA1"]}, "hallazgos_secundarios[0]"),
])
def test_valida_hallazgos_y_genes_manuales(api, token, crear_paciente, patologias, extra, campo):
    r = alta_con(api, token, crear_paciente(), patologias, **extra)
    assert r.status_code == 400
    assert campo in [c["campo"] for c in r.get_json()["error"]["detalle"]["campos"]]


def test_la_vista_previa_muestra_cada_origen_el_total_y_el_monto(api, token, patologias):
    consulta = f"patologias={patologias['Fabry'].id}&hallazgos=BRCA1,BRCA2,TP53,LDLR,TTR&manuales=CFTR,gla"
    r = api.get(f"/api/estudios/genes?{consulta}", token)
    assert r.status_code == 200, r.get_json()
    datos = r.get_json()
    assert datos["hallazgos_secundarios"] == ["BRCA1", "BRCA2", "TP53", "LDLR", "TTR"]
    assert datos["genes_manuales"] == ["CFTR", "GLA"]
    total = 1 + 5 + 1  # GLA (patología), 5 de hallazgos, CFTR (GLA manual no se repite)
    assert datos["cantidad_genes"] == total
    assert datos["monto_estimado"] == str(500 + 30 * (total - 5)) + ".00"


def test_la_vista_previa_con_hasta_5_genes_cuesta_el_precio_base(api, token, patologias):
    datos = api.get(f"/api/estudios/genes?patologias={patologias['Fabry'].id}", token).get_json()
    assert datos["monto_estimado"] == "500.00"


def test_la_vista_previa_rechaza_genes_manuales_inexistentes(api, token, patologias):
    r = api.get(f"/api/estudios/genes?patologias={patologias['Fabry'].id}&manuales=NOEXISTE", token)
    assert r.status_code == 400


def test_buscar_genes(api, token):
    assert api.get("/api/genes?q=ga", token).get_json()["genes"] == ["GAA", "GAB1", "GAB2", "GALC"]


@pytest.mark.parametrize("q", ["", "g", "G_", "G%25"])
def test_buscar_genes_corto_o_con_comodines_no_consulta(api, token, q, monkeypatch):
    def no_llamar():
        raise AssertionError("no tenía que consultar a bioinformática")

    import src.web.controllers.estudios as controlador
    monkeypatch.setattr(controlador, "get_bioinformatica", no_llamar)
    r = api.get(f"/api/genes?q={q}", token)
    assert r.status_code == 200 and r.get_json()["genes"] == []


def test_buscar_genes_solo_medico(api, crear_usuario):
    crear_usuario(rol=RolUsuario.administrativo, correo=ADMINISTRATIVO)
    assert api.get("/api/genes?q=ga", api.token(correo=ADMINISTRATIVO)).status_code == 403
