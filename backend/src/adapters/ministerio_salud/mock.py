"""Simulación local del Ministerio de Salud: genera un PDF real con ReportLab."""
import io
import uuid
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from src.core.turnos.calendario import ZONA_ARGENTINA


class MinisterioSaludMock:
    def autorizar_lote(self, lote_id: uuid.UUID, csv_contenido: bytes, cantidad_muestras: int) -> bytes:
        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=A4)
        fecha = datetime.now(ZONA_ARGENTINA).strftime("%d/%m/%Y %H:%M")

        pdf.setTitle(f"Autorizacion Ministerio - Lote {lote_id}")
        pdf.setFont("Helvetica-Bold", 16)
        pdf.drawString(50, 780, "Ministerio de Salud de la Nacion")
        pdf.setFont("Helvetica", 12)
        pdf.drawString(50, 755, "Autorizacion de exportacion de muestras biologicas a Corea")
        pdf.line(50, 745, 545, 745)

        pdf.setFont("Helvetica", 11)
        pdf.drawString(50, 715, f"Lote ID: {lote_id}")
        pdf.drawString(50, 695, f"Fecha de emision: {fecha} (ART)")
        pdf.drawString(50, 675, f"Cantidad de muestras autorizadas: {cantidad_muestras}")
        pdf.drawString(50, 645, "Estado: AUTORIZADO PARA ENVIO INTERNACIONAL (SIMULADO)")

        pdf.showPage()
        pdf.save()
        return buffer.getvalue()