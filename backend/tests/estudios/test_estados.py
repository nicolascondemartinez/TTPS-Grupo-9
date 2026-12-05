"""Tests unitarios de la máquina de estados del estudio (sin base de datos)."""
import pytest

from src.core.common.errors import ApiError
from src.core.enums import EstadoEstudio as E
from src.core.estudios.estados import TRANSICIONES, es_transicion_valida, validar_transicion

# Las transiciones que ya usan los flujos del grupo: ninguna puede quedar afuera de la tabla.
USADAS_POR_EL_GRUPO = [
    (E.creado, E.pagado),                                        # pago particular
    (E.pagado, E.turno_sacado),                                  # sacar turno
    (E.turno_sacado, E.pagado),                                  # cancelar turno o inasistencia
    (E.turno_sacado, E.creado),                                  # quinta inasistencia: pierde el pago
    (E.turno_sacado, E.listo_para_retirar),                      # extracción
    (E.listo_para_retirar, E.en_camino_laboratorio_central),     # el transportista recoge la parada
    (E.en_camino_laboratorio_central, E.esperando_armado_lote),  # llegada al laboratorio central
    (E.esperando_armado_lote, E.en_viaje_a_corea),               # el lote sale hacia Corea
    (E.en_viaje_a_corea, E.pagado),                              # remuestreo
    (E.en_viaje_a_corea, E.en_analisis_bioinformatica),          # carga de datos crudos
    (E.en_analisis_bioinformatica, E.en_analisis_de_un_bioinformatico),  # un bioinformático lo toma
    (E.en_analisis_de_un_bioinformatico, E.finalizado),          # informe generado
    (E.finalizado, E.en_analisis_bioinformatica),                # re-análisis
]


def test_todos_los_estados_estan_en_la_tabla():
    assert set(TRANSICIONES) == set(E)
    for destinos in TRANSICIONES.values():
        assert destinos <= set(E)


@pytest.mark.parametrize("desde,hacia", USADAS_POR_EL_GRUPO)
def test_las_transiciones_que_usa_el_grupo_son_validas(desde, hacia):
    assert es_transicion_valida(desde, hacia)
    validar_transicion(desde, hacia)  # no lanza


@pytest.mark.parametrize("desde,hacia", [
    (E.creado, E.turno_sacado),            # sin pagar
    (E.creado, E.finalizado),
    (E.pagado, E.en_viaje_a_corea),        # se saltea la logística
    (E.finalizado, E.creado),
    (E.en_analisis_bioinformatica, E.finalizado),  # sin que lo tome un bioinformático
])
def test_una_transicion_no_permitida_da_409(desde, hacia):
    assert not es_transicion_valida(desde, hacia)
    with pytest.raises(ApiError) as error:
        validar_transicion(desde, hacia)
    assert error.value.status == 409
    assert error.value.codigo == "TRANSICION_INVALIDA"
    assert error.value.detalle == {"estado_actual": desde.value, "estado_pedido": hacia.value}


@pytest.mark.parametrize("estado", list(E))
def test_pasar_al_mismo_estado_no_es_valido(estado):
    assert not es_transicion_valida(estado, estado)


def test_rechazado_todavia_no_tiene_salida():
    assert TRANSICIONES[E.rechazado] == frozenset()
