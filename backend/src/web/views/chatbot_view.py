from src.adapters.chatbot import RespuestaChatbot


def respuesta_chatbot_view(r: RespuestaChatbot) -> dict:
    return {"respuesta": r.texto, "conversacion_id": r.conversacion_id, "tipo": r.tipo.value}
