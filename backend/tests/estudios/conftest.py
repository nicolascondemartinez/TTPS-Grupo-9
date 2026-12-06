"""Fixtures compartidos por los tests del alta de estudio y del re-análisis."""
from datetime import date

import pytest

from src.core.enums import RolUsuario, TipoSospecha
from src.core.models import Medico, Paciente, Patologia

MEDICO = "medico@exoma.test"


@pytest.fixture
def patologias(db):
    """Las 5 patologías del seed, por nombre (el mock de bioinformática las conoce así)."""
    todas = {n: Patologia(nombre=n) for n in ["Fabry", "Pompe", "Mucopolisacaridosis 1", "Gaucher", "ASMD"]}
    db.add_all(todas.values())
    db.commit()
    return todas


@pytest.fixture
def medico(db, crear_usuario):
    usuario = crear_usuario(rol=RolUsuario.medico, correo=MEDICO)
    db.add(Medico(usuario_id=usuario.id, matricula="MP-0001"))
    db.commit()
    return usuario


@pytest.fixture
def token(api, medico):
    return api.token(correo=MEDICO)


@pytest.fixture
def crear_paciente(db, crear_usuario, medico, patologias):
    numeros = iter(range(1, 1000))

    def _crear(nacimiento=date(1990, 1, 1), medico_alta=None):
        n = next(numeros)
        usuario = crear_usuario(rol=RolUsuario.paciente, correo=f"paciente{n}@exoma.test")
        db.add(Paciente(
            usuario_id=usuario.id, dni=f"3000{n:04d}", fecha_nacimiento=nacimiento,
            medico_alta_id=(medico_alta or medico).id, diagnostico_presuntivo=[patologias["Fabry"]],
            tipo_sospecha=TipoSospecha.clinica, historia_clinica="Resumen",
        ))
        db.commit()
        return usuario

    return _crear
