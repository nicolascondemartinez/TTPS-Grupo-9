"""JSON de los cupones de descuento (gerente médico y médico)."""
from src.adapters.cupones import EstadoCupon


def _fecha(valor) -> str | None:
    return valor.isoformat() if valor is not None else None


def _persona(usuario) -> dict | None:
    if usuario is None:
        return None
    return {"id": str(usuario.id), "nombre": usuario.nombre, "apellido": usuario.apellido}


def estado_del_cupon(info) -> str:
    """El estado que se muestra: el del módulo, "vencido" si ya no se puede usar por la fecha, o "sin_datos" si el
    módulo no tiene el cupón (pasa con el módulo simulado cuando se reinicia el backend)."""
    if info is None:
        return "sin_datos"
    if info.estado != EstadoCupon.usado and info.vencido:
        return "vencido"
    return info.estado.value


def cupon_view(item) -> dict:
    """`item` = CuponConEstado (nuestra copia + lo que dice el módulo + médico y paciente)."""
    cupon, info = item.cupon, item.modulo
    return {
        "codigo": cupon.codigo_externo,
        "descuento_porcentaje": float(cupon.descuento_porcentaje),
        "estado": estado_del_cupon(info),
        "fecha_vencimiento": _fecha(info.fecha_vencimiento) if info else None,
        "medico": _persona(item.medico),
        "paciente": _persona(item.paciente),
        "generado_at": _fecha(cupon.emitido_at or cupon.created_at),
        "asignado_medico_at": _fecha(cupon.asignado_medico_at),
        "asignado_paciente_at": _fecha(cupon.asignado_paciente_at),
        "usado_at": _fecha(info.fecha_uso if info and info.fecha_uso else cupon.usado_at),
    }


def cupones_view(items) -> dict:
    return {"cupones": [cupon_view(item) for item in items]}


def cupones_generados_view(cupones) -> dict:
    """Respuesta del alta: los códigos nuevos (todavía sin médico)."""
    return {"cupones": [{"codigo": c.codigo_externo, "descuento_porcentaje": float(c.descuento_porcentaje)}
                        for c in cupones]}


def medicos_view(medicos) -> dict:
    return {"medicos": [{**_persona(m.usuario), "matricula": m.matricula} for m in medicos]}
