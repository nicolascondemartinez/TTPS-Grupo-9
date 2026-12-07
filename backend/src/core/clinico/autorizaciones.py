"""Médicos que el paciente autoriza a ver su historia clínica (#23, requerimiento nuevo).

El médico autorizado ve lo mismo que el médico que lo dio de alta (ficha, familiograma, estudios e informes), pero no
hace cambios: eso lo controla core/clinico/acceso.py. La autorización no se quita (el requerimiento no lo pide)."""
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from src.core.avisos.mail_service import MailSender
from src.core.avisos.service import notificar
from src.core.clinico.models import PacienteMedicoAutorizado
from src.core.common.errors import ApiError, validation_error
from src.core.common.validation import validar_uuid
from src.core.enums import TipoAviso
from src.core.models import Medico, Paciente, Usuario


@dataclass(frozen=True)
class MedicosDelPaciente:
    medico_alta: Medico
    autorizados: list[PacienteMedicoAutorizado]  # el más reciente primero
    disponibles: list[Medico]  # los que todavía puede autorizar, por apellido y nombre


def _paciente_propio(session: Session, paciente_id: str, usuario: Usuario) -> Paciente:
    """Las autorizaciones las ve y las da solo el propio paciente. Si no es él, 404 (no revela si existe)."""
    paciente = session.get(Paciente, uuid.UUID(paciente_id)) if validar_uuid(paciente_id) else None
    if paciente is None or paciente.usuario_id != usuario.id:
        raise ApiError(404, "PACIENTE_NO_ENCONTRADO", "El paciente no existe")
    return paciente


def _medicos_activos(session: Session) -> list[Medico]:
    return list(session.scalars(
        select(Medico).join(Usuario, Usuario.id == Medico.usuario_id).where(Usuario.activo.is_(True))
        .order_by(Usuario.apellido, Usuario.nombre)
        .options(selectinload(Medico.usuario).selectinload(Usuario.especialidades))
    ))


def medicos_del_paciente(session: Session, paciente_id: str, usuario: Usuario) -> MedicosDelPaciente:
    paciente = _paciente_propio(session, paciente_id, usuario)
    autorizados = list(session.scalars(
        select(PacienteMedicoAutorizado).where(PacienteMedicoAutorizado.paciente_id == paciente.usuario_id)
        .order_by(PacienteMedicoAutorizado.autorizado_at.desc())
        .options(selectinload(PacienteMedicoAutorizado.medico).selectinload(Medico.usuario)
                 .selectinload(Usuario.especialidades))
    ))
    ya_ven = {paciente.medico_alta_id} | {a.medico_id for a in autorizados}
    disponibles = [m for m in _medicos_activos(session) if m.usuario_id not in ya_ven]
    return MedicosDelPaciente(session.get(Medico, paciente.medico_alta_id), autorizados, disponibles)


def validar_autorizacion(datos) -> str:
    medico_id = datos.get("medico_id") if isinstance(datos, dict) else None
    if not isinstance(medico_id, str) or not validar_uuid(medico_id):
        raise validation_error([{"campo": "medico_id", "problema": "elegí un médico"}])
    return medico_id


def autorizar_medico(session: Session, paciente_id: str, medico_id: str, usuario: Usuario,
                     mail: MailSender | None = None) -> tuple[PacienteMedicoAutorizado, bool]:
    """El paciente autoriza a un médico activo. Devuelve la autorización y si es nueva: autorizar otra vez al mismo
    médico no duplica nada ni lo vuelve a avisar. 404 MEDICO_NO_ENCONTRADO si no existe o está inactivo;
    409 MEDICO_DEL_ALTA si es el médico que ya lo atiende. Al médico le llega un aviso y un mail."""
    paciente = _paciente_propio(session, paciente_id, usuario)
    medico = session.get(Medico, uuid.UUID(medico_id))
    if medico is None or not medico.usuario.activo:
        raise ApiError(404, "MEDICO_NO_ENCONTRADO", "El médico no existe")
    if medico.usuario_id == paciente.medico_alta_id:
        raise ApiError(409, "MEDICO_DEL_ALTA", "Es tu médico tratante: ya puede ver tu historia clínica")
    existente = session.get(PacienteMedicoAutorizado, (paciente.usuario_id, medico.usuario_id))
    if existente is not None:
        return existente, False

    autorizacion = PacienteMedicoAutorizado(paciente_id=paciente.usuario_id, medico_id=medico.usuario_id)
    session.add(autorizacion)
    nombre = f"{paciente.usuario.nombre} {paciente.usuario.apellido}"
    notificar(session, medico.usuario, TipoAviso.medico_autorizado, "Un paciente te autorizó a ver su historia clínica",
              f"{nombre} (DNI {paciente.dni}) te autorizó a ver su historia clínica, sus estudios y sus informes. "
              "Lo encontrás en Pacientes. Podés ver sus datos, pero los cambios los hace su médico tratante.",
              mail=mail)
    try:
        session.commit()
    except IntegrityError:  # el mismo pedido dos veces a la vez: ganó el otro
        session.rollback()
        return session.get(PacienteMedicoAutorizado, (paciente.usuario_id, medico.usuario_id)), False
    return autorizacion, True
