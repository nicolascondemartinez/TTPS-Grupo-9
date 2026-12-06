"""Cupón de descuento sobre el estudio (módulo 3).

Los cupones los genera el gerente médico y se los asigna el médico al paciente (eso es de la Persona 2).
Acá el paciente solo los usa: se validan antes de pagar y se marcan como usados al pagar.

Reglas:
- El cupón descuenta un porcentaje del total del presupuesto.
- Sirve una sola vez y solo para el paciente al que se lo asignaron. Eso lo controla el módulo 3.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.adapters.cupones import Cupones
from src.adapters.cupones.interfaz import normalizar_codigo
from src.core.common.errors import validation_error
from src.core.models import Cupon, Estudio, Usuario

CENTAVOS = Decimal("0.01")


@dataclass(frozen=True)
class CuponAplicado:
    codigo: str
    porcentaje: Decimal
    monto_total: Decimal
    descuento: Decimal

    @property
    def monto_a_pagar(self) -> Decimal:
        return self.monto_total - self.descuento


def leer_codigo(datos, obligatorio: bool = True) -> str | None:
    """El código que manda el front ({"codigo_cupon": "..."}), sin espacios ni guiones."""
    codigo = datos.get("codigo_cupon") if isinstance(datos, dict) else None
    if codigo is None and not obligatorio:
        return None  # pago sin cupón
    codigo = normalizar_codigo(codigo) if isinstance(codigo, str) else ""
    if not codigo:
        raise validation_error([{"campo": "codigo_cupon", "problema": "es obligatorio"}])
    return codigo


def calcular_descuento(monto_total: Decimal, porcentaje: Decimal) -> Decimal:
    # se redondea a centavos: 12,5 % de 590 = 73,75
    return (monto_total * porcentaje / 100).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def validar_cupon(cupones: Cupones, paciente: Usuario, codigo: str, monto_total: Decimal) -> CuponAplicado:
    """Le pregunta al módulo 3 si el cupón le sirve al paciente. Si no sirve, sale el error del
    módulo: 404 (no existe o es de otro), 409 (ya usado) o 400 (vencido)."""
    info = cupones.validar_cupon(paciente.id, codigo)
    porcentaje = info.descuento_porcentaje or Decimal("0")
    return CuponAplicado(info.codigo, porcentaje, monto_total, calcular_descuento(monto_total, porcentaje))


def canjear_cupon(session: Session, cupones: Cupones, paciente: Usuario, estudio: Estudio, codigo: str) -> Cupon | None:
    """Lo marca como usado en el módulo 3 y en la copia local, si existe (la crea quien genera el cupón)."""
    cupones.canjear_cupon(paciente.id, codigo)
    local = session.scalars(select(Cupon).where(Cupon.codigo_externo == codigo)).first()
    if local is not None:
        local.estudio_id = estudio.id
        local.usado_at = datetime.now(timezone.utc)
    return local