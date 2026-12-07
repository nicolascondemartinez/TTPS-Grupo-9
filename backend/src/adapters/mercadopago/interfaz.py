"""Mercado Pago (Checkout Pro). El sistema no toca la tarjeta: arma una "preferencia" (qué se cobra y adónde
vuelve el paciente), manda al paciente a la página de Mercado Pago y después consulta el pago para saber si
se aprobó. Nunca se confía en lo que llega en la URL de vuelta: siempre se le pregunta a Mercado Pago."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

# estados de un pago en Mercado Pago (solo nos importa "approved"; el resto es "todavía no" o "no")
APROBADO = "approved"


@dataclass(frozen=True)
class PedidoDePago:
    referencia: str  # el id de la cuota: vuelve en external_reference y así sabemos qué se pagó
    titulo: str  # lo que ve el paciente en Mercado Pago
    monto: Decimal  # en pesos
    url_vuelta: str  # pantalla del front a la que vuelve el paciente (con ?payment_id=...&status=...)
    url_notificacion: str | None = None  # webhook del back; None si el back no es público (localhost)
    email: str | None = None  # para completar el mail del pagador en Mercado Pago


@dataclass(frozen=True)
class Preferencia:
    id: str
    url_pago: str  # a donde se manda al paciente (init_point)


@dataclass(frozen=True)
class PagoMP:
    id: str
    estado: str  # approved | pending | in_process | rejected | cancelled | refunded ...
    referencia: str | None  # external_reference: el id de la cuota
    monto: Decimal  # en pesos

    @property
    def aprobado(self) -> bool:
        return self.estado == APROBADO


class MercadoPago(Protocol):
    def crear_preferencia(self, pedido: PedidoDePago) -> Preferencia: ...

    def consultar_pago(self, pago_id: str) -> PagoMP | None:
        """El pago, o None si Mercado Pago no lo conoce."""
        ...