"""Máquina de estados del estudio: qué cambios de estado están permitidos. No conoce la base.

La tabla sale de los flujos que ya usa el grupo (pagos, turnos, logística, análisis) y del re-análisis.
La validación es explícita: cambiar_estado_estudio() no la aplica (los seeds y tests del grupo la usan para
dejar un estudio en cualquier estado). Un flujo que quiera validar llama a validar_transicion() antes:

    validar_transicion(estudio.estado, EstadoEstudio.pagado)
    cambiar_estado_estudio(session, estudio, EstadoEstudio.pagado, usuario.id)
"""
from src.core.common.errors import ApiError
from src.core.enums import EstadoEstudio as E

TRANSICIONES: dict[E, frozenset[E]] = {
    # Pago particular o pedido de autorización a la obra social.
    E.creado: frozenset({E.pagado, E.esperando_autorizacion}),
    # La obra social cubre todo (pagado), una parte (vuelve a creado a pagar la diferencia) o rechaza.
    E.esperando_autorizacion: frozenset({E.pagado, E.creado, E.rechazado}),
    # Tras el rechazo: pago particular o demanda a la obra social.
    E.rechazado: frozenset({E.pagado, E.demanda_en_curso}),
    # La obra social revisa la demanda: mismas respuestas que la autorización.
    E.demanda_en_curso: frozenset({E.pagado, E.creado, E.rechazado}),
    E.pagado: frozenset({E.turno_sacado}),
    # Cancelar el turno o faltar (vuelve a pagado), quinta inasistencia (pierde el pago) o extracción.
    E.turno_sacado: frozenset({E.pagado, E.creado, E.listo_para_retirar}),
    E.listo_para_retirar: frozenset({E.en_camino_laboratorio_central}),
    E.en_camino_laboratorio_central: frozenset({E.esperando_armado_lote}),
    E.esperando_armado_lote: frozenset({E.en_viaje_a_corea}),
    # Llegan los datos crudos, o Corea avisa que la muestra se desnaturalizó (remuestreo: vuelve a pagado).
    E.en_viaje_a_corea: frozenset({E.en_analisis_bioinformatica, E.pagado}),
    E.en_analisis_bioinformatica: frozenset({E.en_analisis_de_un_bioinformatico}),
    E.en_analisis_de_un_bioinformatico: frozenset({E.finalizado}),
    # Re-análisis: mismo estudio, sin nueva extracción.
    E.finalizado: frozenset({E.en_analisis_bioinformatica}),
}


def es_transicion_valida(desde: E, hacia: E) -> bool:
    return hacia in TRANSICIONES.get(desde, frozenset())


def validar_transicion(desde: E, hacia: E) -> None:
    """409 si el estudio no puede pasar de `desde` a `hacia` (pasar al mismo estado tampoco es un cambio válido)."""
    if not es_transicion_valida(desde, hacia):
        raise ApiError(
            409, "TRANSICION_INVALIDA", "El estudio no puede pasar a ese estado desde el estado actual",
            {"estado_actual": desde.value, "estado_pedido": hacia.value},
        )
