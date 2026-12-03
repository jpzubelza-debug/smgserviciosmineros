"""Export de una resolución de horas compensables: PDF (formato SMG, ver smg_pdf) y Excel (openpyxl).

Se genera al vuelo en cada descarga: no hay archivo en disco. La entrada es lo que devuelve hs_compensables.obtener().

Filtro del detalle: «todos» (por defecto), «aplican» o «no_aplican». La cabecera es siempre la de la resolución entera.
Los totales suman los que aplican; con el filtro «no_aplican», suman esos (horas que no se pagan).
"""
from datetime import datetime
from io import BytesIO

ESTADOS = {"BORRADOR": "Borrador", "CONFIRMADA": "Confirmada", "ANULADA": "Anulada"}
ENCABEZADOS = ["Aplica", "Empleado", "Función", "Saldo ant.", "Horas período", "Ajustes", "Total", "Jornadas", "Arrastra", "Motivo"]
CAMPOS_NUM = ["saldo_anterior_hs", "horas_periodo_hs", "ajustes_hs", "total_hs", "jornadas_pagadas", "saldo_arrastre_hs"]
# filtro → (descripción, sufijo del archivo)
FILTROS = {"todos": ("Todos los empleados", ""), "aplican": ("Solo los que aplican", "-aplican"),
           "no_aplican": ("Solo los que no aplican", "-no-aplican")}


def referencia(res):
    return f"RES-{int(res['numero']):04d}" if res.get("numero") else f"RES-BORRADOR-{res['id']}"


def nombre_archivo(res, extension, filtro="todos"):
    return f"{referencia(res)}{FILTROS[filtro][1]}.{extension}"


def _suman_aplica(filtro):
    """Valor de «aplica» de las filas que entran en los totales."""
    return filtro != "no_aplican"


def _etiqueta_totales(filtro):
    return "Totales (no aplican)" if filtro == "no_aplican" else "Totales (aplican)"


def _titulo(nombre):
    return " ".join(p[:1].upper() + p[1:] for p in str(nombre or "").strip().lower().split())


def _fecha(valor, con_hora=False):
    texto = str(valor or "").strip()
    if not texto:
        return "—"
    try:
        d = datetime.fromisoformat(texto)
    except ValueError:
        return texto
    return d.strftime("%d/%m/%Y %H:%M" if con_hora and len(texto) > 10 else "%d/%m/%Y")


def _quien(fecha, usuario):
    return "—" if not fecha else f"{_fecha(fecha, True)} · {usuario or '—'}"


def _motivo(e):
    if e["aplica"]:
        return e.get("motivo") or ""
    if e.get("motivo"):
        return e["motivo"]
    return "Marca manual en el legajo" if e.get("origen_decision") == "MARCA_MANUAL" else "Sin función Mecánico"


def _filas(detalle, filtro="todos"):
    """Una fila por empleado (según el filtro), ya con los textos que muestran los dos formatos."""
    for e in detalle["empleados"]:
        if filtro != "todos" and bool(e["aplica"]) != (filtro == "aplican"):
            continue
        yield {
            "aplica": bool(e["aplica"]),
            "empleado": (f"{e['legajo']} · " if e.get("legajo") else "") + _titulo(e["nombre"]),
            "funcion": e.get("funciones") or "Sin función",
            "motivo": _motivo(e),
            **{k: float(e.get(k) or 0) for k in CAMPOS_NUM},
        }


def _totales(filas, filtro="todos"):
    suman = [f for f in filas if f["aplica"] == _suman_aplica(filtro)]
    return {k: round(sum(f[k] for f in suman), 2) for k in CAMPOS_NUM}


def _cabecera(detalle, filtro="todos"):
    """Pares (etiqueta, valor) de la cabecera, en el orden de los dos formatos."""
    r, emp = detalle["resolucion"], detalle["empleados"]
    pares = [
        ("Resolución", f"N.º {r['numero']}" if r.get("numero") else "Borrador (sin número)"),
        ("Estado", ESTADOS.get(r["estado"], r["estado"]).upper()),
        ("Período desde", _fecha(r["periodo_desde"])),
        ("Período hasta", _fecha(r["periodo_hasta"])),
        ("Divisor de jornada", r["divisor_jornada"]),
        ("Jornada base", r["jornada_base_hs"]),
        ("Empleados alcanzados", f"{sum(1 for e in emp if e['aplica'])} de {len(emp)}"),
        ("Confirmada", _quien(r.get("confirmada_en"), r.get("confirmada_por"))),
    ]
    if r["estado"] == "ANULADA":
        pares += [("Anulada", _quien(r.get("anulada_en"), r.get("anulada_por"))), ("Motivo de anulación", r.get("motivo_anulacion") or "—")]
    if filtro != "todos":
        cuantos = sum(1 for e in emp if bool(e["aplica"]) == (filtro == "aplican"))
        pares.append(("Detalle filtrado", f"{FILTROS[filtro][0]} ({cuantos} de {len(emp)})"))
    return pares


# ====================================================================================================================== PDF
def pdf(detalle, logo_path=None, filtro="todos"):
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

    import smg_pdf as s

    r = detalle["resolucion"]
    ref = referencia(r)
    anulada = r["estado"] == "ANULADA"
    salida = BytesIO()
    doc = s.documento(salida, f"Resolución de horas compensables {ref}")
    numero = f"N.º {r['numero']}" if r.get("numero") else "(BORRADOR)"
    story = [Paragraph(f"RESOLUCIÓN DE HORAS COMPENSABLES {numero}", s.TITULO)]

    if anulada:
        aviso = Table([[s.parrafo(f"RESOLUCIÓN ANULADA el {_fecha(r.get('anulada_en'), True)} por {r.get('anulada_por') or '—'}. "
                                  f"Motivo: {r.get('motivo_anulacion') or '—'}. No corresponde liquidar las jornadas de este documento; "
                                  "sus horas volvieron a quedar pendientes.", ESTILO_ANULADA)]],
                      colWidths=[s.ANCHO_UTIL], hAlign="LEFT")
        aviso.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEE2E2")),
                                   ("BOX", (0, 0), (-1, -1), 1.2, colors.HexColor("#B91C1C")),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                   ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        story += [aviso, Spacer(1, 4)]

    story.append(Paragraph("Datos generales", s.SECCION))
    pares = [(k, f"{s.numero(v)} h" if isinstance(v, (int, float)) else v) for k, v in _cabecera(detalle, filtro)]
    grilla = []
    for i in range(0, len(pares), 2):
        izq, der = pares[i], pares[i + 1] if i + 1 < len(pares) else (" ", " ")
        grilla.append([s.parrafo(izq[0], s.ETIQUETA), s.parrafo(izq[1]), s.parrafo(der[0], s.ETIQUETA), s.parrafo(der[1])])
    story.append(s.tabla(grilla, [33 * mm, 52 * mm, 33 * mm, 58 * mm], encabezado=False))
    if r["estado"] == "CONFIRMADA":
        story.append(s.parrafo("Resolución confirmada: los números de este documento quedan congelados.", s.SMALL))
    elif r["estado"] == "BORRADOR":
        story.append(s.parrafo("Borrador: los números pueden cambiar hasta que se confirme. No sirve para liquidar.", s.SMALL))

    story.append(Paragraph("Detalle por empleado" + ("" if filtro == "todos" else f" · {FILTROS[filtro][0].lower()}"), s.SECCION))
    filas = list(_filas(detalle, filtro))
    tot = _totales(filas, filtro)
    datos = [[s.parrafo(h, s.ETIQUETA_NUM if 3 <= i <= 8 else s.ETIQUETA) for i, h in enumerate(ENCABEZADOS)]]
    for f in filas:
        estilo, num = (s.SMALL, s.SMALL_NUM) if f["aplica"] else (ESTILO_NO_APLICA, ESTILO_NO_APLICA_NUM)
        datos.append([s.parrafo("Sí" if f["aplica"] else "No", estilo), s.parrafo(f["empleado"], estilo), s.parrafo(f["funcion"], estilo),
                      *[s.parrafo(s.numero(f[k]), num) for k in CAMPOS_NUM], s.parrafo(f["motivo"], estilo)])
    datos.append(["", s.parrafo(_etiqueta_totales(filtro), s.ETIQUETA), "",
                  *[s.parrafo(s.numero(tot[k]), s.ETIQUETA_NUM) for k in CAMPOS_NUM], ""])
    if not filas:
        vacio = "Sin empleados en el período." if filtro == "todos" else f"Ningún empleado en «{FILTROS[filtro][0].lower()}»."
        datos.insert(1, [s.parrafo(vacio, s.SMALL)] + [""] * 9)
    t = s.tabla(datos, [14 * mm, 31 * mm, 22 * mm, 14 * mm, 15 * mm, 14 * mm, 14 * mm, 17 * mm, 16 * mm, 19 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, -1), (-1, -1), s.FONDO_CABECERA),
                           ("LINEABOVE", (0, -1), (-1, -1), 1, s.NAVY)]
                          + ([("SPAN", (0, 1), (-1, 1))] if not filas else [])))
    story.append(t)
    story.append(Spacer(1, 4))
    story.append(s.parrafo(f"{_etiqueta_totales(filtro)} · Horas del período: {s.numero(tot['horas_periodo_hs'])} h · "
                           f"Horas compensables: {s.numero(tot['total_hs'])} h · Jornadas pagadas: {s.numero(tot['jornadas_pagadas'])} · "
                           f"Horas arrastradas: {s.numero(tot['saldo_arrastre_hs'])} h", s.SMALL))

    obs = (r.get("observaciones") or "").strip()
    if obs:
        story += [Paragraph("Observaciones", s.SECCION), s.tabla([[s.parrafo(obs)]], [s.ANCHO_UTIL], encabezado=False)]

    pie = s.encabezado_pagina(f"RESOLUCIÓN {ref}", f"SMG · {ref}", logo_path, marca_agua="ANULADA" if anulada else None)
    doc.build(story, onFirstPage=pie, onLaterPages=pie)
    return salida.getvalue()


def _estilos_pdf():
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle

    import smg_pdf as s
    gris = colors.HexColor("#808080")
    return (ParagraphStyle("ResNoAplica", parent=s.SMALL, fontName="Helvetica-Oblique", textColor=gris),
            ParagraphStyle("ResNoAplicaNum", parent=s.SMALL_NUM, fontName="Helvetica-Oblique", textColor=gris),
            ParagraphStyle("ResAnulada", parent=s.NORMAL, fontName="Helvetica-Bold", textColor=colors.HexColor("#B91C1C")))


ESTILO_NO_APLICA, ESTILO_NO_APLICA_NUM, ESTILO_ANULADA = _estilos_pdf()


# ==================================================================================================================== Excel
def xlsx(detalle, filtro="todos"):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.properties import PageSetupProperties

    r = detalle["resolucion"]
    ref = referencia(r)
    navy, fondo, borde_c = "17365D", "E8EEF5", "CBD5E1"
    lado = Side(style="thin", color=borde_c)
    borde = Border(left=lado, right=lado, top=lado, bottom=lado)
    negrita = Font(bold=True, color=navy)
    num_fmt = "#,##0.00"

    wb = Workbook()
    ws = wb.active
    ws.title = ref[:31]
    for i, ancho in enumerate([8, 34, 22, 12, 13, 11, 11, 11, 11, 34], 1):
        ws.column_dimensions[get_column_letter(i)].width = ancho

    numero = f"N.º {r['numero']}" if r.get("numero") else "(borrador)"
    ws["A1"] = f"Resolución de horas compensables {numero}"
    ws["A1"].font = Font(bold=True, size=14, color=navy)
    ws.merge_cells("A1:J1")
    if r["estado"] == "ANULADA":
        ws["A2"] = (f"ANULADA el {_fecha(r.get('anulada_en'), True)} por {r.get('anulada_por') or '—'}: "
                    "no corresponde liquidar estas jornadas; sus horas volvieron a quedar pendientes.")
        ws["A2"].font = Font(bold=True, color="B91C1C")
        ws["A2"].fill = PatternFill("solid", fgColor="FEE2E2")
        ws.merge_cells("A2:J2")
    elif r["estado"] == "BORRADOR":
        ws["A2"] = "Borrador: los números pueden cambiar hasta que se confirme."
        ws["A2"].font = Font(italic=True, color="64748B")
        ws.merge_cells("A2:J2")

    # Cabecera: dos pares etiqueta/valor por fila (A:B → C:D y F:G → H:J).
    fila = 4
    pares = _cabecera(detalle, filtro) + [("Observaciones", (r.get("observaciones") or "").strip() or "—")]
    i = 0
    while i < len(pares):
        ancho_completo = pares[i][0] in ("Observaciones", "Motivo de anulación")
        bloques = [("A", "B", "C", "J" if ancho_completo else "D")]
        if not ancho_completo and i + 1 < len(pares) and pares[i + 1][0] not in ("Observaciones", "Motivo de anulación"):
            bloques.append(("F", "G", "H", "J"))
        for (la, lb, va, vb) in bloques:
            etiqueta, valor = pares[i]
            ws[f"{la}{fila}"] = etiqueta
            ws[f"{la}{fila}"].font = negrita
            ws[f"{la}{fila}"].fill = PatternFill("solid", fgColor=fondo)
            ws.merge_cells(f"{la}{fila}:{lb}{fila}")
            celda = ws[f"{va}{fila}"]
            if etiqueta in ("Período desde", "Período hasta"):
                celda.value = datetime.fromisoformat(r["periodo_desde" if etiqueta == "Período desde" else "periodo_hasta"])
                celda.number_format = "dd/mm/yyyy"
            elif isinstance(valor, (int, float)):
                celda.value = float(valor)
                celda.number_format = '#,##0.00" h"'
            else:
                celda.value = valor
            celda.alignment = Alignment(horizontal="left", vertical="top", wrap_text=ancho_completo)
            ws.merge_cells(f"{va}{fila}:{vb}{fila}")
            for col in range(ord(la) - 64, ord(vb) - 64 + 1):
                ws.cell(fila, col).border = borde
            i += 1
        fila += 1

    # Detalle por empleado
    fila += 1
    ws.cell(fila, 1, "Detalle por empleado" + ("" if filtro == "todos" else f" · {FILTROS[filtro][0].lower()}")).font = Font(bold=True, size=11, color=navy)
    fila += 1
    cab = fila
    for c, h in enumerate(ENCABEZADOS, 1):
        celda = ws.cell(cab, c, h)
        celda.font = negrita
        celda.fill = PatternFill("solid", fgColor=fondo)
        celda.border = borde
        celda.alignment = Alignment(horizontal="right" if 4 <= c <= 9 else "left", vertical="center", wrap_text=True)
    filas = list(_filas(detalle, filtro))
    gris = Font(italic=True, color="808080")
    for f in filas:
        fila += 1
        valores = ["Sí" if f["aplica"] else "No", f["empleado"], f["funcion"], *[f[k] for k in CAMPOS_NUM], f["motivo"] or None]
        for c, v in enumerate(valores, 1):
            celda = ws.cell(fila, c, v)
            celda.border = borde
            celda.alignment = Alignment(vertical="top", wrap_text=c in (2, 3, 10))
            if 4 <= c <= 9:
                celda.number_format = num_fmt
            if not f["aplica"]:
                celda.font = gris
    primera, ultima = cab + 1, max(fila, cab + 1)

    tot = fila + 1
    ws.cell(tot, 2, _etiqueta_totales(filtro))
    criterio = "Sí" if _suman_aplica(filtro) else "No"
    for c in range(4, 10):
        col = get_column_letter(c)
        ws.cell(tot, c, f'=SUMIFS({col}{primera}:{col}{ultima},$A${primera}:$A${ultima},"{criterio}")').number_format = num_fmt
    for c in range(1, 11):
        celda = ws.cell(tot, c)
        celda.font = negrita
        celda.fill = PatternFill("solid", fgColor=fondo)
        celda.border = Border(left=lado, right=lado, bottom=lado, top=Side(style="medium", color=navy))

    ws.freeze_panes = ws.cell(cab + 1, 1)
    ws.auto_filter.ref = f"A{cab}:J{ultima}"
    ws.print_title_rows = f"{cab}:{cab}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_options.horizontalCentered = True
    ws.oddFooter.left.text = f"SMG · {ref}"
    ws.oddFooter.right.text = "Página &P de &N"

    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()
