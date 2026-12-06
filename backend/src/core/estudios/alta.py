"""Alta del estudio por el médico tratante (escenario "Dar de alta el estudio").

1. El paciente tiene que ser uno que el médico puede ver, y no tener otro estudio sin finalizar.
2. Los genes se piden a bioinformática (módulo 5): los de cada patología sospechada, los de hallazgos secundarios
   si el médico los pide, y los manuales se validan uno por uno (tienen que existir en el módulo). Un gen que llega
   por dos lados queda una vez (genes.unificar_genes).
3. Estudio en estado Creado, con su análisis original (número 1), sus patologías y sus genes; un solo commit.
   No hace falta avisar al administrativo: el estudio le aparece en "Presupuestos pendientes" (estado Creado
   y sin presupuesto).

Pompe urgente (con Pompe entre las patologías sospechadas, edad el día del alta del estudio): menor de 4 meses es
automático; desde los 4 y antes de los 5 lo decide el médico; desde los 5 no es urgente.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.adapters.bioinformatica import Bioinformatica, get_bioinformatica
from src.core.clinico.acceso import obtener_paciente_a_cargo
from src.core.clinico.edad import MESES_POMPE_URGENTE_OPCIONAL, es_menor_de_4_meses, es_menor_de_meses
from src.core.clinico.service import obtener_patologia
from src.core.common.errors import ApiError, validation_error
from src.core.enums import EstadoEstudio, OrigenGen
from src.core.estudios.genes import unificar_genes
from src.core.pagos.service import precio
from src.core.models import (Analisis, AnalisisGen, AnalisisPatologia, Estudio, Gen, Medico, Paciente, Patologia,
                             Usuario)

POMPE = "Pompe"  # el nombre de una patología no cambia después de creada (bioinformática busca por nombre)

# Qué hace el alta con el Pompe urgente (ver el docstring del módulo).
POMPE_AUTOMATICO = "automatico"
POMPE_OPCIONAL = "opcional"
POMPE_NO = "no"


@dataclass
class GenesPedidos:
    """Los genes del análisis según su origen y la lista final sin repetidos ({símbolo: origen})."""
    por_patologia: dict  # {Patologia: [símbolos]}
    hallazgos_secundarios: list[str] = field(default_factory=list)
    manuales: list[str] = field(default_factory=list)
    genes: dict[str, OrigenGen] = field(default_factory=dict)

    @property
    def monto_estimado(self) -> Decimal | None:
        """Con la regla de precios de pagos (Persona 3); el presupuesto final lo emite el administrativo."""
        return precio(len(self.genes)) if self.genes else None


def validar_genes_manuales(simbolos: list[str], bioinformatica: Bioinformatica) -> list[str]:
    """Cada gen tiene que existir en bioinformática; vuelven escritos como los guarda el módulo. 400 con los que no."""
    encontrados, problemas = [], []
    for i, simbolo in enumerate(simbolos):
        gen = bioinformatica.obtener_gen(simbolo)
        if gen is None:
            problemas.append({"campo": f"genes_manuales[{i}]", "problema": f"el gen {simbolo} no existe en bioinformática"})
        else:
            encontrados.append(gen)
    if problemas:
        raise validation_error(problemas)
    return encontrados


def armar_genes(patologias: list[Patologia], hallazgos_secundarios: bool = False, manuales: list[str] = (),
                bioinformatica: Bioinformatica | None = None, excluir: list[str] = ()) -> GenesPedidos:
    """`excluir`: genes que no se vuelven a pedir (en el re-análisis, los de los análisis anteriores)."""
    bioinformatica = bioinformatica or get_bioinformatica()
    pedidos = GenesPedidos(
        por_patologia={p: bioinformatica.genes_por_patologia(p.nombre) for p in patologias},
        hallazgos_secundarios=bioinformatica.genes_hallazgos_secundarios() if hallazgos_secundarios else [],
        manuales=validar_genes_manuales(list(manuales), bioinformatica),
    )
    pedidos.genes = unificar_genes(
        por_patologia=[g for lista in pedidos.por_patologia.values() for g in lista],
        hallazgos_secundarios=pedidos.hallazgos_secundarios,
        manuales=pedidos.manuales,
        excluir=excluir,
    )
    return pedidos


def vista_previa(session: Session, datos: dict, medico: Usuario, hoy: date | None = None,
                 bioinformatica: Bioinformatica | None = None) -> tuple[GenesPedidos, str | None]:
    """Lo que el médico ve antes de confirmar: los genes por origen, el total sin repetidos, el monto estimado y,
    si se indica el paciente, la regla del Pompe urgente (automatico, opcional o no).
    `datos` = {patologia_ids, paciente_id (o None), hallazgos_secundarios, genes_manuales} ya validados."""
    patologias = [obtener_patologia(session, i) for i in datos["patologia_ids"]]
    regla = None
    if datos["paciente_id"] is not None:
        paciente = obtener_paciente_a_cargo(session, datos["paciente_id"], medico)
        regla = regla_pompe_urgente(patologias, paciente, hoy or date.today())
    return armar_genes(patologias, datos["hallazgos_secundarios"], datos["genes_manuales"], bioinformatica), regla


def estudio_sin_finalizar(session: Session, paciente: Paciente) -> Estudio | None:
    return session.scalar(
        select(Estudio).where(Estudio.paciente_id == paciente.usuario_id, Estudio.estado != EstadoEstudio.finalizado)
    )


def regla_pompe_urgente(patologias: list[Patologia], paciente: Paciente, hoy: date) -> str:
    """automatico (menor de 4 meses), opcional (desde 4 y antes de 5) o no; siempre "no" sin Pompe sospechada."""
    if not any(p.nombre == POMPE for p in patologias):
        return POMPE_NO
    if es_menor_de_4_meses(paciente.fecha_nacimiento, hoy):
        return POMPE_AUTOMATICO
    if es_menor_de_meses(paciente.fecha_nacimiento, MESES_POMPE_URGENTE_OPCIONAL, hoy):
        return POMPE_OPCIONAL
    return POMPE_NO


def pacientes_con_estudio_en_curso(session: Session, paciente_ids: list) -> set:
    """De esos pacientes, los que tienen un estudio sin finalizar (una sola consulta, para el listado)."""
    if not paciente_ids:
        return set()
    return set(session.scalars(
        select(Estudio.paciente_id).where(Estudio.paciente_id.in_(paciente_ids), Estudio.estado != EstadoEstudio.finalizado)
    ))


def es_pompe_urgente(regla: str, pedido_por_el_medico: bool) -> bool:
    """El valor final: automático siempre es urgente; opcional, lo que eligió el médico. Pedirlo cuando no
    corresponde es un error del pedido (400), no se ignora en silencio."""
    if regla == POMPE_AUTOMATICO:
        return True
    if regla == POMPE_OPCIONAL:
        return pedido_por_el_medico
    if pedido_por_el_medico:
        raise validation_error([{"campo": "pompe_urgente",
                                 "problema": "solo se puede marcar con sospecha de Pompe y un paciente menor de 5 meses"}])
    return False


def _gen_en_cache(session: Session, simbolo: str) -> Gen:
    gen = session.scalar(select(Gen).where(Gen.simbolo == simbolo))
    if gen is None:
        gen = Gen(simbolo=simbolo)
        session.add(gen)
        session.flush()
    return gen


def dar_de_alta(session: Session, datos: dict, medico: Usuario, hoy: date | None = None,
                bioinformatica: Bioinformatica | None = None) -> Estudio:
    """`datos` = {paciente_id, patologia_ids, pompe_urgente, hallazgos_secundarios, genes_manuales} ya validados.
    Devuelve el estudio creado."""
    hoy = hoy or date.today()
    if session.get(Medico, medico.id) is None:
        raise ApiError(409, "SIN_PERFIL_MEDICO", "Tu usuario no tiene perfil de médico (matrícula): pedí que lo carguen")
    paciente = obtener_paciente_a_cargo(session, datos["paciente_id"], medico)
    if estudio_sin_finalizar(session, paciente) is not None:
        raise ApiError(409, "ESTUDIO_EN_CURSO",
                       "El paciente ya tiene un estudio sin finalizar: no se puede dar de alta otro hasta que termine")

    patologias = [obtener_patologia(session, i) for i in datos["patologia_ids"]]
    urgente = es_pompe_urgente(regla_pompe_urgente(patologias, paciente, hoy), datos["pompe_urgente"])
    genes = armar_genes(patologias, datos["hallazgos_secundarios"], datos["genes_manuales"], bioinformatica).genes
    if not genes:
        raise ApiError(409, "SIN_GENES", "Bioinformática no tiene genes para las patologías elegidas",
                       {"patologias": [p.nombre for p in patologias]})

    try:
        estudio = Estudio(paciente_id=paciente.usuario_id, medico_id=medico.id,
                          es_pompe_urgente=urgente)
        session.add(estudio)
        session.flush()
        analisis = Analisis(estudio_id=estudio.id, numero=1,
                            incluye_hallazgos_secundarios=datos["hallazgos_secundarios"])
        session.add(analisis)
        session.flush()
        for patologia in patologias:
            session.add(AnalisisPatologia(analisis_id=analisis.id, patologia_id=patologia.id))
        for simbolo, origen in genes.items():
            session.add(AnalisisGen(analisis_id=analisis.id, gen_id=_gen_en_cache(session, simbolo).id, origen=origen))
        session.commit()
    except Exception:
        session.rollback()
        raise
    return estudio
