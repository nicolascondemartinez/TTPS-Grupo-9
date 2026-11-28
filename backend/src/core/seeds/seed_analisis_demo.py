"""Estudios de PRUEBA para probar la carga de resultados y la bandeja del bioinformático.

    poetry run python -m src.core.seeds.seed_analisis_demo

Usa los usuarios de prueba de seed_usuarios_demo (correr antes `seed-db`). Crea 4 pacientes con un estudio cada uno:
uno que viaja a Corea (para que el administrativo cargue sus datos crudos) y tres en la bandeja del bioinformático:
un Pompe urgente de 2 meses (el más nuevo, pero sale primero) y dos Fabry (sale primero el más viejo).
Se puede correr varias veces: los que ya existen no se vuelven a crear. No se ejecuta en producción.
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select

from src.core.almacenamiento import service as almacenamiento
from src.core.auth.password import hash_contrasena
from src.core.clinico.edad import es_menor_de_4_meses
from src.core.database import nueva_sesion
from src.core.enums import EstadoEstudio, OrigenGen, RolUsuario, TipoSospecha
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Analisis, AnalisisGen, AnalisisPatologia, Estudio, Gen, Medico, Paciente, Patologia, Usuario
from src.core.seeds.seed_usuarios_demo import CONTRASENA_DEMO

MEDICO = "medico@exoma.test"
DATOS_CRUDOS = b"ACGTTGCAACGTAGCTAGCTAGGATCCATGCA\nTTAGCGCGATATCGCGCATATGCGCGATATTA\n"
GEN_DE = {"Fabry": "GLA", "Pompe": "GAA"}

# (correo, nombre, apellido, dni, patología, fecha de nacimiento, estado, hace cuánto entró a ese estado)
CASOS = [
    ("paciente.corea@exoma.test", "Carla", "Corea", "30200001", "Fabry", date(1985, 3, 2),
     EstadoEstudio.en_viaje_a_corea, None),
    ("paciente.viejo@exoma.test", "Vera", "Vieja", "30200002", "Fabry", date(1979, 8, 21),
     EstadoEstudio.en_analisis_bioinformatica, timedelta(days=5)),
    ("paciente.reciente@exoma.test", "Rocío", "Reciente", "30200003", "Fabry", date(1992, 11, 9),
     EstadoEstudio.en_analisis_bioinformatica, timedelta(days=1)),
    ("bebe.pompe@exoma.test", "Bautista", "Pompe", "30200004", "Pompe", date.today() - timedelta(days=60),
     EstadoEstudio.en_analisis_bioinformatica, timedelta(hours=12)),
]


def _crear_caso(session, medico: Medico, caso) -> bool:
    correo, nombre, apellido, dni, nombre_patologia, nacimiento, estado, hace = caso
    if session.scalar(select(Usuario.id).where(func.lower(Usuario.email) == correo)) is not None:
        return False
    patologia = session.scalar(select(Patologia).where(Patologia.nombre == nombre_patologia))
    if patologia is None:
        sys.exit(f"No existe la patología {nombre_patologia}: corré primero `flask --app main:create_app seed-db`")

    usuario = Usuario(email=correo, password_hash=hash_contrasena(CONTRASENA_DEMO), nombre=nombre,
                      apellido=apellido, telefono="0000000000", rol=RolUsuario.paciente)
    session.add(usuario)
    session.flush()
    session.add(Paciente(
        usuario_id=usuario.id, dni=dni, fecha_nacimiento=nacimiento, medico_alta_id=medico.usuario_id,
        diagnostico_presuntivo=[patologia], tipo_sospecha=TipoSospecha.clinica,
        historia_clinica=f"Paciente de prueba con sospecha de {nombre_patologia}.",
    ))
    session.flush()

    urgente = nombre_patologia == "Pompe" and es_menor_de_4_meses(nacimiento, date.today())
    estudio = Estudio(paciente_id=usuario.id, medico_id=medico.usuario_id, es_pompe_urgente=urgente)
    session.add(estudio)
    session.flush()
    analisis = Analisis(estudio_id=estudio.id, numero=1)
    session.add(analisis)
    session.flush()
    session.add(AnalisisPatologia(analisis_id=analisis.id, patologia_id=patologia.id))
    simbolo = GEN_DE[nombre_patologia]
    gen = session.scalar(select(Gen).where(Gen.simbolo == simbolo))
    if gen is None:
        gen = Gen(simbolo=simbolo)
        session.add(gen)
        session.flush()
    session.add(AnalisisGen(analisis_id=analisis.id, gen_id=gen.id, origen=OrigenGen.patologia))

    historial = cambiar_estado_estudio(session, estudio, estado)
    if estado == EstadoEstudio.en_analisis_bioinformatica:
        estudio.datos_crudos_url = almacenamiento.guardar(
            session, DATOS_CRUDOS, "text/plain", f"datos-crudos-{estudio.id}.txt")
    if hace is not None:  # para que la bandeja tenga estudios de distinta antigüedad
        historial.created_at = datetime.now(timezone.utc) - hace
    return True


def run() -> None:
    if os.environ.get("FLASK_ENV") == "production":
        sys.exit("No se crean datos de prueba en producción")
    with nueva_sesion() as session:
        usuario = session.scalar(select(Usuario).where(func.lower(Usuario.email) == MEDICO))
        medico = session.get(Medico, usuario.id) if usuario is not None else None
        if medico is None:
            sys.exit(f"No existe el médico de prueba {MEDICO}: corré primero `flask --app main:create_app seed-db`")
        creados = sum(_crear_caso(session, medico, caso) for caso in CASOS)
        session.commit()
        print(f"{creados} estudios de prueba creados ({len(CASOS) - creados} ya existían).")


if __name__ == "__main__":
    from src.web import create_app

    with create_app().app_context():
        run()
