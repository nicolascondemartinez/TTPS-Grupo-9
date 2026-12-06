"""Fixtures de los tests de cupones: un gerente médico, dos médicos con un paciente cada uno y el módulo 3 simulado,
que arranca vacío en cada test (guarda los cupones en memoria)."""
from datetime import date

import pytest
from sqlalchemy import text

from src.adapters.cupones import mock as cupones_mock
from src.core.enums import RolUsuario, TipoSospecha
from src.core.models import GerenteMedico, Medico, Paciente, Patologia

GERENTE = "gerente@exoma.test"
MEDICO = "medico@exoma.test"
OTRO_MEDICO = "otro.medico@exoma.test"


@pytest.fixture(autouse=True)
def tablas_vacias(app, db):
    db.execute(text("TRUNCATE patologia CASCADE"))
    db.commit()


@pytest.fixture(autouse=True)
def modulo_vacio(monkeypatch):
    monkeypatch.setenv("CUPONES_MODE", "mock")
    cupones_mock.reiniciar()
    yield
    cupones_mock.reiniciar()


@pytest.fixture
def gerente(db, crear_usuario):
    usuario = crear_usuario(rol=RolUsuario.gerente_medico, correo=GERENTE)
    db.add(GerenteMedico(usuario_id=usuario.id, matricula="MG-0001"))
    db.commit()
    return usuario


def _medico(db, crear_usuario, correo, matricula, nombre, apellido):
    usuario = crear_usuario(rol=RolUsuario.medico, correo=correo)
    usuario.nombre, usuario.apellido = nombre, apellido
    db.add(Medico(usuario_id=usuario.id, matricula=matricula))
    db.commit()
    return usuario


@pytest.fixture
def medico(db, crear_usuario):
    return _medico(db, crear_usuario, MEDICO, "MP-0001", "Ana", "Suárez")


@pytest.fixture
def otro_medico(db, crear_usuario):
    return _medico(db, crear_usuario, OTRO_MEDICO, "MP-0002", "Bruno", "Paz")


@pytest.fixture
def crear_paciente(db, crear_usuario):
    numeros = iter(range(1, 1000))
    fabry = Patologia(nombre="Fabry")
    db.add(fabry)
    db.commit()

    def _crear(medico_alta, nombre="Lucía", apellido="Gómez"):
        n = next(numeros)
        usuario = crear_usuario(rol=RolUsuario.paciente, correo=f"paciente{n}@exoma.test")
        usuario.nombre, usuario.apellido = nombre, apellido
        db.add(Paciente(
            usuario_id=usuario.id, dni=f"3000{n:04d}", fecha_nacimiento=date(1990, 1, 1),
            medico_alta_id=medico_alta.id, diagnostico_presuntivo=[fabry],
            tipo_sospecha=TipoSospecha.clinica, historia_clinica="Resumen",
        ))
        db.commit()
        return usuario

    return _crear


@pytest.fixture
def token_gerente(api, gerente):
    return api.token(correo=GERENTE)


@pytest.fixture
def token_medico(api, medico):
    return api.token(correo=MEDICO)
