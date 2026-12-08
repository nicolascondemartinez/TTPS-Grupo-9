"""PDF de la orden de extracción y del consentimiento informado (escenario "Sacar el turno").

El cliente dijo que tiene plantillas propias para los dos documentos y que nos las va a pasar.
Mientras tanto, el texto es provisorio. El consentimiento se imprime, se firma y se entrega en el
centro de extracción: no vuelve al sistema. Si el paciente es menor de edad, firma el padre, la madre
o el tutor.
"""
from dataclasses import dataclass
from datetime import date, datetime
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from src.core.common.pdf import CHICO as _CHICO
from src.core.common.pdf import GRIS, TINTA
from src.core.common.pdf import SECCION as _SECCION
from src.core.common.pdf import TEXTO as _TEXTO
from src.core.common.pdf import codigo_estudio as _codigo
from src.core.common.pdf import documento as _documento
from src.core.common.pdf import tabla_datos as _tabla_datos

from src.core.turnos.calendario import ZONA_ARGENTINA

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


@dataclass
class DatosTurno:
    """Lo que necesitan los PDF, ya sacado de la base (así se pueden probar sin base de datos)."""
    paciente: str          # "Apellido, Nombre"
    dni: str
    fecha_nacimiento: date
    estudio_id: str
    fecha_hora: datetime   # con zona horaria
    centro: str
    direccion: str


def es_menor(fecha_nacimiento: date, al_dia: date) -> bool:
    cumplidos = al_dia.year - fecha_nacimiento.year - ((al_dia.month, al_dia.day) < (fecha_nacimiento.month, fecha_nacimiento.day))
    return cumplidos < 18


def _fecha_larga(momento: datetime) -> str:
    local = momento.astimezone(ZONA_ARGENTINA)
    return f"{DIAS[local.weekday()]} {local.day} de {MESES[local.month - 1]} de {local.year}, {local:%H:%M} hs"


def generar_orden(datos: DatosTurno) -> bytes:
    """Orden de extracción: con qué datos se presenta el paciente en el centro."""
    contenido = [
        Paragraph("Paciente", _SECCION),
        _tabla_datos([
            ("Nombre", datos.paciente),
            ("DNI", datos.dni),
            ("Fecha de nacimiento", datos.fecha_nacimiento.strftime("%d/%m/%Y")),
        ]),
        Paragraph("Turno de extracción", _SECCION),
        _tabla_datos([
            ("Día y hora", _fecha_larga(datos.fecha_hora)),
            ("Centro", datos.centro),
            ("Dirección", datos.direccion),
            ("Estudio", f"Exoma clínico · {_codigo(datos.estudio_id)}"),
        ]),
        Paragraph("Indicaciones", _SECCION),
        Paragraph("• <b>No necesita ninguna preparación especial</b> (no hace falta ayuno).", _TEXTO),
        Paragraph("• Presentarse con DNI, esta orden y el consentimiento informado firmado.", _TEXTO),
        Paragraph("• Se extrae una muestra de sangre. El turno dura 15 minutos.", _TEXTO),
        Paragraph("• Si no puede asistir, cancele el turno desde el sistema y saque otro. "
                  "Con 5 inasistencias se pierde el pago del estudio.", _TEXTO),
        Spacer(1, 10 * mm),
        Paragraph(f"Código del estudio: {_codigo(datos.estudio_id)} · Documento generado por el sistema.", _CHICO),
    ]
    return _documento("Orden de extracción", contenido)


def generar_consentimiento(datos: DatosTurno) -> bytes:
    """Consentimiento informado para imprimir y firmar. Si el paciente es menor, firma su responsable."""
    menor = es_menor(datos.fecha_nacimiento, datos.fecha_hora.astimezone(ZONA_ARGENTINA).date())
    firmante = "Firma del padre, madre o tutor" if menor else "Firma del paciente"
    contenido = [
        _tabla_datos([
            ("Paciente", datos.paciente),
            ("DNI", datos.dni),
            ("Estudio", f"Exoma clínico · {_codigo(datos.estudio_id)}"),
        ]),
        Spacer(1, 4 * mm),
        Paragraph(
            ("Quien firma, en su carácter de padre, madre o tutor del paciente, declara" if menor else "Declaro")
            + " haber sido informado/a sobre el estudio de exoma clínico: un análisis del ADN obtenido a partir "
            "de una muestra de sangre, para buscar variantes genéticas relacionadas con la sospecha diagnóstica "
            "indicada por el médico tratante.", _TEXTO),
        Spacer(1, 2 * mm),
        Paragraph("Entiendo que:", _TEXTO),
        Paragraph("• La muestra se envía al exterior para su lectura, con la autorización del Ministerio de Salud.", _TEXTO),
        Paragraph("• El resultado puede ser positivo, negativo o mostrar variantes de significado incierto.", _TEXTO),
        Paragraph("• Si la muestra no es suficiente, puede ser necesario repetir la extracción sin costo.", _TEXTO),
        Paragraph("• Mis datos genéticos son confidenciales y solo los ven el médico tratante y el laboratorio.", _TEXTO),
        Spacer(1, 2 * mm),
        Paragraph("Habiendo comprendido la información, presto mi consentimiento para la realización del estudio.", _TEXTO),
        Spacer(1, 22 * mm),
        _firmas(firmante),
        Spacer(1, 10 * mm),
        Paragraph("Texto provisorio: se reemplaza por la plantilla del laboratorio. "
                  "Este documento se entrega firmado en el centro de extracción.", _CHICO),
    ]
    return _documento("Consentimiento informado", contenido)


def _firmas(firmante: str) -> Table:
    """Tres líneas para firmar, con un espacio entre cada una (las columnas 1 y 3 quedan vacías)."""
    tabla = Table([["", "", "", "", ""], [firmante, "", "Aclaración y DNI", "", "Fecha"]],
                  colWidths=[58 * mm, 8 * mm, 58 * mm, 8 * mm, 38 * mm])
    tabla.setStyle(TableStyle([
        ("LINEABOVE", (0, 1), (0, 1), 0.8, TINTA),
        ("LINEABOVE", (2, 1), (2, 1), 0.8, TINTA),
        ("LINEABOVE", (4, 1), (4, 1), 0.8, TINTA),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, 1), 9),
        ("TEXTCOLOR", (0, 1), (-1, 1), GRIS),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return tabla
