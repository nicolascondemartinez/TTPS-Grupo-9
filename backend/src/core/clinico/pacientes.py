"""Alta y listado de pacientes (escenario "Dar de alta el paciente").

El alta es una sola transacción: si algo falla, no queda un paciente a medias. Orden:
1. Datos ya validados (validation.validar_alta_paciente) y perfil de médico de quien da el alta.
2. DNI y mail no repetidos (409).
3. Las patologías sospechadas se guardan como diagnóstico presuntivo. No se valida contra los síntomas: el
   CDSS solo orienta mientras el médico los elige (ver clinico/cdss.py) y la decisión es del médico.
4. Familiograma (si hay familiares y no se pidió seguir sin él): se genera antes de escribir nada.
5. Usuario (rol paciente, contraseña temporal y cambio obligatorio), paciente, síntomas, patologías, familiares
   y familiograma; commit.
6. Mail con las credenciales (después del commit: si falla, el alta no se pierde y se puede reenviar).
"""
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from src.core.avisos.mail_service import MailSender
from src.core.clinico import familiares as familiares_service
from src.core.clinico.credenciales import asignar_contrasena_temporal, enviar_credenciales
from src.core.clinico.acceso import es_medico_del_alta, filtro_pacientes_visibles, obtener_paciente_visible
from src.core.clinico.service import obtener_patologia, sintoma_en_cache
from src.core.common.errors import ApiError
from src.core.enums import RolUsuario
from src.core.models import Medico, Paciente, Usuario


def _duplicado(campo: str) -> ApiError:
    if campo == "dni":
        return ApiError(409, "DNI_DUPLICADO", "Ya existe un paciente con ese DNI", {"campo": "dni"})
    return ApiError(409, "MAIL_EN_USO", "Ya existe un usuario con ese mail", {"campo": "email"})



def dar_de_alta(session: Session, datos: dict, medico: Usuario, mail: MailSender, url_ingreso: str,
                hoy: date | None = None) -> tuple[Paciente, bool]:
    """Devuelve el paciente y si salió el mail con las credenciales."""
    hoy = hoy or date.today()
    if session.get(Medico, medico.id) is None:
        raise ApiError(409, "SIN_PERFIL_MEDICO", "Tu usuario no tiene perfil de médico (matrícula): pedí que lo carguen")
    if session.scalar(select(Paciente.usuario_id).where(Paciente.dni == datos["dni"])) is not None:
        raise _duplicado("dni")
    if session.scalar(select(Usuario.id).where(func.lower(Usuario.email) == datos["email"])) is not None:
        raise _duplicado("email")

    patologias = [obtener_patologia(session, i) for i in datos["patologia_ids"]]
    familiares = familiares_service.preparar_familiares(session, datos["familiares"])

    familiograma = None
    if not datos["sin_familiograma"]:
        familiograma = familiares_service.generar_familiograma(
            datos["nombre"], datos["apellido"], datos["fecha_nacimiento"], datos["sintomas"], familiares, al_dia=hoy)

    try:
        usuario = Usuario(
            email=datos["email"], nombre=datos["nombre"], apellido=datos["apellido"], telefono=datos["telefono"],
            rol=RolUsuario.paciente,
        )
        contrasena = asignar_contrasena_temporal(usuario)
        session.add(usuario)
        session.flush()
        paciente = Paciente(
            usuario_id=usuario.id, dni=datos["dni"], fecha_nacimiento=datos["fecha_nacimiento"],
            medico_alta_id=medico.id, tipo_sospecha=datos["tipo_sospecha"], historia_clinica=datos["historia_clinica"],
            diagnostico_presuntivo=patologias,
            sintomas=[sintoma_en_cache(session, s["snomed_code"], s["termino"]) for s in datos["sintomas"]],
        )
        session.add(paciente)
        session.flush()
        familiares_service.agregar_familiares(session, paciente, familiares)
        if familiograma is not None:
            familiares_service.guardar_familiograma(session, paciente, familiograma)
        session.commit()
    except IntegrityError as e:
        # Otro médico dio de alta el mismo DNI o mail en el mismo momento.
        session.rollback()
        raise _duplicado("dni" if "dni" in str(e.orig) else "email")
    except Exception:
        session.rollback()
        raise
    return paciente, enviar_credenciales(paciente, contrasena, mail, url_ingreso, hoy)


def listar_pacientes(session: Session, usuario: Usuario) -> list[Paciente]:
    """Los pacientes que el usuario puede ver (el médico, los que dio de alta), del más nuevo al más viejo."""
    consulta = (
        select(Paciente)
        .where(filtro_pacientes_visibles(usuario))
        .options(selectinload(Paciente.usuario), selectinload(Paciente.diagnostico_presuntivo))
        .order_by(Paciente.created_at.desc())
    )
    return list(session.scalars(consulta))


def ficha_del_paciente(session: Session, paciente_id: str, medico: Usuario) -> tuple[Paciente, Medico, bool]:
    """La ficha que ve el médico: el paciente, su médico tratante y si el que mira es ese médico (si no, lo ve como
    médico autorizado). 404 PACIENTE_NO_ENCONTRADO si no lo puede ver."""
    paciente = obtener_paciente_visible(session, paciente_id, medico)
    return paciente, session.get(Medico, paciente.medico_alta_id), es_medico_del_alta(medico, paciente)
