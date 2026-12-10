"""Seed completo para métricas de PowerBI y demo integral del sistema.

Ejecutar luego de `flask --app main reset-db`:
    poetry run python -m src.core.seeds.seed_powerbi

También puede ejecutarse luego de `flask --app main seed-db`: es idempotente y no
duplica datos si ya se corrió antes. No se ejecuta en producción.
"""
from __future__ import annotations

import csv
import io
import os
import random
import sys
import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from src.adapters.bioinformatica.mock import (
    GENES_HALLAZGOS_SECUNDARIOS,
    GENES_POR_PATOLOGIA,
    VARIANTES_POR_GEN,
)
from src.adapters.familiograma.mock import (
    FamiliogramaMock,
    FamiliarFamiliograma,
    PacienteFamiliograma,
)
from src.adapters.ministerio_salud.mock import MinisterioSaludMock
from src.adapters.obras_sociales.mock import OBRAS_SOCIALES
from src.adapters.snomed.interfaz import SintomaSnomed
from src.adapters.snomed.mock import SINTOMAS_POR_PATOLOGIA
from src.core.analisis import informe as informe_pdf
from src.core.auth.password import hash_contrasena
from src.core.auth.service import huella_dispositivo
from src.core.clinico.edad import anios_cumplidos, es_menor_de_4_meses, sumar_meses
from src.core.common.pdf import TEXTO, documento
from src.core.database import nueva_sesion
from src.core.enums import (
    ClasificacionVariante,
    ConceptoPago,
    EstadoEstudio,
    EstadoLote,
    EstadoTurno,
    OrigenGen,
    OrigenPago,
    ResultadoAnalisis,
    RolUsuario,
    Sexo,
    TipoAviso,
    TipoSospecha,
)
from src.core.estudios.genes import clave_de_gen, unificar_genes
from src.core.models import (
    Analisis,
    AnalisisGen,
    AnalisisPatologia,
    AnalisisVariante,
    Archivo,
    Aviso,
    CentroExtraccion,
    Cobertura,
    ConsentimientoFirmado,
    Cuota,
    Cupon,
    Dispositivo,
    DocumentacionJudicial,
    Especialidad,
    Estudio,
    EstudioHistorialEstado,
    Familiar,
    Feriado,
    Gen,
    GerenteMedico,
    JobRun,
    Lote,
    Medico,
    MovimientoFinanciero,
    OrdenDelDia,
    OrdenParada,
    Paciente,
    PacienteMedicoAutorizado,
    ParadaEstudio,
    Patologia,
    PlanPago,
    Presupuesto,
    Provincia,
    Sintoma,
    Transportista,
    Turno,
    Usuario,
    familiar_sintoma,
    paciente_patologia,
    paciente_sintoma,
    usuario_especialidad,
)
from src.core.pagos.cuotas import COTIZACION_DOLAR, dividir_en_cuotas, en_pesos
from src.core.pagos.cupones import calcular_descuento
from src.core.pagos.service import precio
from src.core.seeds.seed_usuarios_demo import CONTRASENA_DEMO
from src.core.turnos.calendario import (
    ZONA_ARGENTINA,
    es_dia_habil,
    franjas_del_dia,
    proximo_dia_habil,
)

from reportlab.platypus import Paragraph

CENTINELA_EMAIL = "pbi.medico.01@exoma.test"
SEED_RANDOM = 20261209
DEVICE_DEMO = "dispositivo-demo-powerbi"
TAMANO_LOTE = 10
DATOS_CRUDOS_EJEMPLO = (
    b"ACGTTGCAACGTAGCTAGCTAGGATCCATGCATTAGCGCGATATCGCGCATATGCGCGATATTACCGTA\n"
    b"GCTAGCTAGGATCCATGCAACGTAGCTGATCGATCGATGCTAGCATCGATCGTAGCTAGCTAGCATCGA\n"
    b"TTAGCGATCGATCGATGCTAGCATCGATCGATCGTAGCTAGCATCGATGCTAGCTAGCATCGATCGTAG\n"
)

FERIADOS_EXTRA = [
    # 2025 (para cubrir ventana histórica de 15 meses)
    (date(2025, 1, 1), "Año Nuevo"),
    (date(2025, 3, 3), "Carnaval"),
    (date(2025, 3, 4), "Carnaval"),
    (date(2025, 3, 24), "Día Nacional de la Memoria por la Verdad y la Justicia"),
    (date(2025, 4, 2), "Día del Veterano y de los Caídos en la Guerra de Malvinas"),
    (date(2025, 4, 18), "Viernes Santo"),
    (date(2025, 5, 1), "Día del Trabajador"),
    (date(2025, 5, 25), "Día de la Revolución de Mayo"),
    (date(2025, 6, 16), "Paso a la Inmortalidad del Gral. Martín Miguel de Güemes"),
    (date(2025, 6, 20), "Paso a la Inmortalidad del Gral. Manuel Belgrano"),
    (date(2025, 7, 9), "Día de la Independencia"),
    (date(2025, 8, 17), "Paso a la Inmortalidad del Gral. José de San Martín"),
    (date(2025, 10, 12), "Día del Respeto a la Diversidad Cultural"),
    (date(2025, 11, 24), "Día de la Soberanía Nacional"),
    (date(2025, 12, 8), "Inmaculada Concepción de María"),
    (date(2025, 12, 25), "Navidad"),
    # 2027 (para cubrir turnos futuros si hoy está cerca de fin de año)
    (date(2027, 1, 1), "Año Nuevo"),
]

CENTROS_EXTRA = [
    # Santa Fe
    ("Instituto de Análisis Clínicos Rosario", "Bv. Oroño 860, Rosario, Santa Fe", "Santa Fe",
     Decimal("-32.948200"), Decimal("-60.653100")),
    ("Laboratorio Cibic Santa Fe", "San Jerónimo 2450, Santa Fe", "Santa Fe",
     Decimal("-31.644300"), Decimal("-60.706100")),
    # Mendoza
    ("Laboratorio Fares Taie Mendoza", "Av. San Martín 1420, Mendoza", "Mendoza",
     Decimal("-32.888400"), Decimal("-68.838800")),
    ("Centro Bioquímico Godoy Cruz", "Av. San Martín Sur 780, Godoy Cruz, Mendoza", "Mendoza",
     Decimal("-32.927500"), Decimal("-68.844200")),
    # Tucumán
    ("Laboratorio Gamma Tucumán", "24 de Septiembre 620, San Miguel de Tucumán", "Tucumán",
     Decimal("-26.830500"), Decimal("-65.205900")),
    ("Diagnóstico Médico Yerba Buena", "Av. Aconquija 1650, Yerba Buena, Tucumán", "Tucumán",
     Decimal("-26.814100"), Decimal("-65.291200")),
    # Salta
    ("Laboratorio Bioquímico del Norte", "Av. Belgrano 945, Salta", "Salta",
     Decimal("-24.787900"), Decimal("-65.415200")),
    # Entre Ríos
    ("Instituto Bioquímico Paraná", "25 de Mayo 310, Paraná, Entre Ríos", "Entre Ríos",
     Decimal("-31.732700"), Decimal("-60.527300")),
    # Neuquén
    ("Centro Médico del Comahue", "Av. Argentina 450, Neuquén", "Neuquén",
     Decimal("-38.950200"), Decimal("-68.059100")),
    # Río Negro
    ("Laboratorio Andino Bariloche", "Mitre 630, San Carlos de Bariloche, Río Negro", "Río Negro",
     Decimal("-41.133800"), Decimal("-71.300900")),
    # Misiones
    ("Instituto de Genética y Bioquímica Misiones", "Junín 1980, Posadas, Misiones", "Misiones",
     Decimal("-27.367100"), Decimal("-55.896100")),
    # Chaco
    ("Laboratorio Central del Chaco", "Av. 9 de Julio 420, Resistencia, Chaco", "Chaco",
     Decimal("-27.452500"), Decimal("-58.983800")),
    # San Juan
    ("Laboratorio Clínico Cuyano", "Av. Ignacio de la Roza 510 Oeste, San Juan", "San Juan",
     Decimal("-31.537200"), Decimal("-68.532600")),
    # Corrientes
    ("Centro de Diagnóstico Litoral", "Junín 1120, Corrientes", "Corrientes",
     Decimal("-27.468200"), Decimal("-58.834100")),
    # Chubut
    ("Laboratorio Patagónico Sur", "San Martín 740, Comodoro Rivadavia, Chubut", "Chubut",
     Decimal("-45.864800"), Decimal("-67.484700")),
    # Jujuy
    ("Instituto Bioquímico Jujeño", "Belgrano 820, San Salvador de Jujuy", "Jujuy",
     Decimal("-24.185800"), Decimal("-65.299500")),
]

# Pesos demográficos para extracciones por provincia (todas las 16 provincias con centros)
PESOS_PROVINCIAS: list[tuple[str, int]] = [
    ("Ciudad Autónoma de Buenos Aires", 28),
    ("Buenos Aires", 25),
    ("Córdoba", 18),
    ("Santa Fe", 14),
    ("Mendoza", 10),
    ("Tucumán", 8),
    ("Salta", 5),
    ("Entre Ríos", 5),
    ("Neuquén", 4),
    ("Río Negro", 3),
    ("Misiones", 4),
    ("Chaco", 3),
    ("San Juan", 3),
    ("Corrientes", 3),
    ("Chubut", 2),
    ("Jujuy", 2),
]

MEDICOS_EXTRA = [
    ("pbi.medico.01@exoma.test", "Lucía", "Fernández", "MP-PBI-1001", ["Genética médica", "Pediatría"]),
    ("pbi.medico.02@exoma.test", "Martín", "Gómez", "MP-PBI-1002", ["Neurología", "Neurología infantil"]),
    ("pbi.medico.03@exoma.test", "Sofía", "Pereyra", "MP-PBI-1003", ["Cardiología", "Clínica médica"]),
    ("pbi.medico.04@exoma.test", "Alejandro", "Rivas", "MP-PBI-1004", ["Nefrología", "Clínica médica"]),
    ("pbi.medico.05@exoma.test", "Valentina", "Sosa", "MP-PBI-1005", ["Hematología", "Pediatría"]),
    ("pbi.medico.06@exoma.test", "Diego", "Morales", "MP-PBI-1006", ["Gastroenterología", "Gastroenterología infantil"]),
    ("pbi.medico.07@exoma.test", "Carolina", "Álvarez", "MP-PBI-1007", ["Genética médica", "Endocrinología"]),
    ("pbi.medico.08@exoma.test", "Federico", "Benítez", "MP-PBI-1008", ["Neumonología infantil", "Pediatría"]),
    ("pbi.medico.09@exoma.test", "Julieta", "Navarro", "MP-PBI-1009", ["Neurología", "Genética médica"]),
    ("pbi.medico.10@exoma.test", "Sebastián", "Castro", "MP-PBI-1010", ["Cardiología infantil", "Pediatría"]),
    ("pbi.medico.11@exoma.test", "Mariana", "Mendoza", "MP-PBI-1011", ["Clínica médica", "Hematología"]),
]
PESOS_MEDICOS = [28, 24, 20, 17, 15, 13, 11, 9, 7, 5, 4, 3]

GENES_MANUALES_CATALOGO = (
    "GLB1", "GALC", "GBA2", "NPC1", "LIPA", "HEXA", "IDS",
    "CFTR", "DMD", "SMN1", "F8", "F9", "GAB1", "GAB2", "HLA-A", "C9orf72",
)

# Genes manuales diferenciales con pesos diferenciados por patología (para PowerBI: genes por patología)
MANUALES_POR_PATOLOGIA: dict[str, list[tuple[str, int]]] = {
    "Fabry": [("GLB1", 32), ("GALC", 24), ("F8", 16), ("F9", 14), ("HLA-A", 14)],
    "Pompe": [("DMD", 34), ("SMN1", 26), ("C9orf72", 18), ("GAB1", 12), ("GAB2", 10)],
    "Mucopolisacaridosis 1": [("IDS", 38), ("GLB1", 26), ("GALC", 20), ("HEXA", 16)],
    "Gaucher": [("GBA2", 34), ("NPC1", 28), ("LIPA", 22), ("HEXA", 16)],
    "ASMD": [("NPC1", 35), ("LIPA", 28), ("CFTR", 17), ("GBA2", 12), ("HEXA", 8)],
}

# Afinidad clínica de hallazgos secundarios individuales por patología (selección 1..4 genes)
HALLAZGOS_POR_PATOLOGIA: dict[str, list[tuple[str, int]]] = {
    "Fabry": [("MYBPC3", 28), ("TTR", 24), ("KCNQ1", 18), ("LDLR", 14), ("BRCA1", 5), ("BRCA2", 4), ("TP53", 3), ("MLH1", 2), ("MSH2", 1), ("RYR1", 1)],
    "Pompe": [("MYBPC3", 26), ("RYR1", 26), ("TTR", 18), ("KCNQ1", 14), ("LDLR", 6), ("TP53", 4), ("BRCA1", 3), ("BRCA2", 3)],
    "Mucopolisacaridosis 1": [("LDLR", 22), ("TP53", 18), ("MYBPC3", 16), ("BRCA1", 14), ("BRCA2", 12), ("MLH1", 10), ("MSH2", 8)],
    "Gaucher": [("BRCA1", 24), ("BRCA2", 22), ("TP53", 18), ("MLH1", 14), ("MSH2", 12), ("LDLR", 6), ("MYBPC3", 4)],
    "ASMD": [("LDLR", 26), ("TTR", 20), ("BRCA1", 16), ("BRCA2", 14), ("TP53", 12), ("MLH1", 6), ("MSH2", 6)],
}

NOMBRES_MASCULINOS = [
    "Mateo", "Bautista", "Juan", "Santiago", "Tomás", "Lucas", "Thiago", "Benjamín",
    "Facundo", "Joaquín", "Ignacio", "Agustín", "Nicolás", "Emiliano", "Valentín",
    "Franco", "Ramiro", "Lautaro", "Gonzalo", "Martín", "Pablo", "Andrés",
]
NOMBRES_FEMENINOS = [
    "Sofía", "Valentina", "Martina", "Camila", "Lucía", "Catalina", "Julieta", "Mía",
    "Delfina", "Florencia", "Agustina", "Victoria", "Milagros", "Abril", "Antonella",
    "Paula", "Rocío", "Clara", "Malena", "Josefina", "Micaela", "Lourdes",
]
APELLIDOS = [
    "García", "Rodríguez", "González", "Fernández", "López", "Martínez", "Sánchez", "Pérez",
    "Gómez", "Díaz", "Torres", "Ruiz", "Álvarez", "Romero", "Suárez", "Acosta",
    "Benítez", "Medina", "Herrera", "Vega", "Molina", "Silva", "Castro", "Rojas",
    "Ortiz", "Peralta", "Quiroga", "Cabrera", "Mansilla", "Bustos", "Ferreyra", "Paz",
]

# Pacientes nuevos por mes en los últimos 15 meses (offset -14 .. 0 = 184 pacientes)
PACIENTES_POR_MES = [7, 8, 9, 8, 10, 12, 11, 13, 14, 13, 16, 17, 16, 18, 12]

# Perfiles epidemiológicos por patología: (patologia, peso, rango_edad_anios, prob_hombre)
PERFILES_PATOLOGIA = [
    ("Fabry", 32, (22, 64), 0.62),
    ("Gaucher", 23, (6, 46), 0.46),
    ("Pompe", 18, (26, 66), 0.50),
    ("Mucopolisacaridosis 1", 16, (1, 16), 0.48),
    ("ASMD", 11, (2, 34), 0.44),
]

# Inasistencias objetivo por mes (offset -14 .. 0) para una curva realista
INASISTENCIAS_OBJETIVO_POR_MES = [3, 4, 3, 5, 4, 6, 5, 4, 6, 5, 7, 6, 5, 4, 2]

MOTIVOS_RECHAZO_OS = [
    "Falta autorización de auditoría médica para panel genético extendido.",
    "Prestación no contemplada en el plan básico sin junta médica previa.",
    "Documentación clínica insuficiente para acreditar criterio de sospecha.",
]


def _primer_dia_mes(ref: date, offset_meses: int) -> date:
    total = ref.year * 12 + (ref.month - 1) + offset_meses
    return date(total // 12, total % 12 + 1, 1)


def _ultimo_dia_mes(primer_dia: date) -> date:
    siguiente = _primer_dia_mes(primer_dia, 1)
    return siguiente - timedelta(days=1)


def _fecha_en_mes(rng: random.Random, hoy: date, offset_meses: int) -> date:
    inicio = _primer_dia_mes(hoy, offset_meses)
    fin = min(_ultimo_dia_mes(inicio), hoy)
    delta = max(0, (fin - inicio).days)
    return inicio + timedelta(days=rng.randint(0, delta))


def _dia_habil_cercano(desde: date, feriados: set[date], direccion: int = 1, limite: date | None = None) -> date:
    """Devuelve `desde` si es hábil, o avanza/retrocede hasta el próximo día hábil dentro de `limite`."""
    d = desde
    for _ in range(30):
        if es_dia_habil(d, feriados) and (limite is None or (d <= limite if direccion > 0 else d >= limite)):
            return d
        d += timedelta(days=direccion)
    # Fallback a la otra dirección si alcanzó el límite
    d = desde
    for _ in range(30):
        if es_dia_habil(d, feriados):
            return d
        d -= timedelta(days=direccion)
    return desde


def _dt_ar(d: date, hora: int, minuto: int = 0) -> datetime:
    return datetime.combine(d, time(hora, minuto), tzinfo=ZONA_ARGENTINA).astimezone(timezone.utc)


def _elegir_ponderado(rng: random.Random, items_pesos: list[tuple], k: int | None = None):
    items = [x[0] for x in items_pesos]
    pesos = [x[1] for x in items_pesos]
    if k is None:
        return rng.choices(items, weights=pesos, k=1)[0]
    elegidos = []
    pool_i, pool_p = list(items), list(pesos)
    for _ in range(min(k, len(pool_i))):
        pick = rng.choices(pool_i, weights=pool_p, k=1)[0]
        idx = pool_i.index(pick)
        elegidos.append(pick)
        pool_i.pop(idx)
        pool_p.pop(idx)
    return elegidos


def _pdf_simple(titulo: str, lineas: list[str]) -> bytes:
    contenido = [Paragraph(linea, TEXTO) for linea in lineas]
    return documento(titulo, contenido)


class AsignadorTurnos:
    """Garantiza unicidad de (centro_id, fecha_hora) y respeta días hábiles, feriados y grilla 9:00-17:45."""

    def __init__(self, feriados: set[date], slots_iniciales: set[tuple[uuid.UUID, datetime]], rng: random.Random):
        self.feriados = feriados
        self.ocupados = set(slots_iniciales)
        self.rng = rng

    def reservar_slot(self, centro_id: uuid.UUID, fecha_objetivo: date,
                      min_fecha: date | None = None, max_fecha: date | None = None) -> datetime:
        """Busca un slot libre válido cercano a `fecha_objetivo` respetando [min_fecha, max_fecha]."""
        base = fecha_objetivo
        if min_fecha is not None:
            base = max(base, min_fecha)
        if max_fecha is not None:
            base = min(base, max_fecha)

        for desplazamiento in range(0, 45):
            for signo in (0,) if desplazamiento == 0 else (1, -1):
                dia = base + timedelta(days=desplazamiento * signo)
                if min_fecha is not None and dia < min_fecha:
                    continue
                if max_fecha is not None and dia > max_fecha:
                    continue
                franjas = franjas_del_dia(dia, self.feriados)
                if not franjas:
                    continue
                candidatas = [f.astimezone(timezone.utc) for f in franjas if (centro_id, f.astimezone(timezone.utc)) not in self.ocupados]
                if candidatas:
                    slot = self.rng.choice(candidatas)
                    self.ocupados.add((centro_id, slot))
                    return slot

        # Último recurso: expandir hacia adelante desde min_fecha o base
        dia = min_fecha or base
        for _ in range(120):
            franjas = franjas_del_dia(dia, self.feriados)
            for f in franjas:
                f_utc = f.astimezone(timezone.utc)
                if (centro_id, f_utc) not in self.ocupados:
                    self.ocupados.add((centro_id, f_utc))
                    return f_utc
            dia += timedelta(days=1)
        raise RuntimeError(f"Sin slots disponibles para centro {centro_id}")


def _poblar_catalogos_extra(session) -> tuple[
    dict[str, uuid.UUID],
    dict[str, Patologia],
    dict[str, Sintoma],
    dict[str, Gen],
    dict[str, uuid.UUID],
    set[date],
]:
    session.execute(
        insert(Feriado)
        .values([{"fecha": f, "descripcion": d} for f, d in FERIADOS_EXTRA])
        .on_conflict_do_nothing(index_elements=["fecha"])
    )
    provincias = {p.nombre: p.id for p in session.scalars(select(Provincia)).all()}

    centros_nuevos = [
        {
            "nombre": nombre,
            "direccion": direccion,
            "provincia_id": provincias[prov],
            "latitud": lat,
            "longitud": lon,
        }
        for nombre, direccion, prov, lat, lon in CENTROS_EXTRA
    ]
    session.execute(
        insert(CentroExtraccion)
        .values(centros_nuevos)
        .on_conflict_do_nothing(index_elements=["nombre"])
    )

    todos_simbolos = sorted(
        {g for genes in GENES_POR_PATOLOGIA.values() for g in genes}
        | set(GENES_HALLAZGOS_SECUNDARIOS)
        | set(GENES_MANUALES_CATALOGO)
        | {"GAB1", "GAB2", "GALC", "GBA2", "GLB1", "F8", "F9", "IDS", "HLA-A", "C9orf72", "CFTR", "DMD", "SMN1"},
        key=str.upper,
    )
    session.execute(
        insert(Gen)
        .values([{"simbolo": s} for s in todos_simbolos])
        .on_conflict_do_nothing(index_elements=["simbolo"])
    )
    session.commit()

    patologias = {p.nombre: p for p in session.scalars(select(Patologia)).all()}
    sintomas = {s.snomed_code: s for s in session.scalars(select(Sintoma)).all()}
    genes = {g.simbolo: g for g in session.scalars(select(Gen)).all()}
    especialidades = {e.nombre: e.id for e in session.scalars(select(Especialidad)).all()}
    feriados = set(session.scalars(select(Feriado.fecha)).all())
    return provincias, patologias, sintomas, genes, especialidades, feriados


def _poblar_staff(
    session,
    pw_hash: str,
    provincias: dict[str, uuid.UUID],
    especialidades: dict[str, uuid.UUID],
    hoy: date,
) -> dict:
    """Crea médicos, bioinformáticos, administrativos y transportistas por provincia."""
    ahora_utc = _dt_ar(hoy, 10, 0)
    creado_staff = _dt_ar(_primer_dia_mes(hoy, -16), 9, 0)
    huella_demo = huella_dispositivo(DEVICE_DEMO)

    perfiles_staff: list = []

    # 1. Médicos (reutiliza medico@exoma.test + 11 médicos nuevos)
    medico_demo_u = session.scalar(select(Usuario).where(func.lower(Usuario.email) == "medico@exoma.test"))
    medicos_usuarios: list[Usuario] = [medico_demo_u]
    matriculas_por_medico: dict[uuid.UUID, str] = {}
    medico_demo_perfil = session.get(Medico, medico_demo_u.id)
    if medico_demo_perfil is None:
        perfiles_staff.append(Medico(usuario_id=medico_demo_u.id, matricula="MP-DEMO-0001"))
        matriculas_por_medico[medico_demo_u.id] = "MP-DEMO-0001"
    else:
        matriculas_por_medico[medico_demo_u.id] = medico_demo_perfil.matricula

    asoc_esp: list[dict] = []
    if "Genética médica" in especialidades:
        asoc_esp.append({"usuario_id": medico_demo_u.id, "especialidad_id": especialidades["Genética médica"]})

    for correo, nombre, apellido, matricula, esps in MEDICOS_EXTRA:
        u = Usuario(
            id=uuid.uuid4(),
            email=correo,
            password_hash=pw_hash,
            nombre=nombre,
            apellido=apellido,
            telefono="115500" + matricula[-4:],
            rol=RolUsuario.medico,
            debe_cambiar_password=False,
            activo=True,
            created_at=creado_staff,
            updated_at=creado_staff,
        )
        session.add(u)
        perfiles_staff.append(Medico(usuario_id=u.id, matricula=matricula))
        matriculas_por_medico[u.id] = matricula
        perfiles_staff.append(Dispositivo(id=uuid.uuid4(), usuario_id=u.id, huella=huella_demo, ultimo_acceso=ahora_utc, created_at=creado_staff))
        for esp_nombre in esps:
            if esp_nombre in especialidades:
                asoc_esp.append({"usuario_id": u.id, "especialidad_id": especialidades[esp_nombre]})
        medicos_usuarios.append(u)

    # 2. Gerente médico demo
    gerente_u = session.scalar(select(Usuario).where(func.lower(Usuario.email) == "gerente@exoma.test"))
    if session.get(GerenteMedico, gerente_u.id) is None:
        perfiles_staff.append(GerenteMedico(usuario_id=gerente_u.id, matricula="MG-DEMO-0001"))

    # 3. Administrativos y bioinformáticos
    admin_demo_u = session.scalar(select(Usuario).where(func.lower(Usuario.email) == "administrativo@exoma.test"))
    bio_demo_u = session.scalar(select(Usuario).where(func.lower(Usuario.email) == "bioinformatico@exoma.test"))

    admin_extra = Usuario(
        id=uuid.uuid4(), email="pbi.admin.01@exoma.test", password_hash=pw_hash,
        nombre="Esteban", apellido="Quiroga", telefono="1144001100",
        rol=RolUsuario.administrativo, debe_cambiar_password=False, activo=True,
        created_at=creado_staff, updated_at=creado_staff,
    )
    session.add(admin_extra)
    perfiles_staff.append(Dispositivo(id=uuid.uuid4(), usuario_id=admin_extra.id, huella=huella_demo, ultimo_acceso=ahora_utc, created_at=creado_staff))

    bios_extra = [
        Usuario(
            id=uuid.uuid4(), email="pbi.bio.01@exoma.test", password_hash=pw_hash,
            nombre="Natalia", apellido="Vega", telefono="1144002201",
            rol=RolUsuario.bioinformatico, debe_cambiar_password=False, activo=True,
            created_at=creado_staff, updated_at=creado_staff,
        ),
        Usuario(
            id=uuid.uuid4(), email="pbi.bio.02@exoma.test", password_hash=pw_hash,
            nombre="Hernán", apellido="Ibáñez", telefono="1144002202",
            rol=RolUsuario.bioinformatico, debe_cambiar_password=False, activo=True,
            created_at=creado_staff, updated_at=creado_staff,
        ),
    ]
    for bu in bios_extra:
        session.add(bu)
        perfiles_staff.append(Dispositivo(id=uuid.uuid4(), usuario_id=bu.id, huella=huella_demo, ultimo_acceso=ahora_utc, created_at=creado_staff))

    # 4. Transportistas (1 por cada provincia con centros de extracción)
    provincias_con_centros = {
        prov_id
        for prov_id in session.scalars(select(CentroExtraccion.provincia_id).distinct()).all()
    }
    transp_por_provincia: dict[uuid.UUID, uuid.UUID] = {
        t.provincia_id: t.usuario_id for t in session.scalars(select(Transportista)).all()
    }
    transp_demo_u = session.scalar(select(Usuario).where(func.lower(Usuario.email) == "transportista@exoma.test"))
    caba_id = provincias["Ciudad Autónoma de Buenos Aires"]
    if transp_demo_u is not None and session.get(Transportista, transp_demo_u.id) is None and caba_id not in transp_por_provincia:
        perfiles_staff.append(Transportista(usuario_id=transp_demo_u.id, provincia_id=caba_id))
        transp_por_provincia[caba_id] = transp_demo_u.id

    prov_nombre_por_id = {v: k for k, v in provincias.items()}
    idx_tr = 1
    for prov_id in sorted(provincias_con_centros, key=lambda pid: prov_nombre_por_id[pid]):
        if prov_id in transp_por_provincia:
            continue
        tu = Usuario(
            id=uuid.uuid4(),
            email=f"pbi.transp.{idx_tr:02d}@exoma.test",
            password_hash=pw_hash,
            nombre=NOMBRES_MASCULINOS[(idx_tr + 3) % len(NOMBRES_MASCULINOS)],
            apellido=APELLIDOS[(idx_tr * 2) % len(APELLIDOS)],
            telefono=f"115700{idx_tr:04d}",
            rol=RolUsuario.transportista,
            debe_cambiar_password=False,
            activo=True,
            created_at=creado_staff,
            updated_at=creado_staff,
        )
        session.add(tu)
        perfiles_staff.append(Transportista(usuario_id=tu.id, provincia_id=prov_id))
        perfiles_staff.append(Dispositivo(id=uuid.uuid4(), usuario_id=tu.id, huella=huella_demo, ultimo_acceso=ahora_utc, created_at=creado_staff))
        transp_por_provincia[prov_id] = tu.id
        idx_tr += 1

    # Dispositivos pre-verificados para los usuarios demo también
    for demo_u in (medico_demo_u, gerente_u, admin_demo_u, bio_demo_u, transp_demo_u):
        if demo_u is not None:
            existe_disp = session.scalar(
                select(Dispositivo.id).where(Dispositivo.usuario_id == demo_u.id, Dispositivo.huella == huella_demo)
            )
            if existe_disp is None:
                perfiles_staff.append(Dispositivo(id=uuid.uuid4(), usuario_id=demo_u.id, huella=huella_demo, ultimo_acceso=ahora_utc, created_at=creado_staff))

    session.flush()  # Usuarios primero para satisfacer FKs de Medico, GerenteMedico, Transportista, Dispositivo y usuario_especialidad
    if perfiles_staff:
        session.add_all(perfiles_staff)
        session.flush()
    if asoc_esp:
        session.execute(insert(usuario_especialidad).values(asoc_esp).on_conflict_do_nothing())

    return {
        "medicos": medicos_usuarios,
        "matriculas_por_medico": matriculas_por_medico,
        "gerente": gerente_u,
        "admins": [admin_demo_u, admin_extra],
        "bios": [bio_demo_u, *bios_extra],
        "transp_por_provincia": transp_por_provincia,
    }


def _armar_familiares_y_svg(
    rng: random.Random,
    nombre_pac: str,
    apellido_pac: str,
    fecha_nac: date,
    sintomas_pac: list[dict],
    patologias_sospechadas: list[Patologia],
    tipo_sospecha: TipoSospecha,
    sintomas_cache: dict[str, Sintoma],
    al_dia: date,
    fam_mock: FamiliogramaMock,
) -> tuple[list[dict], bytes | None]:
    """Construye familiares respetando las reglas de vínculos del módulo de familiograma y genera el SVG."""
    cantidad = rng.choices([1, 2, 3], weights=[40, 40, 20], k=1)[0]
    if tipo_sospecha == TipoSospecha.familiar and cantidad < 1:
        cantidad = 1

    edad_pac = anios_cumplidos(fecha_nac, al_dia)
    familiares_data: list[dict] = []

    # Progenitor 1 (obligatorio si habrá hermanos o como primer familiar)
    sexo_p1 = rng.choice([Sexo.mujer, Sexo.hombre])
    nombre_p1 = rng.choice(NOMBRES_FEMENINOS if sexo_p1 == Sexo.mujer else NOMBRES_MASCULINOS)
    pat_diag_p1 = patologias_sospechadas[0] if (tipo_sospecha == TipoSospecha.familiar or rng.random() < 0.35) else None
    familiares_data.append({
        "parentesco": "progenitor",
        "nombre": f"{nombre_p1} {apellido_pac}",
        "sexo": sexo_p1,
        "edad": min(92, edad_pac + rng.randint(23, 36)),
        "fallecido": rng.random() < 0.12,
        "patologia": pat_diag_p1,
        "sintomas": sintomas_pac[:2] if pat_diag_p1 else [],
    })

    if cantidad >= 2:
        if rng.random() < 0.55:
            # Otro progenitor
            sexo_p2 = Sexo.hombre if sexo_p1 == Sexo.mujer else Sexo.mujer
            nombre_p2 = rng.choice(NOMBRES_FEMENINOS if sexo_p2 == Sexo.mujer else NOMBRES_MASCULINOS)
            familiares_data.append({
                "parentesco": "progenitor",
                "nombre": f"{nombre_p2} {rng.choice(APELLIDOS)}",
                "sexo": sexo_p2,
                "edad": min(95, edad_pac + rng.randint(24, 38)),
                "fallecido": rng.random() < 0.15,
                "patologia": None,
                "sintomas": [],
            })
        else:
            # Hermano/a (válido porque ya está el progenitor)
            sexo_h = rng.choices([Sexo.hombre, Sexo.mujer, Sexo.no_identificado], weights=[47, 47, 6], k=1)[0]
            nombre_h = rng.choice(NOMBRES_FEMENINOS if sexo_h == Sexo.mujer else NOMBRES_MASCULINOS)
            pat_h = patologias_sospechadas[0] if rng.random() < 0.30 else None
            familiares_data.append({
                "parentesco": "hermano/a",
                "nombre": f"{nombre_h} {apellido_pac}",
                "sexo": sexo_h,
                "edad": max(1, edad_pac + rng.randint(-6, 6)),
                "fallecido": False,
                "patologia": pat_h,
                "sintomas": sintomas_pac[:1] if pat_h else [],
            })

    if cantidad >= 3:
        if edad_pac >= 26 and rng.random() < 0.45:
            sexo_hj = rng.choices([Sexo.hombre, Sexo.mujer, Sexo.no_identificado], weights=[45, 45, 10], k=1)[0]
            nombre_hj = rng.choice(NOMBRES_FEMENINOS if sexo_hj == Sexo.mujer else NOMBRES_MASCULINOS)
            familiares_data.append({
                "parentesco": "hijo/a",
                "nombre": f"{nombre_hj} {apellido_pac}",
                "sexo": sexo_hj,
                "edad": max(1, edad_pac - rng.randint(20, 26)),
                "fallecido": False,
                "patologia": None,
                "sintomas": sintomas_pac[:1] if rng.random() < 0.25 else [],
            })
        else:
            sexo_h2 = rng.choices([Sexo.hombre, Sexo.mujer, Sexo.no_identificado], weights=[46, 46, 8], k=1)[0]
            nombre_h2 = rng.choice(NOMBRES_FEMENINOS if sexo_h2 == Sexo.mujer else NOMBRES_MASCULINOS)
            familiares_data.append({
                "parentesco": "hermano/a",
                "nombre": f"{nombre_h2} {apellido_pac}",
                "sexo": sexo_h2,
                "edad": max(1, edad_pac + rng.randint(-8, 8)),
                "fallecido": False,
                "patologia": None,
                "sintomas": [],
            })

    # Generar SVG con el mock para validar vínculos y producir SVG consistente
    pac_fg = PacienteFamiliograma(
        nombre=nombre_pac,
        apellido=apellido_pac,
        edad=max(0.1, float(edad_pac or 0.2)),
        sintomas=[SintomaSnomed(s["snomed_code"], s["termino"]) for s in sintomas_pac],
    )
    fams_fg = [
        FamiliarFamiliograma(
            parentesco=f["parentesco"],
            nombre=f["nombre"],
            sintomas=[SintomaSnomed(s["snomed_code"], s["termino"]) for s in f["sintomas"]],
            diagnostico_previo=f["patologia"].nombre if f["patologia"] else None,
            sexo=f["sexo"].value,
            edad=f["edad"],
            fallecido=f["fallecido"],
        )
        for f in familiares_data
    ]
    svg_archivo = fam_mock.generar_familiograma(pac_fg, fams_fg)
    return familiares_data, svg_archivo.contenido if svg_archivo else None


def _seleccionar_genes_analisis(
    rng: random.Random,
    patologias: list[Patologia],
    hallazgos_prob: float = 0.55,
    manuales_prob: float = 0.65,
    excluir: list[str] = (),
) -> tuple[dict[str, OrigenGen], list[str], list[str]]:
    """Arma genes usando selección individual de hallazgos secundarios y manuales diferenciales."""
    por_pat = [g for p in patologias for g in GENES_POR_PATOLOGIA.get(p.nombre.lower(), ())]
    excluir_keys = {clave_de_gen(s) for s in excluir}
    principal = patologias[0].nombre

    hallazgos: list[str] = []
    if rng.random() < hallazgos_prob:
        candidatos_hs = [(g, w) for g, w in HALLAZGOS_POR_PATOLOGIA[principal] if clave_de_gen(g) not in excluir_keys]
        if candidatos_hs:
            cant_hs = rng.choices([1, 2, 3, 4], weights=[35, 35, 20, 10], k=1)[0]
            hallazgos = _elegir_ponderado(rng, candidatos_hs, k=cant_hs)

    manuales: list[str] = []
    if rng.random() < manuales_prob:
        candidatos_man = [(g, w) for g, w in MANUALES_POR_PATOLOGIA[principal] if clave_de_gen(g) not in excluir_keys]
        if candidatos_man:
            cant_man = rng.choices([1, 2, 3, 4], weights=[30, 38, 22, 10], k=1)[0]
            manuales = _elegir_ponderado(rng, candidatos_man, k=cant_man)

    genes_unificados = unificar_genes(
        por_patologia=por_pat,
        hallazgos_secundarios=hallazgos,
        manuales=manuales,
        excluir=excluir,
    )
    return genes_unificados, hallazgos, manuales


def _generar_variantes_analisis(
    rng: random.Random,
    analisis_id: uuid.UUID,
    genes_unificados: dict[str, OrigenGen],
    genes_cache: dict[str, Gen],
    positivo: bool,
) -> list[AnalisisVariante]:
    """Genera variantes coherentes con el resultado positivo/negativo sobre los genes del análisis."""
    variantes: list[AnalisisVariante] = []
    simbolos_con_var = [s for s in genes_unificados if s.upper() in VARIANTES_POR_GEN]
    if not simbolos_con_var:
        return variantes

    vistos: set[tuple[str, str]] = set()
    if positivo:
        # Asegurar al menos 1 variante patogénica (preferentemente en el gen de la patología)
        con_patogenica = [
            s for s in simbolos_con_var
            if any(v.clasificacion == ClasificacionVariante.patogenica for v in VARIANTES_POR_GEN[s.upper()])
        ]
        primarios = [s for s in con_patogenica if genes_unificados[s] == OrigenGen.patologia]
        elegido = rng.choice(primarios or con_patogenica)
        pat_vars = [v for v in VARIANTES_POR_GEN[elegido.upper()] if v.clasificacion == ClasificacionVariante.patogenica]
        v_pick = rng.choice(pat_vars)
        vistos.add((elegido, v_pick.codigo))
        variantes.append(AnalisisVariante(
            id=uuid.uuid4(),
            analisis_id=analisis_id,
            gen_id=genes_cache[elegido].id,
            variante_codigo=v_pick.codigo,
            clasificacion=v_pick.clasificacion,
        ))
        # Eventual variante secundaria benigna o VUS
        if rng.random() < 0.35 and len(simbolos_con_var) > 1:
            otro = rng.choice(simbolos_con_var)
            v2 = rng.choice(VARIANTES_POR_GEN[otro.upper()])
            if (otro, v2.codigo) not in vistos:
                variantes.append(AnalisisVariante(
                    id=uuid.uuid4(),
                    analisis_id=analisis_id,
                    gen_id=genes_cache[otro].id,
                    variante_codigo=v2.codigo,
                    clasificacion=v2.clasificacion,
                ))
    else:
        # Negativo: 0 variantes o solo benigna/inocua/vus (jamás patogénica)
        if rng.random() < 0.65:
            no_pat = []
            for s in simbolos_con_var:
                for v in VARIANTES_POR_GEN[s.upper()]:
                    if v.clasificacion != ClasificacionVariante.patogenica:
                        no_pat.append((s, v))
            if no_pat:
                s, v = rng.choice(no_pat)
                variantes.append(AnalisisVariante(
                    id=uuid.uuid4(),
                    analisis_id=analisis_id,
                    gen_id=genes_cache[s].id,
                    variante_codigo=v.codigo,
                    clasificacion=v.clasificacion,
                ))
    return variantes


def _crear_estudio_demo_si_falta(
    session,
    rng: random.Random,
    hoy: date,
    medico: Usuario,
    admin: Usuario,
    patologias: dict[str, Patologia],
    sintomas: dict[str, Sintoma],
    genes_cache: dict[str, Gen],
    fam_mock: FamiliogramaMock,
) -> None:
    """Completa el perfil de paciente@exoma.test si no tiene Paciente ni Estudio aún."""
    pac_u = session.scalar(select(Usuario).where(func.lower(Usuario.email) == "paciente@exoma.test"))
    if pac_u is None:
        return
    if session.get(Paciente, pac_u.id) is None:
        fabry = patologias["Fabry"]
        nac = date(1990, 5, 14)
        sints_def = SINTOMAS_POR_PATOLOGIA["Fabry"]
        sints_list = [{"snomed_code": s.snomed_code, "termino": s.termino} for s in (sints_def["cardinales"][0], sints_def["secundarios"][0], sints_def["secundarios"][1])]
        fams, svg_bytes = _armar_familiares_y_svg(rng, pac_u.nombre, pac_u.apellido, nac, sints_list, [fabry], TipoSospecha.clinica, sintomas, hoy, fam_mock)
        fg_url = None
        if svg_bytes:
            fg_id = uuid.uuid4()
            session.add(Archivo(id=fg_id, nombre="familiograma.svg", tipo="image/svg+xml", tamano=len(svg_bytes), contenido=svg_bytes, created_at=_dt_ar(hoy - timedelta(days=20), 11, 0)))
            fg_url = f"db/{fg_id}"
        pac = Paciente(
            usuario_id=pac_u.id,
            dni="30111222",
            fecha_nacimiento=nac,
            medico_alta_id=medico.id,
            tipo_sospecha=TipoSospecha.clinica,
            historia_clinica="Sexo: Femenino | Edad al alta: 36 años. Paciente demo con dolor neuropático e hipohidrosis.",
            familiograma_url=fg_url,
            created_at=_dt_ar(hoy - timedelta(days=20), 11, 0),
        )
        session.add(pac)
        session.flush()
        session.execute(insert(paciente_patologia).values([{"paciente_id": pac_u.id, "patologia_id": fabry.id}]).on_conflict_do_nothing())
        session.execute(insert(paciente_sintoma).values([{"paciente_id": pac_u.id, "sintoma_id": sintomas[s["snomed_code"]].id} for s in sints_list]).on_conflict_do_nothing())
        fam_sint_demo: list[dict] = []
        for f in fams:
            fid = uuid.uuid4()
            session.add(Familiar(
                id=fid, paciente_id=pac_u.id, parentesco=f["parentesco"], nombre=f["nombre"],
                sexo=f["sexo"], edad=f["edad"], fallecido=f["fallecido"],
                patologia_diagnosticada_id=f["patologia"].id if f["patologia"] else None,
            ))
            for s in f["sintomas"]:
                fam_sint_demo.append({"familiar_id": fid, "sintoma_id": sintomas[s["snomed_code"]].id})
        session.flush()
        if fam_sint_demo:
            session.execute(insert(familiar_sintoma).values(fam_sint_demo).on_conflict_do_nothing())


def _construir_cuotas_y_movimientos(
    rng: random.Random,
    estudio: Estudio,
    concepto: ConceptoPago,
    monto_paciente: Decimal,
    fecha_pago: date,
    hoy: date,
    cupon: Cupon | None,
    descuento_cupon: Decimal,
    es_cuotas: bool,
    admin_id: uuid.UUID,
    paciente_id: uuid.UUID,
    seq_mp: list[int],
) -> tuple[PlanPago | None, list[Cuota], list[MovimientoFinanciero]]:
    """Genera plan en cuotas (1, 3, 6, 12) o pago contado con su MovimientoFinanciero."""
    movs: list[MovimientoFinanciero] = []
    cuotas: list[Cuota] = []
    plan: PlanPago | None = None

    if monto_paciente <= Decimal("0.00"):
        return None, cuotas, movs

    if es_cuotas:
        cant = rng.choice([3, 6, 12])
        plan_id = uuid.uuid4()
        plan_dt = _dt_ar(fecha_pago, rng.randint(10, 17), rng.randint(0, 45))
        plan = PlanPago(
            id=plan_id,
            estudio_id=estudio.id,
            concepto=concepto,
            cantidad_cuotas=cant,
            monto_total=monto_paciente,
            monto_descuento=descuento_cupon,
            cupon_id=cupon.id if cupon else None,
            cotizacion=COTIZACION_DOLAR,
            created_at=plan_dt,
        )
        montos_c = dividir_en_cuotas(monto_paciente, cant)
        for num, mc in enumerate(montos_c, start=1):
            fecha_c = sumar_meses(fecha_pago, num - 1)
            pagada = fecha_c <= hoy
            cid = uuid.uuid4()
            seq_mp[0] += 1
            pagada_dt = _dt_ar(fecha_c, rng.randint(9, 18), rng.randint(0, 55)) if pagada else None
            cuota = Cuota(
                id=cid,
                plan_id=plan_id,
                numero=num,
                monto=mc,
                monto_ars=en_pesos(mc, COTIZACION_DOLAR),
                pagada_at=pagada_dt,
                mp_preferencia_id=f"MP-PREF-{seq_mp[0]:06d}",
                mp_pago_id=f"MP-PBI-{seq_mp[0]:06d}" if pagada else None,
            )
            cuotas.append(cuota)
            if pagada:
                movs.append(MovimientoFinanciero(
                    id=uuid.uuid4(),
                    estudio_id=estudio.id,
                    origen=OrigenPago.paciente,
                    concepto=concepto,
                    monto=mc,
                    monto_descuento=descuento_cupon if num == 1 else Decimal("0.00"),
                    moneda="USD",
                    cupon_id=cupon.id if (cupon and num == 1) else None,
                    registrado_por_id=paciente_id,
                    cuota_id=cid,
                    created_at=pagada_dt,
                ))
    else:
        pago_dt = _dt_ar(fecha_pago, rng.randint(10, 18), rng.randint(0, 50))
        movs.append(MovimientoFinanciero(
            id=uuid.uuid4(),
            estudio_id=estudio.id,
            origen=OrigenPago.paciente,
            concepto=concepto,
            monto=monto_paciente,
            monto_descuento=descuento_cupon,
            moneda="USD",
            cupon_id=cupon.id if cupon else None,
            registrado_por_id=paciente_id,
            cuota_id=None,
            created_at=pago_dt,
        ))
    return plan, cuotas, movs


def run() -> None:
    if os.environ.get("FLASK_ENV") == "production":
        sys.exit("No se crean datos de prueba en producción")

    from src.core.seeds import (
        seed_catalogos,
        seed_especialidades,
        seed_patologias,
        seed_permisos,
        seed_usuarios_demo,
    )

    seed_permisos.run()
    seed_catalogos.run()
    seed_especialidades.run()
    seed_patologias.run()
    seed_usuarios_demo.run()

    rng = random.Random(SEED_RANDOM)
    ahora_ar = datetime.now(ZONA_ARGENTINA)
    hoy = ahora_ar.date()
    fam_mock = FamiliogramaMock()
    ministerio_mock = MinisterioSaludMock()

    with nueva_sesion() as session:
        if session.scalar(select(Usuario.id).where(func.lower(Usuario.email) == CENTINELA_EMAIL)) is not None:
            print("seed_powerbi: los datos para PowerBI ya fueron cargados anteriormente.")
            return

        pw_hash = hash_contrasena(CONTRASENA_DEMO)
        provincias, patologias, sintomas, genes_cache, especialidades, feriados = _poblar_catalogos_extra(session)
        staff = _poblar_staff(session, pw_hash, provincias, especialidades, hoy)

        medicos: list[Usuario] = staff["medicos"]
        matriculas_por_medico: dict[uuid.UUID, str] = staff["matriculas_por_medico"]
        gerente: Usuario = staff["gerente"]
        admins: list[Usuario] = staff["admins"]
        bios: list[Usuario] = staff["bios"]
        transp_por_provincia: dict[uuid.UUID, uuid.UUID] = staff["transp_por_provincia"]

        centros_por_prov: dict[uuid.UUID, list[CentroExtraccion]] = defaultdict(list)
        for c in session.scalars(select(CentroExtraccion).where(CentroExtraccion.activo.is_(True))).all():
            centros_por_prov[c.provincia_id].append(c)

        slots_existentes = set(
            (t.centro_id, t.fecha_hora.astimezone(timezone.utc))
            for t in session.scalars(select(Turno)).all()
        )
        asignador = AsignadorTurnos(feriados, slots_existentes, rng)

        _crear_estudio_demo_si_falta(session, rng, hoy, medicos[0], admins[0], patologias, sintomas, genes_cache, fam_mock)

        # Plantillas PDF reutilizables para consentimiento y demanda judicial (cada estudio lleva su propio registro Archivo)
        pdf_consentimiento_base = _pdf_simple(
            "Consentimiento Informado Firmado",
            ["Documento firmado por el paciente autorizando la extracción y secuenciación de exoma clínico."],
        )
        pdf_demanda_base = _pdf_simple(
            "Presentación Judicial / Amparo",
            ["Recurso de amparo presentado ante negativa de cobertura por obra social."],
        )

        # --- Planificar los 184 pacientes a lo largo de los 15 meses ---
        # Construimos fechas de alta ordenadas por mes
        pacientes_plan: list[tuple[int, date]] = []
        for idx_mes, cantidad in enumerate(PACIENTES_POR_MES):
            offset = idx_mes - 14  # -14 .. 0
            for _ in range(cantidad):
                f_alta = _fecha_en_mes(rng, hoy, offset)
                pacientes_plan.append((offset, f_alta))
        pacientes_plan.sort(key=lambda x: x[1])
        total_pac = len(pacientes_plan)  # 184

        # Asignación exacta de estados finales sobre los 184 estudios (distribuidos por antigüedad)
        # Índices 0..total_pac-1 de más antiguo a más reciente:
        # - Los primeros 109 -> finalizado (salvo algunos recientes que están en flujo activo)
        # - Los más recientes reparten los estados en curso para que el sistema tenga trabajo pendiente realista.
        estados_objetivo = (
            [EstadoEstudio.finalizado] * 109
            + [EstadoEstudio.en_analisis_de_un_bioinformatico] * 4
            + [EstadoEstudio.en_analisis_bioinformatica] * 6
            + [EstadoEstudio.en_viaje_a_corea] * 10
            + [EstadoEstudio.esperando_armado_lote] * 13
            + [EstadoEstudio.en_camino_laboratorio_central] * 4
            + [EstadoEstudio.listo_para_retirar] * 5
            + [EstadoEstudio.turno_sacado] * 8
            + [EstadoEstudio.pagado] * 8
            + [EstadoEstudio.demanda_en_curso] * 3
            + [EstadoEstudio.rechazado] * 3
            + [EstadoEstudio.esperando_autorizacion] * 4
            + [EstadoEstudio.creado] * 7
        )
        # Ajuste por si cambia total_pac
        if len(estados_objetivo) < total_pac:
            estados_objetivo = [EstadoEstudio.finalizado] * (total_pac - len(estados_objetivo)) + estados_objetivo
        elif len(estados_objetivo) > total_pac:
            estados_objetivo = estados_objetivo[:total_pac]

        # Reemplazar el último caso en en_analisis_bioinformatica por un Pompe urgente de ~2 meses
        indices_en_bandeja = [i for i, e in enumerate(estados_objetivo) if e == EstadoEstudio.en_analisis_bioinformatica]
        idx_pompe_bandeja = indices_en_bandeja[-1]
        # Ajustar la fecha de alta del bebé Pompe urgente para que sea reciente (~18 días)
        pacientes_plan[idx_pompe_bandeja] = (0, hoy - timedelta(days=18))

        # Índices de remuestreo: 15 finalizados (>= 45 días de antigüedad) + 2 pagado recientes + 1 turno_sacado reciente = 18 estudios
        indices_finalizados = [i for i, e in enumerate(estados_objetivo) if e == EstadoEstudio.finalizado]
        indices_fin_antiguos = [i for i in indices_finalizados if pacientes_plan[i][1] <= hoy - timedelta(days=45)]
        indices_pagado = [i for i, e in enumerate(estados_objetivo) if e == EstadoEstudio.pagado]
        indices_turno = [i for i, e in enumerate(estados_objetivo) if e == EstadoEstudio.turno_sacado]
        indices_creado = [i for i, e in enumerate(estados_objetivo) if e == EstadoEstudio.creado]

        remuestreo_set = set(rng.sample(indices_fin_antiguos[5:], 15)) | set(indices_pagado[:2]) | {indices_turno[0]}
        doble_remuestreo_idx = sorted(remuestreo_set)[3]

        # Re-análisis: 9 en finalizados + 3 que hoy están en bandeja/en análisis de bioinformático = 12
        candidatos_reanalisis_fin = [i for i in indices_fin_antiguos if i not in remuestreo_set]
        reanalisis_fin_set = set(rng.sample(candidatos_reanalisis_fin, 9))
        reanalisis_activo_bio_set = set(indices_en_bandeja[:2])
        reanalisis_activo_tomado_set = {[i for i, e in enumerate(estados_objetivo) if e == EstadoEstudio.en_analisis_de_un_bioinformatico][0]}
        reanalisis_set = reanalisis_fin_set | reanalisis_activo_bio_set | reanalisis_activo_tomado_set

        # 5 inasistencias (pérdida de pago) en 2 estudios de `creado`
        cinco_inasistencias_set = set(indices_creado[-2:])
        # Dentro de `creado` restante (5 estudios): 3 sin presupuesto, 2 con presupuesto (1 con diferencia OS, 1 particular)
        creado_sin_presupuesto_set = set(indices_creado[:3])
        creado_diferencia_os_idx = indices_creado[3]

        # Planificar inasistencias adicionales por mes sobre estudios que pasaron por turno
        inasistencias_por_estudio: dict[int, int] = {}
        estudios_con_turno = [
            i for i, est in enumerate(estados_objetivo)
            if est not in (EstadoEstudio.creado, EstadoEstudio.esperando_autorizacion, EstadoEstudio.rechazado, EstadoEstudio.demanda_en_curso)
        ]
        # Asignar 1..4 inasistencias a ~42 estudios para sumar ~65 ausencias totales (más las 10 de 5-inasistencias)
        candidatos_inas = [i for i in estudios_con_turno if i != idx_pompe_bandeja]
        for idx_i in rng.sample(candidatos_inas, min(42, len(candidatos_inas))):
            inasistencias_por_estudio[idx_i] = rng.choices([1, 2, 3, 4], weights=[55, 28, 12, 5], k=1)[0]

        # Pre-crear cupones (28 total)
        cupones_pool: list[Cupon] = []
        porcentajes_cupon = [Decimal("10.00"), Decimal("15.00"), Decimal("20.00"), Decimal("25.00"), Decimal("30.00"), Decimal("50.00")]
        for k in range(1, 29):
            mes_cup = -14 if k <= 19 else rng.randint(-12, -1)
            c_dt = _dt_ar(_fecha_en_mes(rng, hoy, mes_cup), 10, 0)
            cup = Cupon(
                id=uuid.uuid4(),
                codigo_externo=f"PBI-CUP-{k:04d}",
                descuento_porcentaje=rng.choice(porcentajes_cupon),
                pdf_url=None,
                gerente_id=gerente.id,
                medico_id=None,
                paciente_id=None,
                estudio_id=None,
                emitido_at=c_dt,
                asignado_medico_at=None,
                asignado_paciente_at=None,
                usado_at=None,
                created_at=c_dt,
            )
            if k > 4:
                # Asignado a médico
                med_u = _elegir_ponderado(rng, list(zip(medicos, PESOS_MEDICOS)))
                cup.medico_id = med_u.id
                cup.asignado_medico_at = c_dt + timedelta(days=rng.randint(1, 5))
            cupones_pool.append(cup)

        cupones_usables = [c for c in cupones_pool if c.medico_id is not None][:19]
        cupon_idx_cursor = 0

        # Acumuladores de objetos para persistir en bloque
        archivos_all: list[Archivo] = []
        usuarios_all: list[Usuario] = []
        dispositivos_all: list[Dispositivo] = []
        pacientes_all: list[Paciente] = []
        pac_pat_rows: list[dict] = []
        pac_sint_rows: list[dict] = []
        pac_med_aut_all: list[PacienteMedicoAutorizado] = []
        familiares_all: list[Familiar] = []
        fam_sint_rows: list[dict] = []

        estudios_all: list[Estudio] = []
        historial_all: list[EstudioHistorialEstado] = []
        analisis_all: list[Analisis] = []
        an_pat_rows: list[dict] = []
        an_gen_rows: list[dict] = []
        an_var_all: list[AnalisisVariante] = []

        presupuestos_all: list[Presupuesto] = []
        coberturas_all: list[Cobertura] = []
        doc_jud_all: list[DocumentacionJudicial] = []
        planes_all: list[PlanPago] = []
        cuotas_all: list[Cuota] = []
        movs_all: list[MovimientoFinanciero] = []

        turnos_all: list[Turno] = []
        consentimientos_all: list[ConsentimientoFirmado] = []
        avisos_all: list[Aviso] = []

        # Para lotes y órdenes del día
        estudios_para_lote_historico: list[tuple[Estudio, date]] = []  # ya en Corea/bioinfo/finalizado
        estudios_en_viaje_actual: list[Estudio] = []
        estudios_esperando_lote_actual: list[Estudio] = []
        extracciones_historicas: list[tuple[date, CentroExtraccion, Estudio]] = []
        extracciones_en_camino_hoy: list[tuple[CentroExtraccion, Estudio]] = []

        seq_mp = [0]
        dni_base = 24_100_000
        stats_resumen = defaultdict(int)
        huella_demo = huella_dispositivo(DEVICE_DEMO)

        for idx, (mes_offset, fecha_alta) in enumerate(pacientes_plan):
            estado_final = estados_objetivo[idx]
            med_pesos = list(zip(medicos, PESOS_MEDICOS))
            medico_u = _elegir_ponderado(rng, med_pesos)
            admin_u = rng.choice(admins)
            bio_u = rng.choice(bios)

            # Elección de patología principal y edad/género
            if idx == idx_pompe_bandeja or (idx in indices_finalizados and idx % 22 == 0):
                nombre_pat = "Pompe"
                if idx == idx_pompe_bandeja:
                    # Menor de 4 meses para activar Pompe urgente en bandeja
                    fecha_nac = hoy - timedelta(days=62)
                    es_lactante_pompe = True
                else:
                    fecha_nac = fecha_alta - timedelta(days=rng.randint(35, 105))
                    es_lactante_pompe = True
                prob_hombre = 0.50
            else:
                perfil = rng.choices(
                    PERFILES_PATOLOGIA,
                    weights=[p[1] for p in PERFILES_PATOLOGIA],
                    k=1,
                )[0]
                nombre_pat, _, (edad_min, edad_max), prob_hombre = perfil
                es_lactante_pompe = False
                anios_pac = rng.randint(edad_min, edad_max)
                fecha_nac = date(fecha_alta.year - anios_pac, rng.randint(1, 12), rng.randint(1, 28))
                if fecha_nac >= fecha_alta:
                    fecha_nac = fecha_alta - timedelta(days=365)

            es_hombre = rng.random() < prob_hombre
            sexo_label = "Masculino" if es_hombre else "Femenino"
            nombre_pac = rng.choice(NOMBRES_MASCULINOS if es_hombre else NOMBRES_FEMENINOS)
            apellido_pac = rng.choice(APELLIDOS)
            pat_principal = patologias[nombre_pat]

            # ~15% con 2 patologías sospechadas (evitando sumar Pompe si es lactante para mantener claridad)
            pat_secundaria = None
            if rng.random() < 0.15:
                otras = [p for n, p in patologias.items() if n != nombre_pat and n != "Pompe"]
                if otras:
                    pat_secundaria = rng.choice(otras)
            pat_sospechadas = [pat_principal] + ([pat_secundaria] if pat_secundaria else [])

            # Síntomas consistentes con CDSS (cardinal + 2..3 secundarios por patología)
            sints_pac_dicts: list[dict] = []
            vistos_snomed: set[str] = set()
            for p_obj in pat_sospechadas:
                definicion = SINTOMAS_POR_PATOLOGIA[p_obj.nombre]
                picks = [definicion["cardinales"][0]] + rng.sample(list(definicion["secundarios"]), k=min(3, len(definicion["secundarios"])))
                for s in picks:
                    if s.snomed_code not in vistos_snomed:
                        vistos_snomed.add(s.snomed_code)
                        sints_pac_dicts.append({"snomed_code": s.snomed_code, "termino": s.termino})

            tipo_sosp = TipoSospecha.familiar if rng.random() < 0.28 else TipoSospecha.clinica
            alta_dt = _dt_ar(fecha_alta, rng.randint(8, 17), rng.randint(0, 55))

            pac_uid = uuid.uuid4()
            dni_str = str(dni_base + idx + 1)
            pac_usuario = Usuario(
                id=pac_uid,
                email=f"pbi.pac.{idx + 1:03d}@exoma.test",
                password_hash=pw_hash,
                nombre=nombre_pac,
                apellido=apellido_pac,
                telefono=f"1158{idx + 1:06d}",
                rol=RolUsuario.paciente,
                debe_cambiar_password=False,
                activo=True,
                created_at=alta_dt,
                updated_at=alta_dt,
            )
            usuarios_all.append(pac_usuario)
            dispositivos_all.append(Dispositivo(id=uuid.uuid4(), usuario_id=pac_uid, huella=huella_demo, ultimo_acceso=alta_dt, created_at=alta_dt))

            # Familiares y SVG
            fams_data, svg_bytes = _armar_familiares_y_svg(
                rng, nombre_pac, apellido_pac, fecha_nac, sints_pac_dicts,
                pat_sospechadas, tipo_sosp, sintomas, fecha_alta, fam_mock,
            )
            fg_url = None
            if svg_bytes is not None:
                fg_id = uuid.uuid4()
                archivos_all.append(Archivo(
                    id=fg_id, nombre="familiograma.svg", tipo="image/svg+xml",
                    tamano=len(svg_bytes), contenido=svg_bytes, created_at=alta_dt,
                ))
                fg_url = f"db/{fg_id}"

            if es_lactante_pompe:
                meses_edad = max(1, (fecha_alta - fecha_nac).days // 30)
                edad_txt = f"{meses_edad} meses"
            else:
                edad_txt = f"{anios_cumplidos(fecha_nac, fecha_alta)} años"

            sintomas_txt = ", ".join(s["termino"] for s in sints_pac_dicts[:4])
            hc = (
                f"Sexo: {sexo_label} | Edad al alta: {edad_txt}. "
                f"Sospecha {tipo_sosp.value} de {', '.join(p.nombre for p in pat_sospechadas)}. "
                f"Cuadro clínico con {sintomas_txt}."
            )

            pacientes_all.append(Paciente(
                usuario_id=pac_uid,
                dni=dni_str,
                fecha_nacimiento=fecha_nac,
                medico_alta_id=medico_u.id,
                tipo_sospecha=tipo_sosp,
                historia_clinica=hc,
                familiograma_url=fg_url,
                created_at=alta_dt,
            ))
            for p_obj in pat_sospechadas:
                pac_pat_rows.append({"paciente_id": pac_uid, "patologia_id": p_obj.id})
            for s in sints_pac_dicts:
                pac_sint_rows.append({"paciente_id": pac_uid, "sintoma_id": sintomas[s["snomed_code"]].id})

            for f in fams_data:
                fid = uuid.uuid4()
                familiares_all.append(Familiar(
                    id=fid,
                    paciente_id=pac_uid,
                    parentesco=f["parentesco"],
                    nombre=f["nombre"],
                    sexo=f["sexo"],
                    edad=f["edad"],
                    fallecido=f["fallecido"],
                    patologia_diagnosticada_id=f["patologia"].id if f["patologia"] else None,
                ))
                for fs in f["sintomas"]:
                    fam_sint_rows.append({"familiar_id": fid, "sintoma_id": sintomas[fs["snomed_code"]].id})

            # Médicos autorizados adicionales por el paciente (0..3)
            cant_aut = rng.choices([0, 1, 2, 3], weights=[35, 35, 20, 10], k=1)[0]
            if cant_aut > 0:
                otros_meds = [m for m in medicos if m.id != medico_u.id]
                for m_aut in rng.sample(otros_meds, k=min(cant_aut, len(otros_meds))):
                    aut_dt = alta_dt + timedelta(days=rng.randint(0, 3))
                    pac_med_aut_all.append(PacienteMedicoAutorizado(
                        paciente_id=pac_uid, medico_id=m_aut.id, autorizado_at=aut_dt,
                    ))
                    avisos_all.append(Aviso(
                        id=uuid.uuid4(),
                        usuario_id=m_aut.id,
                        tipo=TipoAviso.medico_autorizado,
                        titulo="Paciente autorizado",
                        mensaje=f"{apellido_pac}, {nombre_pac} te autorizó a consultar su historia clínica.",
                        leido=True,
                        leido_at=aut_dt + timedelta(hours=2),
                        created_at=aut_dt,
                    ))

            # --- Estudio y Análisis N° 1 ---
            est_id = uuid.uuid4()
            urgente_inicial = any(p.nombre == "Pompe" for p in pat_sospechadas) and es_menor_de_4_meses(fecha_nac, fecha_alta)
            an1_id = uuid.uuid4()
            genes_1, hs_1, _ = _seleccionar_genes_analisis(rng, pat_sospechadas)

            for p_obj in pat_sospechadas:
                an_pat_rows.append({"analisis_id": an1_id, "patologia_id": p_obj.id})
            for simb, orig in genes_1.items():
                an_gen_rows.append({"analisis_id": an1_id, "gen_id": genes_cache[simb].id, "origen": orig})

            # Historial de estados desde None -> creado
            cursor_fecha = fecha_alta
            cursor_dt = alta_dt
            estado_actual = EstadoEstudio.creado
            historial_all.append(EstudioHistorialEstado(
                id=uuid.uuid4(), estudio_id=est_id,
                estado_anterior=None, estado_nuevo=EstadoEstudio.creado,
                usuario_id=medico_u.id, created_at=cursor_dt,
            ))

            def _transicionar(nuevo: EstadoEstudio, dt_cambio: datetime, actor_id: uuid.UUID | None) -> None:
                nonlocal estado_actual
                historial_all.append(EstudioHistorialEstado(
                    id=uuid.uuid4(), estudio_id=est_id,
                    estado_anterior=estado_actual, estado_nuevo=nuevo,
                    usuario_id=actor_id, created_at=dt_cambio,
                ))
                estado_actual = nuevo

            # Presupuesto (todos salvo los 3 creado_sin_presupuesto_set)
            monto_pres = precio(len(genes_1))
            if idx not in creado_sin_presupuesto_set:
                pres_dt = min(_dt_ar(cursor_fecha + timedelta(days=1), 11, 0), ahora_ar.astimezone(timezone.utc))
                presupuestos_all.append(Presupuesto(
                    id=uuid.uuid4(),
                    estudio_id=est_id,
                    cantidad_genes=len(genes_1),
                    monto_total=monto_pres,
                    moneda="USD",
                    emitido_por_id=admin_u.id,
                    emitido_at=pres_dt,
                ))
                avisos_all.append(Aviso(
                    id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.presupuesto_emitido,
                    titulo="Tu presupuesto está disponible",
                    mensaje=f"El presupuesto de tu estudio es de USD {monto_pres}.",
                    estudio_id=est_id, leido=True, leido_at=pres_dt + timedelta(hours=3), created_at=pres_dt,
                ))
                cursor_dt = pres_dt

            # --- Flujo de Pago / Obra Social ---
            estudio_obj = Estudio(
                id=est_id,
                paciente_id=pac_uid,
                medico_id=medico_u.id,
                estado=estado_final,
                es_pompe_urgente=urgente_inicial,
                inasistencias=0,
                volumen_ml=None,
                datos_crudos_url=None,
                lote_id=None,
                created_at=alta_dt,
                updated_at=alta_dt,
            )

            # Estados previos al pago
            if estado_final in (EstadoEstudio.esperando_autorizacion, EstadoEstudio.rechazado, EstadoEstudio.demanda_en_curso):
                os_pick = rng.choice(OBRAS_SOCIALES)
                solicitud_id = uuid.uuid4()
                dt_os = cursor_dt + timedelta(hours=4)
                _transicionar(EstadoEstudio.esperando_autorizacion, dt_os, pac_uid)
                cob = Cobertura(
                    id=uuid.uuid4(), estudio_id=est_id,
                    obra_social_externa_id=uuid.UUID(os_pick.id),
                    obra_social_nombre=os_pick.nombre,
                    porcentaje_cobertura=None, monto_obra_social=None, monto_paciente=None,
                    motivo_rechazo=None, solicitud_externa_id=solicitud_id,
                    created_at=dt_os,
                )
                if estado_final in (EstadoEstudio.rechazado, EstadoEstudio.demanda_en_curso):
                    dt_rec = dt_os + timedelta(days=2)
                    cob.motivo_rechazo = rng.choice(MOTIVOS_RECHAZO_OS)
                    _transicionar(EstadoEstudio.rechazado, dt_rec, None)
                    avisos_all.append(Aviso(
                        id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.rechazo_obra_social,
                        titulo="Tu obra social rechazó el estudio",
                        mensaje=f"Motivo: {cob.motivo_rechazo}.",
                        estudio_id=est_id, leido=False, created_at=dt_rec,
                    ))
                    if estado_final == EstadoEstudio.demanda_en_curso:
                        dt_dem = dt_rec + timedelta(days=2)
                        dem_id = uuid.uuid4()
                        archivos_all.append(Archivo(
                            id=dem_id, nombre="demanda.pdf", tipo="application/pdf",
                            tamano=len(pdf_demanda_base), contenido=pdf_demanda_base, created_at=dt_dem,
                        ))
                        doc_jud_all.append(DocumentacionJudicial(
                            id=uuid.uuid4(), estudio_id=est_id, archivo_url=f"db/{dem_id}", subido_at=dt_dem,
                        ))
                        _transicionar(EstadoEstudio.demanda_en_curso, dt_dem, pac_uid)
                        cursor_dt = dt_dem
                    else:
                        cursor_dt = dt_rec
                else:
                    cursor_dt = dt_os
                coberturas_all.append(cob)

            elif idx == creado_diferencia_os_idx:
                # Obra social cubrió un porcentaje parcial y quedó en creado esperando diferencia
                os_pick = rng.choice([o for o in OBRAS_SOCIALES if o.porcentaje_cobertura < Decimal("100")])
                dt_os = cursor_dt + timedelta(hours=3)
                _transicionar(EstadoEstudio.esperando_autorizacion, dt_os, pac_uid)
                dt_aut = dt_os + timedelta(days=2)
                pct = os_pick.porcentaje_cobertura
                m_os = calcular_descuento(monto_pres, pct)
                m_pac = monto_pres - m_os
                coberturas_all.append(Cobertura(
                    id=uuid.uuid4(), estudio_id=est_id,
                    obra_social_externa_id=uuid.UUID(os_pick.id),
                    obra_social_nombre=os_pick.nombre,
                    porcentaje_cobertura=pct, monto_obra_social=m_os, monto_paciente=m_pac,
                    motivo_rechazo=None, solicitud_externa_id=uuid.uuid4(), created_at=dt_os,
                ))
                movs_all.append(MovimientoFinanciero(
                    id=uuid.uuid4(), estudio_id=est_id, origen=OrigenPago.obra_social,
                    concepto=ConceptoPago.cobertura_obra_social, monto=m_os,
                    monto_descuento=Decimal("0.00"), moneda="USD", created_at=dt_aut,
                ))
                _transicionar(EstadoEstudio.creado, dt_aut, None)
                avisos_all.append(Aviso(
                    id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.diferencia_a_abonar,
                    titulo="Tu obra social cubre una parte",
                    mensaje=f"{os_pick.nombre} cubre el {pct.normalize():f} %. Te queda abonar USD {m_pac}.",
                    estudio_id=est_id, leido=False, created_at=dt_aut,
                ))
                cursor_dt = dt_aut

            elif estado_final != EstadoEstudio.creado or idx in cinco_inasistencias_set:
                # Estudios que se pagaron (incluye los 2 que perdieron el pago por 5 inasistencias)
                modo_pago = rng.choices(
                    ["particular_contado", "particular_cuotas", "os_total", "os_parcial", "os_demanda_ganada"],
                    weights=[28, 22, 18, 24, 8],
                    k=1,
                )[0]
                fecha_pago_base = min(cursor_fecha + timedelta(days=rng.randint(1, 4)), hoy)

                # Asignar cupón si corresponde (solo en pagos donde el paciente paga algo)
                cup_usado: Cupon | None = None
                desc_cup = Decimal("0.00")
                if modo_pago in ("particular_contado", "particular_cuotas", "os_parcial") and cupon_idx_cursor < len(cupones_usables) and rng.random() < 0.25:
                    cup_usado = cupones_usables[cupon_idx_cursor]
                    cupon_idx_cursor += 1
                    cup_usado.paciente_id = pac_uid
                    cup_usado.asignado_paciente_at = alta_dt + timedelta(hours=1)
                    cup_usado.estudio_id = est_id
                    cup_usado.usado_at = _dt_ar(fecha_pago_base, 12, 0)

                if modo_pago in ("particular_contado", "particular_cuotas"):
                    monto_pac = monto_pres
                    if cup_usado:
                        desc_cup = calcular_descuento(monto_pac, cup_usado.descuento_porcentaje)
                        monto_pac -= desc_cup
                    plan, cuotas_gen, movs_gen = _construir_cuotas_y_movimientos(
                        rng, estudio_obj, ConceptoPago.estudio, monto_pac, fecha_pago_base, hoy,
                        cup_usado, desc_cup, modo_pago == "particular_cuotas", admin_u.id, pac_uid, seq_mp,
                    )
                    if plan:
                        planes_all.append(plan)
                        cuotas_all.extend(cuotas_gen)
                    movs_all.extend(movs_gen)
                    dt_pag = _dt_ar(fecha_pago_base, 12, 0)
                    _transicionar(EstadoEstudio.pagado, dt_pag, pac_uid)
                    cursor_fecha = fecha_pago_base
                    cursor_dt = dt_pag

                elif modo_pago in ("os_total", "os_demanda_ganada"):
                    os_pick = OBRAS_SOCIALES[3] if modo_pago == "os_total" else rng.choice(OBRAS_SOCIALES)
                    dt_os = cursor_dt + timedelta(hours=3)
                    _transicionar(EstadoEstudio.esperando_autorizacion, dt_os, pac_uid)
                    if modo_pago == "os_demanda_ganada":
                        dt_rec = dt_os + timedelta(days=2)
                        _transicionar(EstadoEstudio.rechazado, dt_rec, None)
                        dem_id = uuid.uuid4()
                        archivos_all.append(Archivo(
                            id=dem_id, nombre="demanda.pdf", tipo="application/pdf",
                            tamano=len(pdf_demanda_base), contenido=pdf_demanda_base, created_at=dt_rec + timedelta(days=1),
                        ))
                        doc_jud_all.append(DocumentacionJudicial(
                            id=uuid.uuid4(), estudio_id=est_id, archivo_url=f"db/{dem_id}", subido_at=dt_rec + timedelta(days=1),
                        ))
                        _transicionar(EstadoEstudio.demanda_en_curso, dt_rec + timedelta(days=1), pac_uid)
                        fecha_pago_base = min(cursor_fecha + timedelta(days=6), hoy)
                    dt_aut = _dt_ar(fecha_pago_base, 14, 0)
                    coberturas_all.append(Cobertura(
                        id=uuid.uuid4(), estudio_id=est_id,
                        obra_social_externa_id=uuid.UUID(os_pick.id), obra_social_nombre=os_pick.nombre,
                        porcentaje_cobertura=Decimal("100.00"), monto_obra_social=monto_pres,
                        monto_paciente=Decimal("0.00"), motivo_rechazo=None,
                        solicitud_externa_id=uuid.uuid4(), created_at=dt_os,
                    ))
                    movs_all.append(MovimientoFinanciero(
                        id=uuid.uuid4(), estudio_id=est_id, origen=OrigenPago.obra_social,
                        concepto=ConceptoPago.cobertura_obra_social, monto=monto_pres,
                        monto_descuento=Decimal("0.00"), moneda="USD", created_at=dt_aut,
                    ))
                    _transicionar(EstadoEstudio.pagado, dt_aut, None)
                    cursor_fecha = fecha_pago_base
                    cursor_dt = dt_aut

                else:  # os_parcial
                    os_pick = rng.choice([o for o in OBRAS_SOCIALES if o.porcentaje_cobertura < Decimal("100")])
                    dt_os = cursor_dt + timedelta(hours=3)
                    _transicionar(EstadoEstudio.esperando_autorizacion, dt_os, pac_uid)
                    fecha_aut = min(cursor_fecha + timedelta(days=2), hoy)
                    dt_aut = _dt_ar(fecha_aut, 13, 0)
                    pct = os_pick.porcentaje_cobertura
                    m_os = calcular_descuento(monto_pres, pct)
                    m_pac_bruto = monto_pres - m_os
                    coberturas_all.append(Cobertura(
                        id=uuid.uuid4(), estudio_id=est_id,
                        obra_social_externa_id=uuid.UUID(os_pick.id), obra_social_nombre=os_pick.nombre,
                        porcentaje_cobertura=pct, monto_obra_social=m_os, monto_paciente=m_pac_bruto,
                        motivo_rechazo=None, solicitud_externa_id=uuid.uuid4(), created_at=dt_os,
                    ))
                    movs_all.append(MovimientoFinanciero(
                        id=uuid.uuid4(), estudio_id=est_id, origen=OrigenPago.obra_social,
                        concepto=ConceptoPago.cobertura_obra_social, monto=m_os,
                        monto_descuento=Decimal("0.00"), moneda="USD", created_at=dt_aut,
                    ))
                    _transicionar(EstadoEstudio.creado, dt_aut, None)

                    fecha_dif = min(fecha_aut + timedelta(days=1), hoy)
                    m_pac = m_pac_bruto
                    if cup_usado:
                        desc_cup = calcular_descuento(m_pac, cup_usado.descuento_porcentaje)
                        m_pac -= desc_cup
                    plan, cuotas_gen, movs_gen = _construir_cuotas_y_movimientos(
                        rng, estudio_obj, ConceptoPago.diferencia_cobertura, m_pac, fecha_dif, hoy,
                        cup_usado, desc_cup, rng.random() < 0.40, admin_u.id, pac_uid, seq_mp,
                    )
                    if plan:
                        planes_all.append(plan)
                        cuotas_all.extend(cuotas_gen)
                    movs_all.extend(movs_gen)
                    dt_pag = _dt_ar(fecha_dif, 16, 0)
                    _transicionar(EstadoEstudio.pagado, dt_pag, pac_uid)
                    cursor_fecha = fecha_dif
                    cursor_dt = dt_pag

            # --- Flujo de Turnos, Inasistencias, Cancelaciones y Extracción ---
            if (
                estado_final not in (
                    EstadoEstudio.creado, EstadoEstudio.esperando_autorizacion,
                    EstadoEstudio.rechazado, EstadoEstudio.demanda_en_curso, EstadoEstudio.pagado,
                )
                and stats_resumen["prov_seed_idx"] < len(PESOS_PROVINCIAS)
            ):
                prov_nombre_extr = PESOS_PROVINCIAS[stats_resumen["prov_seed_idx"]][0]
                stats_resumen["prov_seed_idx"] += 1
            else:
                prov_nombre_extr = _elegir_ponderado(rng, PESOS_PROVINCIAS)
            prov_id_extr = provincias[prov_nombre_extr]
            centro_extr = rng.choice(centros_por_prov[prov_id_extr])

            # Casos de 5 inasistencias (perdieron el pago y volvieron a creado)
            if idx in cinco_inasistencias_set:
                for n_inas in range(1, 6):
                    f_turno = min(cursor_fecha + timedelta(days=2 * n_inas), hoy - timedelta(days=1))
                    slot_dt = asignador.reservar_slot(centro_extr.id, f_turno, max_fecha=hoy - timedelta(days=1))
                    t_id = uuid.uuid4()
                    turnos_all.append(Turno(
                        id=t_id, estudio_id=est_id, centro_id=centro_extr.id,
                        fecha_hora=slot_dt, estado=EstadoTurno.ausente,
                        created_at=slot_dt - timedelta(days=1), updated_at=slot_dt + timedelta(hours=6),
                    ))
                    _transicionar(EstadoEstudio.turno_sacado, slot_dt - timedelta(days=1), pac_uid)
                    stats_resumen["inasistencias"] += 1
                    if n_inas < 5:
                        _transicionar(EstadoEstudio.pagado, slot_dt + timedelta(hours=6), None)
                        avisos_all.append(Aviso(
                            id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.puede_sacar_turno,
                            titulo="Inasistencia registrada — podés sacar un nuevo turno",
                            mensaje=f"Acumulás {n_inas} de 5 inasistencias permitidas.",
                            estudio_id=est_id, turno_id=t_id, leido=True,
                            leido_at=slot_dt + timedelta(hours=8), created_at=slot_dt + timedelta(hours=6),
                        ))
                    else:
                        _transicionar(EstadoEstudio.creado, slot_dt + timedelta(hours=6), None)
                        avisos_all.append(Aviso(
                            id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.pago_perdido,
                            titulo="Perdiste el pago por alcanzar 5 inasistencias",
                            mensaje="Registraste tu quinta inasistencia. El estudio volvió a estado Creado.",
                            estudio_id=est_id, turno_id=t_id, leido=False, created_at=slot_dt + timedelta(hours=6),
                        ))
                estudio_obj.inasistencias = 0
                estudio_obj.updated_at = historial_all[-1].created_at

            # Estudios que llegaron al menos a pagado/turno
            elif estado_final not in (EstadoEstudio.creado, EstadoEstudio.esperando_autorizacion, EstadoEstudio.rechazado, EstadoEstudio.demanda_en_curso):
                # Turnos cancelados ocasionales (~8% de los estudios)
                if rng.random() < 0.08 and cursor_fecha < hoy - timedelta(days=3):
                    slot_canc = asignador.reservar_slot(centro_extr.id, cursor_fecha + timedelta(days=2), max_fecha=hoy - timedelta(days=1))
                    turnos_all.append(Turno(
                        id=uuid.uuid4(), estudio_id=est_id, centro_id=centro_extr.id,
                        fecha_hora=slot_canc, estado=EstadoTurno.cancelado,
                        created_at=slot_canc - timedelta(days=2), updated_at=slot_canc - timedelta(days=1),
                    ))
                    _transicionar(EstadoEstudio.turno_sacado, slot_canc - timedelta(days=2), pac_uid)
                    _transicionar(EstadoEstudio.pagado, slot_canc - timedelta(days=1), pac_uid)
                    cursor_fecha = (slot_canc - timedelta(days=1)).astimezone(ZONA_ARGENTINA).date()

                # Inasistencias previas (1..4) distribuidas en el mes correspondiente
                cant_inas = min(inasistencias_por_estudio.get(idx, 0), max(0, (hoy - cursor_fecha).days // 3))
                if cant_inas > 0:
                    for n_inas in range(1, cant_inas + 1):
                        f_inas = min(cursor_fecha + timedelta(days=2 * n_inas), hoy - timedelta(days=2))
                        slot_inas = asignador.reservar_slot(centro_extr.id, f_inas, max_fecha=hoy - timedelta(days=1))
                        t_inas_id = uuid.uuid4()
                        turnos_all.append(Turno(
                            id=t_inas_id, estudio_id=est_id, centro_id=centro_extr.id,
                            fecha_hora=slot_inas, estado=EstadoTurno.ausente,
                            created_at=slot_inas - timedelta(days=1), updated_at=slot_inas + timedelta(hours=6),
                        ))
                        _transicionar(EstadoEstudio.turno_sacado, slot_inas - timedelta(days=1), pac_uid)
                        _transicionar(EstadoEstudio.pagado, slot_inas + timedelta(hours=6), None)
                        avisos_all.append(Aviso(
                            id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.puede_sacar_turno,
                            titulo="Inasistencia registrada — podés sacar un nuevo turno",
                            mensaje=f"Acumulás {n_inas} de 5 inasistencias permitidas.",
                            estudio_id=est_id, turno_id=t_inas_id, leido=True,
                            leido_at=slot_inas + timedelta(hours=8), created_at=slot_inas + timedelta(hours=6),
                        ))
                        stats_resumen["inasistencias"] += 1
                    estudio_obj.inasistencias = cant_inas
                    cursor_fecha = min((turnos_all[-1].fecha_hora + timedelta(days=1)).astimezone(ZONA_ARGENTINA).date(), hoy)

                # Si es turno_sacado futuro (sin remuestreo o tras remuestreo)
                if estado_final == EstadoEstudio.turno_sacado:
                    if idx in remuestreo_set:
                        # Tuvo una extracción que viajó a Corea y volvió por remuestreo, y ahora sacó nuevo turno
                        slot_1 = asignador.reservar_slot(centro_extr.id, min(cursor_fecha + timedelta(days=2), hoy - timedelta(days=10)), max_fecha=hoy - timedelta(days=10))
                        turnos_all.append(Turno(
                            id=uuid.uuid4(), estudio_id=est_id, centro_id=centro_extr.id,
                            fecha_hora=slot_1, estado=EstadoTurno.asistido,
                            created_at=slot_1 - timedelta(days=1), updated_at=slot_1 + timedelta(minutes=20),
                        ))
                        stats_resumen["extracciones"] += 1
                        cons_id = uuid.uuid4()
                        archivos_all.append(Archivo(
                            id=cons_id, nombre="consentimiento-firmado.pdf", tipo="application/pdf",
                            tamano=len(pdf_consentimiento_base), contenido=pdf_consentimiento_base,
                            created_at=slot_1 - timedelta(hours=2),
                        ))
                        consentimientos_all.append(ConsentimientoFirmado(
                            id=uuid.uuid4(), estudio_id=est_id, archivo_url=f"db/{cons_id}",
                            subido_por_id=pac_uid, subido_at=slot_1 - timedelta(hours=2),
                        ))
                        estudio_obj.volumen_ml = Decimal(str(round(rng.uniform(4.5, 8.0), 1)))
                        _transicionar(EstadoEstudio.turno_sacado, slot_1 - timedelta(days=1), pac_uid)
                        _transicionar(EstadoEstudio.listo_para_retirar, slot_1 + timedelta(minutes=20), admin_u.id)
                        f_rec_1 = _dia_habil_cercano(slot_1.astimezone(ZONA_ARGENTINA).date() + timedelta(days=1), feriados, 1, hoy - timedelta(days=7))
                        extracciones_historicas.append((f_rec_1, centro_extr, estudio_obj))
                        _transicionar(EstadoEstudio.en_camino_laboratorio_central, _dt_ar(f_rec_1, 11, 0), transp_por_provincia[prov_id_extr])
                        _transicionar(EstadoEstudio.esperando_armado_lote, _dt_ar(f_rec_1, 16, 0), transp_por_provincia[prov_id_extr])
                        _transicionar(EstadoEstudio.en_viaje_a_corea, _dt_ar(f_rec_1 + timedelta(days=2), 14, 0), None)
                        estudios_para_lote_historico.append((estudio_obj, f_rec_1 + timedelta(days=2)))
                        dt_rem = _dt_ar(hoy - timedelta(days=2), 10, 0)
                        _transicionar(EstadoEstudio.pagado, dt_rem, admin_u.id)
                        avisos_all.append(Aviso(
                            id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.remuestreo,
                            titulo="Se requiere una nueva muestra de sangre (extracción sin costo)",
                            mensaje="La muestra enviada no pudo procesarse. Tu estudio volvió a Pagado.",
                            estudio_id=est_id, leido=True, leido_at=dt_rem + timedelta(hours=1), created_at=dt_rem,
                        ))
                        avisos_all.append(Aviso(
                            id=uuid.uuid4(), usuario_id=medico_u.id, tipo=TipoAviso.remuestreo,
                            titulo=f"Remuestreo requerido — {apellido_pac}, {nombre_pac}",
                            mensaje="La muestra enviada a Corea no pudo procesarse.",
                            estudio_id=est_id, leido=True, leido_at=dt_rem + timedelta(hours=2), created_at=dt_rem,
                        ))
                        stats_resumen["remuestreos"] += 1

                    # Turno reservado futuro
                    f_fut = hoy + timedelta(days=rng.randint(1, 14))
                    slot_fut = asignador.reservar_slot(centro_extr.id, f_fut, min_fecha=hoy + timedelta(days=1))
                    t_fut_id = uuid.uuid4()
                    turnos_all.append(Turno(
                        id=t_fut_id, estudio_id=est_id, centro_id=centro_extr.id,
                        fecha_hora=slot_fut, estado=EstadoTurno.reservado,
                        created_at=ahora_ar.astimezone(timezone.utc) - timedelta(hours=4),
                        updated_at=ahora_ar.astimezone(timezone.utc) - timedelta(hours=4),
                    ))
                    _transicionar(EstadoEstudio.turno_sacado, ahora_ar.astimezone(timezone.utc) - timedelta(hours=4), pac_uid)
                    avisos_all.append(Aviso(
                        id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.recordatorio_turno,
                        titulo="Recordatorio de turno",
                        mensaje=f"Tenés un turno de extracción en {centro_extr.nombre}.",
                        estudio_id=est_id, turno_id=t_fut_id, leido=False,
                        created_at=ahora_ar.astimezone(timezone.utc) - timedelta(hours=2),
                    ))

                elif estado_final == EstadoEstudio.pagado and idx in remuestreo_set:
                    # Viajó a Corea recientemente, se pidió remuestreo y está en Pagado esperando nuevo turno
                    slot_1 = asignador.reservar_slot(centro_extr.id, min(cursor_fecha + timedelta(days=2), hoy - timedelta(days=12)), max_fecha=hoy - timedelta(days=12))
                    turnos_all.append(Turno(
                        id=uuid.uuid4(), estudio_id=est_id, centro_id=centro_extr.id,
                        fecha_hora=slot_1, estado=EstadoTurno.asistido,
                        created_at=slot_1 - timedelta(days=1), updated_at=slot_1 + timedelta(minutes=20),
                    ))
                    stats_resumen["extracciones"] += 1
                    cons_id = uuid.uuid4()
                    archivos_all.append(Archivo(
                        id=cons_id, nombre="consentimiento-firmado.pdf", tipo="application/pdf",
                        tamano=len(pdf_consentimiento_base), contenido=pdf_consentimiento_base,
                        created_at=slot_1 - timedelta(hours=2),
                    ))
                    consentimientos_all.append(ConsentimientoFirmado(
                        id=uuid.uuid4(), estudio_id=est_id, archivo_url=f"db/{cons_id}",
                        subido_por_id=pac_uid, subido_at=slot_1 - timedelta(hours=2),
                    ))
                    estudio_obj.volumen_ml = Decimal(str(round(rng.uniform(4.5, 8.0), 1)))
                    _transicionar(EstadoEstudio.turno_sacado, slot_1 - timedelta(days=1), pac_uid)
                    _transicionar(EstadoEstudio.listo_para_retirar, slot_1 + timedelta(minutes=20), admin_u.id)
                    f_rec_1 = _dia_habil_cercano(slot_1.astimezone(ZONA_ARGENTINA).date() + timedelta(days=1), feriados, 1, hoy - timedelta(days=8))
                    extracciones_historicas.append((f_rec_1, centro_extr, estudio_obj))
                    _transicionar(EstadoEstudio.en_camino_laboratorio_central, _dt_ar(f_rec_1, 11, 0), transp_por_provincia[prov_id_extr])
                    _transicionar(EstadoEstudio.esperando_armado_lote, _dt_ar(f_rec_1, 16, 0), transp_por_provincia[prov_id_extr])
                    _transicionar(EstadoEstudio.en_viaje_a_corea, _dt_ar(f_rec_1 + timedelta(days=2), 14, 0), None)
                    estudios_para_lote_historico.append((estudio_obj, f_rec_1 + timedelta(days=2)))
                    dt_rem = _dt_ar(hoy - timedelta(days=1), 11, 30)
                    _transicionar(EstadoEstudio.pagado, dt_rem, admin_u.id)
                    avisos_all.append(Aviso(
                        id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.remuestreo,
                        titulo="Se requiere una nueva muestra de sangre (extracción sin costo)",
                        mensaje="La muestra enviada no pudo procesarse. Podés sacar un nuevo turno sin cargo.",
                        estudio_id=est_id, leido=False, created_at=dt_rem,
                    ))
                    avisos_all.append(Aviso(
                        id=uuid.uuid4(), usuario_id=medico_u.id, tipo=TipoAviso.remuestreo,
                        titulo=f"Remuestreo requerido — {apellido_pac}, {nombre_pac}",
                        mensaje="La muestra enviada a Corea no pudo procesarse.",
                        estudio_id=est_id, leido=False, created_at=dt_rem,
                    ))
                    stats_resumen["remuestreos"] += 1

                elif estado_final != EstadoEstudio.pagado:
                    # Al menos 1 extracción asistida (y consentimiento firmado)
                    f_extr_max = hoy if estado_final in (EstadoEstudio.listo_para_retirar, EstadoEstudio.en_camino_laboratorio_central) else min(cursor_fecha + timedelta(days=6), hoy - timedelta(days=1))
                    f_extr_obj = min(cursor_fecha + timedelta(days=2), f_extr_max)
                    slot_asist = asignador.reservar_slot(centro_extr.id, f_extr_obj, max_fecha=f_extr_max)
                    turnos_all.append(Turno(
                        id=uuid.uuid4(), estudio_id=est_id, centro_id=centro_extr.id,
                        fecha_hora=slot_asist, estado=EstadoTurno.asistido,
                        created_at=slot_asist - timedelta(days=1), updated_at=slot_asist + timedelta(minutes=25),
                    ))
                    stats_resumen["extracciones"] += 1
                    cons_id = uuid.uuid4()
                    archivos_all.append(Archivo(
                        id=cons_id, nombre="consentimiento-firmado.pdf", tipo="application/pdf",
                        tamano=len(pdf_consentimiento_base), contenido=pdf_consentimiento_base,
                        created_at=slot_asist - timedelta(hours=3),
                    ))
                    consentimientos_all.append(ConsentimientoFirmado(
                        id=uuid.uuid4(), estudio_id=est_id, archivo_url=f"db/{cons_id}",
                        subido_por_id=pac_uid, subido_at=slot_asist - timedelta(hours=3),
                    ))
                    estudio_obj.volumen_ml = Decimal(str(round(rng.uniform(4.5, 8.0), 1)))
                    _transicionar(EstadoEstudio.turno_sacado, slot_asist - timedelta(days=1), pac_uid)
                    _transicionar(EstadoEstudio.listo_para_retirar, slot_asist + timedelta(minutes=25), admin_u.id)

                    f_asist_d = slot_asist.astimezone(ZONA_ARGENTINA).date()

                    if estado_final == EstadoEstudio.en_camino_laboratorio_central:
                        f_hoy_habil = _dia_habil_cercano(hoy, feriados, -1)
                        _transicionar(EstadoEstudio.en_camino_laboratorio_central, _dt_ar(f_hoy_habil, 9, 30), transp_por_provincia[prov_id_extr])
                        extracciones_en_camino_hoy.append((centro_extr, estudio_obj))

                    elif estado_final != EstadoEstudio.listo_para_retirar:
                        # Transportista recogió y entregó en Laboratorio Central
                        f_rec = _dia_habil_cercano(f_asist_d + timedelta(days=1), feriados, 1, hoy)
                        extracciones_historicas.append((f_rec, centro_extr, estudio_obj))
                        _transicionar(EstadoEstudio.en_camino_laboratorio_central, _dt_ar(f_rec, 11, 0), transp_por_provincia[prov_id_extr])
                        _transicionar(EstadoEstudio.esperando_armado_lote, _dt_ar(f_rec, 16, 30), transp_por_provincia[prov_id_extr])
                        cursor_fecha = f_rec

                        if estado_final == EstadoEstudio.esperando_armado_lote:
                            estudios_esperando_lote_actual.append(estudio_obj)
                        else:
                            # Lote y viaje a Corea
                            f_viaje = min(cursor_fecha + timedelta(days=2), hoy)
                            _transicionar(EstadoEstudio.en_viaje_a_corea, _dt_ar(f_viaje, 14, 0), None)
                            estudios_para_lote_historico.append((estudio_obj, f_viaje))
                            cursor_fecha = f_viaje

                            # Si tuvo remuestreo (o doble remuestreo) antes de finalizar
                            if idx in remuestreo_set:
                                repeticiones = 2 if idx == doble_remuestreo_idx else 1
                                ult_f_rec = f_rec
                                for _rep in range(repeticiones):
                                    f_rem_d = min(cursor_fecha + timedelta(days=3), hoy - timedelta(days=3))
                                    dt_rem = _dt_ar(f_rem_d, 10, 0)
                                    _transicionar(EstadoEstudio.pagado, dt_rem, admin_u.id)
                                    avisos_all.append(Aviso(
                                        id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.remuestreo,
                                        titulo="Se requiere una nueva muestra de sangre (extracción sin costo)",
                                        mensaje="La muestra enviada no pudo procesarse. Sacá un nuevo turno sin costo.",
                                        estudio_id=est_id, leido=True, leido_at=dt_rem + timedelta(hours=2), created_at=dt_rem,
                                    ))
                                    avisos_all.append(Aviso(
                                        id=uuid.uuid4(), usuario_id=medico_u.id, tipo=TipoAviso.remuestreo,
                                        titulo=f"Remuestreo requerido — {apellido_pac}, {nombre_pac}",
                                        mensaje="La muestra enviada a Corea no pudo procesarse.",
                                        estudio_id=est_id, leido=True, leido_at=dt_rem + timedelta(hours=3), created_at=dt_rem,
                                    ))
                                    stats_resumen["remuestreos"] += 1

                                    f_2 = min(f_rem_d + timedelta(days=2), hoy - timedelta(days=1))
                                    slot_2 = asignador.reservar_slot(centro_extr.id, f_2, min_fecha=f_rem_d + timedelta(days=1), max_fecha=hoy - timedelta(days=1))
                                    turnos_all.append(Turno(
                                        id=uuid.uuid4(), estudio_id=est_id, centro_id=centro_extr.id,
                                        fecha_hora=slot_2, estado=EstadoTurno.asistido,
                                        created_at=slot_2 - timedelta(days=1), updated_at=slot_2 + timedelta(minutes=20),
                                    ))
                                    stats_resumen["extracciones"] += 1
                                    _transicionar(EstadoEstudio.turno_sacado, slot_2 - timedelta(days=1), pac_uid)
                                    _transicionar(EstadoEstudio.listo_para_retirar, slot_2 + timedelta(minutes=20), admin_u.id)
                                    f_rec_2 = _dia_habil_cercano(max(ult_f_rec + timedelta(days=1), slot_2.astimezone(ZONA_ARGENTINA).date() + timedelta(days=1)), feriados, 1, hoy)
                                    if f_rec_2 <= ult_f_rec:
                                        f_rec_2 = proximo_dia_habil(ult_f_rec, feriados)
                                    ult_f_rec = f_rec_2
                                    extracciones_historicas.append((f_rec_2, centro_extr, estudio_obj))
                                    _transicionar(EstadoEstudio.en_camino_laboratorio_central, _dt_ar(f_rec_2, 11, 0), transp_por_provincia[prov_id_extr])
                                    _transicionar(EstadoEstudio.esperando_armado_lote, _dt_ar(f_rec_2, 16, 0), transp_por_provincia[prov_id_extr])
                                    f_viaje_2 = min(f_rec_2 + timedelta(days=2), hoy)
                                    _transicionar(EstadoEstudio.en_viaje_a_corea, _dt_ar(f_viaje_2, 14, 0), None)
                                    estudios_para_lote_historico.append((estudio_obj, f_viaje_2))
                                    cursor_fecha = f_viaje_2

                            if estado_final == EstadoEstudio.en_viaje_a_corea:
                                estudios_en_viaje_actual.append(estudio_obj)
                            else:
                                # Llegaron los datos crudos desde Corea
                                if idx == idx_pompe_bandeja:
                                    dt_crudos = ahora_ar.astimezone(timezone.utc) - timedelta(hours=10)
                                    f_crudos = dt_crudos.astimezone(ZONA_ARGENTINA).date()
                                else:
                                    f_crudos = min(cursor_fecha + timedelta(days=6), hoy)
                                    dt_crudos = _dt_ar(f_crudos, rng.randint(9, 17), rng.randint(0, 45))
                                crudos_id = uuid.uuid4()
                                archivos_all.append(Archivo(
                                    id=crudos_id, nombre=f"datos-crudos-{est_id}.txt", tipo="text/plain",
                                    tamano=len(DATOS_CRUDOS_EJEMPLO), contenido=DATOS_CRUDOS_EJEMPLO, created_at=dt_crudos,
                                ))
                                estudio_obj.datos_crudos_url = f"db/{crudos_id}"
                                _transicionar(EstadoEstudio.en_analisis_bioinformatica, dt_crudos, admin_u.id)
                                cursor_fecha = f_crudos

            # --- Bioinformática y Re-análisis ---
            an1_resultado = None
            an1_bio_id = None
            an1_tomado_dt = None
            an1_fin_dt = None
            an1_inf_url = None

            if estado_final in (EstadoEstudio.en_analisis_de_un_bioinformatico, EstadoEstudio.finalizado) or idx in reanalisis_set:
                if idx in reanalisis_set:
                    # El análisis 1 se finalizó antes de pedir re-análisis
                    an1_bio_id = bio_u.id
                    an1_tomado_dt = historial_all[-1].created_at + timedelta(hours=3)
                    _transicionar(EstadoEstudio.en_analisis_de_un_bioinformatico, an1_tomado_dt, bio_u.id)
                    an1_resultado = ResultadoAnalisis.negativo
                    an1_fin_dt = an1_tomado_dt + timedelta(days=1)
                    vars_1 = _generar_variantes_analisis(rng, an1_id, genes_1, genes_cache, positivo=False)
                    an_var_all.extend(vars_1)

                    por_gen_1: dict[str, list[informe_pdf.VarianteInforme]] = defaultdict(list)
                    for v in vars_1:
                        simb_v = next(s for s, g in genes_cache.items() if g.id == v.gen_id)
                        por_gen_1[simb_v].append(informe_pdf.VarianteInforme(v.variante_codigo, v.clasificacion))
                    pdf_bytes = informe_pdf.generar_informe(informe_pdf.DatosInforme(
                        estudio_id=str(est_id), numero_analisis=1,
                        paciente=f"{apellido_pac}, {nombre_pac}", dni=dni_str,
                        medico=f"{medico_u.apellido}, {medico_u.nombre}",
                        matricula=matriculas_por_medico[medico_u.id],
                        fecha=an1_fin_dt, resultado=an1_resultado,
                        patologias=[p.nombre for p in pat_sospechadas],
                        genes=[informe_pdf.GenInforme(s, o, por_gen_1.get(s, [])) for s, o in genes_1.items()],
                    ))
                    inf_id = uuid.uuid4()
                    archivos_all.append(Archivo(
                        id=inf_id, nombre=f"informe-{str(est_id)[:8].upper()}-n1.pdf", tipo="application/pdf",
                        tamano=len(pdf_bytes), contenido=pdf_bytes, created_at=an1_fin_dt,
                    ))
                    an1_inf_url = f"db/{inf_id}"
                    _transicionar(EstadoEstudio.finalizado, an1_fin_dt, bio_u.id)

                    # Re-análisis N° 2: nueva patología no analizada + nuevos hallazgos secundarios individuales
                    pat_ya = {p.id for p in pat_sospechadas}
                    pat_disponibles = [p for p in patologias.values() if p.id not in pat_ya]
                    pat_re = [rng.choice(pat_disponibles)] if pat_disponibles else []
                    excluir_1 = list(genes_1.keys())
                    genes_2, hs_2, _ = _seleccionar_genes_analisis(
                        rng, pat_re or pat_sospechadas, hallazgos_prob=0.80, manuales_prob=0.75, excluir=excluir_1,
                    )
                    if not genes_2:
                        # Fallback a gen manual no analizado aún
                        extra_g = next(g for g in GENES_MANUALES_CATALOGO if g not in excluir_1)
                        genes_2 = {extra_g: OrigenGen.manual}

                    dt_rean = min(an1_fin_dt + timedelta(days=5), ahora_ar.astimezone(timezone.utc) - timedelta(hours=6))
                    urgente_re = bool(pat_re and pat_re[0].nombre == "Pompe" and es_menor_de_4_meses(fecha_nac, dt_rean.date()))
                    estudio_obj.es_pompe_urgente = urgente_re
                    _transicionar(EstadoEstudio.en_analisis_bioinformatica, dt_rean, medico_u.id)

                    an2_id = uuid.uuid4()
                    for p_obj in pat_re:
                        an_pat_rows.append({"analisis_id": an2_id, "patologia_id": p_obj.id})
                    for simb, orig in genes_2.items():
                        an_gen_rows.append({"analisis_id": an2_id, "gen_id": genes_cache[simb].id, "origen": orig})

                    an2_bio_id = None
                    an2_tomado = None
                    an2_res = None
                    an2_inf_url = None
                    an2_fin = None

                    if estado_final in (EstadoEstudio.en_analisis_de_un_bioinformatico, EstadoEstudio.finalizado):
                        an2_bio_id = bio_u.id
                        an2_tomado = dt_rean + timedelta(hours=3)
                        _transicionar(EstadoEstudio.en_analisis_de_un_bioinformatico, an2_tomado, bio_u.id)

                    if estado_final == EstadoEstudio.finalizado:
                        an2_res = ResultadoAnalisis.positivo if rng.random() < 0.55 else ResultadoAnalisis.negativo
                        an2_fin = min(an2_tomado + timedelta(days=1), ahora_ar.astimezone(timezone.utc) - timedelta(hours=1))
                        vars_2 = _generar_variantes_analisis(rng, an2_id, genes_2, genes_cache, positivo=(an2_res == ResultadoAnalisis.positivo))
                        an_var_all.extend(vars_2)
                        por_gen_2: dict[str, list[informe_pdf.VarianteInforme]] = defaultdict(list)
                        for v in vars_2:
                            simb_v = next(s for s, g in genes_cache.items() if g.id == v.gen_id)
                            por_gen_2[simb_v].append(informe_pdf.VarianteInforme(v.variante_codigo, v.clasificacion))
                        pdf2_bytes = informe_pdf.generar_informe(informe_pdf.DatosInforme(
                            estudio_id=str(est_id), numero_analisis=2,
                            paciente=f"{apellido_pac}, {nombre_pac}", dni=dni_str,
                            medico=f"{medico_u.apellido}, {medico_u.nombre}",
                            matricula=matriculas_por_medico[medico_u.id],
                            fecha=an2_fin, resultado=an2_res,
                            patologias=[p.nombre for p in pat_re] or [p.nombre for p in pat_sospechadas],
                            genes=[informe_pdf.GenInforme(s, o, por_gen_2.get(s, [])) for s, o in genes_2.items()],
                        ))
                        inf2_id = uuid.uuid4()
                        archivos_all.append(Archivo(
                            id=inf2_id, nombre=f"informe-{str(est_id)[:8].upper()}-n2.pdf", tipo="application/pdf",
                            tamano=len(pdf2_bytes), contenido=pdf2_bytes, created_at=an2_fin,
                        ))
                        an2_inf_url = f"db/{inf2_id}"
                        _transicionar(EstadoEstudio.finalizado, an2_fin, bio_u.id)

                    analisis_all.append(Analisis(
                        id=an2_id, estudio_id=est_id, numero=2,
                        incluye_hallazgos_secundarios=bool(hs_2), solicitado_at=dt_rean,
                        bioinformatico_id=an2_bio_id, tomado_at=an2_tomado,
                        resultado=an2_res, informe_url=an2_inf_url,
                        informe_generado_at=an2_fin, finalizado_at=an2_fin,
                    ))
                    stats_resumen["reanalisis"] += 1

                else:
                    # Flujo normal sin re-análisis (en_analisis_de_un_bioinformatico o finalizado)
                    an1_bio_id = bio_u.id
                    an1_tomado_dt = min(historial_all[-1].created_at + timedelta(hours=3), ahora_ar.astimezone(timezone.utc) - timedelta(hours=2))
                    _transicionar(EstadoEstudio.en_analisis_de_un_bioinformatico, an1_tomado_dt, bio_u.id)

                    if estado_final == EstadoEstudio.finalizado:
                        an1_resultado = ResultadoAnalisis.positivo if rng.random() < 0.58 else ResultadoAnalisis.negativo
                        an1_fin_dt = min(an1_tomado_dt + timedelta(days=1), ahora_ar.astimezone(timezone.utc) - timedelta(minutes=30))
                        vars_1 = _generar_variantes_analisis(rng, an1_id, genes_1, genes_cache, positivo=(an1_resultado == ResultadoAnalisis.positivo))
                        an_var_all.extend(vars_1)

                        por_gen_1 = defaultdict(list)
                        for v in vars_1:
                            simb_v = next(s for s, g in genes_cache.items() if g.id == v.gen_id)
                            por_gen_1[simb_v].append(informe_pdf.VarianteInforme(v.variante_codigo, v.clasificacion))
                        pdf_bytes = informe_pdf.generar_informe(informe_pdf.DatosInforme(
                            estudio_id=str(est_id), numero_analisis=1,
                            paciente=f"{apellido_pac}, {nombre_pac}", dni=dni_str,
                            medico=f"{medico_u.apellido}, {medico_u.nombre}",
                            matricula=matriculas_por_medico[medico_u.id],
                            fecha=an1_fin_dt, resultado=an1_resultado,
                            patologias=[p.nombre for p in pat_sospechadas],
                            genes=[informe_pdf.GenInforme(s, o, por_gen_1.get(s, [])) for s, o in genes_1.items()],
                        ))
                        inf_id = uuid.uuid4()
                        archivos_all.append(Archivo(
                            id=inf_id, nombre=f"informe-{str(est_id)[:8].upper()}-n1.pdf", tipo="application/pdf",
                            tamano=len(pdf_bytes), contenido=pdf_bytes, created_at=an1_fin_dt,
                        ))
                        an1_inf_url = f"db/{inf_id}"
                        _transicionar(EstadoEstudio.finalizado, an1_fin_dt, bio_u.id)
                        avisos_all.append(Aviso(
                            id=uuid.uuid4(), usuario_id=pac_uid, tipo=TipoAviso.resultado_disponible,
                            titulo="Resultado de estudio disponible",
                            mensaje="Ya está disponible el informe de tu estudio.",
                            estudio_id=est_id, leido=True, leido_at=an1_fin_dt + timedelta(hours=4), created_at=an1_fin_dt,
                        ))
                        avisos_all.append(Aviso(
                            id=uuid.uuid4(), usuario_id=medico_u.id, tipo=TipoAviso.resultado_disponible,
                            titulo="Resultado de estudio disponible",
                            mensaje=f"Ya está disponible el informe del estudio de {apellido_pac}, {nombre_pac}.",
                            estudio_id=est_id, leido=True, leido_at=an1_fin_dt + timedelta(hours=2), created_at=an1_fin_dt,
                        ))

            analisis_all.append(Analisis(
                id=an1_id, estudio_id=est_id, numero=1,
                incluye_hallazgos_secundarios=bool(hs_1),
                solicitado_at=alta_dt,
                bioinformatico_id=an1_bio_id,
                tomado_at=an1_tomado_dt,
                resultado=an1_resultado,
                informe_url=an1_inf_url,
                informe_generado_at=an1_fin_dt,
                finalizado_at=an1_fin_dt,
            ))

            estudio_obj.updated_at = historial_all[-1].created_at
            estudios_all.append(estudio_obj)

        # --- Asignar cupones no usados restantes a pacientes sin cupón (manteniendo 1 cupón max por paciente) ---
        pacientes_con_cupon = {c.paciente_id for c in cupones_pool if c.paciente_id is not None}
        for cup in cupones_pool[cupon_idx_cursor:]:
            if cup.medico_id is not None and len(pacientes_con_cupon) < len(pacientes_all):
                if rng.random() < 0.45:
                    cand = next((p for p in pacientes_all if p.usuario_id not in pacientes_con_cupon), None)
                    if cand is not None:
                        cup.paciente_id = cand.usuario_id
                        cup.asignado_paciente_at = cup.asignado_medico_at + timedelta(days=1)
                        pacientes_con_cupon.add(cand.usuario_id)
                        avisos_all.append(Aviso(
                            id=uuid.uuid4(), usuario_id=cand.usuario_id, tipo=TipoAviso.cupon_asignado,
                            titulo="Tenés un cupón de descuento",
                            mensaje=f"Tenés un cupón del {cup.descuento_porcentaje.normalize():f} % ({cup.codigo_externo}).",
                            leido=False, created_at=cup.asignado_paciente_at,
                        ))

        # --- Nivel 5/7: Lotes (máx 10 muestras por lote) ---
        lotes_all: list[Lote] = []

        def _crear_lote(muestras: list[Estudio], estado_lote: EstadoLote, fecha_lote: date, asignar_lote_id: bool) -> Lote:
            lote_id = uuid.uuid4()
            dt_lote = _dt_ar(fecha_lote, 14, 0)
            es_urg = any(e.es_pompe_urgente for e in muestras)

            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["estudio_id", "dni", "es_pompe_urgente"])
            pac_by_id = {p.usuario_id: p for p in pacientes_all}
            for e in muestras:
                p = pac_by_id.get(e.paciente_id)
                w.writerow([str(e.id), p.dni if p else "", "si" if e.es_pompe_urgente else "no"])
            csv_bytes = buf.getvalue().encode("utf-8")
            csv_id = uuid.uuid4()
            archivos_all.append(Archivo(id=csv_id, nombre=f"lote-{lote_id}.csv", tipo="text/csv", tamano=len(csv_bytes), contenido=csv_bytes, created_at=dt_lote))

            pdf_bytes = ministerio_mock.autorizar_lote(lote_id, csv_bytes, len(muestras))
            pdf_id = uuid.uuid4()
            archivos_all.append(Archivo(id=pdf_id, nombre=f"autorizacion-ministerio-{lote_id}.pdf", tipo="application/pdf", tamano=len(pdf_bytes), contenido=pdf_bytes, created_at=dt_lote))

            ret_dt = _dt_ar(_dia_habil_cercano(fecha_lote + timedelta(days=1), feriados, 1), 15, 0)
            lote = Lote(
                id=lote_id,
                estado=estado_lote,
                es_urgente=es_urg,
                csv_url=f"db/{csv_id}",
                autorizacion_pdf_url=f"db/{pdf_id}",
                token_retiro=uuid.uuid4(),
                sellado_at=dt_lote,
                retiro_programado_at=ret_dt,
                fedex_url_seguimiento=f"mock://fedex/retiros/{uuid.uuid4().hex}",
                created_at=dt_lote,
            )
            if asignar_lote_id:
                for e in muestras:
                    if e.estado in (
                        EstadoEstudio.esperando_armado_lote,
                        EstadoEstudio.en_viaje_a_corea,
                        EstadoEstudio.en_analisis_bioinformatica,
                        EstadoEstudio.en_analisis_de_un_bioinformatico,
                        EstadoEstudio.finalizado,
                    ):
                        e.lote_id = lote_id
            lotes_all.append(lote)
            return lote

        # Lote actual esperando retiro (9 muestras de esperando_armado_lote; 4 quedan sueltas con lote_id=None)
        if len(estudios_esperando_lote_actual) >= 9:
            _crear_lote(estudios_esperando_lote_actual[:9], EstadoLote.esperando_retiro, hoy, asignar_lote_id=True)

        # Lote actual en viaje a Corea (10 muestras)
        if estudios_en_viaje_actual:
            for i in range(0, len(estudios_en_viaje_actual), TAMANO_LOTE):
                chunk = estudios_en_viaje_actual[i:i + TAMANO_LOTE]
                _crear_lote(chunk, EstadoLote.en_viaje_a_corea, hoy - timedelta(days=2), asignar_lote_id=True)

        # Lotes históricos (para estudios ya en Corea/bioinfo/finalizado) - agrupar sin duplicar estudio.lote_id
        vistos_lote_est: set[uuid.UUID] = set()
        hist_unicos: list[tuple[Estudio, date]] = []
        for e, f_v in reversed(estudios_para_lote_historico):
            if e not in estudios_en_viaje_actual and e.id not in vistos_lote_est:
                vistos_lote_est.add(e.id)
                hist_unicos.append((e, f_v))
        hist_unicos.reverse()
        for i in range(0, len(hist_unicos), TAMANO_LOTE):
            chunk_pairs = hist_unicos[i:i + TAMANO_LOTE]
            muestras = [p[0] for p in chunk_pairs]
            f_max = max(p[1] for p in chunk_pairs)
            # Solo asignamos lote_id al último lote histórico en el que viajó el estudio
            _crear_lote(muestras, EstadoLote.en_viaje_a_corea, f_max, asignar_lote_id=True)

        # --- Nivel 7: Órdenes del Día, Paradas y ParadaEstudio ---
        ordenes_all: list[OrdenDelDia] = []
        paradas_all: list[OrdenParada] = []
        parada_est_all: list[ParadaEstudio] = []

        # Agrupar extracciones históricas por (fecha_rec, transportista_id) -> centro_id -> [estudios]
        agrupado_hist: dict[tuple[date, uuid.UUID], dict[uuid.UUID, list[Estudio]]] = defaultdict(lambda: defaultdict(list))
        for f_rec, centro, est in extracciones_historicas:
            tr_id = transp_por_provincia[centro.provincia_id]
            agrupado_hist[(f_rec, tr_id)][centro.id].append(est)

        for (f_rec, tr_id), centros_dict in sorted(agrupado_hist.items(), key=lambda x: x[0][0]):
            orden_id = uuid.uuid4()
            dt_orden = _dt_ar(f_rec, 7, 0)
            ordenes_all.append(OrdenDelDia(
                id=orden_id, fecha=f_rec, transportista_id=tr_id,
                llegada_central_at=_dt_ar(f_rec, 16, 30), created_at=dt_orden,
            ))
            for pos, (centro_id, ests) in enumerate(centros_dict.items(), start=1):
                parada_id = uuid.uuid4()
                paradas_all.append(OrdenParada(
                    id=parada_id, orden_id=orden_id, centro_id=centro_id,
                    posicion=pos, recogida_at=_dt_ar(f_rec, 10 + min(pos, 5), 0),
                ))
                for est in ests:
                    parada_est_all.append(ParadaEstudio(parada_id=parada_id, estudio_id=est.id))

        # Órdenes del día abiertas de HOY para los estudios en_camino_laboratorio_central
        if extracciones_en_camino_hoy:
            f_hoy_habil = _dia_habil_cercano(hoy, feriados, -1)
            # Evitar colisión si una histórica cayó justo en f_hoy_habil para el mismo transportista
            f_abierta = proximo_dia_habil(f_hoy_habil, feriados) if any(
                o.fecha == f_hoy_habil and o.transportista_id == transp_por_provincia[c.provincia_id]
                for o in ordenes_all for c, _ in extracciones_en_camino_hoy
            ) else f_hoy_habil
            agrupado_abierto: dict[uuid.UUID, dict[uuid.UUID, list[Estudio]]] = defaultdict(lambda: defaultdict(list))
            for centro, est in extracciones_en_camino_hoy:
                tr_id = transp_por_provincia[centro.provincia_id]
                agrupado_abierto[tr_id][centro.id].append(est)

            for tr_id, centros_dict in agrupado_abierto.items():
                orden_id = uuid.uuid4()
                dt_orden = _dt_ar(f_abierta, 7, 0)
                ordenes_all.append(OrdenDelDia(
                    id=orden_id, fecha=f_abierta, transportista_id=tr_id,
                    llegada_central_at=None, created_at=dt_orden,
                ))
                for pos, (centro_id, ests) in enumerate(centros_dict.items(), start=1):
                    parada_id = uuid.uuid4()
                    paradas_all.append(OrdenParada(
                        id=parada_id, orden_id=orden_id, centro_id=centro_id,
                        posicion=pos, recogida_at=_dt_ar(f_abierta, 9, 30),
                    ))
                    for est in ests:
                        parada_est_all.append(ParadaEstudio(parada_id=parada_id, estudio_id=est.id))
                avisos_all.append(Aviso(
                    id=uuid.uuid4(), usuario_id=tr_id, tipo=TipoAviso.orden_del_dia_asignada,
                    titulo=f"Nueva orden del día asignada ({f_abierta.strftime('%d/%m/%Y')})",
                    mensaje=f"Se generó tu recorrido con {len(centros_dict)} parada(s) para retirar.",
                    leido=False, created_at=dt_orden,
                ))

        # --- Nivel 8: JobRuns recientes ---
        jobs_all = [
            JobRun(
                id=uuid.uuid4(), job="procesar_inasistencias", disparado_por="scheduler",
                fecha_simulada=hoy, iniciado_at=_dt_ar(hoy, 0, 30), terminado_at=_dt_ar(hoy, 0, 31),
                ok=True, resumen={"fecha_corte": hoy.isoformat(), "procesados": 2, "pagos_perdidos": 0},
            ),
            JobRun(
                id=uuid.uuid4(), job="orden_del_dia", disparado_por="scheduler",
                fecha_simulada=hoy, iniciado_at=_dt_ar(hoy, 7, 0), terminado_at=_dt_ar(hoy, 7, 1),
                ok=True, resumen={"fecha": hoy.isoformat(), "ordenes": len(extracciones_en_camino_hoy)},
            ),
            JobRun(
                id=uuid.uuid4(), job="recordatorios_turno", disparado_por="scheduler",
                fecha_simulada=hoy, iniciado_at=_dt_ar(hoy, 8, 0), terminado_at=_dt_ar(hoy, 8, 1),
                ok=True, resumen={"enviados": len(indices_turno)},
            ),
            JobRun(
                id=uuid.uuid4(), job="sincronizar_obras_sociales", disparado_por="scheduler",
                fecha_simulada=hoy, iniciado_at=_dt_ar(hoy, 12, 0), terminado_at=_dt_ar(hoy, 12, 1),
                ok=True, resumen={"consultadas": 7, "respondidas": 2, "errores": 0},
            ),
            JobRun(
                id=uuid.uuid4(), job="sincronizar_fedex", disparado_por="scheduler",
                fecha_simulada=hoy, iniciado_at=_dt_ar(hoy, 14, 0), terminado_at=_dt_ar(hoy, 14, 1),
                ok=True, resumen={"retirados": 1},
            ),
        ]

        # --- Persistir todo en orden topológico estricto por niveles de FK ---
        # Nivel 1-2: Archivos y Usuarios raíz
        session.add_all(archivos_all)
        session.add_all(usuarios_all)
        session.flush()

        # Nivel 4a: Dispositivos y Perfiles de Paciente
        session.add_all(dispositivos_all)
        session.add_all(pacientes_all)
        session.flush()

        # Nivel 4b: Asociativas clínicas, médicos autorizados y familiares
        if pac_pat_rows:
            session.execute(insert(paciente_patologia).values(pac_pat_rows).on_conflict_do_nothing())
        if pac_sint_rows:
            session.execute(insert(paciente_sintoma).values(pac_sint_rows).on_conflict_do_nothing())
        session.add_all(pac_med_aut_all)
        session.add_all(familiares_all)
        session.flush()
        if fam_sint_rows:
            session.execute(insert(familiar_sintoma).values(fam_sint_rows).on_conflict_do_nothing())

        # Nivel 5a: Lotes -> Estudios
        session.add_all(lotes_all)
        session.flush()
        session.add_all(estudios_all)
        session.flush()

        # Nivel 5b: Historial y Análisis -> AnalisisPatologia / AnalisisGen -> AnalisisVariante
        session.add_all(historial_all)
        session.add_all(analisis_all)
        session.flush()
        if an_pat_rows:
            session.execute(insert(AnalisisPatologia.__table__).values(an_pat_rows).on_conflict_do_nothing())
        if an_gen_rows:
            session.execute(insert(AnalisisGen.__table__).values(an_gen_rows).on_conflict_do_nothing())
        session.add_all(an_var_all)
        session.flush()

        # Nivel 6: Presupuestos, Coberturas, Documentación Judicial, Cupones -> PlanPago -> Cuota -> MovimientoFinanciero
        session.add_all(presupuestos_all)
        session.add_all(coberturas_all)
        session.add_all(doc_jud_all)
        session.add_all(cupones_pool)
        session.flush()
        session.add_all(planes_all)
        session.flush()
        session.add_all(cuotas_all)
        session.flush()
        session.add_all(movs_all)
        session.flush()

        # Nivel 7: Turnos, Consentimientos, OrdenDelDia -> OrdenParada -> ParadaEstudio
        session.add_all(turnos_all)
        session.add_all(consentimientos_all)
        session.add_all(ordenes_all)
        session.flush()
        session.add_all(paradas_all)
        session.flush()
        session.add_all(parada_est_all)
        session.flush()

        # Nivel 8: Avisos y JobRun (dependen de usuario, estudio y turno)
        session.add_all(avisos_all)
        session.add_all(jobs_all)
        session.flush()

        session.commit()

        print(
            "seed_powerbi completado:\n"
            f"  - Médicos totales: {len(medicos)} | Pacientes creados: {len(pacientes_all)} | Familiares: {len(familiares_all)}\n"
            f"  - Estudios: {len(estudios_all)} (re-análisis: {stats_resumen['reanalisis']}, remuestreos: {stats_resumen['remuestreos']})\n"
            f"  - Turnos totales: {len(turnos_all)} (extracciones asistidas: {stats_resumen['extracciones']}, inasistencias: {stats_resumen['inasistencias']})\n"
            f"  - Movimientos financieros: {len(movs_all)} | Lotes: {len(lotes_all)} | Órdenes del día: {len(ordenes_all)}\n"
            f"  - Contraseña usuarios demo/PBI: {CONTRASENA_DEMO}"
        )


if __name__ == "__main__":
    from src.web import create_app

    with create_app().app_context():
        run()
