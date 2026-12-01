import base64
import os

from src.adapters import HttpClient, leer_config
from src.adapters.fedex.interfaz import FedEx, RetiroProgramado
from src.adapters.fedex.mock import FedExMock
from src.adapters.fedex.real import FedExReal


def get_fedex() -> FedEx:
    config = leer_config("FEDEX")
    if config.modo == "mock":
        return FedExMock()

    user = os.environ.get("FEDEX_USER", "").strip()
    password = os.environ.get("FEDEX_PASS", "").strip()
    if not config.url or not user or not password:
        raise RuntimeError("FEDEX_MODE=real requiere FEDEX_API_URL, FEDEX_USER y FEDEX_PASS")

    credenciales = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    http = HttpClient(
        config.modulo,
        config.url,
        api_key=f"Basic {credenciales}",
        timeout=config.timeout,
        header_api_key="Authorization",
    )
    return FedExReal(http)