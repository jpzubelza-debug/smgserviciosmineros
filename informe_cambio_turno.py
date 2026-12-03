# -*- coding: utf-8 -*-
"""
Informe de Cambio de Turno — PDF + Excel, con el formato "Informe OT".

Emite el informe de UNA fecha de movimiento para UN centro de costo, tomando los
datos de la vista Tarja general › Próximos movimientos, con la columna
"Permanecen" ya agrupada por rol.

Referencia de estilo: Doc_Mantenimiento/informes/{numero}.pdf  (_mt_informe_pdf)
    azul corporativo  #17365D
    borde de tablas   #CBD5E1
    relleno encabezado#E8EEF5
    texto de valores  #404040
    pie               #76849A

Uso:
    python informe_cambio_turno.py             # genera la muestra con DATOS_DEMO
    from informe_cambio_turno import generar_pdf, generar_xlsx
    generar_pdf(datos, "CT-107-20261202.pdf")   # destino: ruta o archivo en memoria (BytesIO)
    generar_xlsx(datos, "CT-107-20261202.xlsx")

Los datos reales los arma tarja_cambio_turno.armar(); el endpoint es
GET /api/tarja/cambio-turno/{cc_id}/{fecha}?formato=pdf|xlsx (main.py). Se genera en cada
descarga y no se guarda: la tarja se sigue editando.

DNI: cada persona lleva la clave "dni". Si viene None y demo=True se dibuja el
marcador «dni»; en producción, si el operador no tiene DNI cargado, va "—".
"""

import os
import unicodedata
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageBreak,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)

from smg_pdf import BORDE, FONDO_CABECERA as HDR_FILL, NAVY as AZUL

# --------------------------------------------------------------------------
# Paleta: azul, borde y encabezado son los del informe de OT (smg_pdf); el resto, propios.
# --------------------------------------------------------------------------
TXT       = colors.HexColor("#404040")
MUTED     = colors.HexColor("#76849A")
ALERTA    = colors.HexColor("#FFF8E6")
ALERTA_LN = colors.HexColor("#F0DCA8")

# Mismo logo que el informe de OT (main.MEMBRETE_LOGO_PATH).
LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Imagenes", "09-smg.png")
SIN_ROL = "Sin asignar"
LEYENDA_PIE = "Informe emitido desde Sistema de Gestion Integral SMG S.R.L."

MARGEN_X   = 18 * mm
MARGEN_SUP = 28 * mm
MARGEN_INF = 18 * mm
ANCHO_UTIL = A4[0] - 2 * MARGEN_X

_ss = getSampleStyleSheet()
EST = {
    "titulo":  ParagraphStyle("titulo", parent=_ss["Title"], fontName="Helvetica-Bold",
                              fontSize=17, leading=21, textColor=AZUL, alignment=TA_CENTER,
                              spaceAfter=10),
    "seccion": ParagraphStyle("seccion", fontName="Helvetica-Bold", fontSize=11.5,
                              leading=14, textColor=AZUL, spaceBefore=11, spaceAfter=5),
    "celda":   ParagraphStyle("celda", fontName="Helvetica", fontSize=7.8, leading=9.6,
                              textColor=TXT),
    "celdaB":  ParagraphStyle("celdaB", fontName="Helvetica-Bold", fontSize=7.8, leading=9.6,
                              textColor=TXT),
    "hdr":     ParagraphStyle("hdr", fontName="Helvetica-Bold", fontSize=7.4, leading=9,
                              textColor=AZUL),
    "label":   ParagraphStyle("label", fontName="Helvetica-Bold", fontSize=8.2, leading=10.5,
                              textColor=TXT),
    "valor":   ParagraphStyle("valor", fontName="Helvetica", fontSize=8.2, leading=10.5,
                              textColor=TXT),
    "nota":    ParagraphStyle("nota", fontName="Helvetica", fontSize=7.4, leading=9.5,
                              textColor=MUTED, spaceBefore=3),
}

PLACEHOLDER_DNI = "«dni»"   # sólo en muestras (demo=True)


# --------------------------------------------------------------------------
# Agrupación por rol  —  misma regla que la vista Próximos movimientos
# --------------------------------------------------------------------------
def rol_efectivo(p):
    """Rol asignado; si el operador está 'Sin asignar', el rol elegido en el combo."""
    return p.get("rol") or p.get("rol_seleccionado") or SIN_ROL


def _orden(texto):
    """Clave de orden parecida a localeCompare('es') de la pantalla: sin tildes ni mayúsculas."""
    s = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()


def vigencia(datos):
    """«del 02/12 al 09/12», o «desde el 02/12 en adelante» si no hay otro cambio en el rango."""
    if datos["vigencia_hasta"] == "en adelante":
        return "desde el %s en adelante" % datos["vigencia_desde"]
    return "del %s al %s" % (datos["vigencia_desde"], datos["vigencia_hasta"])


def foto_vigente(grupos):
    """Dotación que queda en obra desde esta fecha hasta el próximo movimiento.

    Es permanecen + ingresan de cada rol: los que bajan hoy ya no cuentan, y los
    que suben hoy sí. El total debe dar la dotación al cierre del día.
    Devuelve [(rol, [(persona, origen), ...]), ...] ordenado por rol y apellido.
    """
    foto = []
    for g in grupos:
        gente = [(p, "En obra") for p in g["permanecen"]]
        gente += [(m["sube"], "Ingresa") for m in g["movs"] if m.get("sube")]
        if not gente:
            continue
        gente.sort(key=lambda x: _orden(x[0]["nombre"]))
        foto.append((g["rol"], gente))
    return foto


def agrupar_por_rol(movimientos, permanecen):
    grupos = {}

    def get(rol):
        if rol not in grupos:
            grupos[rol] = {"rol": rol, "movs": [], "permanecen": []}
        return grupos[rol]

    for m in movimientos:
        get(m["rol"])["movs"].append(m)
    for p in permanecen:
        get(rol_efectivo(p))["permanecen"].append(p)

    # Alfabético como la pantalla; «Sin asignar» siempre al final.
    return sorted(grupos.values(), key=lambda g: (g["rol"] == SIN_ROL, _orden(g["rol"])))


# --------------------------------------------------------------------------
# Helpers de dibujo
# --------------------------------------------------------------------------
def _dni(p, demo):
    v = p.get("dni")
    if v:
        return str(v)
    return PLACEHOLDER_DNI if demo else "—"


def _sin_par_txt(datos):
    """«3», o «25 (24 sin rol asignado)» si hay movimientos que no se emparejaron por falta de rol."""
    n = datos.get("sin_rol") or 0
    return "%d (%d sin rol asignado)" % (datos["sin_par"], n) if n else str(datos["sin_par"])


def _P(texto, estilo="celda"):
    # Escapado: un nombre con «&» o «<» rompería el marcado de reportlab.
    return Paragraph(escape(str(texto)), EST[estilo])


def _tabla(filas, anchos, encabezado=True, resaltar=None, alinear_der=(),
           compacto=False):
    """Tabla con el estilo del informe de OT."""
    pad = 2.4 if compacto else 3.5
    t = Table(filas, colWidths=anchos, repeatRows=1 if encabezado else 0)
    cmds = [
        ("GRID",        (0, 0), (-1, -1), 0.4, BORDE),
        ("VALIGN",      (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING",  (0, 0), (-1, -1), pad),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    if encabezado:
        cmds.append(("BACKGROUND", (0, 0), (-1, 0), HDR_FILL))
    for c in alinear_der:
        cmds.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
    for i in (resaltar or []):
        cmds.append(("BACKGROUND", (0, i), (-1, i), ALERTA))
        cmds.append(("LINEBEFORE", (0, i), (0, i), 1.6, ALERTA_LN))
    t.setStyle(TableStyle(cmds))
    return t


def _encabezado_pie(datos):
    """Callback de página: logo + título corto arriba, numeración abajo."""
    def dibujar(canvas, doc):
        canvas.saveState()
        ancho, alto = A4
        # --- encabezado
        if os.path.exists(LOGO):
            canvas.drawImage(LOGO, MARGEN_X, alto - 22 * mm, width=26 * mm, height=13 * mm,
                             mask="auto", preserveAspectRatio=True, anchor="sw")
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(AZUL)
        canvas.drawRightString(ancho - MARGEN_X, alto - 15 * mm,
                               "INFORME DE CAMBIO DE TURNO %s" % datos["numero"])
        canvas.setStrokeColor(BORDE)
        canvas.setLineWidth(0.8)
        canvas.line(MARGEN_X, alto - 24 * mm, ancho - MARGEN_X, alto - 24 * mm)
        # --- pie
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(MARGEN_X, 12 * mm, "SMG · %s" % datos["numero"])
        canvas.drawCentredString(ancho / 2, 12 * mm, LEYENDA_PIE)
        canvas.drawRightString(ancho - MARGEN_X, 12 * mm, "Página %d" % doc.page)
        canvas.restoreState()
    return dibujar


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------
def generar_pdf(datos, destino, demo=False):
    grupos = agrupar_por_rol(datos["movimientos"], datos["permanecen"])
    hist = []

    doc = BaseDocTemplate(destino, pagesize=A4,
                          leftMargin=MARGEN_X, rightMargin=MARGEN_X,
                          topMargin=MARGEN_SUP, bottomMargin=MARGEN_INF,
                          title="Informe de cambio de turno %s" % datos["numero"],
                          author="SMG Servicios Mineros")
    frame = Frame(MARGEN_X, MARGEN_INF, ANCHO_UTIL,
                  A4[1] - MARGEN_SUP - MARGEN_INF, id="cuerpo")
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame],
                                       onPage=_encabezado_pie(datos))])

    hist.append(Paragraph("INFORME DE CAMBIO DE TURNO", EST["titulo"]))
    if demo:
        hist.append(Paragraph(
            "Muestra de formato. La columna DNI se completa desde el maestro de "
            "operadores; aquí va con marcador «dni».", EST["nota"]))

    # ---------------- 1. Datos generales ----------------
    hist.append(Paragraph("Datos generales", EST["seccion"]))
    cc = "%s - %s" % (datos["cc_codigo"], datos["cc_nombre"])
    pares = [
        ("Fecha de cambio", datos["fecha_label"], "Número", datos["numero"]),
        ("Centro de costo", cc, "Régimen", datos["regimen"]),
        ("Dotación al cierre", str(datos["dotacion"]), "Cruce del día", str(datos["cruce"])),
        ("Ingresan", str(datos["ingresan"]), "Salen", str(datos["salen"])),
        ("Movimientos sin par", _sin_par_txt(datos), "Emitido",
         "%s · %s" % (datos["generado_en"], datos["generado_por"])),
    ]
    filas = [[_P(a, "label"), _P(b, "valor"), _P(c, "label"), _P(d, "valor")]
             for a, b, c, d in pares]
    t = Table(filas, colWidths=[ANCHO_UTIL * .17, ANCHO_UTIL * .41,
                                ANCHO_UTIL * .15, ANCHO_UTIL * .27])
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, BORDE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    hist.append(t)

    # ---------------- 2. Resumen por rol ----------------
    hist.append(Paragraph("Resumen por rol", EST["seccion"]))
    filas = [[_P("Rol", "hdr"), _P("Ingresan", "hdr"), _P("Salen", "hdr"),
              _P("Permanecen", "hdr"), _P("Dotación al cierre", "hdr")]]
    ti = ts = tp = tq = 0
    for g in grupos:
        ing = sum(1 for m in g["movs"] if m.get("sube"))
        sal = sum(1 for m in g["movs"] if m.get("baja"))
        per = len(g["permanecen"])
        queda = per + ing
        ti, ts, tp, tq = ti + ing, ts + sal, tp + per, tq + queda
        filas.append([_P(g["rol"], "celdaB"), _P(ing), _P(sal), _P(per), _P(queda, "celdaB")])
    filas.append([_P("TOTAL", "celdaB"), _P(ti, "celdaB"), _P(ts, "celdaB"),
                  _P(tp, "celdaB"), _P(tq, "celdaB")])
    anchos = [ANCHO_UTIL * .40] + [ANCHO_UTIL * .15] * 4
    t = _tabla(filas, anchos, alinear_der=(1, 2, 3, 4))
    t.setStyle(TableStyle([("BACKGROUND", (0, len(filas) - 1), (-1, len(filas) - 1), HDR_FILL)]))
    hist.append(t)
    hist.append(Paragraph(
        "Dotación al cierre = permanecen + ingresan. El total debe coincidir con la "
        "dotación del día informada por la Tarja (%d)." % datos["dotacion"], EST["nota"]))

    # ---------------- 3. Ingresan ----------------
    hist.append(Paragraph("Ingresan al turno (%d)" % datos["ingresan"], EST["seccion"]))
    filas = [[_P(h, "hdr") for h in ("Legajo", "DNI", "Apellido y nombre", "Rol",
                                     "Hasta", "Días", "Destino al salir", "Reemplaza a")]]
    for g in grupos:
        for m in g["movs"]:
            s = m.get("sube")
            if not s:
                continue
            b = m.get("baja")
            filas.append([
                _P(s["legajo"], "celdaB"), _P(_dni(s, demo)), _P(s["nombre"]),
                _P(rol_efectivo(s)), _P(s.get("hasta", "—")),
                _P(s.get("dias", "—")), _P(s.get("destino", "—")),
                _P("%s %s" % (b["legajo"], b["nombre"]) if b else "— sin par"),
            ])
    hist.append(_tabla(filas, [ANCHO_UTIL * w for w in
                               (.075, .095, .225, .135, .075, .055, .145, .195)]))

    # ---------------- 4. Salen ----------------
    hist.append(Paragraph("Salen del turno (%d)" % datos["salen"], EST["seccion"]))
    filas = [[_P(h, "hdr") for h in ("Legajo", "DNI", "Apellido y nombre", "Rol",
                                     "Días en obra", "Destino", "Reemplazado por")]]
    resaltar = []
    for g in grupos:
        for m in g["movs"]:
            b = m.get("baja")
            if not b:
                continue
            s = m.get("sube")
            if not s:
                resaltar.append(len(filas))
            filas.append([
                _P(b["legajo"], "celdaB"), _P(_dni(b, demo)), _P(b["nombre"]),
                _P(rol_efectivo(b)), _P(b.get("en_obra", "—")),
                _P(b.get("destino", "—")),
                _P("%s %s" % (s["legajo"], s["nombre"])) if s else
                _P("SIN REEMPLAZO", "celdaB"),
            ])
    hist.append(_tabla(filas, [ANCHO_UTIL * w for w in
                               (.08, .10, .245, .145, .085, .155, .19)], resaltar=resaltar))

    # ---------------- 5. Permanecen ----------------
    total_perm = sum(len(g["permanecen"]) for g in grupos)
    hist.append(Paragraph("Permanecen en obra (%d)" % total_perm, EST["seccion"]))
    filas = [[_P(h, "hdr") for h in ("Rol", "Legajo", "DNI", "Apellido y nombre", "Hasta")]]
    sep = []
    for g in grupos:
        if not g["permanecen"]:
            continue
        sep.append(len(filas))
        for i, p in enumerate(sorted(g["permanecen"], key=lambda x: _orden(x["nombre"]))):
            filas.append([
                _P(g["rol"], "celdaB") if i == 0 else _P(""),
                _P(p["legajo"], "celdaB"), _P(_dni(p, demo)),
                _P(p["nombre"]), _P(p.get("hasta", "—")),
            ])
    t = _tabla(filas, [ANCHO_UTIL * w for w in (.22, .09, .12, .40, .17)])
    t.setStyle(TableStyle([("LINEABOVE", (0, i), (-1, i), 0.9, BORDE) for i in sep]))
    hist.append(t)

    # ---------------- 6. Sin par ----------------
    sin_par = [(g, m) for g in grupos for m in g["movs"]
               if not m.get("sube") or not m.get("baja")]
    if sin_par:
        hist.append(Paragraph("Movimientos sin par (%d)" % len(sin_par), EST["seccion"]))
        filas = [[_P(h, "hdr") for h in ("Rol", "Tipo", "Legajo", "DNI",
                                         "Apellido y nombre", "Detalle")]]
        for g, m in sin_par:
            if m.get("baja") and not m.get("sube"):
                p, tipo = m["baja"], ("Egreso" if m["baja"].get("egreso") else "Baja")
                det = "Sale a %s sin reemplazo · %s d en obra" % (
                    p.get("destino", "—"), p.get("en_obra", "—"))
            else:
                p, tipo = m["sube"], "Alta"
                det = "Ingresa sin relevo asignado"
            filas.append([_P(g["rol"], "celdaB"), _P(tipo, "celdaB"), _P(p["legajo"]),
                          _P(_dni(p, demo)), _P(p["nombre"]), _P(det)])
        hist.append(_tabla(filas, [ANCHO_UTIL * w for w in
                                   (.18, .09, .08, .11, .26, .28)],
                           resaltar=list(range(1, len(filas)))))

    # ---------------- 8. Foto del turno (última sección, hoja propia) ------
    hist.append(PageBreak())
    foto = foto_vigente(grupos)
    total_foto = sum(len(gente) for _, gente in foto)
    hist.append(Paragraph(
        "Foto del turno — %s (%d operadores)" % (vigencia(datos), total_foto),
        EST["seccion"]))
    hasta_txt = ("del %s" % datos["vigencia_hasta"] if datos["vigencia_hasta"] != "en adelante"
                 else "(no hay otro cambio en el rango consultado)")
    hist.append(Paragraph(
        "Dotación que queda en obra tras este cambio y hasta el próximo movimiento "
        "%s. Son los que permanecen más los que ingresan hoy." % hasta_txt,
        EST["nota"]))
    filas = [[_P(h, "hdr") for h in ("Rol en el turno", "Legajo", "DNI", "Operador",
                                     "Origen", "Hasta")]]
    sep = []
    for rol, gente in foto:
        sep.append(len(filas))
        for i, (p, origen) in enumerate(gente):
            # El rol va en cada fila (el rol con el que cumple el período); la primera del grupo lleva el total.
            filas.append([
                _P("%s (%d)" % (rol, len(gente)), "celdaB") if i == 0 else _P(rol),
                _P(p["legajo"], "celdaB"), _P(_dni(p, demo)), _P(p["nombre"]),
                _P(origen), _P(p.get("hasta", "—")),
            ])
    t = _tabla(filas, [ANCHO_UTIL * w for w in (.235, .085, .105, .345, .11, .12)],
               compacto=True)
    t.setStyle(TableStyle([("LINEABOVE", (0, i), (-1, i), 0.9, BORDE) for i in sep]))
    hist.append(t)

    # ---------------- 9. Firmas ----------------
    firmas = Table(
        [[_P("", "celda"), _P("", "celda"), _P("", "celda")],
         [_P("Jefe de Obra", "celdaB"), _P("Supervisor de turno", "celdaB"),
          _P("Recursos Humanos", "celdaB")]],
        colWidths=[ANCHO_UTIL / 3.0] * 3, rowHeights=[24, 12])
    firmas.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, BORDE),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 1), (-1, 1), 2),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 0),
    ]))
    hist.append(KeepTogether([Spacer(1, 9), firmas]))

    doc.build(hist)
    return destino


# --------------------------------------------------------------------------
# Excel
# --------------------------------------------------------------------------
def generar_xlsx(datos, destino, demo=False):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    grupos = agrupar_por_rol(datos["movimientos"], datos["permanecen"])

    f_titulo = Font(name="Calibri", size=14, bold=True, color="17365D")
    f_sec    = Font(name="Calibri", size=11, bold=True, color="17365D")
    f_hdr    = Font(name="Calibri", size=9,  bold=True, color="17365D")
    f_lbl    = Font(name="Calibri", size=9,  bold=True, color="404040")
    f_txt    = Font(name="Calibri", size=9,  color="404040")
    fill_hdr = PatternFill("solid", fgColor="E8EEF5")
    fill_alert = PatternFill("solid", fgColor="FFF8E6")
    thin = Side(style="thin", color="CBD5E1")
    box  = Border(left=thin, right=thin, top=thin, bottom=thin)
    top  = Alignment(vertical="top", wrap_text=True)

    wb = Workbook()

    # ============ hoja 1: Informe (misma estructura que el PDF) ============
    ws = wb.active
    ws.title = "Cambio de turno"
    ws.sheet_view.showGridLines = False
    r = 1

    def seccion(txt):
        nonlocal r
        r += 1
        ws.cell(r, 1, txt).font = f_sec
        r += 1

    def encabezados(cols):
        nonlocal r
        for i, h in enumerate(cols, start=1):
            c = ws.cell(r, i, h)
            c.font, c.fill, c.border, c.alignment = f_hdr, fill_hdr, box, top
        r += 1

    def fila(vals, alerta=False):
        nonlocal r
        for i, v in enumerate(vals, start=1):
            c = ws.cell(r, i, v)
            c.font, c.border, c.alignment = f_txt, box, top
            if alerta:
                c.fill = fill_alert
        r += 1

    ws.cell(r, 1, "INFORME DE CAMBIO DE TURNO").font = f_titulo
    r += 1
    ws.cell(r, 1, "SMG · %s" % datos["numero"]).font = f_txt
    r += 1

    seccion("Datos generales")
    for k, v in [
        ("Fecha de cambio", datos["fecha_label"]),
        ("Centro de costo", "%s - %s" % (datos["cc_codigo"], datos["cc_nombre"])),
        ("Régimen", datos["regimen"]),
        ("Dotación al cierre", datos["dotacion"]),
        ("Cruce del día", datos["cruce"]),
        ("Ingresan", datos["ingresan"]),
        ("Salen", datos["salen"]),
        ("Movimientos sin par", _sin_par_txt(datos)),
        ("Emitido", "%s · %s" % (datos["generado_en"], datos["generado_por"])),
    ]:
        ws.cell(r, 1, k).font = f_lbl
        ws.cell(r, 1).border = box
        ws.cell(r, 2, v).font = f_txt
        ws.cell(r, 2).border = box
        r += 1

    seccion("Resumen por rol")
    encabezados(["Rol", "Ingresan", "Salen", "Permanecen", "Dotación al cierre"])
    ti = ts = tp = tq = 0
    for g in grupos:
        ing = sum(1 for m in g["movs"] if m.get("sube"))
        sal = sum(1 for m in g["movs"] if m.get("baja"))
        per = len(g["permanecen"])
        ti, ts, tp, tq = ti + ing, ts + sal, tp + per, tq + per + ing
        fila([g["rol"], ing, sal, per, per + ing])
    fila(["TOTAL", ti, ts, tp, tq])
    for i in range(1, 6):
        ws.cell(r - 1, i).font = f_hdr
        ws.cell(r - 1, i).fill = fill_hdr

    seccion("Ingresan al turno (%d)" % datos["ingresan"])
    encabezados(["Legajo", "DNI", "Apellido y nombre", "Rol", "Hasta", "Días",
                 "Destino al salir", "Reemplaza a"])
    for g in grupos:
        for m in g["movs"]:
            s = m.get("sube")
            if not s:
                continue
            b = m.get("baja")
            fila([s["legajo"], _dni(s, demo), s["nombre"], rol_efectivo(s),
                  s.get("hasta", ""), s.get("dias", ""), s.get("destino", ""),
                  ("%s %s" % (b["legajo"], b["nombre"])) if b else "— sin par"])

    seccion("Salen del turno (%d)" % datos["salen"])
    encabezados(["Legajo", "DNI", "Apellido y nombre", "Rol", "Días en obra",
                 "Destino", "Reemplazado por"])
    for g in grupos:
        for m in g["movs"]:
            b = m.get("baja")
            if not b:
                continue
            s = m.get("sube")
            fila([b["legajo"], _dni(b, demo), b["nombre"], rol_efectivo(b),
                  b.get("en_obra", ""), b.get("destino", ""),
                  ("%s %s" % (s["legajo"], s["nombre"])) if s else "SIN REEMPLAZO"],
                 alerta=not s)

    total_perm = sum(len(g["permanecen"]) for g in grupos)
    seccion("Permanecen en obra (%d)" % total_perm)
    encabezados(["Rol", "Legajo", "DNI", "Apellido y nombre", "Hasta"])
    for g in grupos:
        for i, p in enumerate(sorted(g["permanecen"], key=lambda x: _orden(x["nombre"]))):
            fila([g["rol"] if i == 0 else "", p["legajo"], _dni(p, demo),
                  p["nombre"], p.get("hasta", "")])

    foto = foto_vigente(grupos)
    total_foto = sum(len(gente) for _, gente in foto)
    seccion("Foto del turno — %s (%d operadores)" % (vigencia(datos), total_foto))
    encabezados(["Rol en el turno", "Legajo", "DNI", "Operador", "Origen", "Hasta"])
    for rol, gente in foto:
        for i, (p, origen) in enumerate(gente):
            fila(["%s (%d)" % (rol, len(gente)) if i == 0 else rol,
                  p["legajo"], _dni(p, demo), p["nombre"], origen,
                  p.get("hasta", "")])

    for col, w in zip("ABCDEFGH", (26, 14, 34, 22, 14, 10, 20, 26)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A4"
    r += 1
    ws.cell(r, 1, LEYENDA_PIE).font = Font(name="Calibri", size=8, italic=True, color="76849A")

    # ============ hoja 3: Foto del turno (plana, filtrable) ============
    wf = wb.create_sheet("Foto del turno")
    cols_f = ["Rol en el turno", "Legajo", "DNI", "Operador", "Origen", "Hasta",
              "Vigente desde", "Vigente hasta", "CC código"]
    for i, h in enumerate(cols_f, start=1):
        c = wf.cell(1, i, h)
        c.font, c.fill, c.border = f_hdr, fill_hdr, box
    fr = 2
    for rol, gente in foto:
        for p, origen in gente:
            vals = [rol, p["legajo"], _dni(p, demo), p["nombre"], origen,
                    p.get("hasta", ""), datos["vigencia_desde"],
                    datos["vigencia_hasta"], datos["cc_codigo"]]
            for i, v in enumerate(vals, start=1):
                c = wf.cell(fr, i, v)
                c.font, c.border = f_txt, box
            fr += 1
    for col, w in zip("ABCDEFGHI", (24, 9, 13, 32, 12, 10, 14, 14, 10)):
        wf.column_dimensions[col].width = w
    wf.freeze_panes = "A2"
    wf.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(cols_f)), fr - 1)

    # ============ hoja 2: Datos (plano, para tablas dinámicas) ============
    wd = wb.create_sheet("Datos")
    cols = ["Fecha", "CC código", "CC nombre", "Movimiento", "Rol", "Legajo", "DNI",
            "Apellido y nombre", "Hasta", "Días", "Destino", "Días en obra",
            "Contraparte", "Sin par"]
    for i, h in enumerate(cols, start=1):
        c = wd.cell(1, i, h)
        c.font, c.fill, c.border = f_hdr, fill_hdr, box
    rr = 2

    def plano(tipo, p, rol, **kw):
        nonlocal rr
        vals = [datos["fecha"], datos["cc_codigo"], datos["cc_nombre"], tipo, rol,
                p["legajo"], _dni(p, demo), p["nombre"],
                kw.get("hasta", p.get("hasta", "")), kw.get("dias", p.get("dias", "")),
                kw.get("destino", p.get("destino", "")),
                kw.get("en_obra", p.get("en_obra", "")),
                kw.get("contraparte", ""), "Sí" if kw.get("sin_par") else "No"]
        for i, v in enumerate(vals, start=1):
            c = wd.cell(rr, i, v)
            c.font, c.border = f_txt, box
        rr += 1

    for g in grupos:
        for m in g["movs"]:
            s, b = m.get("sube"), m.get("baja")
            if s:
                plano("INGRESA", s, g["rol"],
                      contraparte="%s %s" % (b["legajo"], b["nombre"]) if b else "",
                      sin_par=not b)
            if b:
                plano("SALE", b, g["rol"],
                      contraparte="%s %s" % (s["legajo"], s["nombre"]) if s else "",
                      sin_par=not s)
        for p in g["permanecen"]:
            plano("PERMANECE", p, g["rol"])

    for col, w in zip("ABCDEFGHIJKLMN", (12, 10, 38, 13, 22, 9, 13, 32, 10, 8, 18, 13, 26, 9)):
        wd.column_dimensions[col].width = w
    wd.freeze_panes = "A2"
    wd.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(cols)), rr - 1)

    # Pie de página al imprimir, en todas las hojas: leyenda al centro y número de página a la derecha.
    for hoja in wb.worksheets:
        hoja.oddFooter.left.text = "SMG · %s" % datos["numero"]
        hoja.oddFooter.center.text = LEYENDA_PIE
        hoja.oddFooter.right.text = "Página &P de &N"
        for parte in (hoja.oddFooter.left, hoja.oddFooter.center, hoja.oddFooter.right):
            parte.size, parte.color = 8, "76849A"
    wb.save(destino)
    return destino


# --------------------------------------------------------------------------
# DATOS DE MUESTRA — mié 02/12/2026, CC 107 (tal cual los muestra la Tarja)
# --------------------------------------------------------------------------
def _S(lg, nm, rol=None, sel=None):
    return {"legajo": lg, "nombre": nm, "rol": rol, "rol_seleccionado": sel,
            "dni": None, "hasta": "16/12", "dias": 15, "destino": "D (Descanso)"}


def _B(lg, nm, rol, dias, sel=None, destino="D (Descanso)", egreso=False):
    return {"legajo": lg, "nombre": nm, "rol": rol, "rol_seleccionado": sel,
            "dni": None, "en_obra": dias, "destino": destino, "egreso": egreso}


def _P_(lg, nm, rol, hasta, sel=None):
    return {"legajo": lg, "nombre": nm, "rol": rol, "rol_seleccionado": sel,
            "dni": None, "hasta": hasta}


DATOS_DEMO = {
    "numero": "CT-107-20261202",
    "fecha": "2026-12-02",
    "fecha_label": "miércoles 02/12/2026",
    "cc_codigo": "107",
    "cc_nombre": "CONSTRUCCIÓN DE POZAS EXAR, UTE SMG-AB-BSD",
    "regimen": "Rotativos",
    "vigencia_desde": "02/12",          # esta fecha de cambio
    "vigencia_hasta": "09/12",          # próxima fecha de cambio del mismo CC
    "dotacion": 39, "cruce": 58,
    "ingresan": 16, "salen": 19, "sin_par": 3,
    "generado_en": "2026-12-02 22:35", "generado_por": "ZJ",
    "movimientos": [
        {"rol": "Camión Regador", "sube": _S(518, "SALVA CAMILO DAMIAN", "Camión Regador"),
         "baja": _B(1002, "APARICIO ESTEBAN CRISTIAN", "Camión Regador", 15)},
        {"rol": "Camión Regador", "sube": _S(1036, "TOLEDO FABIAN ALFREDO", "Camión Regador"),
         "baja": _B(1006, "CAUCOTA DAVID", "Camión Regador", 15)},
        {"rol": "Camión Regador", "sube": _S(1040, "TORRES FRANCO GABRIEL", "Camión Regador"),
         "baja": _B(533, "QUISPE GABRIEL CRISPIN", "Camión Regador", 8)},
        {"rol": "Camión Volcador", "sube": _S(515, "COCA SOCOMPE HUGO VICTOR", "Camión Volcador"),
         "baja": _B(1045, "CRUZ ALBERTO", "Camión Volcador", 15)},
        {"rol": "Camión Volcador", "sube": _S(512, "CRUZ WALTER", "Camión Volcador"),
         "baja": _B(1012, "FARFAN ANGELO EMANUEL", "Camión Volcador", 15)},
        {"rol": "Camión Volcador", "sube": _S(1030, "GUTIERREZ MARIO DARIO", "Camión Volcador"),
         "baja": _B(330, "GUARI ARISTIDES GUSTAVO", "Camión Volcador", 15)},
        {"rol": "Camión Volcador", "sube": _S(508, "LUNA ANGEL RODRIGO", "Camión Volcador"),
         "baja": _B(520, "LIQUIN EMILIO FRANCISCO", "Camión Volcador", 15)},
        {"rol": "Camión Volcador", "sube": _S(1019, "MAMANI LOPEZ SERGIO", "Camión Volcador"),
         "baja": _B(1032, "MECHULAN BRUNO IGNACIO", "Camión Volcador", 22)},
        {"rol": "Camión Volcador", "sube": None,
         "baja": _B(1029, "ZABALA JOSE LUIS", "Camión Volcador", 8,
                    destino="BAJA (Baja/Renuncia)", egreso=True)},
        {"rol": "Cargas Peligrosas", "sube": _S(1033, "JURADO JULIO AGUSTIN", "Cargas Peligrosas"),
         "baja": _B(1013, "FLORES ALEX MAXIMILIANO", "Cargas Peligrosas", 15)},
        {"rol": "Excavadora", "sube": _S(450, "SANCHEZ ANTONIO ISMAEL", None, "Excavadora"),
         "baja": _B(335, "ALANCAY HECTOR ANDRES", "Excavadora", 15)},
        {"rol": "Excavadora", "sube": _S(511, "SORUCO OMAR ELBER", "Excavadora"),
         "baja": _B(560, "QUISPE JOSE FABRICIO", "Excavadora", 15)},
        {"rol": "Motoniveladora", "sube": _S(1005, "CARABAJAL ANGEL CLEMENTE", "Motoniveladora"),
         "baja": _B(1047, "GONZALES LUIS ALBERTO", "Motoniveladora", 15)},
        {"rol": "Pala Cargadora", "sube": _S(513, "ARANCIBIA JAIRO MARTIN", None, "Pala Cargadora"),
         "baja": _B(1003, "ALANCAY RAMON", "Pala Cargadora", 15)},
        {"rol": "Rodillo Compactador", "sube": _S(541, "ALANCAY SERBANDO", "Rodillo Compactador"),
         "baja": _B(1046, "CRUZ MARCELO DANIEL", "Rodillo Compactador", 15)},
        {"rol": "Rodillo Compactador", "sube": _S(1034, "ENRIQUEZ EDGAR", "Rodillo Compactador"),
         "baja": _B(1026, "VASQUEZ MARIO GUSTAVO", "Rodillo Compactador", 15)},
        {"rol": "Rodillo Compactador", "sube": _S(1035, "SOSSA JAIME", "Rodillo Compactador"),
         "baja": _B(1027, "VELASQUEZ CARLOS SAUL", "Rodillo Compactador", 15)},
        {"rol": "Supervisor", "sube": None,
         "baja": _B(76, "MAMANI JULIO ANIBAL", None, 15, "Supervisor")},
        {"rol": "Tecnico HyS", "sube": None,
         "baja": _B(1000, "BENITEZ MAXIMILIANO", None, 15, "Tecnico HyS")},
    ],
    "permanecen": [
        _P_(390, "ALANCAY MISAEL DANTE EZEQUIE", None, "09/12", "Chofer Liviano"),
        _P_(461, "BRITO MARTIN ARNALDO", None, "09/12", "Excavadora"),
        _P_(1044, "CORSO JOSE ANTONIO", "Camión Volcador", "16/12"),
        _P_(540, "COSTILLA JOSUE RODRIGO LEONARDO", "Camión Volcador", "09/12"),
        _P_(441, "CRUZ ALDO RUBEN", "Rodillo Compactador", "09/12"),
        _P_(524, "CUSSI CARLOS SAUL", "Camión Volcador", "09/12"),
        _P_(1048, "GONZALES ROBERTO CARLOS", "Camión Regador", "09/12"),
        _P_(1049, "HOYOS CAYETANO DARIO", "Rodillo Compactador", "09/12"),
        _P_(1050, "LAMAS LEONEL ERNESTO", "Camión Volcador", "09/12"),
        _P_(1016, "LIQUIN ANTONIO WALTER", "Excavadora", "09/12"),
        _P_(439, "LOPEZ JUAN RENE", "Camión Volcador", "09/12"),
        _P_(1051, "MAIDANA MARIO JAVIER", "Camión Regador", "09/12"),
        _P_(453, "QUISPE MILTON RODRIGO", None, "09/12", "Rodillo Compactador"),
        _P_(1021, "ROMERO CLAUDIO SEBASTIAN", "Excavadora", "09/12"),
        _P_(457, "ROMERO NESTOR DAVID", "Pala Cargadora", "09/12"),
        _P_(1022, "SANCHEZ MIGUEL", "Camión Regador", "09/12"),
        _P_(519, "SENGER RUBEN DARIO", None, "09/12", "Mecánico"),
        _P_(1023, "SILVA JUAN SEBASTIAN", "Cargas Peligrosas", "09/12"),
        _P_(416, "TRUJILLO BRUNO ISRAEL", None, "09/12", "Tecnico HyS"),
        _P_(501, "VALDIVIEZO FILEMON SATURNINO", "Excavadora", "09/12"),
        _P_(1028, "VALERIANO JUAN MOISES", "Camión Volcador", "09/12"),
        _P_(1052, "ZALAZAR GERMAN LEOPOLDO", "Motoniveladora", "09/12"),
        _P_(215, "ZUBELZA SANDRO", None, "09/12", "Supervisor"),
    ],
}


if __name__ == "__main__":
    n = DATOS_DEMO["numero"]
    generar_pdf(DATOS_DEMO, "%s.pdf" % n, demo=True)
    generar_xlsx(DATOS_DEMO, "%s.xlsx" % n, demo=True)
    print("ok:", n + ".pdf", n + ".xlsx")
