"""JSON de presupuestos y pagos que va a recibir
el front. Los montos van como texto ("590.00") para no perder precisión."""
from src.core.enums import EstadoEstudio
from src.core.pagos.cuotas import CANTIDADES_DE_CUOTAS, COTIZACION_DOLAR, cuotas_pagadas, proxima_cuota, saldo
from src.core.pagos.service import GENES_INCLUIDOS, PRECIO_BASE, PRECIO_GEN_ADICIONAL, monto_a_pagar


def presupuesto_view(presupuesto) -> dict:
    return {
        "id": str(presupuesto.id),
        "estudio_id": str(presupuesto.estudio_id),
        "cantidad_genes": presupuesto.cantidad_genes,
        "genes_incluidos": GENES_INCLUIDOS,
        "genes_adicionales": max(0, presupuesto.cantidad_genes - GENES_INCLUIDOS),
        "precio_base": str(PRECIO_BASE),
        "precio_gen_adicional": str(PRECIO_GEN_ADICIONAL),
        "monto_total": str(presupuesto.monto_total),
        "moneda": presupuesto.moneda,
        "emitido_at": presupuesto.emitido_at.isoformat(),
    }


def pago_view(estudio, monto, descuento) -> dict:
    return {
        "estudio_id": str(estudio.id),
        "monto": str(monto),
        "descuento": str(descuento),
        "moneda": "USD",
        "estado_estudio": estudio.estado.value,
    }


def cupon_view(aplicado) -> dict:
    """Lo que descuenta un cupón, antes de pagar."""
    return {
        "codigo": aplicado.codigo,
        "descuento_porcentaje": str(aplicado.porcentaje),
        "monto_total": str(aplicado.monto_total),
        "descuento": str(aplicado.descuento),
        "monto_a_pagar": str(aplicado.monto_a_pagar),
    }

def pendientes_de_presupuesto_view(pendientes, precio) -> dict:
    """pendientes: [(estudio, cantidad_de_genes)]. precio: la función que calcula el monto."""
    return {
        "estudios": [
            {
                "estudio_id": str(estudio.id),
                "paciente": f"{estudio.paciente.usuario.apellido}, {estudio.paciente.usuario.nombre}",
                "dni": estudio.paciente.dni,
                "cantidad_genes": genes,
                "monto_estimado": str(precio(genes)) if genes else None,
                "creado_at": estudio.created_at.isoformat(),
            }
            for estudio, genes in pendientes
        ]
    }



def cobertura_view(cobertura, estudio) -> dict | None:
    if cobertura is None:
        return None
    # la cobertura no tiene estado propio: sale del estado del estudio
    if estudio.estado in (EstadoEstudio.esperando_autorizacion, EstadoEstudio.demanda_en_curso):
        estado = "pendiente"
    elif estudio.estado == EstadoEstudio.rechazado:
        estado = "rechazada"
    else:
        estado = "autorizada" if cobertura.porcentaje_cobertura is not None else "rechazada"
    return {
        "obra_social": cobertura.obra_social_nombre,
        "estado": estado,
        "porcentaje": str(cobertura.porcentaje_cobertura) if cobertura.porcentaje_cobertura is not None else None,
        "monto_obra_social": str(cobertura.monto_obra_social) if cobertura.monto_obra_social is not None else None,
        "monto_paciente": str(cobertura.monto_paciente) if cobertura.monto_paciente is not None else None,
        "motivo_rechazo": cobertura.motivo_rechazo,
    }


def plan_view(plan) -> dict | None:
    """El plan de cuotas con el estado de cada una. Montos en dólares y, cada cuota, también en pesos."""
    if plan is None:
        return None
    proxima = proxima_cuota(plan)
    return {
        "id": str(plan.id),
        "cantidad_cuotas": plan.cantidad_cuotas,
        "cuotas_pagadas": cuotas_pagadas(plan),
        "proxima_cuota": proxima.numero if proxima else None,  # None: ya pagó todo
        "monto_total": str(plan.monto_total),
        "descuento": str(plan.monto_descuento),
        "saldo": str(saldo(plan)),
        "cotizacion": str(plan.cotizacion),
        "cuotas": [
            {
                "numero": cuota.numero,
                "monto": str(cuota.monto),
                "monto_ars": str(cuota.monto_ars),
                "estado": "pagada" if cuota.pagada_at else "pendiente",
                "pagada_at": cuota.pagada_at.isoformat() if cuota.pagada_at else None,
            }
            for cuota in plan.cuotas
        ],
    }


def estudios_del_paciente_view(estudios, planes=None) -> dict:
    """estudios: [(estudio, presupuesto o None, cobertura o None)]. planes: {estudio_id: plan vigente o None}."""
    planes = planes or {}
    return {
        "cotizacion_dolar": str(COTIZACION_DOLAR),
        "cantidades_de_cuotas": list(CANTIDADES_DE_CUOTAS),
        "estudios": [
            {
                "estudio_id": str(estudio.id),
                "estado": estudio.estado.value,
                "creado_at": estudio.created_at.isoformat(),
                "presupuesto": presupuesto_view(presupuesto) if presupuesto else None,
                "cobertura": cobertura_view(cobertura, estudio),
                # lo que le queda por pagar (el total o la diferencia), si tiene que pagar algo
                "monto_a_pagar": str(monto_a_pagar(estudio, presupuesto, cobertura)[0]) if presupuesto else None,
                "plan": plan_view(planes.get(estudio.id)),  # None: todavía no eligió las cuotas
            }
            for estudio, presupuesto, cobertura in estudios
        ]
    }