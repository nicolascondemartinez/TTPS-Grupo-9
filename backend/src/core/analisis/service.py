"""Análisis y resultados. Reglas de negocio. No conoce Flask: recibe la sesión de la base y los datos ya leídos.

- El administrativo carga los datos crudos que llegan de Corea: el estudio pasa de "En viaje a Corea" a
  "En análisis por bioinformática" y se avisa a todos los bioinformáticos.
"""
import string
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.almacenamiento import service as almacenamiento
from src.core.avisos.mail_service import MailSender
from src.core.avisos.service import notificar_rol
from src.core.common.errors import ApiError
from src.core.common.validation import validar_uuid
from src.core.enums import EstadoEstudio, RolUsuario, TipoAviso
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Estudio, Usuario

TOPE_DATOS_CRUDOS = 5 * 1024 * 1024  # bytes: los archivos van a la base, así que se pone un tope
_PERMITIDOS = string.ascii_letters.encode() + b"\r\n"  # cualquier letra (A-Z) y saltos de línea


# --- Búsqueda ---

def _obtener_estudio(session: Session, estudio_id: str, bloquear: bool = False) -> Estudio:
    """bloquear=True traba la fila hasta el commit: dos cargas a la vez se turnan en vez de pisarse."""
    if not validar_uuid(estudio_id):
        raise ApiError(404, "ESTUDIO_NO_ENCONTRADO", "El estudio no existe")
    consulta = select(Estudio).where(Estudio.id == uuid.UUID(estudio_id))
    if bloquear:
        consulta = consulta.with_for_update()
    estudio = session.scalars(consulta).first()
    if estudio is None:
        raise ApiError(404, "ESTUDIO_NO_ENCONTRADO", "El estudio no existe")
    return estudio


# --- Carga de los datos crudos (administrativo) ---

def listar_pendientes_de_resultado(session: Session) -> list[Estudio]:
    """Estudios que viajan a Corea y todavía no tienen su resultado, del más viejo al más nuevo."""
    consulta = select(Estudio).where(Estudio.estado == EstadoEstudio.en_viaje_a_corea).order_by(Estudio.created_at)
    return list(session.scalars(consulta))


def _validar_datos_crudos(contenido: bytes) -> None:
    if len(contenido) > TOPE_DATOS_CRUDOS:
        raise ApiError(413, "ARCHIVO_DEMASIADO_GRANDE", "El archivo supera el tamaño máximo permitido",
                       {"maximo_bytes": TOPE_DATOS_CRUDOS})
    if not contenido.strip():
        raise ApiError(422, "ARCHIVO_INVALIDO", "El archivo está vacío")
    if contenido.translate(None, _PERMITIDOS):  # quedó algo que no es letra ni salto de línea
        raise ApiError(422, "ARCHIVO_INVALIDO", "El archivo solo puede tener letras y saltos de línea")


def cargar_resultado(session: Session, estudio_id: str, administrativo: Usuario, contenido: bytes,
                     mail: MailSender) -> Estudio:
    """Guarda los datos crudos, pasa el estudio a En análisis por bioinformática y avisa a los bioinformáticos."""
    _validar_datos_crudos(contenido)
    estudio = _obtener_estudio(session, estudio_id, bloquear=True)
    if estudio.estado != EstadoEstudio.en_viaje_a_corea:
        raise ApiError(409, "ESTADO_INVALIDO", "Solo se puede cargar el resultado de un estudio que viaja a Corea")

    estudio.datos_crudos_url = almacenamiento.guardar(
        session, contenido, "text/plain", f"datos-crudos-{estudio.id}.txt")
    cambiar_estado_estudio(session, estudio, EstadoEstudio.en_analisis_bioinformatica, administrativo.id)
    notificar_rol(session, RolUsuario.bioinformatico, TipoAviso.resultado_para_analizar,
                  "Nuevo resultado para analizar",
                  "Llegaron los datos crudos de un estudio. Ya está en la lista de estudios disponibles.",
                  estudio_id=estudio.id, mail=mail)
    session.commit()
    return estudio
