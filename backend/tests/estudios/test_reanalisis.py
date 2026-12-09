"""Re-análisis de un estudio Finalizado (escenario "Solicitar el re-análisis de un estudio"), con bioinformática en mock."""
from datetime import date

import pytest
from sqlalchemy import func, select, text

from src.adapters.errors import AdaptadorNoDisponible
from src.core.avisos.models import Aviso
from src.core.enums import EstadoEstudio, OrigenGen, ResultadoAnalisis, RolUsuario, TipoAviso
from src.core.estudios import alta as alta_service
from src.core.estudios import reanalisis as reanalisis_service
from src.core.models import Analisis, Estudio, EstudioHistorialEstado, Medico

OTRO_MEDICO = "otro.medico@exoma.test"
BIOINFORMATICO = "bio@exoma.test"


@pytest.fixture(autouse=True)
def tablas_vacias(app, db):
    db.execute(text("TRUNCATE estudio, patologia, gen, aviso CASCADE"))
    db.commit()


@pytest.fixture
def bioinformatico(crear_usuario):
    return crear_usuario(rol=RolUsuario.bioinformatico, correo=BIOINFORMATICO)


@pytest.fixture
def finalizado(db, medico, crear_paciente, patologias):
    """Estudio de Fabry (GLA) ya analizado: negativo y Finalizado."""
    def _crear(nombres=("Fabry",), hallazgos=(), nacimiento=date(1990, 1, 1)):
        paciente = crear_paciente(nacimiento=nacimiento)
        datos = {"paciente_id": str(paciente.id), "patologia_ids": [str(patologias[n].id) for n in nombres],
                 "pompe_urgente": False, "hallazgos_secundarios": list(hallazgos), "genes_manuales": []}
        estudio = alta_service.dar_de_alta(db, datos, medico, hoy=date(2026, 1, 1))
        estudio.estado = EstadoEstudio.finalizado
        estudio.analisis[0].resultado = ResultadoAnalisis.negativo
        estudio.analisis[0].informe_url = "informe-1.pdf"
        db.commit()
        return estudio

    return _crear


def pedir(api, token, estudio, **cuerpo):
    return api.client.post(f"/api/estudios/{estudio.id}/reanalisis", json=cuerpo,
                           headers={"Authorization": f"Bearer {token}"})


def ids(patologias, *nombres):
    return [str(patologias[n].id) for n in nombres]


def codigo(r):
    return r.get_json()["error"]["codigo"]


# ---------- Pedido ----------

def test_suma_un_analisis_al_mismo_estudio_y_lo_pasa_a_bioinformatica(api, db, token, finalizado, patologias):
    estudio = finalizado()
    r = pedir(api, token, estudio, patologia_ids=ids(patologias, "Mucopolisacaridosis 1"))
    assert r.status_code == 201, r.get_json()
    datos = r.get_json()
    assert datos["numero"] == 2 and datos["estudio_id"] == str(estudio.id)
    assert datos["estado"] == "en_analisis_bioinformatica"
    assert datos["patologias"] == ["Mucopolisacaridosis 1"]
    assert datos["genes"] == [{"simbolo": "IDUA", "origen": "patologia"}]

    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Estudio)) == 1  # no se crea otro estudio
    estudio = db.get(Estudio, estudio.id)
    assert estudio.estado == EstadoEstudio.en_analisis_bioinformatica
    nuevo = estudio.analisis[1]
    assert nuevo.bioinformatico_id is None and nuevo.resultado is None  # queda en la bandeja de bioinformática


def test_el_analisis_anterior_se_conserva(api, db, token, finalizado, patologias):
    estudio = finalizado()
    pedir(api, token, estudio, patologia_ids=ids(patologias, "Gaucher"))
    db.expire_all()
    original = db.scalar(select(Analisis).where(Analisis.estudio_id == estudio.id, Analisis.numero == 1))
    assert original.resultado == ResultadoAnalisis.negativo and original.informe_url == "informe-1.pdf"
    assert [ag.gen.simbolo for ag in original.genes] == ["GLA"]


def test_queda_en_el_historial_de_estados(api, db, token, medico, finalizado, patologias):
    estudio = finalizado()
    pedir(api, token, estudio, patologia_ids=ids(patologias, "Gaucher"))
    ultimo = db.scalars(select(EstudioHistorialEstado).where(EstudioHistorialEstado.estudio_id == estudio.id)
                        .order_by(EstudioHistorialEstado.created_at.desc())).first()
    assert (ultimo.estado_anterior, ultimo.estado_nuevo) == (EstadoEstudio.finalizado, EstadoEstudio.en_analisis_bioinformatica)
    assert ultimo.usuario_id == medico.id


def test_avisa_a_los_bioinformaticos_con_mail(api, db, mail, token, bioinformatico, finalizado, patologias):
    estudio = finalizado()
    pedir(api, token, estudio, patologia_ids=ids(patologias, "Gaucher"))
    [aviso] = db.scalars(select(Aviso).where(Aviso.usuario_id == bioinformatico.id)).all()
    assert aviso.tipo == TipoAviso.resultado_para_analizar and aviso.estudio_id == estudio.id
    assert [m.destino for m in mail.enviados if m.asunto == aviso.titulo] == [BIOINFORMATICO]


def test_los_genes_ya_analizados_no_se_vuelven_a_pedir(api, db, token, finalizado, patologias):
    estudio = finalizado()
    r = pedir(api, token, estudio, patologia_ids=ids(patologias, "Gaucher"), genes_manuales=["gla", "CFTR"])
    assert r.status_code == 201
    assert r.get_json()["genes"] == [{"simbolo": "CFTR", "origen": "manual"}, {"simbolo": "GBA1", "origen": "patologia"}]


def test_solo_genes_manuales_alcanza(api, token, finalizado):
    r = pedir(api, token, finalizado(), genes_manuales=["CFTR"])
    assert r.status_code == 201
    assert r.get_json()["patologias"] == [] and r.get_json()["genes"] == [{"simbolo": "CFTR", "origen": "manual"}]


def test_se_piden_los_genes_de_hallazgos_elegidos(api, token, finalizado):
    r = pedir(api, token, finalizado(), hallazgos_secundarios=["BRCA1", "TP53"])
    assert r.status_code == 201
    assert r.get_json()["incluye_hallazgos_secundarios"] is True
    assert r.get_json()["genes"] == [{"simbolo": "BRCA1", "origen": "hallazgo_secundario"},
                                     {"simbolo": "TP53", "origen": "hallazgo_secundario"}]


def test_los_hallazgos_ya_analizados_no_se_vuelven_a_pedir_y_se_pueden_sumar_otros(api, db, token, finalizado):
    estudio = finalizado(hallazgos=["BRCA1"])
    r = pedir(api, token, estudio, hallazgos_secundarios=["BRCA1", "TP53"])
    assert r.status_code == 201, r.get_json()
    assert r.get_json()["genes"] == [{"simbolo": "TP53", "origen": "hallazgo_secundario"}]


def test_un_gen_que_no_es_de_hallazgos_da_400(api, db, token, finalizado):
    estudio = finalizado()
    r = pedir(api, token, estudio, hallazgos_secundarios=["CFTR"])
    assert r.status_code == 400
    assert r.get_json()["error"]["detalle"]["campos"][0]["campo"] == "hallazgos_secundarios[0]"
    assert len(db.get(Estudio, estudio.id).analisis) == 1


def test_un_gen_de_hallazgos_no_se_pide_a_mano(api, token, finalizado):
    r = pedir(api, token, finalizado(), genes_manuales=["BRCA1"])
    assert r.status_code == 400
    assert r.get_json()["error"]["detalle"]["campos"][0]["campo"] == "genes_manuales[0]"


def test_una_patologia_ya_analizada_da_400(api, token, finalizado, patologias):
    r = pedir(api, token, finalizado(), patologia_ids=ids(patologias, "Gaucher", "Fabry"))
    assert r.status_code == 400
    assert r.get_json()["error"]["detalle"]["campos"][0]["campo"] == "patologia_ids[1]"


def test_sin_genes_nuevos_da_409(api, db, token, finalizado):
    estudio = finalizado()
    r = pedir(api, token, estudio, genes_manuales=["GLA"])
    assert r.status_code == 409 and codigo(r) == "SIN_GENES_NUEVOS"
    assert r.get_json()["error"]["detalle"]["ya_analizados"] == ["GLA"]
    db.expire_all()
    assert db.get(Estudio, estudio.id).estado == EstadoEstudio.finalizado


def test_hay_que_pedir_algo(api, token, finalizado):
    r = pedir(api, token, finalizado())
    assert r.status_code == 400


@pytest.mark.parametrize("estado", [EstadoEstudio.creado, EstadoEstudio.en_viaje_a_corea,
                                    EstadoEstudio.en_analisis_de_un_bioinformatico])
def test_solo_sobre_estudios_finalizados(api, db, token, finalizado, patologias, estado):
    estudio = finalizado()
    estudio.estado = estado
    db.commit()
    r = pedir(api, token, estudio, patologia_ids=ids(patologias, "Gaucher"))
    assert r.status_code == 409 and codigo(r) == "ESTADO_INVALIDO"
    assert len(db.get(Estudio, estudio.id).analisis) == 1


def test_no_se_puede_pedir_dos_veces_seguidas(api, token, finalizado, patologias):
    estudio = finalizado()
    assert pedir(api, token, estudio, patologia_ids=ids(patologias, "Gaucher")).status_code == 201
    r = pedir(api, token, estudio, patologia_ids=ids(patologias, "ASMD"))
    assert r.status_code == 409 and codigo(r) == "ESTADO_INVALIDO"


def test_un_segundo_reanalisis_excluye_los_genes_de_todos_los_anteriores(api, db, token, finalizado, patologias):
    estudio = finalizado()
    pedir(api, token, estudio, patologia_ids=ids(patologias, "Gaucher"))
    db.execute(text("UPDATE estudio SET estado = 'finalizado'"))
    db.commit()
    r = pedir(api, token, estudio, genes_manuales=["GLA", "GBA1", "CFTR"])
    assert r.status_code == 201
    assert r.get_json()["numero"] == 3 and [g["simbolo"] for g in r.get_json()["genes"]] == ["CFTR"]


def test_un_medico_que_no_ve_al_paciente_recibe_404(api, db, crear_usuario, finalizado, patologias):
    otro = crear_usuario(rol=RolUsuario.medico, correo=OTRO_MEDICO)
    db.add(Medico(usuario_id=otro.id, matricula="MP-0002"))
    db.commit()
    r = pedir(api, api.token(correo=OTRO_MEDICO), finalizado(), patologia_ids=ids(patologias, "Gaucher"))
    assert r.status_code == 404 and codigo(r) == "ESTUDIO_NO_ENCONTRADO"


@pytest.mark.parametrize("estudio_id", ["no-es-un-id", "8b0f7d3e-1111-4222-8333-944455556666"])
def test_estudio_inexistente_da_404(api, token, estudio_id):
    r = api.client.post(f"/api/estudios/{estudio_id}/reanalisis", json={"genes_manuales": ["CFTR"]},
                        headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 404


def test_solo_el_medico(api, crear_usuario, bioinformatico, finalizado):
    r = pedir(api, api.token(correo=BIOINFORMATICO), finalizado(), genes_manuales=["CFTR"])
    assert r.status_code == 403


def test_si_bioinformatica_no_responde_da_503_y_no_cambia_nada(api, db, token, finalizado, patologias, monkeypatch):
    estudio = finalizado()

    class Caido:
        def genes_por_patologia(self, patologia):
            raise AdaptadorNoDisponible("bioinformatica")

    monkeypatch.setattr(alta_service, "get_bioinformatica", Caido)
    r = pedir(api, token, estudio, patologia_ids=ids(patologias, "Gaucher"))
    assert r.status_code == 503
    db.expire_all()
    assert db.get(Estudio, estudio.id).estado == EstadoEstudio.finalizado
    assert db.scalar(select(func.count()).select_from(Analisis)) == 1


def test_un_gen_manual_que_no_existe_da_400(api, token, finalizado):
    r = pedir(api, token, finalizado(), genes_manuales=["NOEXISTE1"])
    assert r.status_code == 400
    assert r.get_json()["error"]["detalle"]["campos"][0]["campo"] == "genes_manuales[0]"


# ---------- Pompe urgente (misma regla que el alta, con las patologías nuevas) ----------
HOY = date(2026, 12, 5)


def pedir_directo(db, medico, estudio, nombres, patologias, pompe_urgente=False):
    datos = {"patologia_ids": ids(patologias, *nombres), "pompe_urgente": pompe_urgente,
             "hallazgos_secundarios": [], "genes_manuales": []}
    return reanalisis_service.pedir_reanalisis(db, str(estudio.id), datos, medico, hoy=HOY)


def test_pompe_en_un_menor_de_4_meses_es_urgente(db, medico, finalizado, patologias):
    estudio = finalizado(nacimiento=date(2026, 9, 1))
    pedir_directo(db, medico, estudio, ["Pompe"], patologias)
    assert db.get(Estudio, estudio.id).es_pompe_urgente is True


@pytest.mark.parametrize("elige", [True, False])
def test_pompe_entre_4_y_5_meses_decide_el_medico(db, medico, finalizado, patologias, elige):
    estudio = finalizado(nacimiento=date(2026, 7, 20))
    pedir_directo(db, medico, estudio, ["Pompe"], patologias, pompe_urgente=elige)
    assert db.get(Estudio, estudio.id).es_pompe_urgente is elige


def test_un_reanalisis_sin_pompe_no_es_urgente(db, medico, finalizado, patologias):
    estudio = finalizado(nacimiento=date(2026, 9, 1))
    estudio.es_pompe_urgente = True
    db.commit()
    pedir_directo(db, medico, estudio, ["Gaucher"], patologias)
    assert db.get(Estudio, estudio.id).es_pompe_urgente is False


# ---------- Contexto y vista previa ----------

def test_el_contexto_muestra_lo_ya_analizado(api, token, finalizado, patologias):
    estudio = finalizado(nombres=("Fabry", "Gaucher"), hallazgos=["BRCA1"])
    r = api.get(f"/api/estudios/{estudio.id}/reanalisis", token)
    assert r.status_code == 200
    datos = r.get_json()
    assert datos["puede_pedir_reanalisis"] is True
    assert sorted(p["nombre"] for p in datos["patologias_analizadas"]) == ["Fabry", "Gaucher"]
    assert {"GLA", "GBA1", "BRCA1"} <= set(datos["genes_analizados"])
    [analisis] = datos["analisis"]
    assert analisis["numero"] == 1 and analisis["resultado"] == "negativo"


def test_el_contexto_de_un_estudio_sin_finalizar_no_deja_pedir(api, db, token, finalizado):
    estudio = finalizado()
    estudio.estado = EstadoEstudio.en_viaje_a_corea
    db.commit()
    assert api.get(f"/api/estudios/{estudio.id}/reanalisis", token).get_json()["puede_pedir_reanalisis"] is False


def test_la_vista_previa_separa_genes_nuevos_y_ya_analizados_sin_monto(api, token, finalizado, patologias):
    estudio = finalizado()
    q = f"patologias={patologias['Gaucher'].id}&manuales=gla,CFTR"
    r = api.get(f"/api/estudios/{estudio.id}/reanalisis/genes?{q}", token)
    assert r.status_code == 200, r.get_json()
    datos = r.get_json()
    assert [g["simbolo"] for g in datos["genes"]] == ["GBA1", "CFTR"]
    assert datos["ya_analizados"] == ["GLA"]
    assert datos["cantidad_genes"] == 2 and "monto_estimado" not in datos
    assert datos["pompe_urgente"] == "no"


def test_la_vista_previa_sin_nada_elegido_no_trae_genes(api, token, finalizado):
    r = api.get(f"/api/estudios/{finalizado().id}/reanalisis/genes", token)
    assert r.status_code == 200 and r.get_json()["genes"] == []


def test_la_vista_previa_rechaza_una_patologia_ya_analizada(api, token, finalizado, patologias):
    r = api.get(f"/api/estudios/{finalizado().id}/reanalisis/genes?patologias={patologias['Fabry'].id}", token)
    assert r.status_code == 400
