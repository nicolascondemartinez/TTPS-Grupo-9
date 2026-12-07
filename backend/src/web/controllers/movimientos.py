"""Registro financiero (administrativo): los movimientos con filtros, su exportación a CSV y los totales."""
from flask import Blueprint, Response, request

from src.core.database import get_db
from src.core.pagos import movimientos as movimientos_service
from src.web.security import require_permission
from src.web.views.movimiento_view import movimientos_view, resumen_view

bp = Blueprint("movimientos", __name__)


@bp.get("/movimientos")
@require_permission("movimiento_listar")
def listar():
    """?desde=&hasta=&origen=&concepto= (todos opcionales)."""
    filtros = movimientos_service.leer_filtros(request.args)
    return movimientos_view(movimientos_service.listar_movimientos(get_db(), filtros))


@bp.get("/movimientos.csv")
@require_permission("movimiento_listar")
def exportar():
    """Los mismos filtros que el listado. La marca BOM del principio hace que Excel respete los acentos."""
    filtros = movimientos_service.leer_filtros(request.args)
    contenido = "\ufeff" + movimientos_service.a_csv(movimientos_service.listar_movimientos(get_db(), filtros))
    return Response(contenido, mimetype="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="movimientos.csv"'})


@bp.get("/movimientos/resumen")
@require_permission("movimiento_listar")
def resumen():
    """Totales del período, caja por día, lo cobrado a cada obra social y lo que deben los pacientes."""
    filtros = movimientos_service.leer_filtros(request.args)
    return resumen_view(movimientos_service.resumen(get_db(), filtros))