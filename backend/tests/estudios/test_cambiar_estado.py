"""Validación explícita de transiciones junto con cambiar_estado_estudio(), contra la base."""
from datetime import date

import pytest
from sqlalchemy import func, select, text

from src.core.common.errors import ApiError
from src.core.enums import EstadoEstudio, RolUsuario, TipoSospecha
from src.core.estudios.estados import validar_transicion
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Estudio, EstudioHistorialEstado, Medico, Paciente, Patologia


@pytest.fixture(autouse=True)
def tablas_vacias(app, db):
    db.execute(text("TRUNCATE estudio, patologia CASCADE"))
    db.commit()


@pytest.fixture
def estudio(db, crear_usuario):
    medico = crear_usuario(rol=RolUsuario.medico, correo="medico@exoma.test")
    db.add(Medico(usuario_id=medico.id, matricula="MP-0001"))
    paciente = crear_usuario(rol=RolUsuario.paciente, correo="paciente@exoma.test")
    patologia = Patologia(nombre="Fabry")
    db.add(patologia)
    db.flush()
    db.add(Paciente(
        usuario_id=paciente.id, dni="30111222", fecha_nacimiento=date(1990, 1, 1), medico_alta_id=medico.id,
        diagnostico_presuntivo=[patologia], tipo_sospecha=TipoSospecha.clinica, historia_clinica="Resumen",
    ))
    db.flush()
    estudio = Estudio(paciente_id=paciente.id, medico_id=medico.id)
    db.add(estudio)
    db.commit()
    return estudio


def validar_y_cambiar(db, estudio, nuevo_estado, usuario_id=None):
    """Lo que hace un flujo que valida: primero la tabla, después el cambio compartido."""
    validar_transicion(estudio.estado, nuevo_estado)
    return cambiar_estado_estudio(db, estudio, nuevo_estado, usuario_id)


def filas_de_historial(db, estudio) -> int:
    return db.scalar(select(func.count()).select_from(EstudioHistorialEstado)
                     .where(EstudioHistorialEstado.estudio_id == estudio.id))


def test_una_transicion_valida_cambia_el_estado_y_la_registra(db, estudio):
    validar_y_cambiar(db, estudio, EstadoEstudio.pagado, estudio.paciente_id)
    db.commit()
    db.refresh(estudio)
    assert estudio.estado == EstadoEstudio.pagado
    [fila] = db.scalars(select(EstudioHistorialEstado).where(EstudioHistorialEstado.estudio_id == estudio.id))
    assert (fila.estado_anterior, fila.estado_nuevo, fila.usuario_id) == (
        EstadoEstudio.creado, EstadoEstudio.pagado, estudio.paciente_id)


def test_una_transicion_no_permitida_da_409_y_no_cambia_nada(db, estudio):
    with pytest.raises(ApiError) as error:
        validar_y_cambiar(db, estudio, EstadoEstudio.finalizado)
    assert (error.value.status, error.value.codigo) == (409, "TRANSICION_INVALIDA")
    db.commit()
    db.refresh(estudio)
    assert estudio.estado == EstadoEstudio.creado
    assert filas_de_historial(db, estudio) == 0


def test_cambiar_estado_estudio_sigue_sin_validar(db, estudio):
    # Los seeds y tests del grupo la usan para dejar un estudio en cualquier estado: no debe cambiar.
    cambiar_estado_estudio(db, estudio, EstadoEstudio.en_analisis_bioinformatica)
    db.commit()
    db.refresh(estudio)
    assert estudio.estado == EstadoEstudio.en_analisis_bioinformatica
