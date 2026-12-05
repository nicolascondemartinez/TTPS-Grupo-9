"""PDF del informe del estudio (escenario "Generar el informe del estudio").

Funciones puras: reciben `DatosInforme` ya leído de la base y devuelven bytes (así se prueba sin base de datos).

DECISIONES:
- De cada variante se muestran solo el código y la clasificación: es lo que guarda AnalisisVariante. No se
  consulta el módulo 5 al generar el PDF, para que la confirmación no dependa de la red y el informe siempre
  salga igual, aunque el módulo cambie después.
- Un informe por análisis: un re-análisis genera otro PDF y no pisa el anterior.
- Texto provisorio: se reemplaza por la plantilla del laboratorio cuando el cliente la pase.
"""
from dataclasses import dataclass
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from src.core.common.pdf import CHICO, LINEA, SECCION, TEXTO, codigo_estudio, documento, tabla_datos
from src.core.enums import ClasificacionVariante, OrigenGen, ResultadoAnalisis
from src.core.turnos.calendario import ZONA_ARGENTINA

ROJO = colors.HexColor("#B42318")
FONDO_ROJO = colors.HexColor("#FDECEC")
VERDE = colors.HexColor("#067647")
FONDO_VERDE = colors.HexColor("#E8F5EE")
ANCHO = 170 * mm  # A4 menos los márgenes de common/pdf.py

_CELDA = ParagraphStyle("celda", parent=TEXTO, fontSize=9, leading=12)
_CELDA_NEGRITA = ParagraphStyle("celda_negrita", parent=_CELDA, fontName="Helvetica-Bold")
_CELDA_ROJA = ParagraphStyle("celda_roja", parent=_CELDA_NEGRITA, textColor=ROJO)

_ORIGEN = {
    OrigenGen.patologia: "Patología sospechada",
    OrigenGen.hallazgo_secundario: "Hallazgo secundario",
    OrigenGen.manual: "Agregado por el médico",
}
_CLASIFICACION = {
    ClasificacionVariante.patogenica: "Patogénica",
    ClasificacionVariante.benigna: "Benigna",
    ClasificacionVariante.inocua: "Inocua",
    ClasificacionVariante.vus: "Significado incierto (VUS)",
}


@dataclass
class VarianteInforme:
    codigo: str
    clasificacion: ClasificacionVariante


@dataclass
class GenInforme:
    simbolo: str
    origen: OrigenGen
    variantes: list[VarianteInforme]  # vacía = el gen no tiene variantes


@dataclass
class DatosInforme:
    estudio_id: str
    numero_analisis: int
    paciente: str  # "Apellido, Nombre"
    dni: str
    medico: str  # "Apellido, Nombre"
    matricula: str
    fecha: datetime  # con zona horaria
    resultado: ResultadoAnalisis
    patologias: list[str]
    genes: list[GenInforme]


def _caja_resultado(resultado: ResultadoAnalisis) -> Table:
    positivo = resultado == ResultadoAnalisis.positivo
    color, fondo = (ROJO, FONDO_ROJO) if positivo else (VERDE, FONDO_VERDE)
    texto = ("<b>POSITIVO</b><br/>Se detectó al menos una variante patogénica." if positivo else
             "<b>NEGATIVO</b><br/>No se detectaron variantes patogénicas en los genes analizados.")
    estilo = ParagraphStyle("resultado", parent=TEXTO, fontSize=12, leading=16, textColor=color)
    caja = Table([[Paragraph(texto, estilo)]], colWidths=[ANCHO])
    caja.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1, color),
        ("BACKGROUND", (0, 0), (-1, -1), fondo),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
    ]))
    return caja


def _tabla_genes(genes: list[GenInforme]) -> Table:
    filas = [[Paragraph(t, _CELDA_NEGRITA) for t in ("Gen", "Motivo", "Variante", "Clasificación")]]
    patogenicas: list[int] = []  # índices de fila a resaltar
    for gen in sorted(genes, key=lambda g: g.simbolo):
        simbolo = Paragraph(escape(gen.simbolo), _CELDA_NEGRITA)
        origen = Paragraph(_ORIGEN[gen.origen], _CELDA)
        if not gen.variantes:
            filas.append([simbolo, origen, Paragraph("Sin variantes", _CELDA), Paragraph("—", _CELDA)])
            continue
        # patogénicas primero, después por código
        ordenadas = sorted(gen.variantes, key=lambda v: (v.clasificacion != ClasificacionVariante.patogenica, v.codigo))
        for i, v in enumerate(ordenadas):
            patogenica = v.clasificacion == ClasificacionVariante.patogenica
            if patogenica:
                patogenicas.append(len(filas))
            filas.append([
                simbolo if i == 0 else "",
                origen if i == 0 else "",
                Paragraph(escape(v.codigo), _CELDA_ROJA if patogenica else _CELDA),
                Paragraph(_CLASIFICACION[v.clasificacion], _CELDA_ROJA if patogenica else _CELDA),
            ])
    tabla = Table(filas, colWidths=[28 * mm, 42 * mm, 55 * mm, 45 * mm], repeatRows=1)
    estilos = [
        ("BACKGROUND", (0, 0), (-1, 0), LINEA),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINEA),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ] + [("BACKGROUND", (0, r), (-1, r), FONDO_ROJO) for r in patogenicas]
    tabla.setStyle(TableStyle(estilos))
    return tabla


def generar_informe(datos: DatosInforme) -> bytes:
    codigo = codigo_estudio(datos.estudio_id)
    tipo = "análisis original" if datos.numero_analisis == 1 else "re-análisis"
    contenido = [
        _caja_resultado(datos.resultado),
        Paragraph("Paciente y estudio", SECCION),
        tabla_datos([
            ("Paciente", escape(datos.paciente)),
            ("DNI", escape(datos.dni)),
            ("Estudio", f"Exoma clínico · {codigo}"),
            ("Análisis", f"N° {datos.numero_analisis} ({tipo})"),
            ("Médico tratante", f"{escape(datos.medico)} · Mat. {escape(datos.matricula)}"),
            ("Fecha del informe", datos.fecha.astimezone(ZONA_ARGENTINA).strftime("%d/%m/%Y")),
        ]),
        Paragraph("Patologías sospechadas", SECCION),
        Paragraph(escape(", ".join(sorted(datos.patologias))) or "—", TEXTO),
        Paragraph("Genes analizados y variantes", SECCION),
        _tabla_genes(datos.genes),
        Spacer(1, 6 * mm),
        Paragraph("Una variante de significado incierto (VUS) es un cambio genético sobre el que todavía no hay "
                  "evidencia suficiente para considerarlo patogénico ni benigno. Este informe debe ser interpretado "
                  "por el médico tratante.", CHICO),
        Spacer(1, 2 * mm),
        Paragraph(f"Código del estudio: {codigo} · Documento generado por el sistema. "
                  "Texto provisorio: se reemplaza por la plantilla del laboratorio.", CHICO),
    ]
    return documento("Informe de exoma clínico", contenido)