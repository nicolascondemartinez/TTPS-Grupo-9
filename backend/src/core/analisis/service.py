"""Análisis y resultados. Reglas de negocio. No conoce Flask: recibe la sesión de la base y los datos ya leídos.

- El administrativo carga los datos crudos que llegan de Corea: el estudio pasa de "En viaje a Corea" a
  "En análisis por bioinformática" y se avisa a todos los bioinformáticos.
- El bioinformático ve la bandeja (Pompe urgente primero y después el más viejo primero), elige un análisis y lo
  toma: el estudio pasa a "En análisis de un bioinformático".
- El bioinformático confirma el análisis: se genera el informe, el estudio pasa a Finalizado y se avisa al 
  paciente y al médico.
"""
import string
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from src.adapters import AdaptadorError
from src.adapters.bioinformatica import Variante, get_bioinformatica
from src.core.almacenamiento import service as almacenamiento
from src.core.almacenamiento.service import ArchivoLeido
from src.core.analisis import informe as informe_pdf
from src.core.avisos.mail_service import MailSender
from src.core.avisos.service import notificar, notificar_rol
from src.core.clinico.acceso import puede_ver_paciente
from src.core.clinico.pacientes import listar_pacientes
from src.core.common.errors import ApiError, validation_error
from src.core.common.validation import validar_uuid
from src.core.common.pdf import codigo_estudio
from src.core.enums import ClasificacionVariante, EstadoEstudio, ResultadoAnalisis, RolUsuario, TipoAviso
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Analisis, AnalisisVariante, Estudio, EstudioHistorialEstado, Gen, Usuario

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


# --- Bandeja y toma del análisis (bioinformático) ---

def _entrada_a_la_bandeja():
    """Cuándo entró el estudio a "En análisis por bioinformática". Toma la última vez: un re-análisis vuelve a entrar."""
    return (
        select(func.max(EstudioHistorialEstado.created_at))
        .where(EstudioHistorialEstado.estudio_id == Analisis.estudio_id,
               EstudioHistorialEstado.estado_nuevo == EstadoEstudio.en_analisis_bioinformatica)
        .correlate(Analisis)
        .scalar_subquery()
    )


def listar_disponibles(session: Session) -> list[tuple[Analisis, datetime]]:
    """Análisis que nadie tomó, con la fecha desde la que están disponibles. Primero los Pompe urgentes y después
    el resto; en cada grupo, el más viejo primero (para que no queden olvidados)."""
    desde = _entrada_a_la_bandeja().label("disponible_desde")
    consulta = (
        select(Analisis, desde)
        .join(Estudio, Estudio.id == Analisis.estudio_id)
        .where(Estudio.estado == EstadoEstudio.en_analisis_bioinformatica,
               Analisis.bioinformatico_id.is_(None), Analisis.resultado.is_(None))
        .order_by(Estudio.es_pompe_urgente.desc(), desde, Analisis.numero)
    )
    return [(analisis, fecha) for analisis, fecha in session.execute(consulta)]


def listar_mios(session: Session, bioinformatico: Usuario) -> list[Analisis]:
    """Análisis que el bioinformático tomó y todavía no terminó."""
    consulta = (
        select(Analisis)
        .where(Analisis.bioinformatico_id == bioinformatico.id, Analisis.resultado.is_(None))
        .order_by(Analisis.tomado_at)
    )
    return list(session.scalars(consulta))


def tomar_analisis(session: Session, analisis_id: str, bioinformatico: Usuario) -> Analisis:
    """El bioinformático elige un análisis de la bandeja y lo toma. Si dos lo toman a la vez, gana el primero
    y el segundo recibe ANALISIS_YA_TOMADO (la fila del estudio se traba hasta el commit)."""
    analisis = session.get(Analisis, uuid.UUID(analisis_id)) if validar_uuid(analisis_id) else None
    if analisis is None:
        raise ApiError(404, "ANALISIS_NO_ENCONTRADO", "El análisis no existe")
    estudio = session.scalars(
        select(Estudio).where(Estudio.id == analisis.estudio_id).with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    session.refresh(analisis)  # por si otro lo tomó mientras esperábamos el bloqueo

    if analisis.bioinformatico_id is not None or analisis.resultado is not None:
        raise ApiError(409, "ANALISIS_YA_TOMADO", "El análisis ya fue tomado")
    if estudio.estado != EstadoEstudio.en_analisis_bioinformatica:
        raise ApiError(409, "ESTADO_INVALIDO", "El estudio no está disponible para analizar")

    analisis.bioinformatico_id = bioinformatico.id
    analisis.tomado_at = datetime.now(timezone.utc)
    cambiar_estado_estudio(session, estudio, EstadoEstudio.en_analisis_de_un_bioinformatico, bioinformatico.id)
    session.commit()
    return analisis


def obtener_datos_crudos(session: Session, estudio_id: str, bioinformatico: Usuario) -> ArchivoLeido:
    """Solo para el bioinformático que tiene tomado el análisis en curso del estudio. Si no, 404."""
    estudio = _obtener_estudio(session, estudio_id)
    en_curso = session.scalar(
        select(Analisis.id).where(Analisis.estudio_id == estudio.id, Analisis.bioinformatico_id == bioinformatico.id,
                                  Analisis.resultado.is_(None)).limit(1)
    )
    if en_curso is None or not estudio.datos_crudos_url:
        raise ApiError(404, "DATOS_CRUDOS_NO_ENCONTRADOS", "No hay datos crudos disponibles para este estudio")
    return almacenamiento.leer(session, estudio.datos_crudos_url)


# --- Carga de variantes y confirmación (bioinformático) ---

def _cargar_analisis_propio(session: Session, analisis_id: str, bioinformatico: Usuario) -> Analisis:
    """El análisis tiene que ser del bioinformático; si no, 404 (igual que los datos crudos)."""
    analisis = session.get(Analisis, uuid.UUID(analisis_id)) if validar_uuid(analisis_id) else None
    if analisis is None or analisis.bioinformatico_id != bioinformatico.id:
        raise ApiError(404, "ANALISIS_NO_ENCONTRADO", "El análisis no existe")
    return analisis


def _gen_pedido(analisis: Analisis, gen_id: str) -> Gen:
    for ag in analisis.genes:
        if str(ag.gen_id) == gen_id:
            return ag.gen
    raise ApiError(404, "GEN_NO_ENCONTRADO", "El gen no fue pedido en este análisis")


def _variantes_del_modulo(simbolo: str) -> dict[str, Variante]:
    try:
        return {str(v.codigo): v for v in get_bioinformatica().variantes_por_gen(simbolo)}
    except AdaptadorError as e:
        raise ApiError(503, "BIOINFORMATICA_NO_DISPONIBLE",
                       "No pudimos consultar las variantes del gen. Reintentá en unos minutos.",
                       {"motivo": e.mensaje})


def _bloquear_en_curso(session: Session, analisis: Analisis) -> None:
    """Traba el estudio y revisa que el análisis siga abierto (sin confirmar)."""
    estudio = session.scalars(
        select(Estudio).where(Estudio.id == analisis.estudio_id).with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    session.refresh(analisis)
    if analisis.resultado is not None:
        raise ApiError(409, "ANALISIS_YA_CONFIRMADO", "El análisis ya fue confirmado")
    if estudio.estado != EstadoEstudio.en_analisis_de_un_bioinformatico:
        raise ApiError(409, "ESTADO_INVALIDO", "El estudio no está en análisis de un bioinformático")


def listar_variantes_del_gen(session, analisis_id, gen_id, bioinformatico) -> tuple[list[Variante], set[str]]:
    analisis = _cargar_analisis_propio(session, analisis_id, bioinformatico)
    gen = _gen_pedido(analisis, gen_id)
    registradas = {v.variante_codigo for v in analisis.variantes if v.gen_id == gen.id}
    return list(_variantes_del_modulo(gen.simbolo).values()), registradas


def registrar_variantes_de_gen(session: Session, analisis_id: str, gen_id: str, codigos: list[str],
                               bioinformatico: Usuario) -> list[AnalisisVariante]:
    """Reemplaza las variantes registradas para ese gen. Lista vacía = el gen no tiene variantes.
    La clasificación la pone el módulo 5, no el usuario."""
    analisis = _cargar_analisis_propio(session, analisis_id, bioinformatico)
    gen = _gen_pedido(analisis, gen_id)
    codigos = list(dict.fromkeys(codigos))  # sin repetidos, conserva el orden
    disponibles = _variantes_del_modulo(gen.simbolo)  # antes de trabar: no se espera a la red con la fila tomada
    problemas = [{"campo": f"variantes[{i}]", "problema": "la variante no existe para este gen"}
                 for i, c in enumerate(codigos) if c not in disponibles]
    if problemas:
        raise validation_error(problemas)

    _bloquear_en_curso(session, analisis)
    session.execute(delete(AnalisisVariante).where(
        AnalisisVariante.analisis_id == analisis.id, AnalisisVariante.gen_id == gen.id))
    nuevas = [AnalisisVariante(analisis_id=analisis.id, gen_id=gen.id, variante_codigo=c,
                               clasificacion=disponibles[c].clasificacion)
              for c in codigos]
    session.add_all(nuevas)
    session.commit()
    session.expire(analisis, ["variantes"])
    return nuevas


def confirmar_analisis(session: Session, analisis_id: str, bioinformatico: Usuario,
                       mail: MailSender | None = None) -> Analisis:
    """Cierra la carga: los genes sin variantes registradas quedan como sin variantes. Positivo si hay alguna
    patogénica en cualquier gen. Genera el informe, finaliza el estudio y avisa al paciente y al médico, todo en
    la misma transacción: si algo falla, no queda un resultado confirmado sin informe."""
    analisis = _cargar_analisis_propio(session, analisis_id, bioinformatico)
    _bloquear_en_curso(session, analisis)
    hay_patogenica = session.scalar(
        select(AnalisisVariante.id).where(
            AnalisisVariante.analisis_id == analisis.id,
            AnalisisVariante.clasificacion == ClasificacionVariante.patogenica).limit(1)
    ) is not None
    analisis.resultado = ResultadoAnalisis.positivo if hay_patogenica else ResultadoAnalisis.negativo
    _finalizar_con_informe(session, analisis, bioinformatico, mail)
    session.commit()
    return analisis


def _finalizar_con_informe(session: Session, analisis: Analisis, bioinformatico: Usuario,
                           mail: MailSender | None) -> None:
    estudio, ahora = analisis.estudio, datetime.now(timezone.utc)
    paciente, medico = estudio.paciente, estudio.medico
    por_gen: dict = {}
    for v in analisis.variantes:
        por_gen.setdefault(v.gen_id, []).append(informe_pdf.VarianteInforme(v.variante_codigo, v.clasificacion))
    datos = informe_pdf.DatosInforme(
        estudio_id=str(estudio.id), numero_analisis=analisis.numero,
        paciente=f"{paciente.usuario.apellido}, {paciente.usuario.nombre}", dni=paciente.dni,
        medico=f"{medico.usuario.apellido}, {medico.usuario.nombre}", matricula=medico.matricula,
        fecha=ahora, resultado=analisis.resultado,
        patologias=[ap.patologia.nombre for ap in analisis.patologias],
        genes=[informe_pdf.GenInforme(ag.gen.simbolo, ag.origen, por_gen.get(ag.gen_id, []))
               for ag in analisis.genes],
    )
    codigo = codigo_estudio(str(estudio.id))
    analisis.informe_url = almacenamiento.guardar(
        session, informe_pdf.generar_informe(datos), "application/pdf", f"informe-{codigo}-n{analisis.numero}.pdf")
    analisis.informe_generado_at = analisis.finalizado_at = ahora
    cambiar_estado_estudio(session, estudio, EstadoEstudio.finalizado, bioinformatico.id)
    for destinatario in (paciente.usuario, medico.usuario):  # sin datos clínicos: ni siquiera positivo o negativo
        notificar(session, destinatario, TipoAviso.resultado_disponible, "Resultado de estudio disponible",
                  f"Ya está disponible el informe del estudio {codigo}. Ingresá al sistema para descargarlo.",
                  estudio_id=estudio.id, mail=mail)

# --- Descarga del informe (paciente y médico) ---

def obtener_informe_del_estudio(session: Session, estudio_id: str, usuario: Usuario) -> ArchivoLeido:
    """El último informe del estudio (el del análisis con mayor número). Si el usuario no puede ver al paciente,
    404 igual que si el estudio no existiera."""
    estudio = _obtener_estudio(session, estudio_id)
    if not puede_ver_paciente(usuario, estudio.paciente):
        raise ApiError(404, "ESTUDIO_NO_ENCONTRADO", "El estudio no existe")
    ultimo = session.scalars(
        select(Analisis).where(Analisis.estudio_id == estudio.id, Analisis.informe_url.is_not(None))
        .order_by(Analisis.numero.desc()).limit(1)
    ).first()
    if ultimo is None:
        raise ApiError(404, "INFORME_NO_ENCONTRADO", "El estudio todavía no tiene informe")
    return almacenamiento.leer(session, ultimo.informe_url)


def obtener_informe_del_analisis(session: Session, analisis_id: str, usuario: Usuario) -> ArchivoLeido:
    """El informe de una versión puntual (para el historial)."""
    analisis = session.get(Analisis, uuid.UUID(analisis_id)) if validar_uuid(analisis_id) else None
    if analisis is None or not puede_ver_paciente(usuario, analisis.estudio.paciente):
        raise ApiError(404, "ANALISIS_NO_ENCONTRADO", "El análisis no existe")
    if not analisis.informe_url:
        raise ApiError(404, "INFORME_NO_ENCONTRADO", "El análisis todavía no tiene informe")
    return almacenamiento.leer(session, analisis.informe_url)


def listar_historial(session: Session, usuario: Usuario) -> list[tuple[Estudio, list[Analisis]]]:
    """Estudios que el usuario puede ver, del más nuevo al más viejo, cada uno con sus informes ya generados
    (uno por versión, de la más vieja a la más nueva). Paciente: los suyos. Médico: los de sus pacientes."""
    if usuario.rol == RolUsuario.paciente:
        ids = [usuario.id]
    elif usuario.rol == RolUsuario.medico:
        ids = [p.usuario_id for p in listar_pacientes(session, usuario)]
    else:
        return []
    if not ids:
        return []
    estudios = list(session.scalars(
        select(Estudio).where(Estudio.paciente_id.in_(ids)).order_by(Estudio.created_at.desc())))
    informes: dict = {}
    if estudios:
        consulta = (select(Analisis)
                    .where(Analisis.estudio_id.in_([e.id for e in estudios]), Analisis.informe_url.is_not(None))
                    .order_by(Analisis.numero))
        for analisis in session.scalars(consulta):
            informes.setdefault(analisis.estudio_id, []).append(analisis)
    return [(e, informes.get(e.id, [])) for e in estudios]