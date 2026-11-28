"""El administrativo carga los datos crudos que llegan de Corea."""
import io
import uuid

import pytest
from sqlalchemy import select

from src.core.almacenamiento import service as almacenamiento
from src.core.analisis import service as analisis_service
from src.core.enums import EstadoEstudio, RolUsuario, TipoAviso
from src.core.models import Aviso, Estudio, EstudioHistorialEstado, Usuario

DATOS = b"ACGT\nTTGA\n"


def subir(api, token, estudio_id, contenido=DATOS):
    return api.client.post(
        f"/api/estudios/{estudio_id}/resultado", headers={"Authorization": f"Bearer {token}"},
        data={"archivo": (io.BytesIO(contenido), "datos.txt")}, content_type="multipart/form-data")


def codigo_error(respuesta):
    return respuesta.get_json()["error"]["codigo"]


def estado_de(db, estudio):
    db.expire_all()
    return db.get(Estudio, estudio.id).estado


def test_el_administrativo_ve_los_estudios_que_viajan_a_corea(api, admin, crear_estudio_en):
    viaja = crear_estudio_en(EstadoEstudio.en_viaje_a_corea)
    crear_estudio_en(EstadoEstudio.pagado)
    r = api.get("/api/resultados/pendientes", admin)
    assert r.status_code == 200
    assert [e["estudio_id"] for e in r.get_json()["estudios"]] == [str(viaja.id)]


def test_cargar_el_resultado_guarda_el_archivo_cambia_el_estado_y_avisa_a_los_bioinformaticos(
        api, db, mail, admin, crear_usuario, crear_estudio_en):
    crear_usuario(rol=RolUsuario.bioinformatico, correo="bio@exoma.test")
    crear_usuario(rol=RolUsuario.bioinformatico, correo="bio2@exoma.test")
    estudio = crear_estudio_en(EstadoEstudio.en_viaje_a_corea)

    r = subir(api, admin, estudio.id)
    assert r.status_code == 201, r.get_json()
    assert r.get_json()["estado"] == "en_analisis_bioinformatica"

    db.expire_all()
    estudio = db.get(Estudio, estudio.id)
    assert estudio.estado == EstadoEstudio.en_analisis_bioinformatica
    assert almacenamiento.leer(db, estudio.datos_crudos_url).contenido == DATOS

    historial = db.scalars(select(EstudioHistorialEstado).where(
        EstudioHistorialEstado.estudio_id == estudio.id,
        EstudioHistorialEstado.estado_nuevo == EstadoEstudio.en_analisis_bioinformatica)).one()
    assert historial.estado_anterior == EstadoEstudio.en_viaje_a_corea
    assert historial.usuario_id == db.scalar(select(Usuario.id).where(Usuario.email == "admin@exoma.test"))

    avisos = db.scalars(select(Aviso).where(Aviso.estudio_id == estudio.id)).all()
    assert len(avisos) == 2 and all(a.tipo == TipoAviso.resultado_para_analizar for a in avisos)
    assert {m.destino for m in mail.enviados} == {"bio@exoma.test", "bio2@exoma.test"}


def test_no_se_carga_si_el_estudio_no_viaja_a_corea(api, db, admin, crear_estudio_en):
    estudio = crear_estudio_en(EstadoEstudio.pagado)
    r = subir(api, admin, estudio.id)
    assert r.status_code == 409
    assert codigo_error(r) == "ESTADO_INVALIDO"
    assert estado_de(db, estudio) == EstadoEstudio.pagado


def test_no_se_carga_dos_veces(api, admin, crear_estudio_en):
    estudio = crear_estudio_en(EstadoEstudio.en_viaje_a_corea)
    subir(api, admin, estudio.id)
    r = subir(api, admin, estudio.id)
    assert r.status_code == 409
    assert codigo_error(r) == "ESTADO_INVALIDO"


@pytest.mark.parametrize("contenido", [b"", b"  \n", b"ACGT 123", b"AC GT", b"ACGT\tACGT", "ÁCGT".encode()])
def test_el_archivo_solo_puede_tener_letras_y_saltos_de_linea(api, db, admin, crear_estudio_en, contenido):
    estudio = crear_estudio_en(EstadoEstudio.en_viaje_a_corea)
    r = subir(api, admin, estudio.id, contenido)
    assert r.status_code == 422
    assert codigo_error(r) == "ARCHIVO_INVALIDO"
    assert estado_de(db, estudio) == EstadoEstudio.en_viaje_a_corea


def test_acepta_cualquier_letra_y_saltos_de_linea_de_windows(api, admin, crear_estudio_en):
    estudio = crear_estudio_en(EstadoEstudio.en_viaje_a_corea)
    assert subir(api, admin, estudio.id, b"ACGTNacgtn\r\nXYZ\n").status_code == 201


def test_el_archivo_tiene_un_tope_de_tamano(api, db, admin, crear_estudio_en, monkeypatch):
    monkeypatch.setattr(analisis_service, "TOPE_DATOS_CRUDOS", 8)
    estudio = crear_estudio_en(EstadoEstudio.en_viaje_a_corea)
    assert subir(api, admin, estudio.id, b"ACGTACGT").status_code == 201
    otro = crear_estudio_en(EstadoEstudio.en_viaje_a_corea)
    r = subir(api, admin, otro.id, b"ACGTACGTA")
    assert r.status_code == 413
    assert codigo_error(r) == "ARCHIVO_DEMASIADO_GRANDE"
    assert estado_de(db, otro) == EstadoEstudio.en_viaje_a_corea


def test_falta_el_archivo(api, admin, crear_estudio_en):
    estudio = crear_estudio_en(EstadoEstudio.en_viaje_a_corea)
    r = api.client.post(f"/api/estudios/{estudio.id}/resultado", headers={"Authorization": f"Bearer {admin}"},
                        data={}, content_type="multipart/form-data")
    assert r.status_code == 400
    assert codigo_error(r) == "ARCHIVO_REQUERIDO"


@pytest.mark.parametrize("estudio_id", ["no-es-un-uuid", str(uuid.uuid4())])
def test_estudio_inexistente_da_404(api, admin, estudio_id):
    r = subir(api, admin, estudio_id)
    assert r.status_code == 404
    assert codigo_error(r) == "ESTUDIO_NO_ENCONTRADO"


def test_solo_el_administrativo_carga_resultados(api, bio, crear_estudio_en):
    estudio = crear_estudio_en(EstadoEstudio.en_viaje_a_corea)
    assert subir(api, bio, estudio.id).status_code == 403
    assert api.get("/api/resultados/pendientes", bio).status_code == 403
