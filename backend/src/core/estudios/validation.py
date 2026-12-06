"""Validación de las entradas del alta de estudio: devuelve los datos limpios o un 400 con el detalle de cada campo."""
from src.core.common.errors import validation_error
from src.core.common.validation import validar_uuid


def _patologia_ids(ids, problemas: list[dict]) -> list[str]:
    if not isinstance(ids, list) or not ids:
        problemas.append({"campo": "patologia_ids", "problema": "elegí al menos una patología sospechada"})
        return []
    if not all(isinstance(i, str) and validar_uuid(i) for i in ids):
        problemas.append({"campo": "patologia_ids", "problema": "hay una patología que no es válida"})
        return []
    return list(dict.fromkeys(ids))


def validar_alta_estudio(datos) -> dict:
    """{paciente_id, patologia_ids: [uuid, ...], pompe_urgente?: bool} -> los mismos datos, sin patologías
    repetidas (pompe_urgente es False si no viene)."""
    if not isinstance(datos, dict):
        raise validation_error([{"campo": "(cuerpo)", "problema": "se esperaba un JSON en el cuerpo de la petición"}])
    problemas = []
    paciente_id = datos.get("paciente_id")
    if not isinstance(paciente_id, str) or not validar_uuid(paciente_id):
        problemas.append({"campo": "paciente_id", "problema": "elegí un paciente"})
    patologia_ids = _patologia_ids(datos.get("patologia_ids"), problemas)
    pompe_urgente = datos.get("pompe_urgente", False)
    if not isinstance(pompe_urgente, bool):
        problemas.append({"campo": "pompe_urgente", "problema": "tiene que ser verdadero o falso"})
    if problemas:
        raise validation_error(problemas)
    return {"paciente_id": paciente_id, "patologia_ids": patologia_ids, "pompe_urgente": pompe_urgente}


def validar_consulta_de_genes(patologias: str | None, paciente: str | None) -> tuple[list[str], str | None]:
    """?patologias=<uuid>,<uuid>[&paciente=<uuid>] de la vista previa de genes."""
    problemas = []
    ids = _patologia_ids([i.strip() for i in (patologias or "").split(",") if i.strip()], problemas)
    if paciente is not None and not validar_uuid(paciente):
        problemas.append({"campo": "paciente", "problema": "no es un paciente válido"})
    if problemas:
        raise validation_error(problemas)
    return ids, paciente
