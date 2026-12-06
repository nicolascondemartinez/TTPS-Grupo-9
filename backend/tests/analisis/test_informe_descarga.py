"""Informe: generación al confirmar (parte E) y descarga (partes F)."""
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from datetime import datetime, timezone

from src.core.almacenamiento import service as almacenamiento
from src.core.analisis import service as analisis_service
from src.core.avisos.models import Aviso
from src.core.enums import EstadoEstudio, OrigenGen, RolUsuario, TipoAviso
from src.core.models import Analisis, AnalisisGen, Estudio, Gen, Usuario

EN_BANDEJA = EstadoEstudio.en_analisis_bioinformatica
EN_ANALISIS = EstadoEstudio.en_analisis_de_un_bioinformatico
GLA_PATOGENICA = "GLA:c.644A>G"  # código del mock de Apigen
RUTA_HISTORIAL = "/api/estudios/historial"


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def codigo_error(respuesta):
    return respuesta.get_json()["error"]["codigo"]


def ruta_estudio(estudio_id):
    return f"/api/estudios/{estudio_id}/informe.pdf"


def ruta_analisis(analisis_id):
    return f"/api/analisis/{analisis_id}/informe.pdf"


@pytest.fixture
def listo(api, db, bio, crear_estudio_en):
    """Análisis tomado por `bio`, con GLA pedido y una patogénica registrada: listo para confirmar."""
    estudio = crear_estudio_en(EN_BANDEJA)
    analisis_id = estudio.analisis[0].id
    gla = Gen(simbolo="GLA")
    db.add(gla)
    db.flush()
    db.add(AnalisisGen(analisis_id=analisis_id, gen_id=gla.id, origen=OrigenGen.patologia))
    db.commit()
    assert api.client.post(f"/api/analisis/{analisis_id}/tomar", headers=auth(bio)).status_code == 200
    r = api.client.put(f"/api/analisis/{analisis_id}/genes/{gla.id}/variantes",
                       json={"variantes": [GLA_PATOGENICA]}, headers=auth(bio))
    assert r.status_code == 204
    return SimpleNamespace(
        estudio_id=estudio.id, analisis_id=str(analisis_id),
        paciente_id=estudio.paciente_id, paciente_email=estudio.paciente.usuario.email,
        medico_id=estudio.medico_id, medico_email=estudio.medico.usuario.email,
    )


@pytest.fixture
def con_informe(api, bio, listo):
    r = api.client.post(f"/api/analisis/{listo.analisis_id}/confirmar", headers=auth(bio))
    assert r.status_code == 200, r.get_json()
    return listo


@pytest.fixture
def token_paciente(api, listo):
    return api.token(correo=listo.paciente_email)


@pytest.fixture
def token_medico(api, listo):
    return api.token(correo=listo.medico_email)


def test_confirmar_guarda_el_informe_y_finaliza_el_estudio(db, con_informe):
    db.expire_all()
    analisis = db.get(Analisis, uuid.UUID(con_informe.analisis_id))
    assert db.get(Estudio, con_informe.estudio_id).estado == EstadoEstudio.finalizado
    assert analisis.informe_generado_at is not None and analisis.finalizado_at is not None
    archivo = almacenamiento.leer(db, analisis.informe_url)
    assert archivo.tipo == "application/pdf"
    assert archivo.contenido.startswith(b"%PDF-")


def test_confirmar_avisa_al_paciente_y_al_medico_sin_datos_clinicos(db, con_informe):
    avisos = list(db.scalars(select(Aviso).where(
        Aviso.estudio_id == con_informe.estudio_id, Aviso.tipo == TipoAviso.resultado_disponible)))
    assert {a.usuario_id for a in avisos} == {con_informe.paciente_id, con_informe.medico_id}
    for a in avisos:
        texto = f"{a.titulo} {a.mensaje}".lower()
        assert "positiv" not in texto and "negativ" not in texto


def test_si_falla_el_pdf_no_queda_nada_confirmado(db, bio, listo, monkeypatch):
    def falla(datos):
        raise RuntimeError("falló el PDF")

    monkeypatch.setattr("src.core.analisis.service.informe_pdf.generar_informe", falla)
    usuario_bio = db.scalar(select(Usuario).where(Usuario.email == "bio@exoma.test"))
    with pytest.raises(RuntimeError):
        analisis_service.confirmar_analisis(db, listo.analisis_id, usuario_bio)
    db.rollback()
    analisis = db.get(Analisis, uuid.UUID(listo.analisis_id))
    assert analisis.resultado is None and analisis.informe_url is None
    assert db.get(Estudio, listo.estudio_id).estado == EN_ANALISIS


def test_el_paciente_descarga_el_informe(api, con_informe, token_paciente):
    r = api.get(ruta_estudio(con_informe.estudio_id), token_paciente)
    assert r.status_code == 200
    assert r.mimetype == "application/pdf"
    assert r.data.startswith(b"%PDF-")
    assert "informe-EST-" in r.headers["Content-Disposition"]


def test_el_medico_descarga_el_informe(api, con_informe, token_medico):
    assert api.get(ruta_estudio(con_informe.estudio_id), token_medico).status_code == 200


def test_otro_paciente_recibe_404(api, con_informe, crear_estudio_en):
    ajeno = crear_estudio_en(EN_BANDEJA)
    token = api.token(correo=ajeno.paciente.usuario.email)
    r = api.get(ruta_estudio(con_informe.estudio_id), token)
    assert r.status_code == 404
    assert codigo_error(r) == "ESTUDIO_NO_ENCONTRADO"


def test_otro_medico_recibe_404(api, crear_usuario, con_informe):
    crear_usuario(rol=RolUsuario.medico, correo="otro.medico@exoma.test")
    token = api.token(correo="otro.medico@exoma.test")
    assert api.get(ruta_estudio(con_informe.estudio_id), token).status_code == 404


def test_el_bioinformatico_no_tiene_permiso(api, bio, con_informe):
    assert api.get(ruta_estudio(con_informe.estudio_id), bio).status_code == 403


def test_sin_sesion_da_401(api, con_informe):
    assert api.client.get(ruta_estudio(con_informe.estudio_id)).status_code == 401


def test_un_estudio_sin_informe_da_404(api, listo, token_paciente):
    r = api.get(ruta_estudio(listo.estudio_id), token_paciente)
    assert r.status_code == 404
    assert codigo_error(r) == "INFORME_NO_ENCONTRADO"


def test_un_id_invalido_da_404(api, token_paciente):
    r = api.get(ruta_estudio("no-es-un-uuid"), token_paciente)
    assert r.status_code == 404
    assert codigo_error(r) == "ESTUDIO_NO_ENCONTRADO"


def test_la_descarga_del_estudio_trae_el_informe_del_ultimo_analisis(api, db, con_informe, token_paciente):
    original = api.get(ruta_estudio(con_informe.estudio_id), token_paciente).data
    nueva = almacenamiento.guardar(db, b"%PDF-reanalisis", "application/pdf", "informe-n2.pdf")
    db.add(Analisis(estudio_id=con_informe.estudio_id, numero=2, informe_url=nueva))
    db.commit()
    assert api.get(ruta_estudio(con_informe.estudio_id), token_paciente).data == b"%PDF-reanalisis"
    # la versión original sigue disponible por análisis
    assert api.get(ruta_analisis(con_informe.analisis_id), token_paciente).data == original


def test_un_reanalisis_sin_informe_todavia_no_tapa_al_anterior(api, db, con_informe, token_paciente):
    original = api.get(ruta_estudio(con_informe.estudio_id), token_paciente).data
    db.add(Analisis(estudio_id=con_informe.estudio_id, numero=2))
    db.commit()
    assert api.get(ruta_estudio(con_informe.estudio_id), token_paciente).data == original


def test_el_informe_de_un_analisis_ajeno_da_404(api, con_informe, crear_estudio_en):
    ajeno = crear_estudio_en(EN_BANDEJA)
    token = api.token(correo=ajeno.paciente.usuario.email)
    r = api.get(ruta_analisis(con_informe.analisis_id), token)
    assert r.status_code == 404
    assert codigo_error(r) == "ANALISIS_NO_ENCONTRADO"


def test_un_analisis_sin_informe_da_404(api, listo, token_paciente):
    r = api.get(ruta_analisis(listo.analisis_id), token_paciente)
    assert r.status_code == 404
    assert codigo_error(r) == "INFORME_NO_ENCONTRADO"


def test_el_paciente_ve_solo_sus_estudios_con_su_informe(api, con_informe, crear_estudio_en, token_paciente):
    crear_estudio_en(EN_BANDEJA)  # estudio de otro paciente: no tiene que aparecer
    r = api.get(RUTA_HISTORIAL, token_paciente)
    assert r.status_code == 200
    estudios = r.get_json()["estudios"]
    assert [e["estudio_id"] for e in estudios] == [str(con_informe.estudio_id)]
    assert estudios[0]["estado"] == "finalizado"
    assert [(i["analisis_id"], i["numero"], i["es_reanalisis"]) for i in estudios[0]["informes"]] == [
        (con_informe.analisis_id, 1, False)]


def test_el_medico_ve_los_estudios_de_sus_pacientes_del_mas_nuevo_al_mas_viejo(
        api, con_informe, crear_estudio_en, token_medico):
    nuevo = crear_estudio_en(EN_BANDEJA)  # mismo médico, otro paciente, sin informe
    estudios = api.get(RUTA_HISTORIAL, token_medico).get_json()["estudios"]
    assert [e["estudio_id"] for e in estudios] == [str(nuevo.id), str(con_informe.estudio_id)]
    assert estudios[0]["informes"] == []
    assert len(estudios[1]["informes"]) == 1


def test_otro_medico_no_ve_estudios_ajenos(api, crear_usuario, con_informe):
    crear_usuario(rol=RolUsuario.medico, correo="otro.medico@exoma.test")
    token = api.token(correo="otro.medico@exoma.test")
    r = api.get(RUTA_HISTORIAL, token)
    assert r.status_code == 200
    assert r.get_json()["estudios"] == []


def test_un_estudio_sin_informe_figura_con_la_lista_vacia(api, listo, token_paciente):
    estudios = api.get(RUTA_HISTORIAL, token_paciente).get_json()["estudios"]
    assert len(estudios) == 1
    assert estudios[0]["estado"] == "en_analisis_de_un_bioinformatico"
    assert estudios[0]["informes"] == []


def test_un_reanalisis_suma_su_version_y_el_que_no_tiene_informe_no_figura(api, db, con_informe, token_paciente):
    nueva = almacenamiento.guardar(db, b"%PDF-reanalisis", "application/pdf", "informe-n2.pdf")
    db.add(Analisis(estudio_id=con_informe.estudio_id, numero=2, informe_url=nueva,
                    informe_generado_at=datetime.now(timezone.utc)))
    db.add(Analisis(estudio_id=con_informe.estudio_id, numero=3))  # en curso: todavía sin informe
    db.commit()

    informes = api.get(RUTA_HISTORIAL, token_paciente).get_json()["estudios"][0]["informes"]
    assert [(i["numero"], i["es_reanalisis"]) for i in informes] == [(1, False), (2, True)]  # de la más vieja a la más nueva
    assert informes[0]["analisis_id"] == con_informe.analisis_id


def test_el_historial_no_expone_el_resultado_clinico(api, con_informe, token_paciente):
    estudio = api.get(RUTA_HISTORIAL, token_paciente).get_json()["estudios"][0]
    assert "resultado" not in estudio
    assert "resultado" not in estudio["informes"][0]


def test_el_historial_requiere_permiso_y_sesion(api, bio, con_informe):
    assert api.get(RUTA_HISTORIAL, bio).status_code == 403
    assert api.client.get(RUTA_HISTORIAL).status_code == 401