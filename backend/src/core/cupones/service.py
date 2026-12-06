"""Cupones de descuento: el gerente médico los genera y se los asigna a los médicos, y el médico se los asigna a sus
pacientes (escenario "Generar el cupón de descuento" y LEL "Asignar cupón"). El uso al pagar es de pagos (Persona 3).

El módulo 3 es la fuente de verdad: decide si un cupón está vigente, a quién pertenece y si ya se usó. La tabla
`cupon` es nuestra copia: guarda qué cupones generó el gerente y a qué médico y paciente se asignaron, para listarlos
con nombres. El estado y el vencimiento que se muestran salen siempre del módulo.

Las escrituras en el módulo no se pueden deshacer: primero se controla todo lo que se puede controlar acá, después se
escribe en el módulo y al final en la base.

Ids que se mandan al módulo: el `usuario_id` del médico y del paciente (el paciente, el mismo que usa pagos al canjear).
"""
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.adapters.cupones import Cupones, CuponInexistente, CuponNoDisponible, CuponNoHabilitado, EstadoCupon, InfoCupon
from src.core.avisos.mail_service import MailSender
from src.core.avisos.service import notificar
from src.core.clinico.acceso import obtener_paciente_a_cargo
from src.core.common.errors import ApiError
from src.core.cupones.validation import DatosGeneracion
from src.core.enums import RolUsuario, TipoAviso
from src.core.models import Cupon, GerenteMedico, Medico, Usuario


@dataclass
class CuponConEstado:
    """Nuestra copia del cupón, lo que dice el módulo (None si el módulo no lo tiene) y los usuarios asignados."""
    cupon: Cupon
    modulo: InfoCupon | None
    medico: Usuario | None
    paciente: Usuario | None


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def generar(session: Session, gerente: Usuario, datos: DatosGeneracion, cupones: Cupones) -> list[Cupon]:
    """Le pide los cupones al módulo y guarda nuestra copia. 409 SIN_PERFIL_GERENTE si el usuario no tiene el perfil."""
    if session.get(GerenteMedico, gerente.id) is None:
        raise ApiError(409, "SIN_PERFIL_GERENTE", "Tu usuario no tiene el perfil de gerente médico")
    generados = cupones.generar_cupones(datos.descuento_porcentaje, datos.cantidad)
    ahora = _ahora()
    nuevos = [Cupon(codigo_externo=info.codigo, descuento_porcentaje=info.descuento_porcentaje or datos.descuento_porcentaje,
                    gerente_id=gerente.id, emitido_at=ahora) for info in generados]
    session.add_all(nuevos)
    session.commit()
    return nuevos


def asignar_a_medico(session: Session, codigo: str, medico_id: str, cupones: Cupones) -> Cupon:
    """El gerente le asigna un cupón disponible a un médico. 404 si el cupón o el médico no existen; 409
    CUPON_YA_ASIGNADO si ya tiene médico; 400 si el módulo dice que venció."""
    cupon = _cupon(session, codigo, bloquear=True)
    medico = session.get(Medico, uuid.UUID(medico_id))
    if medico is None or not medico.usuario.activo:
        raise ApiError(404, "MEDICO_NO_ENCONTRADO", "El médico no existe")
    if cupon.medico_id is not None:
        raise ApiError(409, "CUPON_YA_ASIGNADO", "El cupón ya está asignado a un médico", {"codigo": codigo})
    cupones.asignar_a_medico(medico.usuario_id, codigo)
    cupon.medico_id = medico.usuario_id
    cupon.asignado_medico_at = _ahora()
    session.commit()
    return cupon


def asignar_a_paciente(session: Session, codigo: str, paciente_id: str, medico: Usuario, cupones: Cupones,
                       mail: MailSender | None = None) -> Cupon:
    """El médico le asigna uno de sus cupones a uno de sus pacientes, y al paciente le llega un aviso y un mail con el
    código. 404 si el cupón no es del médico o no ve al paciente; 403 si lo ve solo como médico autorizado; 409 CUPON_YA_ASIGNADO o PACIENTE_CON_CUPON
    (el módulo admite un solo cupón por paciente, aunque ya lo haya usado); 400 si el módulo dice que venció."""
    cupon = _cupon(session, codigo, bloquear=True)
    if cupon.medico_id != medico.id:
        raise CuponInexistente(codigo, "El cupón no existe o no es tuyo.")
    paciente = obtener_paciente_a_cargo(session, paciente_id, medico)
    if cupon.paciente_id is not None:
        raise ApiError(409, "CUPON_YA_ASIGNADO", "El cupón ya está asignado a un paciente", {"codigo": codigo})
    if session.scalar(select(Cupon.id).where(Cupon.paciente_id == paciente.usuario_id)) is not None:
        raise ApiError(409, "PACIENTE_CON_CUPON", "El paciente ya recibió un cupón: se puede dar uno solo por paciente")
    cupones.asignar_a_paciente(medico.id, paciente.usuario_id, codigo)
    cupon.paciente_id = paciente.usuario_id
    cupon.asignado_paciente_at = _ahora()
    descuento = f"{cupon.descuento_porcentaje.normalize():f} %"
    notificar(session, paciente.usuario, TipoAviso.cupon_asignado, "Tenés un cupón de descuento",
              f"{medico.nombre} {medico.apellido} te dio un cupón del {descuento} para tu exoma clínico. "
              f"Código: {cupon.codigo_externo}. Escribilo en Presupuesto y pago antes de pagar. Sirve una sola vez.",
              mail=mail)
    session.commit()
    return cupon


def listar(session: Session, usuario: Usuario, cupones: Cupones) -> list[CuponConEstado]:
    """El gerente ve todos los cupones; el médico, los suyos. El más nuevo primero, con el estado del módulo."""
    consulta = select(Cupon).order_by(Cupon.created_at.desc(), Cupon.codigo_externo)
    if usuario.rol == RolUsuario.gerente_medico:
        del_modulo = cupones.listar_cupones()
    elif usuario.rol == RolUsuario.medico:
        consulta = consulta.where(Cupon.medico_id == usuario.id)
        del_modulo = cupones.listar_cupones(medico_id=usuario.id)
    else:
        return []
    locales = list(session.scalars(consulta))
    if not locales:
        return []
    por_codigo = {info.codigo: info for info in del_modulo}
    ids = {c.medico_id for c in locales} | {c.paciente_id for c in locales}
    usuarios = {u.id: u for u in session.scalars(select(Usuario).where(Usuario.id.in_(ids - {None})))}
    return [CuponConEstado(c, por_codigo.get(c.codigo_externo), usuarios.get(c.medico_id), usuarios.get(c.paciente_id))
            for c in locales]


def para_imprimir(session: Session, codigo: str, usuario: Usuario, cupones: Cupones) -> CuponConEstado:
    """Lo que lleva el PDF del cupón. Lo descarga el gerente (cualquiera) o el médico (los suyos); si no, 404. Solo
    mientras se pueda usar: 404 si el módulo no lo tiene, 409 si ya se usó, 400 si venció."""
    cupon = _cupon(session, codigo)
    if usuario.rol != RolUsuario.gerente_medico and cupon.medico_id != usuario.id:
        raise CuponInexistente(codigo)
    info = cupones.consultar_cupon(codigo)
    if info is None:
        raise CuponInexistente(codigo, "El módulo de cupones no tiene este cupón.")
    if info.estado == EstadoCupon.usado:
        raise CuponNoDisponible(codigo, "El cupón ya se usó.")
    if info.vencido:
        raise CuponNoHabilitado(codigo, "El cupón está vencido.")
    paciente = session.get(Usuario, cupon.paciente_id) if cupon.paciente_id else None
    medico = session.get(Usuario, cupon.medico_id) if cupon.medico_id else None
    return CuponConEstado(cupon, info, medico, paciente)


def _cupon(session: Session, codigo: str, bloquear: bool = False) -> Cupon:
    """Nuestra copia del cupón. Con `bloquear`, traba la fila hasta el commit: dos asignaciones del mismo cupón al
    mismo tiempo se hacen una después de la otra."""
    consulta = select(Cupon).where(Cupon.codigo_externo == codigo)
    cupon = session.scalars(consulta.with_for_update() if bloquear else consulta).first()
    if cupon is None:
        raise CuponInexistente(codigo)
    return cupon
