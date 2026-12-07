"""JSON de presupuestos y pagos que va a recibir
el front. Los montos van como texto ("590.00") para no perder precisión."""
from src.core.enums import EstadoEstudio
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


def estudios_del_paciente_view(estudios) -> dict:
    """estudios: [(estudio, presupuesto o None, cobertura o None)]."""
    return {
        "estudios": [
            {
                "estudio_id": str(estudio.id),
                "estado": estudio.estado.value,
                "creado_at": estudio.created_at.isoformat(),
                "presupuesto": presupuesto_view(presupuesto) if presupuesto else None,
                "cobertura": cobertura_view(cobertura, estudio),
                # lo que le queda por pagar (el total o la diferencia), si tiene que pagar algo
                "monto_a_pagar": str(monto_a_pagar(estudio, presupuesto, cobertura)[0]) if presupuesto else None,
            }
            for estudio, presupuesto, cobertura in estudios
        ]
    }