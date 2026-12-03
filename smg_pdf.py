"""Formato SMG de los informes PDF (reportlab): A4, Helvetica, navy en títulos, tablas con cabecera celeste,
logo y referencia arriba, pie «SMG · <ref>» con número de página.

Lo usan el informe de OT de Mantenimiento (main._mt_informe_pdf) y la resolución de horas compensables
(hs_comp_export). Cualquier cambio acá cambia los dos.
"""
import os
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

NAVY = colors.HexColor("#17365D")
FONDO_CABECERA = colors.HexColor("#E8EEF5")
BORDE = colors.HexColor("#CBD5E1")
GRIS = colors.HexColor("#64748B")

MARGEN = 17 * mm
ANCHO_UTIL = A4[0] - 2 * MARGEN

_base = getSampleStyleSheet()
NORMAL = ParagraphStyle("OTNormal", parent=_base["BodyText"], fontName="Helvetica", fontSize=8.5,
                        leading=11.5, spaceAfter=2, wordWrap="LTR")
SMALL = ParagraphStyle("OTSmall", parent=NORMAL, fontSize=7.5, leading=9.5)
TITULO = ParagraphStyle("OTTitulo", parent=_base["Title"], fontName="Helvetica-Bold", fontSize=17,
                        leading=21, textColor=NAVY, alignment=TA_CENTER, spaceAfter=8)
SECCION = ParagraphStyle("OTSeccion", parent=_base["Heading2"], fontName="Helvetica-Bold", fontSize=10.5,
                         leading=13, textColor=NAVY, spaceBefore=9, spaceAfter=5, keepWithNext=True)
ETIQUETA = ParagraphStyle("OTEtiqueta", parent=SMALL, fontName="Helvetica-Bold")
SMALL_NUM = ParagraphStyle("SMGSmallNum", parent=SMALL, alignment=TA_RIGHT)
ETIQUETA_NUM = ParagraphStyle("SMGEtiquetaNum", parent=ETIQUETA, alignment=TA_RIGHT)


def parrafo(valor, estilo=NORMAL):
    """Texto escapado, con saltos de línea; vacío → «—»."""
    if valor is None or valor == "":
        valor = "—"
    texto = escape(str(valor)).replace("\r\n", "\n").replace("\n", "<br/>")
    return Paragraph(texto, estilo)


def tabla(filas, anchos=None, encabezado=True):
    """Tabla SMG: cabecera #E8EEF5 en navy (si encabezado), grilla #CBD5E1."""
    if not filas:
        return parrafo("Sin registros.", SMALL)
    t = Table(filas, colWidths=anchos, repeatRows=1 if encabezado else 0, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), FONDO_CABECERA) if encabezado else ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("TEXTCOLOR", (0, 0), (-1, 0), NAVY),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.35, BORDE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def numero(v, decimales=2):
    """Formato argentino: 1.234,56."""
    try:
        return f"{float(v):,.{decimales}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return "—" if v is None else str(v)


def encabezado_pagina(titulo_derecha, referencia_pie, logo_path=None, marca_agua=None):
    """Callback onPage: logo a la izquierda, referencia a la derecha, línea divisoria, pie con página.
    marca_agua: texto en diagonal sobre cada página (p. ej. «ANULADA»); None = sin marca."""
    def dibujar(pdf, doc):
        if logo_path and os.path.isfile(logo_path):
            pdf.drawImage(logo_path, MARGEN, A4[1] - 15 * mm, width=34 * mm, height=12 * mm,
                          preserveAspectRatio=True, anchor="sw", mask="auto")
        pdf.setFont("Helvetica-Bold", 9)
        pdf.setFillColor(NAVY)
        pdf.drawRightString(A4[0] - MARGEN, A4[1] - 11 * mm, titulo_derecha)
        pdf.setStrokeColor(BORDE)
        pdf.line(MARGEN, A4[1] - 18 * mm, A4[0] - MARGEN, A4[1] - 18 * mm)
        pdf.setFont("Helvetica", 7)
        pdf.setFillColor(GRIS)
        pdf.drawString(MARGEN, 9 * mm, referencia_pie)
        pdf.drawRightString(A4[0] - MARGEN, 9 * mm, f"Página {doc.page}")
        if marca_agua:
            pdf.saveState()
            pdf.setFont("Helvetica-Bold", 90)
            pdf.setFillColor(colors.Color(0.86, 0.15, 0.15, alpha=0.12))
            pdf.translate(A4[0] / 2, A4[1] / 2)
            pdf.rotate(45)
            pdf.drawCentredString(0, -30, marca_agua)
            pdf.restoreState()
    return dibujar


def documento(salida, titulo_pdf):
    """SimpleDocTemplate A4 con los márgenes SMG (deja lugar a la cabecera y el pie)."""
    return SimpleDocTemplate(salida, pagesize=A4, leftMargin=MARGEN, rightMargin=MARGEN,
                             topMargin=25 * mm, bottomMargin=16 * mm, title=titulo_pdf, author="SMG")
