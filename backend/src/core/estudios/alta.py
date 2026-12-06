"""Alta del estudio por el médico tratante (escenario "Dar de alta el estudio").

1. El paciente tiene que ser uno que el médico puede ver, y no tener otro estudio sin finalizar.
2. Los genes de cada patología sospechada se piden a bioinformática (módulo 5): nunca se toman del front.
3. Estudio en estado Creado, con su análisis original (número 1), sus patologías y sus genes; un solo commit.
   No hace falta avisar al administrativo: el estudio le aparece en "Presupuestos pendientes" (estado Creado
   y sin presupuesto).

Pompe urgente (con Pompe entre las patologías sospechadas, edad el día del alta del estudio): menor de 4 meses es
automático; desde los 4 y antes de los 5 lo decide el médico; desde los 5 no es urgente.
"""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.adapters.bioinformatica import Bioinformatica, get_bioinformatica
from src.core.clinico.acceso import obtener_paciente_visible
from src.core.clinico.edad import MESES_POMPE_URGENTE_OPCIONAL, es_menor_de_4_meses, es_menor_de_meses
from src.core.clinico.service import obtener_patologia
from src.core.common.errors import ApiError, validation_error
from src.core.enums import EstadoEstudio, OrigenGen
from src.core.estudios.genes import unificar_genes
from src.core.models import (Analisis, AnalisisGen, AnalisisPatologia, Estudio, Gen, Medico, Paciente, Patologia,
                             Usuario)

POMPE = "Pompe"  # el nombre de una patología no cambia después de creada (bioinformática busca por nombre)

# Qué hace el alta con el Pompe urgente (ver el docstring del módulo).
POMPE_AUTOMATICO = "automatico"
POMPE_OPCIONAL = "opcional"
POMPE_NO = "no"


def genes_por_patologia(patologias: list[Patologia], bioinformatica: Bioinformatica | None = None) -> dict:
    """{patología: [símbolos]} desde bioinformática, en el orden de `patologias`."""
    bioinformatica = bioinformatica or get_bioinformatica()
    return {p: bioinformatica.genes_por_patologia(p.nombre) for p in patologias}


def vista_previa(session: Session, patologia_ids: list[str], medico: Usuario, paciente_id: str | None = None,
                 hoy: date | None = None,
                 bioinformatica: Bioinformatica | None = None) -> tuple[dict, dict[str, OrigenGen], str | None]:
    """Lo que el médico ve antes de confirmar: los genes de cada patología, el total sin repetidos y, si se indica
    el paciente, la regla del Pompe urgente (automatico, opcional o no)."""
    patologias = [obtener_patologia(session, i) for i in patologia_ids]
    regla = None
    if paciente_id is not None:
        paciente = obtener_paciente_visible(session, paciente_id, medico)
        regla = regla_pompe_urgente(patologias, paciente, hoy or date.today())
    por_patologia = genes_por_patologia(patologias, bioinformatica)
    return por_patologia, unificar_genes(por_patologia=[g for genes in por_patologia.values() for g in genes]), regla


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
    """`datos` = {paciente_id, patologia_ids, pompe_urgente} ya validados. Devuelve el estudio creado."""
    hoy = hoy or date.today()
    if session.get(Medico, medico.id) is None:
        raise ApiError(409, "SIN_PERFIL_MEDICO", "Tu usuario no tiene perfil de médico (matrícula): pedí que lo carguen")
    paciente = obtener_paciente_visible(session, datos["paciente_id"], medico)
    if estudio_sin_finalizar(session, paciente) is not None:
        raise ApiError(409, "ESTUDIO_EN_CURSO",
                       "El paciente ya tiene un estudio sin finalizar: no se puede dar de alta otro hasta que termine")

    patologias = [obtener_patologia(session, i) for i in datos["patologia_ids"]]
    urgente = es_pompe_urgente(regla_pompe_urgente(patologias, paciente, hoy), datos["pompe_urgente"])
    por_patologia = genes_por_patologia(patologias, bioinformatica)
    genes = unificar_genes(por_patologia=[g for lista in por_patologia.values() for g in lista])
    if not genes:
        raise ApiError(409, "SIN_GENES", "Bioinformática no tiene genes para las patologías elegidas",
                       {"patologias": [p.nombre for p in patologias]})

    try:
        estudio = Estudio(paciente_id=paciente.usuario_id, medico_id=medico.id,
                          es_pompe_urgente=urgente)
        session.add(estudio)
        session.flush()
        analisis = Analisis(estudio_id=estudio.id, numero=1)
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
