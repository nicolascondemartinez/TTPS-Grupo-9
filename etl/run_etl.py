import os
import re
import uuid
from datetime import timedelta, timezone
from decimal import Decimal
from pathlib import Path
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / "backend" / ".env")

SOURCE_URL = os.environ["DATABASE_URL"]
TARGET_URL = os.environ.get("ANALYTICS_DATABASE_URL") or SOURCE_URL

engine = create_engine(SOURCE_URL, pool_pre_ping=True)
target_engine = create_engine(TARGET_URL, pool_pre_ping=True)
SCHEMA_DESTINO = "analytics"
ZONA_AR = timezone(timedelta(hours=-3))


def a_fecha_ar(serie_utc: pd.Series) -> pd.Series:
    """Convierte TIMESTAMPTZ a fecha local Argentina (UTC-3 fijo, sin depender de tzdata en Windows)."""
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


def extraer_genero(hc: str) -> str:
    if isinstance(hc, str):
        m = re.search(r"Sexo:\s*(Masculino|Femenino)", hc, re.IGNORECASE)
        if m:
            return m.group(1).capitalize()
    return "No especificado"


def run_etl() -> None:
    with engine.connect() as conn:
        # --- 1. EXTRACT ---
        df_pac = pd.read_sql(text("""
            SELECT p.usuario_id AS paciente_id, p.dni, u.apellido || ', ' || u.nombre AS nombre_completo,
                   p.fecha_nacimiento, p.medico_alta_id, p.tipo_sospecha::text, p.historia_clinica, p.created_at
            FROM public.paciente p
            JOIN public.usuario u ON u.id = p.usuario_id
        """), conn)

        df_med = pd.read_sql(text("""
            SELECT m.usuario_id AS medico_id, u.apellido || ', ' || u.nombre AS nombre_completo, m.matricula,
                   COALESCE(STRING_AGG(e.nombre, ', ' ORDER BY e.nombre), 'Sin especialidad') AS especialidades
            FROM public.medico m
            JOIN public.usuario u ON u.id = m.usuario_id
            LEFT JOIN public.usuario_especialidad ue ON ue.usuario_id = m.usuario_id
            LEFT JOIN public.especialidad e ON e.id = ue.especialidad_id
            GROUP BY m.usuario_id, u.apellido, u.nombre, m.matricula
        """), conn)

        df_pac_pat = pd.read_sql(text("""
            SELECT pp.paciente_id, pp.patologia_id, pat.nombre AS patologia
            FROM public.paciente_patologia pp
            JOIN public.patologia pat ON pat.id = pp.patologia_id
        """), conn)

        df_an_gen = pd.read_sql(text("""
            SELECT a.id AS analisis_id, a.estudio_id, a.numero AS ronda, a.resultado::text,
                   ap.patologia_id, pat.nombre AS patologia,
                   ag.gen_id, g.simbolo AS gen, ag.origen::text AS origen_gen
            FROM public.analisis a
            JOIN public.analisis_patologia ap ON ap.analisis_id = a.id
            JOIN public.patologia pat ON pat.id = ap.patologia_id
            JOIN public.analisis_gen ag ON ag.analisis_id = a.id
            JOIN public.gen g ON g.id = ag.gen_id
        """), conn)

        df_vinculos = pd.read_sql(text("""
            SELECT usuario_id AS paciente_id, medico_alta_id AS medico_id, 'Médico de alta' AS tipo_vinculo
            FROM public.paciente
            UNION ALL
            SELECT paciente_id, medico_id, 'Médico autorizado' AS tipo_vinculo
            FROM public.paciente_medico_autorizado
        """), conn)

        df_finanzas = pd.read_sql(text("""
            SELECT mf.id AS movimiento_id, mf.estudio_id, e.paciente_id,
                   mf.origen::text, mf.concepto::text, mf.monto AS monto_usd,
                   mf.monto_descuento AS descuento_usd, mf.created_at
            FROM public.movimiento_financiero mf
            JOIN public.estudio e ON e.id = mf.estudio_id
        """), conn)

        df_eventos = pd.read_sql(text("""
            SELECT h.id AS evento_id, h.estudio_id, e.paciente_id, e.medico_id,
                   h.estado_anterior::text, h.estado_nuevo::text, h.created_at
            FROM public.estudio_historial_estado h
            JOIN public.estudio e ON e.id = h.estudio_id
        """), conn)

        df_turnos = pd.read_sql(text("""
            SELECT t.id AS turno_id, t.estudio_id, e.paciente_id, t.centro_id,
                   c.nombre AS centro_nombre, pr.nombre AS provincia,
                   c.latitud, c.longitud, t.estado::text, t.fecha_hora
            FROM public.turno t
            JOIN public.estudio e ON e.id = t.estudio_id
            JOIN public.centro_extraccion c ON c.id = t.centro_id
            JOIN public.provincia pr ON pr.id = c.provincia_id
        """), conn)

    # --- 2. TRANSFORM ---
    df_pac["fecha_alta"] = a_fecha_ar(df_pac["created_at"])
    df_pac["fecha_nacimiento"] = pd.to_datetime(df_pac["fecha_nacimiento"]).dt.date
    df_pac["genero"] = df_pac["historia_clinica"].apply(extraer_genero)
    df_pac["edad_alta"] = [
        fa.year - fn.year - ((fa.month, fa.day) < (fn.month, fn.day))
        for fa, fn in zip(df_pac["fecha_alta"], df_pac["fecha_nacimiento"])
    ]
    df_pac["rango_etario"] = df_pac["edad_alta"].apply(clasificar_rango_etario)
    dim_paciente = df_pac.drop(columns=["historia_clinica", "created_at"])

    df_finanzas["fecha_pago"] = a_fecha_ar(df_finanzas["created_at"])
    fact_finanzas = df_finanzas.drop(columns=["created_at"])

    df_eventos["fecha_evento"] = a_fecha_ar(df_eventos["created_at"])
    df_eventos["es_remuestreo"] = (
        (df_eventos["estado_anterior"] == "en_viaje_a_corea") & (df_eventos["estado_nuevo"] == "pagado")
    ).astype(int)
    df_eventos["es_envio_corea"] = (df_eventos["estado_nuevo"] == "en_viaje_a_corea").astype(int)
    df_eventos["es_pago_perdido"] = (
        (df_eventos["estado_anterior"] == "turno_sacado") & (df_eventos["estado_nuevo"] == "creado")
    ).astype(int)
    fact_eventos = df_eventos.drop(columns=["created_at"])

    df_turnos["fecha_turno"] = a_fecha_ar(df_turnos["fecha_hora"])
    df_turnos["ubicacion_mapa"] = df_turnos["provincia"] + ", Argentina"
    df_turnos["es_extraccion"] = (df_turnos["estado"] == "asistido").astype(int)
    df_turnos["es_inasistencia"] = (df_turnos["estado"] == "ausente").astype(int)
    fact_turnos = df_turnos.drop(columns=["fecha_hora"])

    # Dimensión calendario unificada
    fechas = pd.date_range("2025-10-01", "2026-12-31", freq="D")
    dim_fecha = pd.DataFrame({
        "fecha": fechas.date,
        "anio": fechas.year,
        "trimestre_num": fechas.quarter,
        "trimestre": fechas.year.astype(str) + "-T" + fechas.quarter.astype(str),
        "anio_mes": fechas.strftime("%Y-%m"),
        "anio_mes_orden": fechas.year * 100 + fechas.month,
    })

    # --- 3. LOAD (Esquema analytics en DATABASE_URL) ---
    tablas = {
        "dim_fecha": dim_fecha,
        "dim_paciente": dim_paciente,
        "dim_medico": df_med,
        "fact_paciente_patologia": df_pac_pat,
        "fact_analisis_gen": df_an_gen,
        "fact_medico_paciente": df_vinculos,
        "fact_finanzas": fact_finanzas,
        "fact_eventos_estudio": fact_eventos,
        "fact_turnos": fact_turnos,
    }

    with target_engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA_DESTINO}"'))
        for nombre, df in tablas.items():
            df = df.copy()
            for col in df.columns:
                if df[col].dtype == "object":
                    no_nulos = df[col].dropna()
                    muestra = no_nulos.iloc[0] if not no_nulos.empty else None
                    if isinstance(muestra, uuid.UUID):
                        df[col] = df[col].map(lambda v: str(v) if v is not None else None)
                    elif isinstance(muestra, Decimal):
                        df[col] = df[col].astype(float)
            df.to_sql(
                nombre,
                conn,
                schema=SCHEMA_DESTINO,
                if_exists="replace",
                index=False,
                method="multi",
                chunksize=500,
            )
            print(f"  -> {SCHEMA_DESTINO}.{nombre}: {len(df)} filas cargadas")

    print("ETL finalizado correctamente en la base de datos.")

if __name__ == "__main__":
    run_etl()