"""Controladores (la C de MVC). Un archivo por área, cada uno con su blueprint.

Para agregar uno: crear src/web/controllers/<area>.py con `bp = Blueprint("<area>", __name__)`
y sumarlo a CONTROLLERS. Todas las rutas quedan bajo /api.
"""
from src.web.controllers import analisis, auth, avisos, chatbot, coberturas, cuotas, cupones, estudios, health, historia_clinica, jobs, movimientos, pacientes, pagos, logistica, patologias, sintomas, turnos, usuarios

CONTROLLERS = [
    health,
    auth,
    avisos,
    analisis,
    sintomas,
    patologias,
    historia_clinica,
    pacientes,
    estudios,
    pagos,
    coberturas,
    movimientos,
    cupones,
    cuotas,
    chatbot,
    turnos,
    logistica,
    usuarios,
    jobs]


def register_controllers(app):
    for controller in CONTROLLERS:
        app.register_blueprint(controller.bp, url_prefix="/api")