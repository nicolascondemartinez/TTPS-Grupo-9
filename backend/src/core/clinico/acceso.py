"""Quién puede ver los datos de un paciente y quién puede hacer cambios. Todo acceso a un paciente pasa por acá.

- Ver (historia clínica, síntomas, familiograma, estudios, informes): el propio paciente, el médico que lo dio de
  alta y los médicos que el paciente autorizó (#23).
- Hacer cambios (alta de estudio, re-análisis, asignarle un cupón, reenviar credenciales): solo el médico que lo
  dio de alta. Un médico autorizado recibe 403: ya ve al paciente, no hay nada que ocultar.
"""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.clinico.models import PacienteMedicoAutorizado
from src.core.common.errors import ApiError
from src.core.common.validation import validar_uuid
from src.core.enums import RolUsuario
from src.core.models import Paciente, Usuario


def es_medico_del_alta(usuario: Usuario, paciente: Paciente) -> bool:
    return usuario.rol == RolUsuario.medico and usuario.id == paciente.medico_alta_id


def es_medico_autorizado(usuario: Usuario, paciente: Paciente) -> bool:
    return usuario.rol == RolUsuario.medico and any(a.medico_id == usuario.id for a in paciente.medicos_autorizados)


def puede_ver_paciente(usuario: Usuario, paciente: Paciente) -> bool:
    if usuario.id == paciente.usuario_id:
        return True
    return es_medico_del_alta(usuario, paciente) or es_medico_autorizado(usuario, paciente)


def obtener_paciente_visible(session: Session, paciente_id: str, usuario: Usuario) -> Paciente:
    """El paciente, si existe y el usuario lo puede ver. Si no, 404 (y no 403) para no revelar que existe."""
    paciente = session.get(Paciente, uuid.UUID(paciente_id)) if validar_uuid(paciente_id) else None
    if paciente is None or not puede_ver_paciente(usuario, paciente):
        raise ApiError(404, "PACIENTE_NO_ENCONTRADO", "El paciente no existe")
    return paciente


def exigir_medico_del_alta(usuario: Usuario, paciente: Paciente) -> None:
    """Para las acciones que cambian algo del paciente. Llamar después de comprobar que lo puede ver."""
    if not es_medico_del_alta(usuario, paciente):
        raise ApiError(403, "PACIENTE_DE_OTRO_MEDICO",
                       "Solo el médico que dio de alta al paciente puede hacer esto. Como médico autorizado, "
                       "podés ver sus datos pero no hacer cambios.")


def obtener_paciente_a_cargo(session: Session, paciente_id: str, medico: Usuario) -> Paciente:
    """El paciente, si el médico lo dio de alta. 404 si no lo ve; 403 si lo ve solo como médico autorizado."""
    paciente = obtener_paciente_visible(session, paciente_id, medico)
    exigir_medico_del_alta(medico, paciente)
    return paciente


def filtro_pacientes_visibles(usuario: Usuario):
    """Condición SQL con los pacientes que el usuario puede ver (para listados). Misma regla que puede_ver_paciente."""
    condicion = Paciente.usuario_id == usuario.id
    if usuario.rol == RolUsuario.medico:
        autorizados = select(PacienteMedicoAutorizado.paciente_id).where(PacienteMedicoAutorizado.medico_id == usuario.id)
        condicion = condicion | (Paciente.medico_alta_id == usuario.id) | Paciente.usuario_id.in_(autorizados)
    return condicion
