"""PDF del cupón de descuento: lo que el médico le imprime o le manda al paciente.

Lleva el código bien legible, sin QR: el módulo 3 solo trabaja con códigos y el paciente lo escribe al pagar
(pantalla Presupuesto y pago). El vencimiento sale del módulo al momento de descargarlo.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

VIOLETA = colors.HexColor("#6D28D9")
TINTA = colors.HexColor("#160F2E")
GRIS = colors.HexColor("#5B5373")
FONDO = colors.HexColor("#F3EEFF")

_MARCA = ParagraphStyle("marca", fontName="Helvetica-Bold", fontSize=10, leading=12, textColor=VIOLETA)
_TITULO = ParagraphStyle("titulo", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=TINTA)
_DESCUENTO = ParagraphStyle("descuento", fontName="Helvetica-Bold", fontSize=30, leading=36, textColor=VIOLETA,
                            alignment=TA_CENTER)
_ETIQUETA = ParagraphStyle("etiqueta", fontName="Helvetica", fontSize=10, leading=12, textColor=GRIS, alignment=TA_CENTER)
_CODIGO = ParagraphStyle("codigo", fontName="Courier-Bold", fontSize=32, leading=38, textColor=TINTA, alignment=TA_CENTER)
_TEXTO = ParagraphStyle("texto", fontName="Helvetica", fontSize=10, leading=14, textColor=TINTA)
_CHICO = ParagraphStyle("chico", fontName="Helvetica", fontSize=8, leading=10, textColor=GRIS)


@dataclass
class DatosCupon:
    """Lo que necesita el PDF, ya sacado de la base y del módulo (así se puede probar sin ninguno de los dos)."""
    codigo: str
    descuento_porcentaje: Decimal
    vencimiento: date | None
    medico: str | None    # "Nombre Apellido"
    paciente: str | None  # "Apellido, Nombre"


def codigo_legible(codigo: str) -> str:
    """De a 4 caracteres: "2ded2dc3" -> "2ded 2dc3". Se puede escribir así al pagar: los espacios se ignoran."""
    return " ".join(codigo[i:i + 4] for i in range(0, len(codigo), 4))


def nombre_del_archivo(codigo: str) -> str:
    return f"cupon-{codigo}.pdf"


def cupon_pdf(datos: DatosCupon) -> bytes:
    descuento = f"{datos.descuento_porcentaje.normalize():f} %"
    recuadro = Table([
        [Paragraph(f"{descuento} de descuento", _DESCUENTO)],
        [Paragraph("en tu exoma clínico", _ETIQUETA)],
        [Spacer(1, 6 * mm)],
        [Paragraph("CÓDIGO", _ETIQUETA)],
        [Paragraph(escape(codigo_legible(datos.codigo)), _CODIGO)],
    ], colWidths=[150 * mm])
    recuadro.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), FONDO),
        ("BOX", (0, 0), (-1, -1), 1.5, VIOLETA),
        ("TOPPADDING", (0, 0), (-1, 0), 10 * mm),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 10 * mm),
    ]))

    datos_del_cupon = []
    if datos.vencimiento is not None:
        datos_del_cupon.append(f"<b>Vence:</b> {datos.vencimiento:%d/%m/%Y} (se puede usar hasta ese día inclusive)")
    if datos.paciente:
        datos_del_cupon.append(f"<b>Paciente:</b> {escape(datos.paciente)}")
    if datos.medico:
        datos_del_cupon.append(f"<b>Médico:</b> {escape(datos.medico)}")

    contenido = [
        Paragraph("EXOMA CLÍNICO · Laboratorio de genética clínica", _MARCA), Spacer(1, 2 * mm),
        Paragraph("Cupón de descuento", _TITULO), Spacer(1, 8 * mm),
        recuadro, Spacer(1, 8 * mm),
        *[Paragraph(linea, _TEXTO) for linea in datos_del_cupon],
        Spacer(1, 6 * mm),
        Paragraph("<b>Cómo usarlo:</b> ingresá a Exoma Clínico, entrá a <b>Presupuesto y pago</b> y escribí el código "
                  "antes de pagar. El descuento se aplica sobre el total del estudio.", _TEXTO),
        Spacer(1, 4 * mm),
        Paragraph("Sirve una sola vez y solo para el paciente al que se lo asignó su médico.", _CHICO),
    ]
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm, title="Cupón de descuento", author="Exoma Clínico")
    doc.build(contenido)
    return buffer.getvalue()
