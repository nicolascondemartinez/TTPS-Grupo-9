"""Re-análisis de un estudio (escenario "Solicitar el re-análisis de un estudio").

Se analizan otros genes del mismo exoma: no hay nueva extracción ni nueva lectura del ADN, así que no pasa por
presupuesto, pago, turno ni logística.

1. Solo sobre un estudio Finalizado, de un paciente que el médico puede ver (si no lo ve, 404 como si no existiera).
2. El médico elige patologías que no se analizaron, genes manuales y, si nunca se pidieron, los hallazgos
   secundarios. Los genes de los análisis anteriores no se vuelven a pedir (genes.unificar_genes con `excluir`).
3. Se crea un análisis nuevo (número siguiente) en el mismo estudio: los anteriores, con su resultado y su informe,
   no se tocan. El estudio pasa a En análisis por bioinformática (validar_transicion) y se avisa a los
   bioinformáticos, con mail. Un solo commit. La bandeja de bioinformática toma los análisis sin bioinformático
   ni resultado, así que el nuevo aparece ahí solo.

Pompe urgente: la misma regla del alta, con la edad del día del pedido y las patologías nuevas. El valor del estudio
pasa a ser el de este pedido, porque es el que ordena la bandeja de bioinformática.

Precio: por ahora no se cobra ni se muestra monto (pendiente de confirmar con el cliente).
"""
import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.adapters.bioinformatica import Bioinformatica
from src.core.avisos.mail_service import MailSender
from src.core.avisos.service import notificar_rol
from src.core.clinico.acceso import exigir_medico_del_alta, puede_ver_paciente
from src.core.clinico.service import obtener_patologia
from src.core.common.errors import ApiError, validation_error
from src.core.common.validation import validar_uuid
from src.core.enums import EstadoEstudio, RolUsuario, TipoAviso
from src.core.estudios import alta
from src.core.estudios.estados import validar_transicion
from src.core.estudios.genes import clave_de_gen
from src.core.estudios.service import cambiar_estado_estudio
from src.core.models import Analisis, AnalisisGen, AnalisisPatologia, Estudio, Paciente, Patologia, Usuario


@dataclass
class PedidoDeReanalisis:
    """Lo que se va a pedir: los genes nuevos (pedidos.genes), los que se descartan porque ya se analizaron y la
    regla del Pompe urgente para las patologías nuevas (automatico, opcional o no)."""
    pedidos: alta.GenesPedidos
    ya_analizados: list[str]
    pompe_urgente: str


def obtener_estudio_visible(session: Session, estudio_id: str, usuario: Usuario) -> Estudio:
    """El estudio, si existe y el usuario puede ver a su paciente. Si no, 404 (y no 403) para no revelar que existe."""
    estudio = session.get(Estudio, uuid.UUID(estudio_id)) if validar_uuid(estudio_id) else None
    paciente = session.get(Paciente, estudio.paciente_id) if estudio is not None else None
    if paciente is None or not puede_ver_paciente(usuario, paciente):
        raise ApiError(404, "ESTUDIO_NO_ENCONTRADO", "El estudio no existe")
    return estudio


def obtener_estudio_a_cargo(session: Session, estudio_id: str, medico: Usuario) -> Estudio:
    """El estudio, si el médico dio de alta a su paciente: el re-análisis lo pide solo él. 404 si no lo ve; 403 si
    lo ve solo como médico autorizado."""
    estudio = obtener_estudio_visible(session, estudio_id, medico)
    exigir_medico_del_alta(medico, session.get(Paciente, estudio.paciente_id))
    return estudio


def genes_analizados(estudio: Estudio) -> list[str]:
    """Los genes de todos los análisis del estudio, sin repetir, en el orden en que se pidieron."""
    vistos, genes = set(), []
    for analisis in estudio.analisis:
        for ag in analisis.genes:
            if clave_de_gen(ag.gen.simbolo) not in vistos:
                vistos.add(clave_de_gen(ag.gen.simbolo))
                genes.append(ag.gen.simbolo)
    return genes


def patologias_analizadas(estudio: Estudio) -> list[Patologia]:
    vistas, patologias = set(), []
    for analisis in estudio.analisis:
        for ap in analisis.patologias:
            if ap.patologia_id not in vistas:
                vistas.add(ap.patologia_id)
                patologias.append(ap.patologia)
    return patologias


def hallazgos_ya_pedidos(estudio: Estudio) -> bool:
    return any(a.incluye_hallazgos_secundarios for a in estudio.analisis)


def _exigir_finalizado(estudio: Estudio) -> None:
    if estudio.estado != EstadoEstudio.finalizado:
        raise ApiError(409, "ESTADO_INVALIDO", "Solo se puede pedir el re-análisis de un estudio Finalizado",
                       {"estado_actual": estudio.estado.value})


def _armar_pedido(session: Session, estudio: Estudio, datos: dict, hoy: date,
                  bioinformatica: Bioinformatica | None) -> PedidoDeReanalisis:
    patologias = [obtener_patologia(session, i) for i in datos["patologia_ids"]]
    problemas = []
    analizadas = {p.id for p in patologias_analizadas(estudio)}
    for i, patologia in enumerate(patologias):
        if patologia.id in analizadas:
            problemas.append({"campo": f"patologia_ids[{i}]", "problema": f"{patologia.nombre} ya se analizó en este estudio"})
    if datos["hallazgos_secundarios"] and hallazgos_ya_pedidos(estudio):
        problemas.append({"campo": "hallazgos_secundarios", "problema": "los hallazgos secundarios ya se pidieron en este estudio"})
    if problemas:
        raise validation_error(problemas)

    anteriores = genes_analizados(estudio)
    pedidos = alta.armar_genes(patologias, datos["hallazgos_secundarios"], datos["genes_manuales"], bioinformatica,
                               excluir=anteriores)
    anteriores_por_clave = {clave_de_gen(s): s for s in anteriores}
    pedidos_ahora = [g for lista in pedidos.por_patologia.values() for g in lista]
    pedidos_ahora += pedidos.hallazgos_secundarios + pedidos.manuales
    ya_analizados = list(dict.fromkeys(anteriores_por_clave[clave_de_gen(g)] for g in pedidos_ahora
                                       if clave_de_gen(g) in anteriores_por_clave))
    paciente = session.get(Paciente, estudio.paciente_id)
    return PedidoDeReanalisis(pedidos, ya_analizados, alta.regla_pompe_urgente(patologias, paciente, hoy))


def vista_previa(session: Session, estudio_id: str, datos: dict, medico: Usuario, hoy: date | None = None,
                 bioinformatica: Bioinformatica | None = None) -> PedidoDeReanalisis:
    """Lo que el médico ve antes de confirmar. `datos` = {patologia_ids, hallazgos_secundarios, genes_manuales}."""
    estudio = obtener_estudio_a_cargo(session, estudio_id, medico)
    _exigir_finalizado(estudio)
    return _armar_pedido(session, estudio, datos, hoy or date.today(), bioinformatica)


def pedir_reanalisis(session: Session, estudio_id: str, datos: dict, medico: Usuario, mail: MailSender | None = None,
                     hoy: date | None = None, bioinformatica: Bioinformatica | None = None) -> Analisis:
    """`datos` = {patologia_ids, pompe_urgente, hallazgos_secundarios, genes_manuales} ya validados.
    Devuelve el análisis nuevo."""
    estudio = obtener_estudio_a_cargo(session, estudio_id, medico)
    _exigir_finalizado(estudio)
    pedido = _armar_pedido(session, estudio, datos, hoy or date.today(), bioinformatica)
    if not pedido.pedidos.genes:
        raise ApiError(409, "SIN_GENES_NUEVOS", "Todos los genes pedidos ya se analizaron en este estudio",
                       {"ya_analizados": pedido.ya_analizados})
    urgente = alta.es_pompe_urgente(pedido.pompe_urgente, datos["pompe_urgente"])

    try:
        # Bioinformática se consulta antes de trabar la fila. Un estudio solo suma análisis cuando deja de estar
        # Finalizado, así que si sigue Finalizado, los genes ya analizados no cambiaron.
        estudio = session.scalars(
            select(Estudio).where(Estudio.id == estudio.id).with_for_update().execution_options(populate_existing=True)
        ).one()
        _exigir_finalizado(estudio)
        validar_transicion(estudio.estado, EstadoEstudio.en_analisis_bioinformatica)

        analisis = Analisis(estudio_id=estudio.id, numero=max(a.numero for a in estudio.analisis) + 1,
                            incluye_hallazgos_secundarios=datos["hallazgos_secundarios"])
        session.add(analisis)
        session.flush()
        for patologia_id in datos["patologia_ids"]:
            session.add(AnalisisPatologia(analisis_id=analisis.id, patologia_id=obtener_patologia(session, patologia_id).id))
        for simbolo, origen in pedido.pedidos.genes.items():
            session.add(AnalisisGen(analisis_id=analisis.id, gen_id=alta._gen_en_cache(session, simbolo).id, origen=origen))
        estudio.es_pompe_urgente = urgente
        cambiar_estado_estudio(session, estudio, EstadoEstudio.en_analisis_bioinformatica, medico.id)
        notificar_rol(session, RolUsuario.bioinformatico, TipoAviso.resultado_para_analizar,
                      "Nuevo re-análisis para analizar",
                      "Se pidió el re-análisis de un estudio ya finalizado. Ya está en la lista de estudios disponibles.",
                      estudio_id=estudio.id, mail=mail)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return analisis
