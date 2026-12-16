"""Dashboard ejecutivo: una sola consulta de lectura que junta los indicadores de los demás módulos.

No guarda nada ni crea tablas: cada bloque reutiliza la lógica del módulo de origen para que los números coincidan
con los de su pantalla.

    produccion     horas de partes diarios (mismo filtro que los indicadores de Operaciones: fecha válida, con legajo,
                   sin equipos "V", horas topeadas a 24 por parte) y horas pendientes de control (columna control vacía,
                   el mismo criterio que usan las actas de medición para no certificar).
    certificacion  certificados de cliente EMITIDOS por fecha de certificado, total a facturar por moneda.
    flota          estado unificado de Mantenimiento (mantenimiento.listar_equipos) y preventivo.
    mantenimiento  costo correctivo / preventivo por mes (mantenimiento_indicadores.indicadores).
    dotacion       requerida contra asignada hoy en cada centro de costos activo con dotación (dotacion_requerida.control).
    compras        OC emitidas en el período, netas y por moneda (compras_moneda.indicadores).
    alertas        lo que pide acción hoy, con enlace a la pantalla donde se resuelve.

El control documental (SICOP) queda afuera a pedido del usuario.
"""
import sqlite3
from collections import defaultdict
from datetime import date, timedelta

MODULO = "dashboard_ejecutivo"
MESES_SERIE = 12
DIAS_PARTE_SIN_CONTROL = 7       # un parte sin controlar pasa a ser alerta después de estos días
VENTANA_SIN_CONTROL = 90         # ...y solo se miran los últimos 90 días (los históricos sin control no son accionables)
SALDO_OC_ALERTA = 0.15           # saldo de OC de cliente por debajo de este porcentaje
DIAS_VENCE_OC = 30

FECHA_VALIDA = "h.fecha_parte GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'"
EQUIPO_COMPUTABLE = "UPPER(TRIM(COALESCE(h.ci, ''))) NOT LIKE 'V%'"
CON_LEGAJO = "TRIM(COALESCE(h.legajo_empleado, '')) <> ''"
HS_PARTE = "MIN(MAX(COALESCE(h.total_hs, 0), 0), 24)"
SIN_CONTROL = "TRIM(COALESCE(h.control, '')) = ''"
BASE_PARTES = f"{FECHA_VALIDA} AND {CON_LEGAJO} AND {EQUIPO_COMPUTABLE}"


class EjecutivoError(Exception):
    def __init__(self, mensaje):
        super().__init__(mensaje)
        self.mensaje = mensaje


def _fecha(valor, defecto):
    if not valor:
        return defecto
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        raise EjecutivoError(f"Fecha inválida: {valor}")


def _mes_siguiente(d):
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def _meses(hasta, cantidad=MESES_SERIE):
    """Claves YYYY-MM de los últimos `cantidad` meses que terminan en el mes de `hasta`."""
    cursor = date(hasta.year, hasta.month, 1)
    salida = []
    for _ in range(cantidad):
        salida.append(cursor.strftime("%Y-%m"))
        cursor = date(cursor.year - (cursor.month == 1), (cursor.month - 2) % 12 + 1, 1)
    return salida[::-1]


def _dmy(iso):
    iso = str(iso or "")[:10]
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if len(iso) == 10 else iso


def _monto(moneda, valor):
    texto = f"{float(valor or 0):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{moneda} {texto}".strip()


def _r(x, dec=1):
    return round(float(x or 0), dec)


# ---------------------------------------------------------------- producción
def _horas(conn, d, h):
    f = conn.execute(f"""SELECT COUNT(*) AS partes, COALESCE(SUM({HS_PARTE}), 0) AS hs,
                                COUNT(DISTINCT UPPER(TRIM(h.ci))) AS equipos,
                                COALESCE(SUM(CASE WHEN {SIN_CONTROL} THEN {HS_PARTE} END), 0) AS hs_sin_control,
                                COALESCE(SUM(CASE WHEN {SIN_CONTROL} THEN 1 END), 0) AS partes_sin_control
                         FROM horas_maquinas h WHERE {BASE_PARTES} AND h.fecha_parte BETWEEN ? AND ?""", (d, h)).fetchone()
    return {"horas": _r(f["hs"]), "partes": f["partes"], "equipos": f["equipos"],
            "horas_sin_control": _r(f["hs_sin_control"]), "partes_sin_control": f["partes_sin_control"]}


def produccion(conn, desde, hasta, desde_ant, hasta_ant):
    actual = _horas(conn, desde.isoformat(), hasta.isoformat())
    anterior = _horas(conn, desde_ant.isoformat(), hasta_ant.isoformat())
    meses = _meses(hasta)
    inicio = meses[0] + "-01"
    fin = (_mes_siguiente(date(hasta.year, hasta.month, 1)) - timedelta(days=1)).isoformat()
    por_mes = {r[0]: r[1] for r in conn.execute(
        f"""SELECT substr(h.fecha_parte, 1, 7), SUM({HS_PARTE}) FROM horas_maquinas h
            WHERE {BASE_PARTES} AND h.fecha_parte BETWEEN ? AND ? GROUP BY 1""", (inicio, fin))}
    # centro_costo_id existe solo en algunas bases (partes importados); si falta, se agrupa por la obra del parte.
    columnas = {r[1] for r in conn.execute("PRAGMA table_info(horas_maquinas)")}
    if "centro_costo_id" in columnas:
        centro_sql, join_sql = "cc.nombre, ", "LEFT JOIN centros_costos cc ON cc.id = h.centro_costo_id"
    else:
        centro_sql, join_sql = "", ""
    por_centro = conn.execute(
        f"""SELECT COALESCE({centro_sql}NULLIF(TRIM(h.obra), ''), 'Sin obra en el parte') AS centro, SUM({HS_PARTE}) AS hs
            FROM horas_maquinas h {join_sql}
            WHERE {BASE_PARTES} AND h.fecha_parte BETWEEN ? AND ?
            GROUP BY 1 ORDER BY hs DESC""", (desde.isoformat(), hasta.isoformat())).fetchall()
    return {
        **actual,
        "horas_anterior": anterior["horas"],
        "horas_por_mes": [{"mes": m, "horas": _r(por_mes.get(m))} for m in meses],
        "horas_por_centro": [{"centro": r["centro"], "horas": _r(r["hs"])} for r in por_centro],
    }


# ---------------------------------------------------------------- certificación
def certificacion(conn, desde, hasta, desde_ant, hasta_ant):
    def totales(d, h):
        return {r[0] or "ARS": {"total": _r(r[1], 2), "cantidad": r[2]} for r in conn.execute(
            """SELECT moneda, SUM(COALESCE(total_a_facturar, 0)), COUNT(*) FROM certificados_cliente
               WHERE estado = 'EMITIDO' AND substr(fecha_certificado, 1, 10) BETWEEN ? AND ? GROUP BY 1""", (d, h))}

    meses = _meses(hasta)
    serie = defaultdict(dict)
    for mes, moneda, total in conn.execute(
            """SELECT substr(fecha_certificado, 1, 7), moneda, SUM(COALESCE(total_a_facturar, 0)) FROM certificados_cliente
               WHERE estado = 'EMITIDO' AND substr(fecha_certificado, 1, 7) BETWEEN ? AND ? GROUP BY 1, 2""",
            (meses[0], meses[-1])):
        serie[moneda or "ARS"][mes] = _r(total, 2)
    return {
        "por_moneda": totales(desde.isoformat(), hasta.isoformat()),
        "por_moneda_anterior": totales(desde_ant.isoformat(), hasta_ant.isoformat()),
        "por_mes": {mon: [{"mes": m, "total": valores.get(m, 0)} for m in meses] for mon, valores in sorted(serie.items())},
    }


def ordenes_cliente(conn, hoy):
    """Saldo de cada OC de cliente: el del último certificado emitido o, sin certificados, el monto de la OC."""
    salida = []
    for oc in conn.execute(
            """SELECT o.id, o.orden_compra, o.moneda, o.monto_oc, o.vencimiento, cc.nombre AS centro,
                      COALESCE(NULLIF(TRIM(cl.nombre_comercial), ''), cl.razon_social) AS cliente
               FROM Orden_de_compra_cliente o
               LEFT JOIN seguimiento_cc s ON s.id = o.seguimiento_cc_id
               LEFT JOIN centros_costos cc ON cc.id = s.centro_costo_id
               LEFT JOIN clientes cl ON cl.codigo = s.cliente_codigo"""):
        ultimo = conn.execute(
            """SELECT saldo_resultante FROM certificados_cliente WHERE orden_compra_cliente_id = ? AND estado = 'EMITIDO'
               ORDER BY numero DESC, id DESC LIMIT 1""", (oc["id"],)).fetchone()
        monto = float(oc["monto_oc"] or 0)
        saldo = float(ultimo[0]) if ultimo and ultimo[0] is not None else monto
        vence = None
        try:
            vence = date.fromisoformat(str(oc["vencimiento"] or "")[:10])
        except ValueError:
            pass
        salida.append({"id": oc["id"], "oc": oc["orden_compra"], "moneda": oc["moneda"] or "", "monto": _r(monto, 2),
                       "saldo": _r(saldo, 2), "pct_saldo": round(saldo / monto, 4) if monto > 0 else None,
                       "vencimiento": vence.isoformat() if vence else None,
                       "dias_vence": (vence - hoy).days if vence else None,
                       "centro": oc["centro"] or "", "cliente": oc["cliente"] or ""})
    return salida


# ---------------------------------------------------------------- flota y mantenimiento
def flota(conn):
    import mantenimiento as mt
    import mantenimiento_preventivo as mpv

    equipos = mt.listar_equipos(conn)
    proyecto = {str(r[0]).strip().upper(): (str(r[1] or "").strip() or "Sin proyecto")
                for r in conn.execute("SELECT codigo, proyecto FROM vehiculos WHERE TRIM(COALESCE(codigo, '')) <> ''")}
    conteo = {e: 0 for e in mt.ESTADOS_EQUIPO}
    por_proyecto = defaultdict(lambda: {e: 0 for e in mt.ESTADOS_EQUIPO})
    for e in equipos:
        conteo[e["estado"]] = conteo.get(e["estado"], 0) + 1
        por_proyecto[proyecto.get(e["ci"].upper(), "Sin proyecto")][e["estado"]] += 1
    total = len(equipos)
    fuera = sorted((e for e in equipos if e["estado"] == "FUERA_DE_SERVICIO"),
                   key=lambda e: -(e["dias_estado"] or 0))

    def disp(c):
        n = sum(c.values())
        return round((n - c.get("FUERA_DE_SERVICIO", 0)) / n * 100, 1) if n else None

    prev = mpv.resumen(conn)
    return {
        "total": total, "estados": conteo, "disponibilidad": disp(conteo),
        "por_proyecto": sorted(({"proyecto": p, "total": sum(c.values()), "disponibilidad": disp(c), **c}
                                for p, c in por_proyecto.items()), key=lambda r: (-r["total"], r["proyecto"])),
        "fuera_de_servicio": [{"ci": e["ci"], "display": e.get("display") or e["ci"], "dias": e["dias_estado"],
                               "motivo": e.get("estado_motivo") or "", "ot_activas": e["ot_activas"]} for e in fuera],
        "ot_activas": conn.execute(
            f"SELECT COUNT(*) FROM mt_ordenes WHERE estado IN ({', '.join('?' for _ in mt.OT_ACTIVAS)})", mt.OT_ACTIVAS).fetchone()[0],
        "novedades_abiertas": conn.execute("SELECT COUNT(*) FROM mt_novedades WHERE estado = 'ABIERTA'").fetchone()[0],
        "preventivos_vencidos": prev["vencidos"], "preventivos_proximos": prev["proximos"],
    }


def mantenimiento(conn, hasta):
    import mantenimiento_indicadores as mind

    inicio = date.fromisoformat(_meses(hasta)[0] + "-01")
    ind = mind.indicadores(conn, inicio.isoformat(), hasta.isoformat())
    r = ind["resumen"]
    return {"moneda": ind.get("moneda") or "", "costo_mensual": ind["costo_mensual"],
            "costo_correctivo": r["costo_correctivo"], "costo_preventivo": r["costo_preventivo"],
            "costo_total": r["costo_total"], "dias_medio_ot": r["dias_medio_ot"], "ot_finalizadas": r["ot_finalizadas"],
            "desde": ind["desde"], "hasta": ind["hasta"]}


# ---------------------------------------------------------------- dotación
def dotacion(conn, hoy):
    import dotacion_requerida as dot

    activos = {r[0]: r[1] for r in conn.execute("SELECT id, nombre FROM centros_costos WHERE COALESCE(activo, 1) = 1")}
    centros, req, cub, falt = [], 0, 0, 0
    for cc_id in sorted(dot.centros_con_dotacion(conn)):
        if cc_id not in activos:
            continue
        c = dot.control(conn, cc_id, hoy.isoformat())
        t = c["totales"]
        req += t["requerido"]
        cub += t["cubierto"]
        falt += t["faltante"]
        centros.append({"centro_costo_id": cc_id, "centro": activos[cc_id], "requerido": t["requerido"],
                        "asignado": t["asignado"], "cubierto": t["cubierto"], "faltante": t["faltante"],
                        "faltantes": [{"funcion": x["funcion"], "faltan": x["requerido"] - x["asignado"]}
                                      for x in c["lineas"] if x["requerido"] > x["asignado"]]})
    centros.sort(key=lambda c: (-c["faltante"], c["centro"]))
    return {"fecha": hoy.isoformat(), "requerido": req, "cubierto": cub, "faltante": falt,
            "cobertura": round(cub / req * 100, 1) if req else None, "centros": centros}


# ---------------------------------------------------------------- compras
def compras(conn, desde, hasta):
    import compras_moneda as cm

    ind = cm.indicadores(conn, desde.isoformat(), hasta.isoformat())
    estados = {r[0]: r[1] for r in conn.execute(
        """SELECT e.nombre, COUNT(*) FROM solicitud_compra s JOIN estados_compra e ON e.id = s.id_estado GROUP BY e.nombre""")}
    en_revision = sum(n for nombre, n in estados.items() if "revisi" in str(nombre).lower())
    return {"ars": ind["ars"], "usd": ind["usd"], "solicitudes_en_revision": en_revision}


# ---------------------------------------------------------------- alertas
def _partes_sin_control(conn, hoy):
    limite = (hoy - timedelta(days=DIAS_PARTE_SIN_CONTROL)).isoformat()
    inicio = (hoy - timedelta(days=VENTANA_SIN_CONTROL)).isoformat()
    f = conn.execute(f"""SELECT COUNT(*), MIN(h.fecha_parte), COALESCE(SUM({HS_PARTE}), 0) FROM horas_maquinas h
                         WHERE {BASE_PARTES} AND {SIN_CONTROL} AND h.fecha_parte BETWEEN ? AND ?""", (inicio, limite)).fetchone()
    return {"partes": f[0], "desde": f[1], "horas": _r(f[2])}


def alertas(conn, hoy, fl, dt, ocs):
    salida = []

    def add(nivel, area, titulo, detalle, href):
        salida.append({"nivel": nivel, "area": area, "titulo": titulo, "detalle": detalle, "href": href})

    if fl["fuera_de_servicio"]:
        nombres = ", ".join(f"{e['ci']}" + (f" ({e['dias']} d)" if e["dias"] else "") for e in fl["fuera_de_servicio"][:6])
        resto = len(fl["fuera_de_servicio"]) - 6
        add("critico", "Flota", f"{len(fl['fuera_de_servicio'])} equipos fuera de servicio",
            nombres + (f" y {resto} más" if resto > 0 else ""), "/mantenimiento#equipos")
    if fl["preventivos_vencidos"]:
        add("critico", "Mantenimiento", f"{fl['preventivos_vencidos']} preventivos vencidos",
            f"{fl['preventivos_proximos']} más por vencer" if fl["preventivos_proximos"] else "Revisar el plan preventivo",
            "/mantenimiento#preventivo")
    psc = _partes_sin_control(conn, hoy)
    if psc["partes"]:
        add("aviso", "Operaciones", f"{psc['partes']} partes sin controlar hace más de {DIAS_PARTE_SIN_CONTROL} días",
            f"{_monto('', psc['horas'])[:-3]} h sin poder certificar · el más antiguo es del {_dmy(psc['desde'])}", "/operaciones#partes")
    for c in dt["centros"]:
        if c["faltante"]:
            add("aviso", "Dotación", f"{c['centro']}: faltan {c['faltante']} personas",
                ", ".join(f"{x['funcion']} ({x['faltan']})" for x in c["faltantes"][:5]), "/operaciones#tarja")
    for oc in ocs:
        if oc["saldo"] <= 0 or oc["monto"] <= 0:
            continue
        vence = oc["dias_vence"]
        if vence is not None and -VENTANA_SIN_CONTROL <= vence < 0:
            add("critico", "Clientes", f"OC {oc['oc']} vencida con saldo",
                f"{oc['cliente'] or oc['centro']} · venció el {_dmy(oc['vencimiento'])} · saldo {_monto(oc['moneda'], oc['saldo'])}",
                "/operaciones#seguimiento")
        elif vence is not None and 0 <= vence <= DIAS_VENCE_OC:
            add("aviso", "Clientes", f"OC {oc['oc']} vence en {vence} días",
                f"{oc['cliente'] or oc['centro']} · saldo {_monto(oc['moneda'], oc['saldo'])}", "/operaciones#seguimiento")
        elif oc["pct_saldo"] is not None and oc["pct_saldo"] <= SALDO_OC_ALERTA and (vence is None or vence >= 0):
            add("aviso", "Clientes", f"OC {oc['oc']} casi agotada",
                f"{oc['cliente'] or oc['centro']} · queda el {oc['pct_saldo'] * 100:.0f} % ({_monto(oc['moneda'], oc['saldo'])})",
                "/operaciones#seguimiento")
    salida.sort(key=lambda a: a["nivel"] != "critico")
    return salida


# ---------------------------------------------------------------- entrada
def resumen(conn, desde=None, hasta=None, hoy=None):
    hoy = hoy or date.today()
    hasta = _fecha(hasta, hoy)
    desde = _fecha(desde, date(hasta.year, hasta.month, 1))
    if desde > hasta:
        raise EjecutivoError("La fecha «desde» es posterior a «hasta».")
    if (hasta - desde).days > 3 * 366:
        raise EjecutivoError("El período máximo es de 3 años.")
    dias = (hasta - desde).days
    hasta_ant = desde - timedelta(days=1)
    desde_ant = hasta_ant - timedelta(days=dias)

    # Cada sección se calcula por separado: si el esquema de una base no la soporta,
    # esa sección queda vacía y se informa en "errores", sin tirar el resto del tablero.
    errores = []

    def seccion(nombre, fn, vacio):
        try:
            return fn()
        except (sqlite3.Error, KeyError, TypeError, ValueError) as exc:
            errores.append({"seccion": nombre, "detalle": str(exc)})
            return vacio

    sin_monto = {"cantidad": 0, "total": 0}
    fl = seccion("Flota", lambda: flota(conn), {
        "total": 0, "estados": {}, "disponibilidad": None, "por_proyecto": [], "fuera_de_servicio": [],
        "ot_activas": 0, "novedades_abiertas": 0, "preventivos_vencidos": 0, "preventivos_proximos": 0})
    dt = seccion("Dotación", lambda: dotacion(conn, hoy), {
        "fecha": hoy.isoformat(), "requerido": 0, "cubierto": 0, "faltante": 0, "cobertura": None, "centros": []})
    ocs = seccion("OC de clientes", lambda: ordenes_cliente(conn, hoy), [])
    return {
        "desde": desde.isoformat(), "hasta": hasta.isoformat(), "hoy": hoy.isoformat(),
        "desde_anterior": desde_ant.isoformat(), "hasta_anterior": hasta_ant.isoformat(),
        "produccion": seccion("Producción", lambda: produccion(conn, desde, hasta, desde_ant, hasta_ant), {
            "horas": 0, "partes": 0, "equipos": 0, "horas_sin_control": 0, "partes_sin_control": 0,
            "horas_anterior": 0, "horas_por_mes": [], "horas_por_centro": []}),
        "certificacion": seccion("Certificación", lambda: certificacion(conn, desde, hasta, desde_ant, hasta_ant),
                                 {"por_moneda": {}, "por_moneda_anterior": {}, "por_mes": {}}),
        "ordenes_cliente": ocs,
        "flota": fl,
        "mantenimiento": seccion("Mantenimiento", lambda: mantenimiento(conn, hasta), {
            "moneda": "", "costo_mensual": [], "costo_correctivo": 0, "costo_preventivo": 0, "costo_total": 0,
            "dias_medio_ot": None, "ot_finalizadas": 0}),
        "dotacion": dt,
        "compras": seccion("Compras", lambda: compras(conn, desde, hasta),
                           {"ars": dict(sin_monto), "usd": dict(sin_monto), "solicitudes_en_revision": 0}),
        "alertas": seccion("Alertas", lambda: alertas(conn, hoy, fl, dt, ocs), []),
        "errores": errores,
    }
