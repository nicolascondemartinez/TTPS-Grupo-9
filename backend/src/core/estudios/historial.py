"""Consulta de estudios (escenario "Consultar el historial de estudios"): el listado, el detalle y el historial de un
paciente.

Lo ven el médico tratante (pantalla Estudios) y el paciente (Mis estudios), con la misma regla de acceso que el resto
de la historia clínica (clinico.acceso): el paciente solo ve los suyos y el médico los de sus pacientes. Si no lo puede
ver, 404 como si no existiera.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from src.core.clinico.acceso import filtro_pacientes_visibles, obtener_paciente_visible
from src.core.estudios.reanalisis import obtener_estudio_visible
from src.core.models import Analisis, AnalisisGen, AnalisisPatologia, Estudio, Medico, Paciente, Usuario

# Lo que muestra el detalle de un estudio, cargado de una vez.
_DETALLE = (
    selectinload(Estudio.medico).selectinload(Medico.usuario),
    selectinload(Estudio.historial),
    selectinload(Estudio.analisis).selectinload(Analisis.patologias).selectinload(AnalisisPatologia.patologia),
    selectinload(Estudio.analisis).selectinload(Analisis.genes).selectinload(AnalisisGen.gen),
)


def listar_estudios_visibles(session: Session, usuario: Usuario) -> list[Estudio]:
    """Los estudios de los pacientes que el usuario puede ver, el más nuevo primero (pantalla Estudios del médico)."""
    return list(session.scalars(
        select(Estudio)
        .join(Paciente, Paciente.usuario_id == Estudio.paciente_id)
        .where(filtro_pacientes_visibles(usuario))
        .order_by(Estudio.created_at.desc())
        .options(selectinload(Estudio.paciente).selectinload(Paciente.usuario),
                 selectinload(Estudio.analisis).selectinload(Analisis.patologias).selectinload(AnalisisPatologia.patologia))
    ))


def obtener_estudio(session: Session, estudio_id: str, usuario: Usuario) -> tuple[Estudio, Paciente]:
    """El estudio con todo lo que muestra su detalle, y su paciente. 404 ESTUDIO_NO_ENCONTRADO si no lo puede ver."""
    estudio = obtener_estudio_visible(session, estudio_id, usuario)
    estudio = session.scalars(select(Estudio).where(Estudio.id == estudio.id).options(*_DETALLE)).one()
    return estudio, session.get(Paciente, estudio.paciente_id)


def listar_estudios(session: Session, paciente_id: str, usuario: Usuario) -> tuple[Paciente, list[Estudio]]:
    """El paciente y sus estudios, el más nuevo primero, con sus análisis y el recorrido de estados ya cargados."""
    paciente = obtener_paciente_visible(session, paciente_id, usuario)
    estudios = session.scalars(
        select(Estudio)
        .where(Estudio.paciente_id == paciente.usuario_id)
        .order_by(Estudio.created_at.desc())
        .options(*_DETALLE)
    ).all()
    return paciente, list(estudios)
