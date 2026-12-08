"""Envío de mails detrás de una interfaz, para cambiar la implementación por configuración.

- ConsoleMailSender: simulado, escribe el mail en el log (MAIL_MODE=console, valor por defecto).
- SmtpMailSender: envío real por SMTP (MAIL_MODE=smtp).
- MemoryMailSender: guarda los mails en una lista (lo usan los tests).
"""
import json
import urllib.error
import urllib.request
import uuid
import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

logger = logging.getLogger(__name__)


class MailSender(Protocol):
    def send(self, destino: str, asunto: str, cuerpo: str) -> None: ...


class ConsoleMailSender:
    def send(self, destino: str, asunto: str, cuerpo: str) -> None:
        # WARNING y no INFO: es el nivel que se ve por defecto en la consola de Flask y de gunicorn,
        # y el mail simulado tiene que verse para poder copiar el código de verificación.
        logger.warning("[MAIL SIMULADO] Para: %s | Asunto: %s\n%s", destino, asunto, cuerpo)


@dataclass
class MailEnviado:
    destino: str
    asunto: str
    cuerpo: str


class MemoryMailSender:
    def __init__(self) -> None:
        self.enviados: list[MailEnviado] = []

    def send(self, destino: str, asunto: str, cuerpo: str) -> None:
        self.enviados.append(MailEnviado(destino, asunto, cuerpo))


class NotificacionesMailSender:
    """API de Notificaciones por Email: el POST responde 'recibido', el correo sale después."""

    def __init__(self, base_url: str, api_key: str, intentos: int = 2):
        self.base_url, self.api_key, self.intentos = base_url.rstrip("/"), api_key, intentos

    def send(self, destino: str, asunto: str, cuerpo: str) -> None:
        clave = f"aviso-{uuid.uuid4()}"
        datos = json.dumps({
            "asunto": asunto,
            "mensaje": cuerpo,
            "destinatarios": [{"canal": "email", "destino": destino}],
        }).encode()
        for intento in range(1, self.intentos + 1):
            pedido = urllib.request.Request(
                f"{self.base_url}/avisos", data=datos, method="POST",
                headers={"X-API-Key": self.api_key, "Idempotency-Key": clave,
                         "Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(pedido, timeout=15) as respuesta:
                    respuesta.read()
                return
            except urllib.error.HTTPError as e:
                detalle = e.read().decode(errors="replace")
                logger.error("Notificaciones respondió %s: %s", e.code, detalle)
                if e.code < 500 or intento == self.intentos:
                    raise
            except (urllib.error.URLError, OSError):
                logger.exception("Falló el envío de mail a %s (asunto: %s)", destino, asunto)
                if intento == self.intentos:
                    raise


def crear_mail_sender(config) -> MailSender:
    modo = config.get("MAIL_MODE", "console")
    if modo == "smtp":
        if not config.get("SMTP_HOST"):
            raise RuntimeError("MAIL_MODE=smtp requiere SMTP_HOST")
        return SmtpMailSender(
            config["SMTP_HOST"], config["SMTP_PORT"], config["SMTP_USER"], config["SMTP_PASSWORD"],
            config["MAIL_FROM"], config["SMTP_USE_TLS"],
        )
    if modo == "notificaciones":
        if not config.get("NOTIF_API_URL") or not config.get("NOTIF_API_KEY"):
            raise RuntimeError("MAIL_MODE=notificaciones requiere NOTIF_API_URL y NOTIF_API_KEY")
        return NotificacionesMailSender(config["NOTIF_API_URL"], config["NOTIF_API_KEY"])
    if modo != "console":
        raise RuntimeError(f"MAIL_MODE inválido: {modo!r} (console | smtp | notificaciones)")
    logger.warning("MAIL_MODE=console: los mails se escriben en el log (no usar en producción)")
    return ConsoleMailSender()


def init_mail(app) -> None:
    app.extensions["mail_sender"] = crear_mail_sender(app.config)


def get_mail_sender() -> MailSender:
    from flask import current_app

    return current_app.extensions["mail_sender"]


def enviar_codigo_verificacion(sender: MailSender, destino: str, codigo: str, minutos: int) -> None:
    sender.send(
        destino,
        "Código de verificación de ingreso",
        f"Tu código de verificación es: {codigo}\n\n"
        f"Es válido por {minutos} minutos. Si no intentaste ingresar, ignorá este mensaje "
        "y cambiá tu contraseña.",
    )


def enviar_credenciales(sender: MailSender, destino: str, usuario: str, contrasena_temporal: str) -> None:
    sender.send(
        destino,
        "Tu acceso al sistema de exoma clínico",
        f"Usuario: {usuario}\nContraseña temporal: {contrasena_temporal}\n\n"
        "Al ingresar por primera vez vas a tener que definir una contraseña nueva.",
    )
