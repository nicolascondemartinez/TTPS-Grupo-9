"""Validación de las entradas de cupones: devuelve los datos limpios o un 400 con el detalle de cada campo."""
from dataclasses import dataclass
from decimal import Decimal

from src.adapters.cupones.interfaz import normalizar_codigo, validar_cantidad, validar_descuento
from src.core.common.errors import ApiError, validation_error
from src.core.common.validation import validar_uuid


@dataclass(frozen=True)
class DatosGeneracion:
    descuento_porcentaje: Decimal
    cantidad: int


def _cuerpo(datos) -> dict:
    if not isinstance(datos, dict):
        raise validation_error([{"campo": "cuerpo", "problema": "se esperaba un objeto JSON"}])
    return datos


def validar_generacion(datos) -> DatosGeneracion:
    """{"descuento_porcentaje": 15, "cantidad": 10}. Mismas reglas que el módulo 3 (más de 0 y hasta 100 %;
    de 1 a 1000 cupones), para no mandarle un pedido que va a rechazar."""
    datos = _cuerpo(datos)
    problemas = []
    descuento = cantidad = None
    try:
        descuento = validar_descuento(datos.get("descuento_porcentaje"))
    except ApiError as e:  # validation_error del adaptador
        problemas += e.detalle["campos"]
    try:
        cantidad = validar_cantidad(datos.get("cantidad"))
    except ApiError as e:
        problemas += e.detalle["campos"]
    if problemas:
        raise validation_error(problemas)
    return DatosGeneracion(descuento, cantidad)


def validar_id(datos, campo: str) -> str:
    """El id de un usuario ({"medico_id": "<uuid>"} o {"paciente_id": "<uuid>"})."""
    valor = _cuerpo(datos).get(campo)
    if not isinstance(valor, str) or not validar_uuid(valor):
        raise validation_error([{"campo": campo, "problema": "es obligatorio"}])
    return valor


def validar_codigo(codigo: str) -> str:
    """El código de la URL, sin espacios ni guiones (como lo guarda el módulo)."""
    codigo = normalizar_codigo(codigo)
    if not codigo or len(codigo) > 100 or not codigo.isalnum():
        raise validation_error([{"campo": "codigo", "problema": "no es un código de cupón válido"}])
    return codigo
