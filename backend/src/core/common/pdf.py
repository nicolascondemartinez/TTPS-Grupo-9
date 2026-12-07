"""Piezas comunes para armar los PDF del sistema con reportlab (orden de extracción, consentimiento, informe)."""
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

VIOLETA = colors.HexColor("#6D28D9")
TINTA = colors.HexColor("#160F2E")
GRIS = colors.HexColor("#5B5373")
LINEA = colors.HexColor("#E4DEF2")

TITULO = ParagraphStyle("titulo", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=TINTA)
MARCA = ParagraphStyle("marca", fontName="Helvetica-Bold", fontSize=10, leading=12, textColor=VIOLETA)
SECCION = ParagraphStyle("seccion", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=VIOLETA,
                         spaceBefore=10, spaceAfter=4)
TEXTO = ParagraphStyle("texto", fontName="Helvetica", fontSize=10, leading=14, textColor=TINTA)
CHICO = ParagraphStyle("chico", fontName="Helvetica", fontSize=8, leading=10, textColor=GRIS)


def codigo_estudio(estudio_id: str) -> str:
    return f"EST-{estudio_id[:8].upper()}"


def tabla_datos(filas: list[tuple[str, str]]) -> Table:
    tabla = Table([[Paragraph(f"<b>{k}</b>", TEXTO), Paragraph(v, TEXTO)] for k, v in filas], colWidths=[45 * mm, None])
    tabla.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINEA),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return tabla


def documento(titulo: str, contenido: list) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm, title=titulo, author="Exoma Clínico")
    encabezado = [Paragraph("EXOMA CLÍNICO · Laboratorio de genética clínica", MARCA), Spacer(1, 2 * mm),
                  Paragraph(titulo, TITULO), Spacer(1, 6 * mm)]
    doc.build(encabezado + contenido)
    return buffer.getvalue()