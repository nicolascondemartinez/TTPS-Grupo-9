"""Fixtures de análisis y resultados."""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from src.core.almacenamiento import service as almacenamiento
from src.core.enums import EstadoEstudio, OrigenGen, RolUsuario, TipoSospecha
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Analisis, AnalisisGen, AnalisisPatologia, Estudio, Gen, Medico, Paciente, Patologia

DATOS = b"ACGTTGCA\nTTAGCGCG\n"
EN_ANALISIS = (EstadoEstudio.en_analisis_bioinformatica, EstadoEstudio.en_analisis_de_un_bioinformatico)


@pytest.fixture(autouse=True)
def tablas_vacias(app, db):
    db.execute(text("TRUNCATE estudio, patologia, gen, archivo CASCADE"))
    db.commit()


@pytest.fixture
def crear_estudio_en(db, crear_usuario):
    """Crea un paciente con un estudio en `estado` (con su historial). Si el estado es de análisis, ya tiene
    datos crudos. `entro_hace` es cuánto hace que el estudio llegó a ese estado."""
    medico = crear_usuario(rol=RolUsuario.medico, correo="medico@exoma.test")
    db.add(Medico(usuario_id=medico.id, matricula="MP-0001"))
    patologia = Patologia(nombre="Fabry")
    db.add(patologia)
    db.commit()
    numeros = iter(range(1, 1000))

    def _crear(estado=EstadoEstudio.en_viaje_a_corea, *, urgente=False, entro_hace=timedelta(days=1)):
        n = next(numeros)
        usuario = crear_usuario(rol=RolUsuario.paciente, correo=f"paciente{n}@exoma.test")
        db.add(Paciente(
            usuario_id=usuario.id, dni=f"3000{n:04d}", fecha_nacimiento=date(1990, 1, 1), medico_alta_id=medico.id,
            diagnostico_presuntivo=[patologia], tipo_sospecha=TipoSospecha.clinica, historia_clinica="Resumen",
        ))
        db.flush()
        estudio = Estudio(paciente_id=usuario.id, medico_id=medico.id, es_pompe_urgente=urgente)
        db.add(estudio)
        db.flush()
        analisis = Analisis(estudio_id=estudio.id, numero=1)
        db.add(analisis)
        db.flush()
        db.add(AnalisisPatologia(analisis_id=analisis.id, patologia_id=patologia.id))
        gen = Gen(simbolo=f"GEN{n}")
        db.add(gen)
        db.flush()
        db.add(AnalisisGen(analisis_id=analisis.id, gen_id=gen.id, origen=OrigenGen.patologia))
        historial = cambiar_estado_estudio(db, estudio, estado)
        historial.created_at = datetime.now(timezone.utc) - entro_hace
        if estado in EN_ANALISIS:
            estudio.datos_crudos_url = almacenamiento.guardar(db, DATOS, "text/plain", "datos.txt")
        db.commit()
        return estudio

    return _crear


@pytest.fixture
def admin(api, crear_usuario):
    crear_usuario(rol=RolUsuario.administrativo, correo="admin@exoma.test")
    return api.token(correo="admin@exoma.test")


@pytest.fixture
def bio(api, crear_usuario):
    crear_usuario(rol=RolUsuario.bioinformatico, correo="bio@exoma.test")
    return api.token(correo="bio@exoma.test")


@pytest.fixture
def otro_bio(api, crear_usuario):
    crear_usuario(rol=RolUsuario.bioinformatico, correo="bio2@exoma.test")
    return api.token(correo="bio2@exoma.test")
