"""Presupuesto y pago del estudio.Reglas de negocio.
 No conoce Flask: recibe la sesión de la base y los datos ya validados.

Reglas (de la entrevista con el cliente):
- Precio fijo, no editable: USD 500 hasta 5 genes y USD 30 por cada gen adicional.
- El administrativo emite el presupuesto; el paciente lo ve y paga en un solo pago (simulado).
- Puede usar un cupón de descuento del módulo 3 (ver cupones.py).
- Con obra social (ver cobertura.py): si cubre una parte, el paciente paga la diferencia; si la rechaza,
  puede pagar el estudio completo de forma particular.
- Sin pago no hay turno: al pagar, el estudio pasa de Creado a Pagado.
- Cada pago queda en el registro financiero (MovimientoFinanciero) para el tablero futuro.
"""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.adapters.cupones import Cupones
from src.core.avisos.mail_service import MailSender
from src.core.avisos.service import notificar
from src.core.common.errors import ApiError
from src.core.common.validation import validar_uuid
from src.core.enums import ConceptoPago, EstadoEstudio, OrigenPago, RolUsuario, TipoAviso
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Cobertura, Estudio, MovimientoFinanciero, Presupuesto, Usuario
from src.core.pagos.cupones import CuponAplicado, canjear_cupon, validar_cupon

PRECIO_BASE = Decimal("500.00")
GENES_INCLUIDOS = 5
PRECIO_GEN_ADICIONAL = Decimal("30.00")


# --- Precio ---

def precio(cantidad_genes: int) -> Decimal:
    """USD 500 hasta 5 genes y USD 30 por cada gen adicional."""
    if cantidad_genes < 1:
        raise ValueError("El estudio tiene que tener al menos un gen")
    return PRECIO_BASE + PRECIO_GEN_ADICIONAL * max(0, cantidad_genes - GENES_INCLUIDOS)


def cantidad_de_genes(estudio: Estudio) -> int:
    """Genes pedidos en el análisis original (el número 1). Los re-análisis no se presupuestan acá."""
    original = next((a for a in estudio.analisis if a.numero == 1), None)
    return len(original.genes) if original else 0


# --- Busqueda y acceso ---

def obtener_estudio(session: Session, estudio_id: str, usuario: Usuario | None, bloquear: bool = False) -> Estudio:
    """El estudio, si existe y el usuario lo puede ver. Un paciente solo ve los suyos: si no es suyo,
    se responde 404 (y no 403) para no revelar que el estudio existe. usuario None = lo pide el sistema
    (una tarea programada).
    
    bloquear=True traba la fila hasta el commit: si llegan dos pagos a la vez, el segundo espera
    al primero y después encuentra el estudio ya pagado.
    """
    if not validar_uuid(estudio_id):
        raise ApiError(404, "ESTUDIO_NO_ENCONTRADO", "El estudio no existe")
    consulta = select(Estudio).where(Estudio.id == estudio_id)
    if bloquear:
        consulta = consulta.with_for_update()
    estudio = session.scalars(consulta).first()
    if estudio is None or (usuario is not None and usuario.rol == RolUsuario.paciente
                           and estudio.paciente_id != usuario.id):
        raise ApiError(404, "ESTUDIO_NO_ENCONTRADO", "El estudio no existe")
    return estudio


def _presupuesto_de(session: Session, estudio: Estudio) -> Presupuesto | None:
    return session.scalars(select(Presupuesto).where(Presupuesto.estudio_id == estudio.id)).first()


def cobertura_de(session: Session, estudio_id) -> Cobertura | None:
    return session.scalars(select(Cobertura).where(Cobertura.estudio_id == estudio_id)).first()


def monto_a_pagar(estudio: Estudio, presupuesto: Presupuesto, cobertura: Cobertura | None) -> tuple[Decimal, ConceptoPago]:
    """Lo que le toca pagar al paciente: la diferencia si la obra social autorizó una parte, si no el total."""
    if estudio.estado == EstadoEstudio.creado and cobertura is not None and cobertura.monto_paciente is not None:
        return cobertura.monto_paciente, ConceptoPago.diferencia_cobertura
    return presupuesto.monto_total, ConceptoPago.estudio


# --- Presupuesto ---

def listar_pendientes_de_presupuesto(session: Session) -> list[tuple[Estudio, int]]:
    """Estudios en Creado sin presupuesto, del más viejo al más nuevo, con su cantidad de genes."""
    consulta = (
        select(Estudio)
        .outerjoin(Presupuesto, Presupuesto.estudio_id == Estudio.id)
        .where(Estudio.estado == EstadoEstudio.creado, Presupuesto.id.is_(None))
        .order_by(Estudio.created_at)
    )
    return [(e, cantidad_de_genes(e)) for e in session.scalars(consulta)]

def listar_estudios_del_paciente(session: Session, paciente: Usuario) -> list[tuple[Estudio, Presupuesto | None, Cobertura | None]]:
    """Estudios del paciente (el más nuevo primero), cada uno con su presupuesto y su obra social, si tiene."""
    if paciente.rol != RolUsuario.paciente:
        raise ApiError(403, "SOLO_PACIENTES", "Esta consulta es solo para pacientes")
    consulta = (
        select(Estudio, Presupuesto, Cobertura)
        .outerjoin(Presupuesto, Presupuesto.estudio_id == Estudio.id)
        .outerjoin(Cobertura, Cobertura.estudio_id == Estudio.id)
        .where(Estudio.paciente_id == paciente.id)
        .order_by(Estudio.created_at.desc())
    )
    return [tuple(fila) for fila in session.execute(consulta)]



def emitir_presupuesto(session: Session, estudio_id: str, administrativo: Usuario, mail: MailSender) -> Presupuesto:
    estudio = obtener_estudio(session, estudio_id, administrativo, bloquear=True)
    if estudio.estado != EstadoEstudio.creado:
        raise ApiError(409, "ESTADO_INVALIDO", "Solo se puede presupuestar un estudio en estado Creado")
    if _presupuesto_de(session, estudio):
        raise ApiError(409, "PRESUPUESTO_YA_EMITIDO", "El estudio ya tiene un presupuesto emitido")
    genes = cantidad_de_genes(estudio)
    if genes == 0:
        raise ApiError(409, "ESTUDIO_SIN_GENES", "El estudio no tiene genes para presupuestar")

    presupuesto = Presupuesto(
        estudio_id=estudio.id, cantidad_genes=genes, monto_total=precio(genes), emitido_por_id=administrativo.id,
    )
    session.add(presupuesto)
    paciente = estudio.paciente.usuario
    notificar(session, paciente, TipoAviso.presupuesto_emitido, "Tu presupuesto está disponible",
    f"El presupuesto de tu estudio es de USD {presupuesto.monto_total}.", estudio_id=estudio.id, mail=mail)
    session.commit()

    return presupuesto


def obtener_presupuesto(session: Session, estudio_id: str, usuario: Usuario) -> Presupuesto:
    estudio = obtener_estudio(session, estudio_id, usuario)
    presupuesto = _presupuesto_de(session, estudio)
    if presupuesto is None:
        raise ApiError(404, "PRESUPUESTO_NO_EMITIDO", "El estudio todavía no tiene presupuesto")
    return presupuesto


# --- Pago particular ---

def _a_pagar(session: Session, estudio: Estudio) -> tuple[Decimal, ConceptoPago]:
    # Creado: todavía no pagó (o le falta la diferencia). Rechazado: la obra social no cubrió y paga particular.
    if estudio.estado not in (EstadoEstudio.creado, EstadoEstudio.rechazado):
        raise ApiError(409, "ESTADO_INVALIDO", "El estudio no está pendiente de pago")
    presupuesto = _presupuesto_de(session, estudio)
    if presupuesto is None:
        raise ApiError(409, "PRESUPUESTO_NO_EMITIDO", "El estudio todavía no tiene presupuesto")
    return monto_a_pagar(estudio, presupuesto, cobertura_de(session, estudio.id))


def ver_descuento(session: Session, estudio_id: str, paciente: Usuario, codigo: str, cupones: Cupones) -> CuponAplicado:
    """Antes de pagar: cuánto descuenta el cupón. No lo usa todavía."""
    estudio = obtener_estudio(session, estudio_id, paciente)
    monto, _ = _a_pagar(session, estudio)
    return validar_cupon(cupones, paciente, codigo, monto)


def pagar_particular(session: Session, estudio_id: str, paciente: Usuario, mail: MailSender,
                     codigo_cupon: str | None = None, cupones: Cupones | None = None) -> tuple[Estudio, Decimal, Decimal]:
    """Pago simulado, en un solo pago y con un cupón opcional: el total, o la diferencia si la obra social
    cubrió una parte. Registra el movimiento y pasa el estudio a Pagado.
    Devuelve el estudio, lo que pagó y lo que le descontó el cupón."""
    estudio = obtener_estudio(session, estudio_id, paciente, bloquear=True)
    monto, concepto = _a_pagar(session, estudio)

    descuento, cupon = Decimal("0"), None
    if codigo_cupon:
        aplicado = validar_cupon(cupones, paciente, codigo_cupon, monto)
        # el canje va antes que todo lo demás: si el módulo 3 lo rechaza, no se registra el pago
        cupon = canjear_cupon(session, cupones, paciente, estudio, aplicado.codigo)
        monto, descuento = aplicado.monto_a_pagar, aplicado.descuento

    if monto > 0:  # con un cupón del 100 % no entra plata, así que no hay movimiento
        session.add(MovimientoFinanciero(
            estudio_id=estudio.id, origen=OrigenPago.paciente, concepto=concepto,
            monto=monto, monto_descuento=descuento, cupon_id=cupon.id if cupon else None,
            registrado_por_id=paciente.id,
        ))
    cambiar_estado_estudio(session, estudio, EstadoEstudio.pagado, paciente.id)
    notificar(session, paciente, TipoAviso.puede_sacar_turno, "Pago registrado",
    "Ya podés sacar el turno para la extracción de sangre.", estudio_id=estudio.id, mail=mail)
    session.commit()

    return estudio, monto, descuento