"""Registro financiero: consulta de los movimientos (nunca se editan ni se borran) y los totales que va
a usar el tablero futuro: caja por día, lo cobrado a cada obra social y lo que todavía deben los pacientes.

No conoce Flask: los filtros llegan como un dict de textos (los parámetros de la URL).
"""
import csv
import io
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.common.errors import validation_error
from src.core.enums import ConceptoPago, EstadoEstudio, OrigenPago
from src.core.models import Cobertura, Cuota, Cupon, Estudio, MovimientoFinanciero, PlanPago, Presupuesto
from src.core.pagos.cuotas import plan_vigente, saldo
from src.core.pagos.service import monto_a_pagar
from src.core.turnos.calendario import ZONA_ARGENTINA

CERO = Decimal("0.00")
CONCEPTOS = {
    ConceptoPago.estudio: "Pago del estudio",
    ConceptoPago.diferencia_cobertura: "Diferencia de cobertura",
    ConceptoPago.cobertura_obra_social: "Cobertura de obra social",
}


@dataclass(frozen=True)
class Filtros:
    desde: date | None = None  # inclusive, en hora argentina
    hasta: date | None = None  # inclusive
    origen: OrigenPago | None = None
    concepto: ConceptoPago | None = None


def leer_filtros(parametros) -> Filtros:
    """?desde=AAAA-MM-DD&hasta=AAAA-MM-DD&origen=paciente|obra_social&concepto=... (todos opcionales)."""
    errores = []

    def fecha(campo):
        texto = parametros.get(campo) or None
        if texto is None:
            return None
        try:
            return date.fromisoformat(texto)
        except ValueError:
            errores.append({"campo": campo, "problema": "La fecha tiene que tener el formato AAAA-MM-DD"})

    def opcion(campo, enum):
        texto = parametros.get(campo) or None
        if texto is None:
            return None
        try:
            return enum(texto)
        except ValueError:
            errores.append({"campo": campo, "problema": f"Valor inválido: {texto}"})

    filtros = Filtros(fecha("desde"), fecha("hasta"), opcion("origen", OrigenPago), opcion("concepto", ConceptoPago))
    if filtros.desde and filtros.hasta and filtros.desde > filtros.hasta:
        errores.append({"campo": "hasta", "problema": "La fecha hasta no puede ser anterior a la fecha desde"})
    if errores:
        raise validation_error(errores)
    return filtros


def _inicio_del_dia(dia: date) -> datetime:
    return datetime.combine(dia, datetime.min.time(), tzinfo=ZONA_ARGENTINA)


def _aplicar(consulta, filtros: Filtros):
    if filtros.desde:
        consulta = consulta.where(MovimientoFinanciero.created_at >= _inicio_del_dia(filtros.desde))
    if filtros.hasta:  # hasta el final de ese día
        consulta = consulta.where(MovimientoFinanciero.created_at < _inicio_del_dia(filtros.hasta + timedelta(days=1)))
    if filtros.origen:
        consulta = consulta.where(MovimientoFinanciero.origen == filtros.origen)
    if filtros.concepto:
        consulta = consulta.where(MovimientoFinanciero.concepto == filtros.concepto)
    return consulta


# --- Listado ---

def listar_movimientos(session: Session, filtros: Filtros) -> list[tuple[MovimientoFinanciero, Estudio, str | None, str | None]]:
    """Movimientos del más nuevo al más viejo, cada uno con su estudio, la obra social (si la tiene) y el cupón."""
    consulta = (
        select(MovimientoFinanciero, Estudio, Cobertura.obra_social_nombre, Cupon.codigo_externo)
        .join(Estudio, Estudio.id == MovimientoFinanciero.estudio_id)
        .outerjoin(Cobertura, Cobertura.estudio_id == Estudio.id)
        .outerjoin(Cupon, Cupon.id == MovimientoFinanciero.cupon_id)
        .order_by(MovimientoFinanciero.created_at.desc())
    )
    return [tuple(fila) for fila in session.execute(_aplicar(consulta, filtros))]


def a_csv(filas) -> str:
    """Separado por punto y coma, para que Excel en español lo abra en columnas."""
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=";")
    escritor.writerow(["Fecha", "Paciente", "DNI", "Estudio", "Origen", "Concepto", "Cuota", "Obra social",
                       "Cupón", "Descuento", "Monto", "Moneda"])
    for movimiento, estudio, obra_social, cupon in filas:
        usuario = estudio.paciente.usuario
        escritor.writerow([
            movimiento.created_at.astimezone(ZONA_ARGENTINA).strftime("%d/%m/%Y %H:%M"),
            f"{usuario.apellido}, {usuario.nombre}",
            estudio.paciente.dni,
            str(estudio.id),
            "Obra social" if movimiento.origen == OrigenPago.obra_social else "Paciente",
            CONCEPTOS[movimiento.concepto],
            texto_cuota(movimiento),
            obra_social or "",
            cupon or "",
            movimiento.monto_descuento,
            movimiento.monto,
            movimiento.moneda,
        ])
    return salida.getvalue()

def texto_cuota(movimiento: MovimientoFinanciero) -> str:
    """ "2 de 6" si el movimiento es una cuota de Mercado Pago; vacío si no."""
    cuota = movimiento.cuota
    return f"{cuota.numero} de {cuota.plan.cantidad_cuotas}" if cuota else ""

# --- Totales para el tablero ---

def resumen(session: Session, filtros: Filtros) -> dict:
    """Totales del período filtrado, más lo que deben hoy los pacientes (no depende de las fechas)."""
    filas = listar_movimientos(session, filtros)
    total = sum((m.monto for m, *_ in filas), CERO)
    de_pacientes = sum((m.monto for m, *_ in filas if m.origen == OrigenPago.paciente), CERO)
    descuentos = sum((m.monto_descuento for m, *_ in filas), CERO)

    por_dia: dict[date, Decimal] = {}
    por_obra_social: dict[str, list] = {}
    for movimiento, _, obra_social, _ in filas:
        dia = movimiento.created_at.astimezone(ZONA_ARGENTINA).date()
        por_dia[dia] = por_dia.get(dia, CERO) + movimiento.monto
        if movimiento.origen == OrigenPago.obra_social:
            acumulado = por_obra_social.setdefault(obra_social, [CERO, 0])
            acumulado[0] += movimiento.monto
            acumulado[1] += 1

    return {
        "total": total,
        "de_pacientes": de_pacientes,
        "de_obras_sociales": total - de_pacientes,
        "descuentos": descuentos,
        "caja_por_dia": sorted(por_dia.items()),
        "por_obra_social": sorted(((n, t, c) for n, (t, c) in por_obra_social.items()), key=lambda x: -x[1]),
        "deuda_por_paciente": deuda_por_paciente(session),
    }


def deuda_por_paciente(session: Session) -> list[tuple[Estudio, Decimal, PlanPago | None]]:
    """Lo que deben los pacientes, con su plan de cuotas si eligieron uno:
    - estudios con el presupuesto emitido que esperan el pago (el total, o la diferencia si la obra social
      cubrió una parte), del más viejo al más nuevo;
    - después, estudios ya pagados en parte que tienen cuotas pendientes."""
    consulta = (
        select(Estudio, Presupuesto, Cobertura)
        .join(Presupuesto, Presupuesto.estudio_id == Estudio.id)
        .outerjoin(Cobertura, Cobertura.estudio_id == Estudio.id)
        .where(Estudio.estado == EstadoEstudio.creado)
        .order_by(Presupuesto.emitido_at)
    )
    deudas = []
    for estudio, presupuesto, cobertura in session.execute(consulta):
        plan = plan_vigente(session, estudio)
        monto = saldo(plan) if plan else monto_a_pagar(estudio, presupuesto, cobertura)[0]
        deudas.append((estudio, monto, plan))

    con_cuotas = (
        select(PlanPago)
        .join(Estudio, Estudio.id == PlanPago.estudio_id)
        .where(Estudio.estado != EstadoEstudio.creado,
               PlanPago.id.in_(select(Cuota.plan_id).where(Cuota.pagada_at.is_(None))))
        .order_by(PlanPago.created_at)
    )
    for plan in session.scalars(con_cuotas):
        if plan_vigente(session, plan.estudio) is plan:  # los planes perdidos no se cobran
            deudas.append((plan.estudio, saldo(plan), plan))
    return deudas