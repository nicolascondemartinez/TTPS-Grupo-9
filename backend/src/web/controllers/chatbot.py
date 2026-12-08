"""Chatbot del paciente: preguntas sobre estudios genéticos y las 5 patologías (escenario "Consultar al chatbot")."""
from flask import Blueprint, request

from src.core.chatbot import service as chatbot_service
from src.web.security import require_permission
from src.web.views.chatbot_view import respuesta_chatbot_view

bp = Blueprint("chatbot", __name__)


@bp.post("/chatbot")
@require_permission("chatbot_consultar")
def preguntar():
    return respuesta_chatbot_view(chatbot_service.preguntar(request.get_json(silent=True)))
