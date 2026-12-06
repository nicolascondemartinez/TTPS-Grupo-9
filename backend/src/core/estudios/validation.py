"""Validación de las entradas del alta de estudio: devuelve los datos limpios o un 400 con el detalle de cada campo."""
from src.adapters.bioinformatica.interfaz import prefijo_valido
from src.core.common.errors import validation_error
from src.core.common.validation import validar_uuid
from src.core.estudios.genes import clave_de_gen

MAXIMO_GENES_MANUALES = 50
MINIMO_BUSQUEDA_GENES = 2  # hay símbolos de 2 caracteres (F8)


def _patologia_ids(ids, problemas: list[dict], obligatorio: bool = True) -> list[str]:
    if not obligatorio and (ids is None or ids == []):
        return []
    if not isinstance(ids, list) or not ids:
        problemas.append({"campo": "patologia_ids", "problema": "elegí al menos una patología sospechada"})
        return []
    if not all(isinstance(i, str) and validar_uuid(i) for i in ids):
        problemas.append({"campo": "patologia_ids", "problema": "hay una patología que no es válida"})
        return []
    return list(dict.fromkeys(ids))


def _genes_manuales(genes, problemas: list[dict]) -> list[str]:
    """Símbolos con formato válido, sin repetidos (sin distinguir mayúsculas). Que existan lo valida el servicio."""
    if genes is None:
        return []
    if not isinstance(genes, list):
        problemas.append({"campo": "genes_manuales", "problema": "tiene que ser una lista de genes"})
        return []
    if len(genes) > MAXIMO_GENES_MANUALES:
        problemas.append({"campo": "genes_manuales", "problema": f"se pueden agregar hasta {MAXIMO_GENES_MANUALES} genes"})
        return []
    limpios, vistos = [], set()
    for i, gen in enumerate(genes):
        if not isinstance(gen, str) or not prefijo_valido(gen):
            problemas.append({"campo": f"genes_manuales[{i}]", "problema": "no es un símbolo de gen válido"})
        elif clave_de_gen(gen) not in vistos:
            vistos.add(clave_de_gen(gen))
            limpios.append(gen.strip())
    return limpios


def _booleano(valor, campo: str, problemas: list[dict]) -> bool:
    if valor is None:
        return False
    if not isinstance(valor, bool):
        problemas.append({"campo": campo, "problema": "tiene que ser verdadero o falso"})
        return False
    return valor


def validar_alta_estudio(datos) -> dict:
    """{paciente_id, patologia_ids: [uuid, ...], pompe_urgente?, hallazgos_secundarios?, genes_manuales?: [símbolo]}
    -> los mismos datos limpios (los booleanos son False y la lista vacía si no vienen)."""
    if not isinstance(datos, dict):
        raise validation_error([{"campo": "(cuerpo)", "problema": "se esperaba un JSON en el cuerpo de la petición"}])
    problemas = []
    paciente_id = datos.get("paciente_id")
    if not isinstance(paciente_id, str) or not validar_uuid(paciente_id):
        problemas.append({"campo": "paciente_id", "problema": "elegí un paciente"})
    limpio = {
        "paciente_id": paciente_id,
        "patologia_ids": _patologia_ids(datos.get("patologia_ids"), problemas),
        "pompe_urgente": _booleano(datos.get("pompe_urgente"), "pompe_urgente", problemas),
        "hallazgos_secundarios": _booleano(datos.get("hallazgos_secundarios"), "hallazgos_secundarios", problemas),
        "genes_manuales": _genes_manuales(datos.get("genes_manuales"), problemas),
    }
    if problemas:
        raise validation_error(problemas)
    return limpio


def _lista_de_consulta(texto: str | None) -> list[str]:
    return [i.strip() for i in (texto or "").split(",") if i.strip()]


def validar_consulta_de_genes(args) -> dict:
    """?patologias=<uuid>,<uuid>[&paciente=<uuid>][&hallazgos=true][&manuales=GEN,GEN] de la vista previa."""
    problemas = []
    paciente = args.get("paciente")
    if paciente is not None and not validar_uuid(paciente):
        problemas.append({"campo": "paciente", "problema": "no es un paciente válido"})
    limpio = {
        "patologia_ids": _patologia_ids(_lista_de_consulta(args.get("patologias")), problemas),
        "paciente_id": paciente,
        "hallazgos_secundarios": (args.get("hallazgos") or "").lower() in ("1", "true", "si"),
        "genes_manuales": _genes_manuales(_lista_de_consulta(args.get("manuales")), problemas),
    }
    if problemas:
        raise validation_error(problemas)
    return limpio


def validar_busqueda_de_genes(texto: str | None) -> str | None:
    """El prefijo a buscar, o None si es muy corto o no tiene forma de símbolo (no se consulta, no es un error)."""
    texto = (texto or "").strip()
    return texto if len(texto) >= MINIMO_BUSQUEDA_GENES and prefijo_valido(texto) else None


def validar_reanalisis(datos) -> dict:
    """{patologia_ids?: [uuid], pompe_urgente?, hallazgos_secundarios?, genes_manuales?: [símbolo]} -> datos limpios.
    Las patologías no son obligatorias (alcanza con genes nuevos), pero algo hay que pedir."""
    if not isinstance(datos, dict):
        raise validation_error([{"campo": "(cuerpo)", "problema": "se esperaba un JSON en el cuerpo de la petición"}])
    problemas = []
    limpio = {
        "patologia_ids": _patologia_ids(datos.get("patologia_ids"), problemas, obligatorio=False),
        "pompe_urgente": _booleano(datos.get("pompe_urgente"), "pompe_urgente", problemas),
        "hallazgos_secundarios": _booleano(datos.get("hallazgos_secundarios"), "hallazgos_secundarios", problemas),
        "genes_manuales": _genes_manuales(datos.get("genes_manuales"), problemas),
    }
    _algo_pedido(limpio, problemas)
    if problemas:
        raise validation_error(problemas)
    return limpio


def validar_consulta_de_reanalisis(args) -> dict:
    """?patologias=<uuid>,<uuid>&hallazgos=true&manuales=GEN,GEN de la vista previa del re-análisis (todo opcional)."""
    problemas = []
    limpio = {
        "patologia_ids": _patologia_ids(_lista_de_consulta(args.get("patologias")), problemas, obligatorio=False),
        "hallazgos_secundarios": (args.get("hallazgos") or "").lower() in ("1", "true", "si"),
        "genes_manuales": _genes_manuales(_lista_de_consulta(args.get("manuales")), problemas),
    }
    if problemas:
        raise validation_error(problemas)
    return limpio


def _algo_pedido(limpio: dict, problemas: list[dict]) -> None:
    if not problemas and not (limpio["patologia_ids"] or limpio["hallazgos_secundarios"] or limpio["genes_manuales"]):
        problemas.append({"campo": "patologia_ids",
                          "problema": "elegí una patología nueva, agregá genes o pedí los hallazgos secundarios"})
