"""Consultas del paciente al chatbot (módulo 8, a través del adaptador de la #6).

No se guarda nada en la base: la conversación la recuerda el servicio con su `conversacion_id`, y el historial que
ve el paciente vive en su navegador mientras dure la sesión."""
from src.adapters.chatbot import RespuestaChatbot, get_chatbot
from src.core.common.errors import validation_error


def preguntar(datos) -> RespuestaChatbot:
    """Manda la pregunta del paciente al chatbot. `datos` es el cuerpo del pedido: {pregunta, conversacion_id?}.
    El largo y lo obligatorio los valida el adaptador; acá solo que lleguen como texto."""
    datos = datos if isinstance(datos, dict) else {}
    pregunta, conversacion_id = datos.get("pregunta"), datos.get("conversacion_id")
    problemas = []
    if pregunta is not None and not isinstance(pregunta, str):
        problemas.append({"campo": "pregunta", "problema": "tiene que ser un texto"})
    if conversacion_id is not None and not isinstance(conversacion_id, str):
        problemas.append({"campo": "conversacion_id", "problema": "tiene que ser un texto"})
    if problemas:
        raise validation_error(problemas)
    return get_chatbot().preguntar(pregunta or "", conversacion_id or None)
