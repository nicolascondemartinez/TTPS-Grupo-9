"""ETL desacoplado (OLTP public -> Data Warehouse analytics en Modelo Estrella puro).

Ejecución desde backend/:
    poetry run python ..\\etl\\run_etl.py
"""
from __future__ import annotations

import os
import uuid
from datetime import date, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / "backend" / ".env")

SCHEMA_DESTINO = "analytics"
ZONA_AR = timezone(timedelta(hours=-3))

GENES_PANEL_PATOLOGIA = {"GLA", "GAA", "IDUA", "GBA1", "SMPD1"}
GENES_HALLAZGOS_ACMG = {
    "BRCA1", "BRCA2", "MLH1", "MSH2", "TP53",
    "LDLR", "MYBPC3", "KCNQ1", "RYR1", "TTR",
}

REGIONES_AR = {
    "Ciudad Autónoma de Buenos Aires": "AMBA",
    "Buenos Aires": "Centro y Pampeana",
    "Córdoba": "Centro y Pampeana",
    "Santa Fe": "Centro y Pampeana",
    "Entre Ríos": "Centro y Pampeana",
    "La Pampa": "Centro y Pampeana",
    "Mendoza": "Cuyo",
    "San Juan": "Cuyo",
    "San Luis": "Cuyo",
    "La Rioja": "Cuyo",
    "Tucumán": "NOA",
    "Salta": "NOA",
    "Jujuy": "NOA",
    "Catamarca": "NOA",
    "Santiago del Estero": "NOA",
    "Misiones": "NEA",
    "Chaco": "NEA",
    "Corrientes": "NEA",
    "Formosa": "NEA",
    "Neuquén": "Patagonia",
    "Río Negro": "Patagonia",
    "Chubut": "Patagonia",
    "Santa Cruz": "Patagonia",
    "Tierra del Fuego": "Patagonia",
}

GRUPO_CLINICO_PATOLOGIA = {
    "Fabry": "Esfingolipidosis",
    "Gaucher": "Esfingolipidosis",
    "ASMD": "Esfingolipidosis",
    "Pompe": "Glucogenosis",
    "Mucopolisacaridosis 1": "Mucopolisacaridosis",
}

ORDEN_RANGO_ETARIO = {
    "No aplica": 0,
    "0 (< 1 año)": 1,
    "1 - 12 años": 2,
    "13 - 25 años": 3,
    "26 - 45 años": 4,
    "46 - 65 años": 5,
    "66+ años": 6,
}

MESES_ES = {
    1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril",
    5: "Mayo", 6: "Junio", 7: "Julio", 8: "Agosto",
    9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre",
}

DIAS_SEMANA_ES = {
    1: "Lunes", 2: "Martes", 3: "Miércoles", 4: "Jueves",
    5: "Viernes", 6: "Sábado", 7: "Domingo",
}


def a_fecha_ar(serie_utc: pd.Series) -> pd.Series:
    """Convierte TIMESTAMPTZ a fecha local Argentina (UTC-3 fijo, sin depender de tzdata en Windows)."""
    if serie_utc.empty:
        return pd.Series(dtype="object")
    return pd.to_datetime(serie_utc, utc=True).dt.tz_convert(ZONA_AR).dt.date


def clasificar_rango_etario(edad: int) -> str:
    if edad < 1:
        return "0 (< 1 año)"
    if edad <= 12:
        return "1 - 12 años"
    if edad <= 25:
        return "13 - 25 años"
    if edad <= 45:
        return "26 - 45 años"
    if edad <= 65:
        return "46 - 65 años"
    return "66+ años"


def clasificar_gen(simbolo: str) -> str:
    s = simbolo.strip().upper()
    if s in GENES_PANEL_PATOLOGIA:
        return "Panel patología"
    if s in GENES_HALLAZGOS_ACMG:
        return "Hallazgo secundario ACMG"
    return "Gen diferencial"


def _normalizar_tipos_df(df: pd.DataFrame) -> pd.DataFrame:
    """Convierte UUIDs a str y Decimals a float preservando enteros y fechas."""
    df = df.copy()
    for col in df.columns:
        if df[col].dtype == "object":
            no_nulos = df[col].dropna()
            muestra = no_nulos.iloc[0] if not no_nulos.empty else None
            if isinstance(muestra, uuid.UUID):
                df[col] = df[col].map(lambda v: str(v) if v is not None else None)
            elif isinstance(muestra, Decimal):
                df[col] = df[col].map(lambda v: float(v) if v is not None else None)
    return df


def _fecha_key(d: date) -> int:
    return d.year * 10000 + d.month * 100 + d.day


def extraer_fuentes(engine) -> dict[str, pd.DataFrame]:
    """Extrae las tablas necesarias del esquema OLTP `public` en una sola conexión."""
    consultas = {
        "pacientes": """
            SELECT p.usuario_id AS paciente_id, p.fecha_nacimiento,
                   p.medico_alta_id, p.tipo_sospecha::text AS tipo_sospecha, p.created_at
            FROM public.paciente p
            ORDER BY p.created_at, p.usuario_id
        """,
        "medicos": """
            SELECT m.usuario_id AS medico_id, u.apellido || ', ' || u.nombre AS nombre_completo,
                   m.matricula,
                   COALESCE(STRING_AGG(e.nombre, ', ' ORDER BY e.nombre), 'Sin especialidad') AS especialidades
            FROM public.medico m
            JOIN public.usuario u ON u.id = m.usuario_id
            LEFT JOIN public.usuario_especialidad ue ON ue.usuario_id = m.usuario_id
            LEFT JOIN public.especialidad e ON e.id = ue.especialidad_id
            GROUP BY m.usuario_id, u.apellido, u.nombre, m.matricula
            ORDER BY u.apellido, u.nombre, m.usuario_id
        """,
        "patologias": """
            SELECT id AS patologia_id, nombre AS patologia
            FROM public.patologia
            ORDER BY nombre
        """,
        "genes": """
            SELECT id AS gen_id, simbolo
            FROM public.gen
            ORDER BY simbolo
        """,
        "centros": """
            SELECT c.id AS centro_id, c.nombre AS centro_nombre, p.nombre AS provincia,
                   c.latitud, c.longitud
            FROM public.centro_extraccion c
            JOIN public.provincia p ON p.id = c.provincia_id
            ORDER BY p.nombre, c.nombre
        """,
        "paciente_patologia": """
            SELECT paciente_id, patologia_id
            FROM public.paciente_patologia
            ORDER BY paciente_id, patologia_id
        """,
        "analisis_genes": """
            WITH patologias_por_analisis AS (
                SELECT analisis_id,
                       COUNT(DISTINCT patologia_id) AS cant_patologias,
                       MIN(patologia_id::text) AS unica_patologia_id
                FROM public.analisis_patologia
                GROUP BY analisis_id
            )
            SELECT a.id AS analisis_id, a.estudio_id, e.paciente_id, e.medico_id,
                   a.numero AS ronda, a.resultado::text AS resultado, a.solicitado_at,
                   COALESCE(pa.cant_patologias, 0) AS cant_patologias,
                   CASE
                       WHEN pa.cant_patologias = 1 THEN pa.unica_patologia_id
                       ELSE NULL
                   END AS patologia_id,
                   ag.gen_id, ag.origen::text AS origen_gen
            FROM public.analisis a
            JOIN public.estudio e ON e.id = a.estudio_id
            JOIN public.analisis_gen ag ON ag.analisis_id = a.id
            LEFT JOIN patologias_por_analisis pa ON pa.analisis_id = a.id
            ORDER BY a.solicitado_at, a.id, ag.gen_id
        """,
        "vinculos": """
            SELECT usuario_id AS paciente_id, medico_alta_id AS medico_id,
                   'Médico de alta' AS tipo_vinculo, created_at AS fecha_vinculo
            FROM public.paciente
            UNION ALL
            SELECT paciente_id, medico_id,
                   'Médico autorizado' AS tipo_vinculo, autorizado_at AS fecha_vinculo
            FROM public.paciente_medico_autorizado
        """,
        "finanzas": """
            SELECT mf.id AS movimiento_id, mf.estudio_id, e.paciente_id, e.medico_id,
                   mf.origen::text AS origen, mf.concepto::text AS concepto,
                   mf.monto AS monto_usd, mf.monto_descuento AS descuento_usd, mf.created_at
            FROM public.movimiento_financiero mf
            JOIN public.estudio e ON e.id = mf.estudio_id
            ORDER BY mf.created_at, mf.id
        """,
        "eventos_estudio": """
            SELECT h.id AS evento_id, h.estudio_id, e.paciente_id, e.medico_id,
                   h.estado_anterior::text AS estado_anterior,
                   h.estado_nuevo::text AS estado_nuevo,
                   h.created_at
            FROM public.estudio_historial_estado h
            JOIN public.estudio e ON e.id = h.estudio_id
            WHERE (h.estado_anterior = 'en_viaje_a_corea' AND h.estado_nuevo = 'pagado')
               OR (h.estado_nuevo = 'en_viaje_a_corea')
               OR (h.estado_anterior = 'turno_sacado' AND h.estado_nuevo = 'creado')
            ORDER BY h.created_at, h.id
        """,
        "turnos": """
            SELECT t.id AS turno_id, t.estudio_id, e.paciente_id, e.medico_id,
                   t.centro_id, t.estado::text AS estado, t.fecha_hora
            FROM public.turno t
            JOIN public.estudio e ON e.id = t.estudio_id
            ORDER BY t.fecha_hora, t.id
        """,
    }
    fuentes: dict[str, pd.DataFrame] = {}
    with engine.connect() as conn:
        for nombre, sql in consultas.items():
            fuentes[nombre] = _normalizar_tipos_df(pd.read_sql(text(sql), conn))
    return fuentes


def construir_modelo_estrella(fuentes: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Transforma los DataFrames OLTP al Modelo Estrella puro (7 dimensiones + 1 fact_exoma)."""
    df_pac = fuentes["pacientes"].copy()
    df_med = fuentes["medicos"].copy()
    df_pat = fuentes["patologias"].copy()
    df_gen = fuentes["genes"].copy()
    df_cen = fuentes["centros"].copy()
    df_pac_pat = fuentes["paciente_patologia"].copy()
    df_an_gen = fuentes["analisis_genes"].copy()
    df_vinc = fuentes["vinculos"].copy()
    df_fin = fuentes["finanzas"].copy()
    df_ev = fuentes["eventos_estudio"].copy()
    df_tur = fuentes["turnos"].copy()

    # --- Normalización de fechas a hora local Argentina (UTC-3) ---
    if not df_pac.empty:
        df_pac["fecha_alta"] = a_fecha_ar(df_pac["created_at"])
        df_pac["fecha_nacimiento"] = pd.to_datetime(df_pac["fecha_nacimiento"]).dt.date
        df_pac["edad_alta"] = [
            fa.year - fn.year - ((fa.month, fa.day) < (fn.month, fn.day))
            for fa, fn in zip(df_pac["fecha_alta"], df_pac["fecha_nacimiento"])
        ]
        df_pac["rango_etario"] = df_pac["edad_alta"].apply(clasificar_rango_etario)
    else:
        df_pac["fecha_alta"] = pd.Series(dtype="object")
        df_pac["fecha_nacimiento"] = pd.Series(dtype="object")
        df_pac["edad_alta"] = pd.Series(dtype="int64")
        df_pac["rango_etario"] = pd.Series(dtype="object")

    df_an_gen["fecha_evento"] = a_fecha_ar(df_an_gen["solicitado_at"]) if not df_an_gen.empty else pd.Series(dtype="object")
    df_vinc["fecha_evento"] = a_fecha_ar(df_vinc["fecha_vinculo"]) if not df_vinc.empty else pd.Series(dtype="object")
    df_fin["fecha_evento"] = a_fecha_ar(df_fin["created_at"]) if not df_fin.empty else pd.Series(dtype="object")
    df_ev["fecha_evento"] = a_fecha_ar(df_ev["created_at"]) if not df_ev.empty else pd.Series(dtype="object")
    df_tur["fecha_evento"] = a_fecha_ar(df_tur["fecha_hora"]) if not df_tur.empty else pd.Series(dtype="object")

    # --- 1. Dimensiones con claves subrogadas enteras ---
    # 1.1 dim_paciente (0 = No aplica; seudonimizada sin PII)
    dim_paciente_rows = [{
        "paciente_key": 0,
        "paciente_id": None,
        "edad_alta": None,
        "rango_etario": "No aplica",
        "rango_etario_orden": ORDEN_RANGO_ETARIO["No aplica"],
        "tipo_sospecha": "No aplica",
    }]
    paciente_key_map: dict[str, int] = {}
    paciente_alta_map: dict[str, tuple[date, str, str]] = {}
    for idx, row in enumerate(df_pac.itertuples(index=False), start=1):
        pid = str(row.paciente_id)
        paciente_key_map[pid] = idx
        paciente_alta_map[pid] = (row.fecha_alta, str(row.medico_alta_id), str(row.tipo_sospecha))
        dim_paciente_rows.append({
            "paciente_key": idx,
            "paciente_id": pid,
            "edad_alta": int(row.edad_alta),
            "rango_etario": row.rango_etario,
            "rango_etario_orden": ORDEN_RANGO_ETARIO.get(row.rango_etario, 99),
            "tipo_sospecha": row.tipo_sospecha,
        })
    dim_paciente = pd.DataFrame(dim_paciente_rows)
    dim_paciente["edad_alta"] = dim_paciente["edad_alta"].astype("Int64")
    dim_paciente["rango_etario_orden"] = dim_paciente["rango_etario_orden"].astype("int64")

    # 1.2 dim_medico (0 = No aplica)
    dim_medico_rows = [{
        "medico_key": 0,
        "medico_id": None,
        "nombre_completo": "No aplica",
        "matricula": "No aplica",
        "especialidad_principal": "No aplica",
        "especialidades": "No aplica",
    }]
    medico_key_map: dict[str, int] = {}
    for idx, row in enumerate(df_med.itertuples(index=False), start=1):
        mid = str(row.medico_id)
        medico_key_map[mid] = idx
        esps = str(row.especialidades or "Sin especialidad")
        esp_principal = esps.split(",")[0].strip() or "Sin especialidad"
        dim_medico_rows.append({
            "medico_key": idx,
            "medico_id": mid,
            "nombre_completo": row.nombre_completo,
            "matricula": row.matricula,
            "especialidad_principal": esp_principal,
            "especialidades": esps,
        })
    dim_medico = pd.DataFrame(dim_medico_rows)

    # 1.3 dim_patologia (0 = No aplica, último = Varias patologías)
    dim_patologia_rows = [{
        "patologia_key": 0,
        "patologia_id": None,
        "grupo_clinico": "No aplica",
        "patologia": "No aplica",
    }]
    patologia_key_map: dict[str, int] = {}
    for idx, row in enumerate(df_pat.itertuples(index=False), start=1):
        pid = str(row.patologia_id)
        patologia_key_map[pid] = idx
        dim_patologia_rows.append({
            "patologia_key": idx,
            "patologia_id": pid,
            "grupo_clinico": GRUPO_CLINICO_PATOLOGIA.get(str(row.patologia), "Enfermedad lisosomal"),
            "patologia": row.patologia,
        })
    patologia_key_varias = len(dim_patologia_rows)
    dim_patologia_rows.append({
        "patologia_key": patologia_key_varias,
        "patologia_id": None,
        "grupo_clinico": "Múltiples patologías",
        "patologia": "Varias patologías",
    })
    dim_patologia = pd.DataFrame(dim_patologia_rows)

    # 1.4 dim_gen (0 = No aplica)
    dim_gen_rows = [{
        "gen_key": 0,
        "gen_id": None,
        "categoria_gen": "No aplica",
        "simbolo": "No aplica",
    }]
    gen_key_map: dict[str, int] = {}
    for idx, row in enumerate(df_gen.itertuples(index=False), start=1):
        gid = str(row.gen_id)
        gen_key_map[gid] = idx
        dim_gen_rows.append({
            "gen_key": idx,
            "gen_id": gid,
            "categoria_gen": clasificar_gen(row.simbolo),
            "simbolo": row.simbolo,
        })
    dim_gen = pd.DataFrame(dim_gen_rows)

    # 1.5 dim_ubicacion (0 = No aplica)
    dim_ubicacion_rows = [{
        "ubicacion_key": 0,
        "centro_id": None,
        "pais": "No aplica",
        "region": "No aplica",
        "provincia": "No aplica",
        "centro_nombre": "No aplica",
        "ubicacion_mapa": None,
        "latitud": None,
        "longitud": None,
    }]
    ubicacion_key_map: dict[str, int] = {}
    for idx, row in enumerate(df_cen.itertuples(index=False), start=1):
        cid = str(row.centro_id)
        ubicacion_key_map[cid] = idx
        prov = str(row.provincia)
        dim_ubicacion_rows.append({
            "ubicacion_key": idx,
            "centro_id": cid,
            "pais": "Argentina",
            "region": REGIONES_AR.get(prov, "Interior"),
            "provincia": prov,
            "centro_nombre": row.centro_nombre,
            "ubicacion_mapa": f"{prov}, Argentina",
            "latitud": float(row.latitud),
            "longitud": float(row.longitud),
        })
    dim_ubicacion = pd.DataFrame(dim_ubicacion_rows)

    # 1.6 dim_tipo_evento (jerarquía: area_negocio -> tipo_evento -> subtipo)
    catalogo_eventos = [
        ("Clínica", "alta_paciente", "clinica"),
        ("Clínica", "alta_paciente", "familiar"),
        ("Clínica", "vinculo_medico", "Médico de alta"),
        ("Clínica", "vinculo_medico", "Médico autorizado"),
        ("Bioinformática", "analisis_gen", "patologia"),
        ("Bioinformática", "analisis_gen", "hallazgo_secundario"),
        ("Bioinformática", "analisis_gen", "manual"),
        ("Finanzas", "pago", "obra_social"),
        ("Finanzas", "pago", "paciente"),
        ("Finanzas", "pago_perdido", "5ta inasistencia"),
        ("Operaciones y Logística", "turno", "asistido"),
        ("Operaciones y Logística", "turno", "ausente"),
        ("Operaciones y Logística", "turno", "cancelado"),
        ("Operaciones y Logística", "turno", "reservado"),
        ("Operaciones y Logística", "envio_corea", "Envío en lote a Corea"),
        ("Operaciones y Logística", "remuestreo", "Muestra desnaturalizada"),
    ]
    dim_tipo_evento_rows = []
    tipo_evento_key_map: dict[tuple[str, str], int] = {}
    for idx, (area, tipo, subtipo) in enumerate(catalogo_eventos, start=1):
        tipo_evento_key_map[(tipo, subtipo)] = idx
        dim_tipo_evento_rows.append({
            "tipo_evento_key": idx,
            "area_negocio": area,
            "tipo_evento": tipo,
            "subtipo": subtipo,
        })
    dim_tipo_evento = pd.DataFrame(dim_tipo_evento_rows)

    def _get_tipo_evento_key(area: str, tipo: str, subtipo: str) -> int:
        clave = (tipo, subtipo)
        if clave not in tipo_evento_key_map:
            nuevo_idx = len(dim_tipo_evento_rows) + 1
            tipo_evento_key_map[clave] = nuevo_idx
            dim_tipo_evento_rows.append({
                "tipo_evento_key": nuevo_idx,
                "area_negocio": area,
                "tipo_evento": tipo,
                "subtipo": subtipo,
            })
        return tipo_evento_key_map[clave]

    # Mapas auxiliares para enriquecer contexto en fact_exoma sin romper estrella
    patologias_por_pac: dict[str, list[int]] = {}
    for row in df_pac_pat.itertuples(index=False):
        pid = str(row.paciente_id)
        pkey = patologia_key_map.get(str(row.patologia_id), 0)
        patologias_por_pac.setdefault(pid, []).append(pkey)

    patologia_contexto_por_pac: dict[str, int] = {}
    for pid, pkeys in patologias_por_pac.items():
        unicas = sorted(set(k for k in pkeys if k > 0))
        if len(unicas) == 1:
            patologia_contexto_por_pac[pid] = unicas[0]
        elif len(unicas) > 1:
            patologia_contexto_por_pac[pid] = patologia_key_varias
        else:
            patologia_contexto_por_pac[pid] = 0

    ubicacion_por_estudio: dict[str, int] = {}
    for row in df_tur.itertuples(index=False):
        if str(row.estado) != "cancelado":
            ubicacion_por_estudio[str(row.estudio_id)] = ubicacion_key_map.get(str(row.centro_id), 0)
    for row in df_tur.itertuples(index=False):
        if str(row.estado) == "asistido":
            ubicacion_por_estudio[str(row.estudio_id)] = ubicacion_key_map.get(str(row.centro_id), 0)

    # --- 2. Construcción de la tabla de hechos central `fact_exoma` ---
    hechos: list[dict] = []
    fechas_observadas: list[date] = []

    def _agregar_hecho(
        *,
        fecha: date,
        paciente_id: str | None,
        medico_id: str | None,
        patologia_key: int,
        gen_key: int,
        ubicacion_key: int,
        tipo_evento_key: int,
        estudio_id: str | None = None,
        analisis_id: str | None = None,
        turno_id: str | None = None,
        es_alta_patologia: int = 0,
        es_analisis_gen: int = 0,
        es_analisis_finalizado: int = 0,
        es_positivo: int = 0,
        es_vinculo_medico: int = 0,
        es_extraccion: int = 0,
        es_inasistencia: int = 0,
        es_remuestreo: int = 0,
        es_envio_corea: int = 0,
        es_pago_perdido: int = 0,
        monto_usd: float = 0.0,
        descuento_usd: float = 0.0,
    ) -> None:
        fechas_observadas.append(fecha)
        hechos.append({
            "hecho_id": len(hechos) + 1,
            "fecha_key": _fecha_key(fecha),
            "paciente_key": paciente_key_map.get(str(paciente_id), 0) if paciente_id else 0,
            "medico_key": medico_key_map.get(str(medico_id), 0) if medico_id else 0,
            "patologia_key": patologia_key,
            "gen_key": gen_key,
            "ubicacion_key": ubicacion_key,
            "tipo_evento_key": tipo_evento_key,
            "estudio_id": str(estudio_id) if estudio_id else None,
            "analisis_id": str(analisis_id) if analisis_id else None,
            "turno_id": str(turno_id) if turno_id else None,
            "es_alta_patologia": es_alta_patologia,
            "es_analisis_gen": es_analisis_gen,
            "es_analisis_finalizado": es_analisis_finalizado,
            "es_positivo": es_positivo,
            "es_vinculo_medico": es_vinculo_medico,
            "es_extraccion": es_extraccion,
            "es_inasistencia": es_inasistencia,
            "es_remuestreo": es_remuestreo,
            "es_envio_corea": es_envio_corea,
            "es_pago_perdido": es_pago_perdido,
            "monto_usd": float(monto_usd),
            "descuento_usd": float(descuento_usd),
        })

    # 2.1 Eventos de alta de paciente x patología sospechada
    for pid, (f_alta, med_alta, tipo_sosp) in paciente_alta_map.items():
        pat_keys = patologias_por_pac.get(pid) or [0]
        te_key = _get_tipo_evento_key("Clínica", "alta_paciente", tipo_sosp)
        for pkey in pat_keys:
            _agregar_hecho(
                fecha=f_alta,
                paciente_id=pid,
                medico_id=med_alta,
                patologia_key=pkey,
                gen_key=0,
                ubicacion_key=0,
                tipo_evento_key=te_key,
                es_alta_patologia=1 if pkey > 0 else 0,
            )

    # 2.2 Eventos de vínculo médico–paciente
    for row in df_vinc.itertuples(index=False):
        pid = str(row.paciente_id)
        te_key = _get_tipo_evento_key("Clínica", "vinculo_medico", str(row.tipo_vinculo))
        _agregar_hecho(
            fecha=row.fecha_evento,
            paciente_id=pid,
            medico_id=str(row.medico_id),
            patologia_key=patologia_contexto_por_pac.get(pid, 0),
            gen_key=0,
            ubicacion_key=0,
            tipo_evento_key=te_key,
            es_vinculo_medico=1,
        )

    # 2.3 Eventos de análisis bioinformático (1 fila por analisis x gen, sin producto cartesiano)
    for row in df_an_gen.itertuples(index=False):
        te_key = _get_tipo_evento_key("Bioinformática", "analisis_gen", str(row.origen_gen))
        cant_pat = int(row.cant_patologias or 0)
        if cant_pat == 1 and pd.notna(row.patologia_id):
            pat_key = patologia_key_map.get(str(row.patologia_id), 0)
        elif cant_pat > 1:
            pat_key = patologia_key_varias
        else:
            pat_key = 0

        res = str(row.resultado).lower() if pd.notna(row.resultado) else None
        finalizado = 1 if res in {"positivo", "negativo"} else 0
        positivo = 1 if res == "positivo" else 0

        _agregar_hecho(
            fecha=row.fecha_evento,
            paciente_id=str(row.paciente_id),
            medico_id=str(row.medico_id),
            patologia_key=pat_key,
            gen_key=gen_key_map.get(str(row.gen_id), 0),
            ubicacion_key=ubicacion_por_estudio.get(str(row.estudio_id), 0),
            tipo_evento_key=te_key,
            estudio_id=str(row.estudio_id),
            analisis_id=str(row.analisis_id),
            es_analisis_gen=1,
            es_analisis_finalizado=finalizado,
            es_positivo=positivo,
        )

    # 2.4 Eventos financieros (pagos)
    for row in df_fin.itertuples(index=False):
        pid = str(row.paciente_id)
        te_key = _get_tipo_evento_key("Finanzas", "pago", str(row.origen))
        _agregar_hecho(
            fecha=row.fecha_evento,
            paciente_id=pid,
            medico_id=str(row.medico_id),
            patologia_key=patologia_contexto_por_pac.get(pid, 0),
            gen_key=0,
            ubicacion_key=ubicacion_por_estudio.get(str(row.estudio_id), 0),
            tipo_evento_key=te_key,
            estudio_id=str(row.estudio_id),
            monto_usd=float(row.monto_usd),
            descuento_usd=float(row.descuento_usd),
        )

    # 2.5 Eventos de turnos (asistencias, inasistencias, cancelados, reservados)
    for row in df_tur.itertuples(index=False):
        pid = str(row.paciente_id)
        estado = str(row.estado)
        te_key = _get_tipo_evento_key("Operaciones y Logística", "turno", estado)
        _agregar_hecho(
            fecha=row.fecha_evento,
            paciente_id=pid,
            medico_id=str(row.medico_id),
            patologia_key=patologia_contexto_por_pac.get(pid, 0),
            gen_key=0,
            ubicacion_key=ubicacion_key_map.get(str(row.centro_id), 0),
            tipo_evento_key=te_key,
            estudio_id=str(row.estudio_id),
            turno_id=str(row.turno_id),
            es_extraccion=1 if estado == "asistido" else 0,
            es_inasistencia=1 if estado == "ausente" else 0,
        )

    # 2.6 Eventos críticos del ciclo de estudio (remuestreo, envío a Corea, pérdida de pago)
    for row in df_ev.itertuples(index=False):
        pid = str(row.paciente_id)
        est_ant = row.estado_anterior
        est_nvo = row.estado_nuevo
        ub_key = ubicacion_por_estudio.get(str(row.estudio_id), 0)
        pat_key = patologia_contexto_por_pac.get(pid, 0)

        if est_ant == "en_viaje_a_corea" and est_nvo == "pagado":
            te_key = _get_tipo_evento_key("Operaciones y Logística", "remuestreo", "Muestra desnaturalizada")
            _agregar_hecho(
                fecha=row.fecha_evento, paciente_id=pid, medico_id=str(row.medico_id),
                patologia_key=pat_key, gen_key=0, ubicacion_key=ub_key,
                tipo_evento_key=te_key, estudio_id=str(row.estudio_id), es_remuestreo=1,
            )
        elif est_nvo == "en_viaje_a_corea":
            te_key = _get_tipo_evento_key("Operaciones y Logística", "envio_corea", "Envío en lote a Corea")
            _agregar_hecho(
                fecha=row.fecha_evento, paciente_id=pid, medico_id=str(row.medico_id),
                patologia_key=pat_key, gen_key=0, ubicacion_key=ub_key,
                tipo_evento_key=te_key, estudio_id=str(row.estudio_id), es_envio_corea=1,
            )
        elif est_ant == "turno_sacado" and est_nvo == "creado":
            te_key = _get_tipo_evento_key("Finanzas", "pago_perdido", "5ta inasistencia")
            _agregar_hecho(
                fecha=row.fecha_evento, paciente_id=pid, medico_id=str(row.medico_id),
                patologia_key=pat_key, gen_key=0, ubicacion_key=ub_key,
                tipo_evento_key=te_key, estudio_id=str(row.estudio_id), es_pago_perdido=1,
            )

    # Reconstruir dim_tipo_evento por si apareció algún subtipo dinámico
    dim_tipo_evento = pd.DataFrame(dim_tipo_evento_rows)

    # --- 3. Dimensión calendario (`dim_fecha`) cubriendo todo el rango observado ---
    f_min = min([date(2025, 10, 1), *fechas_observadas])
    f_max = max([date(2026, 12, 31), *fechas_observadas])
    rango_fechas = pd.date_range(f_min, f_max, freq="D")
    dim_fecha = pd.DataFrame({
        "fecha_key": [d.year * 10000 + d.month * 100 + d.day for d in rango_fechas],
        "fecha": rango_fechas.date,
        "anio": rango_fechas.year.astype("int64"),
        "trimestre_num": rango_fechas.quarter.astype("int64"),
        "trimestre": rango_fechas.year.astype(str) + "-T" + rango_fechas.quarter.astype(str),
        "mes_num": rango_fechas.month.astype("int64"),
        "mes_nombre": [MESES_ES[m] for m in rango_fechas.month],
        "anio_mes": rango_fechas.strftime("%Y-%m"),
        "anio_mes_orden": (rango_fechas.year * 100 + rango_fechas.month).astype("int64"),
        "dia_semana_num": (rango_fechas.dayofweek + 1).astype("int64"),
        "dia_semana": [DIAS_SEMANA_ES[d + 1] for d in rango_fechas.dayofweek],
    })

    columnas_fact = [
        "hecho_id", "fecha_key", "paciente_key", "medico_key", "patologia_key",
        "gen_key", "ubicacion_key", "tipo_evento_key", "estudio_id", "analisis_id",
        "turno_id", "es_alta_patologia", "es_analisis_gen", "es_analisis_finalizado",
        "es_positivo", "es_vinculo_medico", "es_extraccion", "es_inasistencia",
        "es_remuestreo", "es_envio_corea", "es_pago_perdido", "monto_usd",
        "descuento_usd",
    ]
    fact_exoma = pd.DataFrame(hechos, columns=columnas_fact)
    for col_int in [
        "hecho_id", "fecha_key", "paciente_key", "medico_key", "patologia_key",
        "gen_key", "ubicacion_key", "tipo_evento_key", "es_alta_patologia",
        "es_analisis_gen", "es_analisis_finalizado", "es_positivo",
        "es_vinculo_medico", "es_extraccion", "es_inasistencia",
        "es_remuestreo", "es_envio_corea", "es_pago_perdido",
    ]:
        fact_exoma[col_int] = fact_exoma[col_int].astype("int64")
    for col_float in ["monto_usd", "descuento_usd"]:
        fact_exoma[col_float] = fact_exoma[col_float].astype("float64")

    return {
        "dim_fecha": dim_fecha,
        "dim_paciente": dim_paciente,
        "dim_medico": dim_medico,
        "dim_patologia": dim_patologia,
        "dim_gen": dim_gen,
        "dim_ubicacion": dim_ubicacion,
        "dim_tipo_evento": dim_tipo_evento,
        "fact_exoma": fact_exoma,
    }


def cargar_estrella(target_engine, tablas: dict[str, pd.DataFrame], schema: str = SCHEMA_DESTINO) -> None:
    """Reemplaza el esquema `analytics` con el Modelo Estrella y sus claves PK/FK."""
    orden_carga = [
        "dim_fecha",
        "dim_paciente",
        "dim_medico",
        "dim_patologia",
        "dim_gen",
        "dim_ubicacion",
        "dim_tipo_evento",
        "fact_exoma",
    ]
    pks = {
        "dim_fecha": "fecha_key",
        "dim_paciente": "paciente_key",
        "dim_medico": "medico_key",
        "dim_patologia": "patologia_key",
        "dim_gen": "gen_key",
        "dim_ubicacion": "ubicacion_key",
        "dim_tipo_evento": "tipo_evento_key",
        "fact_exoma": "hecho_id",
    }
    fks_fact = [
        ("fecha_key", "dim_fecha", "fecha_key"),
        ("paciente_key", "dim_paciente", "paciente_key"),
        ("medico_key", "dim_medico", "medico_key"),
        ("patologia_key", "dim_patologia", "patologia_key"),
        ("gen_key", "dim_gen", "gen_key"),
        ("ubicacion_key", "dim_ubicacion", "ubicacion_key"),
        ("tipo_evento_key", "dim_tipo_evento", "tipo_evento_key"),
    ]

    with target_engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))

        for nombre in orden_carga:
            df = tablas[nombre]
            df.to_sql(
                nombre,
                conn,
                schema=schema,
                if_exists="replace",
                index=False,
                method="multi",
                chunksize=500,
            )
            conn.execute(text(f'ALTER TABLE "{schema}"."{nombre}" ADD PRIMARY KEY ("{pks[nombre]}")'))
            print(f"  -> {schema}.{nombre}: {len(df)} filas cargadas")

        for col_local, tabla_ref, col_ref in fks_fact:
            conn.execute(text(
                f'ALTER TABLE "{schema}"."fact_exoma" '
                f'ADD CONSTRAINT "fk_fact_exoma_{col_local}" '
                f'FOREIGN KEY ("{col_local}") REFERENCES "{schema}"."{tabla_ref}" ("{col_ref}")'
            ))


def run_etl() -> None:
    source_url = os.environ["DATABASE_URL"]
    target_url = os.environ.get("ANALYTICS_DATABASE_URL") or source_url

    source_engine = create_engine(source_url, pool_pre_ping=True)
    target_engine = create_engine(target_url, pool_pre_ping=True)

    fuentes = extraer_fuentes(source_engine)
    tablas = construir_modelo_estrella(fuentes)
    cargar_estrella(target_engine, tablas, SCHEMA_DESTINO)
    print("ETL Modelo Estrella finalizado correctamente en esquema analytics.")


if __name__ == "__main__":
    run_etl()
