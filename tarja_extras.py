# -*- coding: utf-8 -*-
"""
Control de extras de la Tarja general — Excel con el formato "Informe OT".

Para un período (el de la toolbar de la tarja) lista los operadores con jornadas extra cargadas, agrupadas en
tramos de días calendario consecutivos. La marca por día es tarja_registros.es_extra (en la grilla, dias[f].x),
la misma que totaliza la columna Extra. Un tramo se cierra solo cuando un día deja de ser extra: el centro de
costo y la observación no cortan, se acumulan como dato del tramo. Espejo de tramosExtra() en dotacion.js.

Paleta del informe de OT (smg_pdf / informe_cambio_turno): azul #17365D, borde #CBD5E1, encabezado #E8EEF5,
texto #404040, pie #76849A.

Endpoint: GET /api/tarja/extras/excel?desde=&hasta=[&cc=][&q=] (main.py). Se genera en cada descarga y no se
guarda: la tarja se sigue editando. Solo lee.
"""

from datetime import date, datetime, timedelta

import tarja

LEYENDA_PIE = "Informe emitido desde Sistema de Gestion Integral SMG S.R.L."
SIN_CC = "Sin centro de costo"


def _plural(n, uno, varios):
    return "%d %s" % (n, uno if n == 1 else varios)


def _fecha(v):
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def _dm(f):
    return f.strftime("%d/%m")


def _dma(f):
    return f.strftime("%d/%m/%Y")


def tramos_extra(dias, desde, hasta):
    """dias: {fecha ISO: celda de la grilla}. Corridas de días consecutivos con x dentro de [desde, hasta]."""
    tramos, actual = [], None
    for iso in sorted(f for f in dias if desde.isoformat() <= f <= hasta.isoformat()):
        dia = dias[iso] or {}
        if not dia.get("x"):
            actual = None
            continue
        f = _fecha(iso)
        if actual is not None and actual["hasta"] == f - timedelta(days=1):
            actual["hasta"] = f
            actual["dias"] += 1
        else:
            actual = {"desde": f, "hasta": f, "dias": 1, "ccs": [], "obs": []}
            tramos.append(actual)
        cc = str(dia.get("c") or "").strip()
        if cc and cc not in actual["ccs"]:
            actual["ccs"].append(cc)
        obs = str(dia.get("o") or "").strip()
        if obs and obs not in actual["obs"]:
            actual["obs"].append(obs)
    # Desde adentro del período no se sabe si el tramo venía de antes o sigue después: se avisa.
    for t in tramos:
        t["abierto_inicio"] = t["desde"] == desde
        t["abierto_fin"] = t["hasta"] == hasta
    return tramos


def aviso_borde(t):
    if t["abierto_inicio"] and t["abierto_fin"]:
        return "Ocupa todo el período: puede seguir antes y después"
    if t["abierto_inicio"]:
        return "Empieza el primer día del período: puede venir de antes"
    if t["abierto_fin"]:
        return "Termina el último día del período: puede seguir después"
    return ""


def texto_rango(t):
    return _dm(t["desde"]) if t["desde"] == t["hasta"] else "%s al %s" % (_dm(t["desde"]), _dm(t["hasta"]))


def armar(conn, desde, hasta, cc="", q="", usuario=""):
    """Modelo del informe. Filtros del panel: cc = centro de costo de algún tramo; q = legajo o nombre."""
    desde, hasta = _fecha(desde), _fecha(hasta)
    g = tarja.grilla(conn, desde, hasta)
    centros = tarja._centros(conn)
    cc = str(cc or "").strip()
    q = str(q or "").strip().lower()

    def etiqueta(cc_id):
        if cc_id in (None, ""):
            return SIN_CC
        try:
            return "%s - %s" % (cc_id, centros.get(int(cc_id), ""))
        except (TypeError, ValueError):
            return str(cc_id)

    filas = []
    for op in g["operadores"]:
        tramos = tramos_extra(op.get("dias") or {}, desde, hasta)
        if not tramos:
            continue
        if cc and not any(cc in t["ccs"] for t in tramos):
            continue
        nombre = op.get("nombre") or ""
        if q and q not in nombre.lower() and q not in str(op["legajo"]).lower():
            continue
        cc_hoy = (op.get("obra") or {}).get("cc_id")
        filas.append({"legajo": op["legajo"], "nombre": nombre, "dni": op.get("dni") or "",
                      "funcion": op.get("funcion") or "", "regimen": op.get("regimen") or "",
                      "cc_hoy": cc_hoy, "obra": etiqueta(cc_hoy),
                      "dias": sum(t["dias"] for t in tramos), "tramos": tramos})
    # Igual que el panel: por centro de costo de hoy, y dentro de cada uno de más a menos días.
    filas.sort(key=lambda f: (f["cc_hoy"] is None, f["cc_hoy"] if f["cc_hoy"] is not None else 0, -f["dias"], f["nombre"]))
    filtros = []
    if cc:
        filtros.append("Centro de costo del tramo: %s" % etiqueta(cc))
    if q:
        filtros.append("Búsqueda: %s" % q)
    return {
        "desde": desde, "hasta": hasta, "filas": filas, "filtros": filtros,
        "etiqueta_cc": etiqueta,
        "numero": "EXTRAS-%s-%s%s" % (desde.strftime("%Y%m%d"), hasta.strftime("%Y%m%d"), ("-CC%s" % cc) if cc else ""),
        "generado_en": datetime.now().strftime("%d/%m/%Y %H:%M"), "generado_por": usuario,
    }


def generar_xlsx(datos, destino):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    f_titulo = Font(name="Calibri", size=14, bold=True, color="17365D")
    f_sec = Font(name="Calibri", size=11, bold=True, color="17365D")
    f_hdr = Font(name="Calibri", size=9, bold=True, color="17365D")
    f_lbl = Font(name="Calibri", size=9, bold=True, color="404040")
    f_txt = Font(name="Calibri", size=9, color="404040")
    f_grp = Font(name="Calibri", size=9, bold=True, color="17365D")
    fill_hdr = PatternFill("solid", fgColor="E8EEF5")
    fill_alert = PatternFill("solid", fgColor="FFF8E6")
    thin = Side(style="thin", color="CBD5E1")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    top = Alignment(vertical="top", wrap_text=True)
    centro = Alignment(horizontal="center", vertical="top")

    filas = datos["filas"]
    total_dias = sum(f["dias"] for f in filas)
    total_tramos = sum(len(f["tramos"]) for f in filas)
    etiqueta = datos["etiqueta_cc"]

    wb = Workbook()

    # ============ hoja 1: Informe ============
    ws = wb.active
    ws.title = "Control de extras"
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

    def fila(vals, alerta=False, centrar=()):
        nonlocal r
        for i, v in enumerate(vals, start=1):
            c = ws.cell(r, i, v)
            c.font, c.border = f_txt, box
            c.alignment = centro if i in centrar else top
            if alerta:
                c.fill = fill_alert
        r += 1

    def total(vals):
        fila(vals)
        for i in range(1, len(vals) + 1):
            ws.cell(r - 1, i).font = f_hdr
            ws.cell(r - 1, i).fill = fill_hdr

    ws.cell(r, 1, "CONTROL DE JORNADAS EXTRA").font = f_titulo
    r += 1
    ws.cell(r, 1, "SMG · %s" % datos["numero"]).font = f_txt
    r += 1

    seccion("Datos generales")
    for k, v in [
        ("Período", "%s al %s" % (_dma(datos["desde"]), _dma(datos["hasta"]))),
        ("Filtros", " · ".join(datos["filtros"]) or "Sin filtros (todos los operadores)"),
        ("Operadores con extras", len(filas)),
        ("Tramos", total_tramos),
        ("Días extra", total_dias),
        ("Emitido", "%s · %s" % (datos["generado_en"], datos["generado_por"])),
    ]:
        ws.cell(r, 1, k).font = f_lbl
        ws.cell(r, 1).border = box
        c = ws.cell(r, 2, v)
        c.font, c.border, c.alignment = f_txt, box, Alignment(horizontal="left", vertical="top")
        r += 1

    if not filas:
        seccion("Sin jornadas extra cargadas en el período.")
    else:
        # Resumen por centro de costo de hoy
        seccion("Resumen por centro de costo (obra de hoy)")
        encabezados(["Centro de costo", "Operadores", "Tramos", "Días extra"])
        grupos = []
        for f in filas:
            if not grupos or grupos[-1][0] != f["obra"]:
                grupos.append([f["obra"], []])
            grupos[-1][1].append(f)
        for obra, fs in grupos:
            fila([obra, len(fs), sum(len(f["tramos"]) for f in fs), sum(f["dias"] for f in fs)], centrar=(2, 3, 4))
        total(["TOTAL", len(filas), total_tramos, total_dias])

        # Detalle: un bloque por operador, una fila por tramo
        seccion("Detalle de tramos (%d)" % total_tramos)
        encabezados(["Legajo", "Apellido y nombre", "Desde", "Hasta", "Días", "Centros de costo", "Observaciones", "Borde del período"])
        for obra, fs in grupos:
            c = ws.cell(r, 1, obra)
            c.font = f_grp
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
            for i in range(1, 9):
                ws.cell(r, i).border = box
            r += 1
            for f in fs:
                for i, t in enumerate(f["tramos"]):
                    borde = aviso_borde(t)
                    fila([f["legajo"] if i == 0 else "", f["nombre"] if i == 0 else "",
                          _dma(t["desde"]), _dma(t["hasta"]), t["dias"],
                          ", ".join(etiqueta(x) if x.isdigit() else x for x in t["ccs"]),
                          " / ".join(t["obs"]), borde], alerta=bool(borde), centrar=(3, 4, 5))
                if len(f["tramos"]) > 1:
                    fila(["", "Total %s" % f["nombre"], "", "", f["dias"], "", "", ""], centrar=(5,))
                    for j in (2, 5):
                        ws.cell(r - 1, j).font = f_lbl
        total(["TOTAL", "%s · %s" % (_plural(len(filas), "operador", "operadores"), _plural(total_tramos, "tramo", "tramos")),
               "", "", total_dias, "", "", ""])

    for col, w in zip("ABCDEFGH", (24, 34, 12, 12, 8, 34, 40, 30)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A4"
    r += 1
    ws.cell(r, 1, LEYENDA_PIE).font = Font(name="Calibri", size=8, italic=True, color="76849A")
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    # ============ hoja 2: Datos (plana, filtrable, para tablas dinámicas) ============
    wd = wb.create_sheet("Datos")
    cols = ["Legajo", "Apellido y nombre", "DNI", "Función", "Régimen", "CC hoy", "Obra (hoy)", "Desde", "Hasta",
            "Días", "Centros de costo", "Observaciones", "Borde del período"]
    for i, h in enumerate(cols, start=1):
        c = wd.cell(1, i, h)
        c.font, c.fill, c.border = f_hdr, fill_hdr, box
    rr = 2
    for f in filas:
        for t in f["tramos"]:
            vals = [f["legajo"], f["nombre"], f["dni"], f["funcion"], f["regimen"],
                    f["cc_hoy"] if f["cc_hoy"] is not None else "", f["obra"], t["desde"], t["hasta"], t["dias"],
                    ", ".join(t["ccs"]), " / ".join(t["obs"]), aviso_borde(t)]
            for i, v in enumerate(vals, start=1):
                c = wd.cell(rr, i, v)
                c.font, c.border = f_txt, box
                if isinstance(v, date):
                    c.number_format = "DD/MM/YYYY"
            rr += 1
    for col, w in zip("ABCDEFGHIJKLM", (9, 32, 12, 22, 12, 8, 36, 12, 12, 7, 18, 40, 30)):
        wd.column_dimensions[col].width = w
    wd.freeze_panes = "A2"
    wd.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(cols)), max(rr - 1, 1))

    # Pie de página al imprimir, en todas las hojas: leyenda al centro y número de página a la derecha.
    for hoja in wb.worksheets:
        hoja.oddFooter.left.text = "SMG · %s" % datos["numero"]
        hoja.oddFooter.center.text = LEYENDA_PIE
        hoja.oddFooter.right.text = "Página &P de &N"
        for parte in (hoja.oddFooter.left, hoja.oddFooter.center, hoja.oddFooter.right):
            parte.size, parte.color = 8, "76849A"
    wb.save(destino)
    return destino
