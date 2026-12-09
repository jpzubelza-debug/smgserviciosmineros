"""Operaciones › Combustible: combustible que entrega el cliente, conciliado contra el gasoil de los partes diarios.

    entregas (combustible_entregas): litros que el cliente deja en el tanque de la obra, sin precio
    períodos (combustible_periodos): corridos por centro de costos; al cerrar se cargan los litros y el precio o el total
      que liquida el cliente, y ese total es el descuento del acta de medición

Los egresos NO se guardan: salen siempre de los partes diarios (horas_maquinas.gasoil) del centro de costos y las fechas.

Arrastre: saldo final = saldo inicial + entregado − consumido, y es el saldo inicial del período siguiente. Mientras el
anterior está abierto se calcula en vivo (provisorio); al cerrarlo queda guardado en el siguiente. Si después se corrige un
parte de un período cerrado, el arrastre guardado no cambia solo: se avisa la diferencia (se reabre y se vuelve a cerrar).

Acta: el descuento va a UNA sola acta. Se imputa solo si hay exactamente un acta del centro de costos con las mismas
fechas; si hay varias (más de una OC o seguimiento) o las fechas no coinciden, la elige el usuario. Nunca se duplica.

Las funciones reciben una conexión SQLite abierta y no hacen commit: main.py las envuelve en BEGIN IMMEDIATE.
Los errores son am.AmError, con los mismos códigos que las actas.
"""
import io
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import actas_medicion as am

PANEL = "combustible"
MODOS = ("precio", "total")
MIN_OBSERVACION = 5

DDL = (
    """
    CREATE TABLE IF NOT EXISTS combustible_periodos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        centro_costo_id INTEGER NOT NULL,
        desde TEXT NOT NULL,
        hasta TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'abierto' CHECK (estado IN ('abierto', 'cerrado')),
        saldo_inicial_litros NUMERIC NOT NULL DEFAULT 0,
        litros_liquidados NUMERIC,
        modo_liquidacion TEXT CHECK (modo_liquidacion IN ('precio', 'total')),
        precio_litro NUMERIC,
        total_liquidado NUMERIC,
        observacion_cierre TEXT,
        cerrado_por TEXT, cerrado_at TEXT,
        created_by TEXT, created_at TEXT NOT NULL,
        CHECK (desde <= hasta),
        CHECK (estado = 'abierto' OR (litros_liquidados IS NOT NULL AND modo_liquidacion IS NOT NULL
               AND precio_litro IS NOT NULL AND total_liquidado IS NOT NULL)),
        UNIQUE (centro_costo_id, desde),
        FOREIGN KEY (centro_costo_id) REFERENCES centros_costos (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS combustible_entregas (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        centro_costo_id INTEGER NOT NULL,
        fecha TEXT NOT NULL,
        remito TEXT,
        litros NUMERIC NOT NULL CHECK (litros > 0),
        observaciones TEXT,
        periodo_id INTEGER,
        created_by TEXT, created_at TEXT NOT NULL,
        updated_by TEXT, updated_at TEXT,
        FOREIGN KEY (centro_costo_id) REFERENCES centros_costos (id) ON DELETE RESTRICT,
        FOREIGN KEY (periodo_id) REFERENCES combustible_periodos (id) ON DELETE SET NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_combustible_entregas ON combustible_entregas (centro_costo_id, fecha)",
)


def migrar(conn):
    """Agrega las tablas y las columnas de actas y centros de costos. Idempotente; va después de am.migrar."""
    for sentencia in DDL:
        conn.execute(sentencia)
    for tabla, columnas in (
        ("centros_costos", {"combustible_provisto_cliente": "INTEGER NOT NULL DEFAULT 0"}),
        ("am_mediciones", {"combustible_periodo_id": "INTEGER REFERENCES combustible_periodos (id)",
                           "descuento_combustible": "NUMERIC", "descuento_combustible_manual": "NUMERIC"}),
    ):
        existentes = {f[1] for f in conn.execute(f"PRAGMA table_info({tabla})").fetchall()}
        for nombre, definicion in columnas.items():
            if nombre not in existentes:
                conn.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {definicion}")


# ============================================================================
# Utilidades
# ============================================================================
def _red(valor, decimales):
    return float(Decimal(str(valor)).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP))


def _numero(valor, campo, decimales=2, admite_cero=False):
    n = am.num(valor)
    try:
        n = None if n is None else _red(n, decimales)
    except InvalidOperation:
        n = None
    if n is None:
        am._err("DATOS", f"{campo}: ingrese un número")
    if n < 0 or (n == 0 and not admite_cero):
        am._err("DATOS", f"{campo}: debe ser {'cero o más' if admite_cero else 'mayor que cero'}")
    return n


def _mas_dias(iso, dias):
    return (date.fromisoformat(iso) + timedelta(days=dias)).isoformat()


def _fin_de_periodo(desde):
    """Un mes desde «desde» (mes calendario si empieza el día 1)."""
    return (am._sumar_meses(date.fromisoformat(desde), 1) - timedelta(days=1)).isoformat()


def _centro(conn, cc_id, exigir=True):
    c = am._fila(conn, """SELECT cc.id, cc.nombre, cc.moneda, cc.cliente_id, COALESCE(cc.combustible_provisto_cliente, 0) AS provisto
                          FROM centros_costos cc WHERE cc.id = ?""", (cc_id,))
    if not c:
        am._err("NO_EXISTE", "centro de costos inexistente")
    if exigir and not c["provisto"]:
        am._err("DATOS", "el centro de costos no tiene marcado «Combustible provisto por el cliente»")
    return c


def _cliente(conn, cc):
    """Cliente del seguimiento del centro de costos; si no hay, el del propio centro (cliente_id guarda 000003 como 3)."""
    f = am._fila(conn, """SELECT cl.razon_social AS n FROM seguimiento_cc s JOIN clientes cl ON cl.codigo = s.cliente_codigo
                          WHERE s.centro_costo_id = ? ORDER BY s.id LIMIT 1""", (cc["id"],))
    if not f and cc["cliente_id"] not in (None, ""):
        f = am._fila(conn, """SELECT razon_social AS n FROM clientes
                              WHERE codigo = ? OR CAST(codigo AS INTEGER) = CAST(? AS INTEGER) LIMIT 1""",
                     (str(cc["cliente_id"]), cc["cliente_id"]))
    return am._texto(f["n"]) if f else ""


def _periodo(conn, periodo_id):
    p = am._fila(conn, "SELECT * FROM combustible_periodos WHERE id = ?", (periodo_id,))
    if not p:
        am._err("NO_EXISTE", "período de combustible inexistente")
    return p


def _anterior(conn, p):
    return am._fila(conn, "SELECT * FROM combustible_periodos WHERE centro_costo_id = ? AND hasta < ? ORDER BY hasta DESC LIMIT 1",
                    (p["centro_costo_id"], p["desde"]))


def _siguiente(conn, p):
    return am._fila(conn, "SELECT * FROM combustible_periodos WHERE centro_costo_id = ? AND desde > ? ORDER BY desde LIMIT 1",
                    (p["centro_costo_id"], p["hasta"]))


def _evento(conn, periodo_id, nombre, usuario, detalle=None):
    am.evento(conn, "COMBUSTIBLE", periodo_id, nombre, usuario, detalle)


# ============================================================================
# Litros: entregas, consumo de los partes y saldo
# ============================================================================
def _entregas(conn, cc_id, desde, hasta):
    return am._filas(conn, """SELECT id, fecha, remito, litros, observaciones, periodo_id FROM combustible_entregas
                              WHERE centro_costo_id = ? AND fecha BETWEEN ? AND ? ORDER BY fecha, id""", (cc_id, desde, hasta))


def _partes(conn, cc_id, desde, hasta):
    """Partes del centro de costos en el período (mismo criterio de centro y de fecha que las actas)."""
    return am._partes_periodo(conn, desde, hasta, cc=cc_id)


def _litros(p):
    return am.num(p.get("gasoil")) or 0.0


def _saldo_propio(conn, p):
    """Entregado − consumido del período, sin el arrastre."""
    entregado = sum(e["litros"] for e in _entregas(conn, p["centro_costo_id"], p["desde"], p["hasta"]))
    return entregado - sum(_litros(x) for x in _partes(conn, p["centro_costo_id"], p["desde"], p["hasta"]))


def saldo_inicial(conn, p):
    """(litros, provisorio). Con el anterior abierto se calcula en vivo; si no, vale el guardado."""
    pendientes, actual = [], p
    while True:
        ant = _anterior(conn, actual)
        if not ant or ant["estado"] == "cerrado":
            break
        pendientes.append(ant)
        actual = ant
    if not pendientes:
        return float(p["saldo_inicial_litros"]), False
    saldo = float(pendientes[-1]["saldo_inicial_litros"]) + sum(_saldo_propio(conn, x) for x in pendientes)
    return _red(saldo, 2), True


# ============================================================================
# Consumo por equipo
# ============================================================================
def _consumo_por_equipo(partes, descripciones):
    """Un equipo mide km si la mayoría de sus partes con uso cargan km (las camionetas también cargan horas); si no, horas."""
    por_ci = {}
    for p in partes:
        por_ci.setdefault(p["_ci"], []).append(p)
    total = sum(_litros(p) for p in partes)
    equipos = []
    for ci, lista in por_ci.items():
        hs = [max(am.num(p.get("total_hs")) or 0.0, 0.0) for p in lista]
        km = [max(am.num(p.get("km_total")) or 0.0, 0.0) for p in lista]
        con_uso = sum(1 for h, k in zip(hs, km) if h or k)
        unidad = "km" if sum(1 for k in km if k) * 2 > con_uso else "hs"
        litros = sum(_litros(p) for p in lista)
        uso = sum(km) if unidad == "km" else sum(hs)
        equipos.append({
            "ci": ci, "descripcion": descripciones.get(ci, ""), "partes": len(lista), "unidad": unidad,
            "horas": _red(sum(hs), 2), "km": _red(sum(km), 2), "litros": _red(litros, 2),
            "rendimiento": _red(litros / uso * (100 if unidad == "km" else 1), 2) if uso and litros else None,
            "pct": _red(litros / total * 100, 1) if total else 0.0,
        })
    equipos.sort(key=lambda x: (-x["litros"], x["ci"]))
    return equipos


# ============================================================================
# Imputación al acta de medición
# ============================================================================
_SQL_ACTAS = """SELECT m.id, m.numero, m.estado, m.periodo_desde, m.periodo_hasta, m.seguimiento_cc_id, m.combustible_periodo_id,
                       m.descuento_combustible, m.descuento_combustible_manual, m.orden_compra_cliente_id,
                       o.orden_compra, o.numero AS oc_numero, o.moneda
                FROM am_mediciones m JOIN seguimiento_cc s ON s.id = m.seguimiento_cc_id
                JOIN Orden_de_compra_cliente o ON o.id = m.orden_compra_cliente_id
                WHERE m.estado <> 'ANULADA' """


def _actas_del_periodo(conn, p):
    """Actas vigentes del centro de costos que se superponen con el período. exacta = mismas fechas."""
    actas = am._filas(conn, _SQL_ACTAS + "AND s.centro_costo_id = ? AND m.periodo_desde <= ? AND m.periodo_hasta >= ? ORDER BY m.id",
                      (p["centro_costo_id"], p["hasta"], p["desde"]))
    for a in actas:
        a["exacta"] = a["periodo_desde"] == p["desde"] and a["periodo_hasta"] == p["hasta"]
        a["certificado"] = am._cert_vigente(conn, a["id"])
    return actas


def _acta_imputada(conn, periodo_id):
    return am._fila(conn, _SQL_ACTAS + "AND m.combustible_periodo_id = ?", (periodo_id,))


def _imputable(a):
    return not a["certificado"] and not a["combustible_periodo_id"]


def _guardar_imputacion(conn, p, acta_id):
    conn.execute("""UPDATE am_mediciones SET combustible_periodo_id = ?, descuento_combustible = ?, descuento_combustible_manual = NULL
                    WHERE id = ?""", (p["id"], p["total_liquidado"], acta_id))


def _quitar_imputacion(conn, acta_id):
    conn.execute("""UPDATE am_mediciones SET combustible_periodo_id = NULL, descuento_combustible = NULL,
                    descuento_combustible_manual = NULL WHERE id = ?""", (acta_id,))


def _imputar_automatico(conn, p, usuario):
    if p["estado"] != "cerrado" or _acta_imputada(conn, p["id"]):
        return
    exactas = [a for a in _actas_del_periodo(conn, p) if a["exacta"]]
    if len(exactas) == 1 and _imputable(exactas[0]):
        _guardar_imputacion(conn, p, exactas[0]["id"])
        _evento(conn, p["id"], "IMPUTADO", usuario, {"acta_id": exactas[0]["id"], "automatico": True, "importe": p["total_liquidado"]})


def imputar(conn, periodo_id, acta_id, usuario):
    """Elige el acta que recibe el descuento (o la cambia)."""
    p = _periodo(conn, periodo_id)
    if p["estado"] != "cerrado":
        am._err("DATOS", "el período está abierto: se imputa al cerrarlo")
    destino = next((a for a in _actas_del_periodo(conn, p) if a["id"] == acta_id), None)
    if not destino:
        am._err("DATOS", "el acta no es de este centro de costos o no se superpone con el período")
    actual = _acta_imputada(conn, periodo_id)
    if actual and actual["id"] == acta_id:
        return vista_periodo(conn, p)
    if not _imputable(destino):
        am._err("INMUTABLE", "el acta ya tiene un certificado vigente o el descuento de otro período")
    if actual:
        _exigir_acta_editable(conn, actual)
        _quitar_imputacion(conn, actual["id"])
    _guardar_imputacion(conn, p, acta_id)
    _evento(conn, periodo_id, "IMPUTADO", usuario, {"acta_id": acta_id, "importe": p["total_liquidado"]})
    return vista_periodo(conn, p)


def _exigir_acta_editable(conn, acta):
    if am._cert_vigente(conn, acta["id"]):
        am._err("INMUTABLE", f"el acta N° {acta['numero']} tiene un certificado vigente; anúlelo primero")
    if acta["estado"] != "BORRADOR":
        am._err("INMUTABLE", f"el acta N° {acta['numero']} está cerrada; reábrala primero")


def cambiar_descuento(conn, periodo_id, importe, usuario):
    """Descuento manual del acta; importe None restaura el automático."""
    p = _periodo(conn, periodo_id)
    acta = _acta_imputada(conn, periodo_id)
    if p["estado"] != "cerrado" or not acta:
        am._err("DATOS", "el período no tiene un descuento imputado a un acta")
    _exigir_acta_editable(conn, acta)
    manual = None if importe is None else _numero(importe, "Descuento", admite_cero=True)
    conn.execute("UPDATE am_mediciones SET descuento_combustible_manual = ? WHERE id = ?", (manual, acta["id"]))
    _evento(conn, periodo_id, "DESCUENTO_RESTAURADO" if manual is None else "DESCUENTO_EDITADO", usuario,
            {"acta_id": acta["id"], "automatico": acta["descuento_combustible"], "antes": acta["descuento_combustible_manual"], "manual": manual})
    return vista_periodo(conn, p)


def al_guardar_acta(conn, acta_id, usuario):
    """La llaman las actas al crearse, modificarse o reabrirse: revisa la imputación con las fechas nuevas."""
    a = am._fila(conn, _SQL_ACTAS + "AND m.id = ?", (acta_id,))
    if not a:
        return
    if a["combustible_periodo_id"]:
        p = _periodo(conn, a["combustible_periodo_id"])
        if any(x["id"] == acta_id for x in _actas_del_periodo(conn, p)):
            return
        _quitar_imputacion(conn, acta_id)
        _evento(conn, p["id"], "IMPUTACION_QUITADA", usuario, {"acta_id": acta_id, "motivo": "el acta cambió de fechas"})
        _imputar_automatico(conn, p, usuario)
    cc = conn.execute("SELECT centro_costo_id FROM seguimiento_cc WHERE id = ?", (a["seguimiento_cc_id"],)).fetchone()
    p = am._fila(conn, "SELECT * FROM combustible_periodos WHERE centro_costo_id = ? AND desde = ? AND hasta = ?",
                 (cc[0], a["periodo_desde"], a["periodo_hasta"]))
    if p:
        _imputar_automatico(conn, p, usuario)


def _descuento_de(a):
    """Descuento que vale: el manual si lo hay (0 incluido), si no el automático."""
    auto = float(a["descuento_combustible"] or 0)
    manual = a["descuento_combustible_manual"]
    return {"automatico": _red(auto, 2), "manual": None if manual is None else _red(manual, 2),
            "aplicado": _red(auto if manual is None else manual, 2)}


def para_acta(conn, acta):
    """Combustible del acta para su resumen económico. None si la obra no tiene combustible provisto por el cliente.
    situacion: imputado | abierto (neto provisorio) | sin_imputar (período cerrado, descuento en otra acta o por elegir) | sin_periodo."""
    cc = am._fila(conn, """SELECT cc.id, COALESCE(cc.combustible_provisto_cliente, 0) AS provisto FROM seguimiento_cc s
                           JOIN centros_costos cc ON cc.id = s.centro_costo_id WHERE s.id = ?""", (acta["seguimiento_cc_id"],))
    imputado = acta.get("combustible_periodo_id")
    if not cc or not (cc["provisto"] or imputado):
        return None
    if imputado:
        p = _periodo(conn, imputado)
        periodos, situacion = [p], "imputado"
    else:
        periodos = am._filas(conn, """SELECT * FROM combustible_periodos WHERE centro_costo_id = ? AND desde <= ? AND hasta >= ?
                                      ORDER BY desde""", (cc["id"], acta["periodo_hasta"], acta["periodo_desde"]))
        if not periodos:
            situacion = "sin_periodo"
        elif any(x["estado"] == "abierto" for x in periodos):
            situacion = "abierto"
        else:
            situacion = "sin_imputar"
    salida = {"centro_costo_id": cc["id"], "situacion": situacion,
              "periodos": [{k: x[k] for k in ("id", "desde", "hasta", "estado", "litros_liquidados", "precio_litro", "total_liquidado",
                                              "observacion_cierre")} for x in periodos],
              "automatico": 0.0, "manual": None, "aplicado": 0.0}
    if imputado:
        salida.update(_descuento_de(acta))
    elif situacion == "sin_imputar":
        otras = [_acta_imputada(conn, x["id"]) for x in periodos]
        if otras and all(otras):  # el descuento ya está, completo, en otras actas: acá no falta nada
            salida["situacion"] = "en_otra_acta"
            salida["actas"] = [f"N° {o['numero']} (OC {o['orden_compra'] or o['oc_numero']})" for o in otras]
    return salida


# ============================================================================
# Pantalla
# ============================================================================
def opciones(conn):
    """Centros de costos con combustible provisto por el cliente y sus períodos."""
    hoy = am._hoy()
    centros = am._filas(conn, """SELECT id, nombre, moneda, cliente_id FROM centros_costos
                                 WHERE COALESCE(combustible_provisto_cliente, 0) = 1 AND COALESCE(activo, 1) = 1 ORDER BY id""")
    for c in centros:
        c["cliente"] = _cliente(conn, c)
        c["periodos"] = am._filas(conn, "SELECT id, desde, hasta, estado FROM combustible_periodos WHERE centro_costo_id = ? ORDER BY desde DESC",
                                  (c["id"],))
    return {"centros": centros, "hoy": hoy}


def pendientes(conn):
    """Para el Panel: períodos abiertos de obras activas. vencidos = ya terminaron y falta la liquidación del cliente."""
    filas = am._filas(conn, """SELECT p.id, p.centro_costo_id, p.desde, p.hasta FROM combustible_periodos p
                               JOIN centros_costos cc ON cc.id = p.centro_costo_id
                               WHERE p.estado = 'abierto' AND COALESCE(cc.activo, 1) = 1
                                 AND COALESCE(cc.combustible_provisto_cliente, 0) = 1 ORDER BY p.hasta, p.id""")
    hoy = am._hoy()
    vencidos = [f for f in filas if f["hasta"] < hoy]
    centros = conn.execute("SELECT COUNT(*) FROM centros_costos WHERE COALESCE(combustible_provisto_cliente, 0) = 1 "
                           "AND COALESCE(activo, 1) = 1").fetchone()[0]
    return {"centros": centros, "vencidos": len(vencidos), "en_curso": len(filas) - len(vencidos),
            "primero": (vencidos or filas or [None])[0]}


def vista(conn, cc_id, desde, hasta):
    """Todo lo de la pantalla para un centro de costos y un rango.
    Si el rango no es un período (p. ej. «7 días»), muestra entregas y consumo sin saldo ni cierre."""
    cc = _centro(conn, cc_id)
    desde, hasta = am._iso(desde, "desde"), am._iso(hasta, "hasta")
    if desde > hasta:
        am._err("DATOS", "el período termina antes de empezar")
    p = am._fila(conn, "SELECT * FROM combustible_periodos WHERE centro_costo_id = ? AND desde = ? AND hasta = ?", (cc_id, desde, hasta))
    entregas = _entregas(conn, cc_id, desde, hasta)
    partes = _partes(conn, cc_id, desde, hasta)
    equipos = _consumo_por_equipo(partes, am._descripcion_equipos(conn))
    unidad = {x["ci"]: x["unidad"] for x in equipos}
    desc = {x["ci"]: x["descripcion"] for x in equipos}
    egresos = [{"id": x["id"], "fecha": x["_fecha"], "ci": x["_ci"], "equipo": desc[x["_ci"]], "nro_parte": am._texto(x.get("nro_parte")),
                "legajo": am._texto(x.get("legajo_empleado")), "maquinista": am._texto(x.get("maquinista")), "unidad": unidad[x["_ci"]],
                "uso": _red(am.num(x.get("km_total" if unidad[x["_ci"]] == "km" else "total_hs")) or 0, 2), "litros": _red(_litros(x), 2)}
               for x in partes if _litros(x)]
    entregado = _red(sum(e["litros"] for e in entregas), 2)
    consumido = _red(sum(e["litros"] for e in egresos), 2)
    miden_hs = [x for x in equipos if x["unidad"] == "hs"]
    horas = _red(sum(x["horas"] for x in miden_hs), 2)
    litros_hs = _red(sum(x["litros"] for x in miden_hs), 2)
    salida = {
        "centro": {"id": cc["id"], "nombre": am._texto(cc["nombre"]), "cliente": _cliente(conn, cc)}, "moneda": cc["moneda"] or "USD",
        "desde": desde, "hasta": hasta, "periodo": None, "entregas": entregas, "egresos": egresos, "equipos": equipos,
        "partes_sin_gasoil": len(partes) - len(egresos), "abrir": None, "acta": None, "avisos": [],
        "totales": {"entregado": entregado, "consumido": consumido, "horas": horas, "litros_hs": litros_hs,
                    "consumo_lh": _red(litros_hs / horas, 2) if horas and litros_hs else None},
    }
    if p:
        _completar_periodo(conn, salida, p)
    else:
        salida["abrir"] = _sugerir_apertura(conn, cc_id, desde, hasta)
    segs = conn.execute("SELECT id FROM seguimiento_cc WHERE centro_costo_id = ? AND COALESCE(estado_seguimiento, '') <> 'Finalizado' ORDER BY id",
                        (cc_id,)).fetchall()
    if len(segs) > 1:
        salida["avisos"].append(f"El centro de costos tiene {len(segs)} seguimientos abiertos ({', '.join(f'#{s[0]}' for s in segs)}): "
                                "revise a qué acta se imputa el descuento. No se prorratea.")
    return salida


def vista_periodo(conn, p):
    return vista(conn, p["centro_costo_id"], p["desde"], p["hasta"])


def _completar_periodo(conn, salida, p):
    inicial, provisorio = saldo_inicial(conn, p)
    t = salida["totales"]
    disponible = _red(inicial + t["entregado"], 2)
    ant, sig = _anterior(conn, p), _siguiente(conn, p)
    t.update({"saldo_inicial": inicial, "disponible": disponible, "saldo_final": _red(disponible - t["consumido"], 2)})
    salida["periodo"] = {**p, "arrastre_provisorio": provisorio, "es_primero": ant is None,
                         "anterior": ant and {k: ant[k] for k in ("id", "desde", "hasta", "estado")},
                         "siguiente": sig and {k: sig[k] for k in ("id", "desde", "hasta", "estado")}}
    if p["estado"] == "cerrado" and sig and _red(sig["saldo_inicial_litros"], 2) != t["saldo_final"]:
        salida["avisos"].append(
            f"Los partes de este período cambiaron después del cierre: el saldo hoy da {t['saldo_final']:g} l y al período siguiente "
            f"pasaron {float(sig['saldo_inicial_litros']):g} l. Para actualizar el arrastre, reabra el período y vuelva a cerrarlo.")
    actas = _actas_del_periodo(conn, p)
    imputada = next((a for a in actas if a["combustible_periodo_id"] == p["id"]), None)
    exactas = [a for a in actas if a["exacta"]]
    elegida = imputada or (exactas[0] if len(exactas) == 1 else None)
    bloque = {"imputada": bool(imputada), "acta": None, "bruto": None, "descuento": None, "neto": None, "candidatas": []}
    if elegida:
        completa = am.obtener(conn, elegida["id"])
        res = completa["resultado"]
        bloque["acta"] = {"id": elegida["id"], "numero": elegida["numero"], "estado": elegida["estado"],
                          "orden_compra": elegida["orden_compra"] or f"OC {elegida['oc_numero']}", "items": len(res["items_oc"]),
                          "equipos": len(res["equipos"]), "certificado": elegida["certificado"],
                          "horas": (((res.get("indicadores") or {}).get("general") or {}).get("valores") or {}).get("total_hs"),
                          "editable": elegida["estado"] == "BORRADOR" and not elegida["certificado"]}
        bloque["bruto"] = res["total_importe"]
        if imputada:
            bloque["descuento"] = _descuento_de(imputada)
            bloque["neto"] = _red(res["total_importe"] - bloque["descuento"]["aplicado"], 2)
        salida["moneda"] = elegida["moneda"] or salida["moneda"]
    elif actas and actas[0]["moneda"]:
        salida["moneda"] = actas[0]["moneda"]
    bloque["candidatas"] = [{"id": a["id"], "numero": a["numero"], "orden_compra": a["orden_compra"] or f"OC {a['oc_numero']}",
                             "desde": a["periodo_desde"], "hasta": a["periodo_hasta"], "estado": a["estado"], "exacta": a["exacta"],
                             "imputable": _imputable(a)} for a in actas]
    salida["acta"] = bloque


def _sugerir_apertura(conn, cc_id, desde, hasta):
    """Qué período se puede abrir. El primero, con las fechas elegidas; los demás siguen al último, sin huecos."""
    ultimo = am._fila(conn, "SELECT * FROM combustible_periodos WHERE centro_costo_id = ? ORDER BY hasta DESC LIMIT 1", (cc_id,))
    superpuestos = am._filas(conn, """SELECT id, desde, hasta, estado FROM combustible_periodos
                                      WHERE centro_costo_id = ? AND desde <= ? AND hasta >= ? ORDER BY desde""", (cc_id, hasta, desde))
    if not ultimo:
        return {"desde": desde, "hasta": hasta, "primero": True, "superpuestos": []}
    sig = _mas_dias(ultimo["hasta"], 1)
    return {"desde": sig, "hasta": hasta if desde == sig else _fin_de_periodo(sig), "primero": False, "superpuestos": superpuestos}


# ============================================================================
# Períodos
# ============================================================================
def abrir(conn, cc_id, desde, hasta, usuario, inicial=None):
    _centro(conn, cc_id)
    desde, hasta = am._iso(desde, "desde"), am._iso(hasta, "hasta")
    if desde > hasta:
        am._err("DATOS", "el período termina antes de empezar")
    ultimo = am._fila(conn, "SELECT * FROM combustible_periodos WHERE centro_costo_id = ? ORDER BY hasta DESC LIMIT 1", (cc_id,))
    if ultimo and desde != _mas_dias(ultimo["hasta"], 1):
        am._err("DATOS", f"los períodos son corridos: el próximo empieza el {am._fecha_txt(_mas_dias(ultimo['hasta'], 1))}")
    saldo = 0.0
    if not ultimo:
        saldo = _numero(inicial or 0, "Saldo inicial", admite_cero=True)
    elif ultimo["estado"] == "cerrado":  # no pasa al cerrar por pantalla (el siguiente se crea solo), sí si se borró el siguiente
        saldo = _red(float(ultimo["saldo_inicial_litros"]) + _saldo_propio(conn, ultimo), 2)
    periodo_id = conn.execute("""INSERT INTO combustible_periodos (centro_costo_id, desde, hasta, saldo_inicial_litros, created_by, created_at)
                                 VALUES (?, ?, ?, ?, ?, ?)""", (cc_id, desde, hasta, saldo, usuario, am._ahora())).lastrowid
    _evento(conn, periodo_id, "ABIERTO", usuario, {"desde": desde, "hasta": hasta})
    return vista(conn, cc_id, desde, hasta)


def cambiar_saldo_inicial(conn, periodo_id, litros, usuario):
    """Solo en el primer período: lo que ya había en el tanque. En los demás es el arrastre."""
    p = _periodo(conn, periodo_id)
    if p["estado"] != "abierto":
        am._err("INMUTABLE", "el período está cerrado")
    if _anterior(conn, p):
        am._err("DATOS", "el saldo inicial es el arrastre del período anterior: no se edita")
    saldo = _numero(litros, "Saldo inicial", admite_cero=True)
    conn.execute("UPDATE combustible_periodos SET saldo_inicial_litros = ? WHERE id = ?", (saldo, periodo_id))
    _evento(conn, periodo_id, "SALDO_INICIAL", usuario, {"antes": p["saldo_inicial_litros"], "litros": saldo})
    return vista_periodo(conn, p)


def eliminar_periodo(conn, periodo_id, usuario):
    """Para deshacer una apertura con fechas equivocadas: el último, abierto y sin entregas."""
    p = _periodo(conn, periodo_id)
    if p["estado"] != "abierto":
        am._err("INMUTABLE", "el período está cerrado")
    if _siguiente(conn, p):
        am._err("DATOS", "solo se elimina el último período")
    if _entregas(conn, p["centro_costo_id"], p["desde"], p["hasta"]):
        am._err("DATOS", "el período tiene entregas cargadas")
    # Las actas anuladas conservan su descuento como historial: si alguna apunta a este período, no se borra.
    if conn.execute("SELECT 1 FROM am_mediciones WHERE combustible_periodo_id = ?", (periodo_id,)).fetchone():
        am._err("INMUTABLE", "el período figura en un acta de medición")
    conn.execute("DELETE FROM combustible_periodos WHERE id = ?", (periodo_id,))
    _evento(conn, periodo_id, "ELIMINADO", usuario, {"centro_costo_id": p["centro_costo_id"], "desde": p["desde"], "hasta": p["hasta"]})
    return {"ok": True}


def liquidacion(modo, litros, precio, total):
    """(precio_litro, total_liquidado) según lo que informa el cliente."""
    if modo == "precio":
        precio = _numero(precio, "Precio por litro", 4)
        return precio, _red(Decimal(str(litros)) * Decimal(str(precio)), 2)
    total = _numero(total, "Total liquidado")
    return _red(Decimal(str(total)) / Decimal(str(litros)), 4), total


def cerrar(conn, periodo_id, datos, usuario):
    p = _periodo(conn, periodo_id)
    if p["estado"] != "abierto":
        am._err("DATOS", "el período ya está cerrado")
    ant = _anterior(conn, p)
    if ant and ant["estado"] == "abierto":
        am._err("DATOS", f"primero cierre el período anterior ({am._fecha_txt(ant['desde'])} al {am._fecha_txt(ant['hasta'])})")
    modo = am._texto(datos.get("modo_liquidacion"))
    if modo not in MODOS:
        am._err("DATOS", "indique si el cliente informa el precio por litro o el total")
    litros = _numero(datos.get("litros_liquidados"), "Litros liquidados")
    precio, total = liquidacion(modo, litros, datos.get("precio_litro"), datos.get("total_liquidado"))
    entregas = _entregas(conn, p["centro_costo_id"], p["desde"], p["hasta"])
    entregado = _red(sum(e["litros"] for e in entregas), 2)
    diferencia = _red(litros - entregado, 2)
    observacion = am._texto(datos.get("observacion_cierre"))[:2000]
    if diferencia and len(observacion) < MIN_OBSERVACION:
        am._err("DATOS", f"el cliente liquida {abs(diferencia):g} l {'de más' if diferencia > 0 else 'de menos'} respecto de los remitos: "
                         "deje una observación del cierre")
    saldo_final = _red(float(p["saldo_inicial_litros"]) + _saldo_propio(conn, p), 2)
    conn.execute("""UPDATE combustible_periodos SET estado = 'cerrado', litros_liquidados = ?, modo_liquidacion = ?, precio_litro = ?,
                    total_liquidado = ?, observacion_cierre = ?, cerrado_por = ?, cerrado_at = ? WHERE id = ?""",
                 (litros, modo, precio, total, observacion or None, usuario, am._ahora(), periodo_id))
    conn.execute("UPDATE combustible_entregas SET periodo_id = ? WHERE centro_costo_id = ? AND fecha BETWEEN ? AND ?",
                 (periodo_id, p["centro_costo_id"], p["desde"], p["hasta"]))
    sig = _siguiente(conn, p)
    if sig:
        conn.execute("UPDATE combustible_periodos SET saldo_inicial_litros = ? WHERE id = ?", (saldo_final, sig["id"]))
    else:
        desde = _mas_dias(p["hasta"], 1)
        conn.execute("""INSERT INTO combustible_periodos (centro_costo_id, desde, hasta, saldo_inicial_litros, created_by, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)""", (p["centro_costo_id"], desde, _fin_de_periodo(desde), saldo_final, usuario, am._ahora()))
    _evento(conn, periodo_id, "CERRADO", usuario, {"modo": modo, "litros": litros, "precio": precio, "total": total, "remitos": entregado,
                                                  "diferencia": diferencia, "saldo_final": saldo_final, "observacion": observacion or None})
    p = _periodo(conn, periodo_id)
    _imputar_automatico(conn, p, usuario)
    return vista_periodo(conn, p)


def reabrir(conn, periodo_id, usuario):
    p = _periodo(conn, periodo_id)
    if p["estado"] != "cerrado":
        am._err("DATOS", "el período no está cerrado")
    sig = _siguiente(conn, p)
    if sig and sig["estado"] == "cerrado":
        am._err("INMUTABLE", "el período siguiente ya está cerrado; reábralo primero")
    acta = _acta_imputada(conn, periodo_id)
    if acta:
        _exigir_acta_editable(conn, acta)
        _quitar_imputacion(conn, acta["id"])
    # La liquidación queda cargada para no volver a escribirla; con el período abierto no se usa.
    conn.execute("UPDATE combustible_periodos SET estado = 'abierto', cerrado_por = NULL, cerrado_at = NULL WHERE id = ?", (periodo_id,))
    conn.execute("UPDATE combustible_entregas SET periodo_id = NULL WHERE periodo_id = ?", (periodo_id,))
    _evento(conn, periodo_id, "REABIERTO", usuario, {"total": p["total_liquidado"], "acta_id": acta["id"] if acta else None})
    return vista_periodo(conn, p)


# ============================================================================
# Entregas
# ============================================================================
def _periodo_abierto_de(conn, cc_id, fecha):
    p = am._fila(conn, "SELECT * FROM combustible_periodos WHERE centro_costo_id = ? AND ? BETWEEN desde AND hasta", (cc_id, fecha))
    if not p:
        am._err("DATOS", f"no hay un período de combustible que incluya el {am._fecha_txt(fecha)}; ábralo primero")
    if p["estado"] != "abierto":
        am._err("INMUTABLE", f"el período del {am._fecha_txt(p['desde'])} al {am._fecha_txt(p['hasta'])} está cerrado")
    return p


def guardar_entrega(conn, datos, usuario, entrega_id=None):
    actual = None
    if entrega_id:
        actual = am._fila(conn, "SELECT * FROM combustible_entregas WHERE id = ?", (entrega_id,))
        if not actual:
            am._err("NO_EXISTE", "entrega inexistente")
        _periodo_abierto_de(conn, actual["centro_costo_id"], actual["fecha"])
    cc_id = actual["centro_costo_id"] if actual else int(datos.get("centro_costo_id") or 0)
    if not actual:
        _centro(conn, cc_id)
    fecha = am._iso(datos.get("fecha"), "fecha")
    litros = _numero(datos.get("litros"), "Litros")
    remito = am._texto(datos.get("remito"))[:60] or None
    observaciones = am._texto(datos.get("observaciones"))[:500] or None
    p = _periodo_abierto_de(conn, cc_id, fecha)
    if remito:
        repetido = am._fila(conn, "SELECT fecha FROM combustible_entregas WHERE centro_costo_id = ? AND UPPER(remito) = UPPER(?) AND id <> ?",
                            (cc_id, remito, entrega_id or 0))
        if repetido:
            am._err("DUPLICADO", f"el remito {remito} ya está cargado el {am._fecha_txt(repetido['fecha'])}")
    if actual:
        conn.execute("""UPDATE combustible_entregas SET fecha = ?, remito = ?, litros = ?, observaciones = ?, updated_by = ?, updated_at = ?
                        WHERE id = ?""", (fecha, remito, litros, observaciones, usuario, am._ahora(), entrega_id))
    else:
        entrega_id = conn.execute("""INSERT INTO combustible_entregas (centro_costo_id, fecha, remito, litros, observaciones, created_by, created_at)
                                     VALUES (?, ?, ?, ?, ?, ?, ?)""", (cc_id, fecha, remito, litros, observaciones, usuario, am._ahora())).lastrowid
    _evento(conn, p["id"], "ENTREGA_MODIFICADA" if actual else "ENTREGA_CARGADA", usuario,
            {"entrega_id": entrega_id, "fecha": fecha, "remito": remito, "litros": litros,
             "antes": actual and {k: actual[k] for k in ("fecha", "remito", "litros")}})
    return {"ok": True, "id": entrega_id, "periodo": {"desde": p["desde"], "hasta": p["hasta"]}}


def eliminar_entrega(conn, entrega_id, usuario):
    e = am._fila(conn, "SELECT * FROM combustible_entregas WHERE id = ?", (entrega_id,))
    if not e:
        am._err("NO_EXISTE", "entrega inexistente")
    p = _periodo_abierto_de(conn, e["centro_costo_id"], e["fecha"])
    conn.execute("DELETE FROM combustible_entregas WHERE id = ?", (entrega_id,))
    _evento(conn, p["id"], "ENTREGA_ELIMINADA", usuario, {k: e[k] for k in ("id", "fecha", "remito", "litros")})
    return {"ok": True}


# ============================================================================
# Excel
# ============================================================================
def exportar_excel(conn, cc_id, desde, hasta):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    v = vista(conn, cc_id, desde, hasta)
    t, p = v["totales"], v["periodo"]
    cab = PatternFill("solid", fgColor="DCE8F7")
    negrita = Font(bold=True)
    L, USD, PRECIO = "#,##0", "#,##0.00", "#,##0.0000"
    wb = Workbook()

    def hoja(titulo, columnas, filas, formatos, total=None):
        ws = wb.create_sheet(titulo)
        ws.append(columnas)
        for f in filas + ([total] if total else []):
            ws.append(f)
        for c in ws[1]:
            c.font, c.fill = negrita, cab
        if total:
            for c in ws[ws.max_row]:
                c.font = negrita
        for i, fmt in enumerate(formatos, 1):
            ancho = max(len(str(ws.cell(r, i).value or "")) for r in range(1, ws.max_row + 1))
            ws.column_dimensions[get_column_letter(i)].width = min(max(ancho + 2, 11), 50)
            for r in range(2, ws.max_row + 1):
                if fmt:
                    ws.cell(r, i).number_format = fmt
        ws.freeze_panes = "A2"
        return ws

    ws = wb.active
    ws.title = "Resumen"
    cerrado = bool(p) and p["estado"] == "cerrado"
    filas = [("Centro de costos", f"{v['centro']['id']} - {v['centro']['nombre']}", None), ("Cliente", v["centro"]["cliente"], None),
             ("Período", f"{am._fecha_txt(v['desde'])} al {am._fecha_txt(v['hasta'])}", None),
             ("Estado", ("Cerrado" if cerrado else "Abierto, sin valorizar") if p else "Consulta (no es un período)", None)]
    if p:
        filas += [("Arrastre anterior (l)", t["saldo_inicial"], L)]
    filas += [("Entregado según remitos (l)", t["entregado"], L)]
    if p:
        filas += [("Disponible (l)", t["disponible"], L)]
    filas += [("Consumido según partes (l)", t["consumido"], L)]
    if p:
        filas += [("Saldo final / arrastre (l)", t["saldo_final"], L)]
    filas += [("Consumo general (l/h)", t["consumo_lh"], USD)]
    if cerrado:
        m, informado = v["moneda"], p["modo_liquidacion"]
        filas += [("Litros liquidados por el cliente", p["litros_liquidados"], L),
                  ("Diferencia con los remitos (l)", _red(p["litros_liquidados"] - t["entregado"], 2), L),
                  (f"Precio por litro ({m}), {'informado' if informado == 'precio' else 'calculado'}", p["precio_litro"], PRECIO),
                  (f"Total liquidado ({m}), {'informado' if informado == 'total' else 'calculado'}", p["total_liquidado"], USD),
                  ("Observación del cierre", p["observacion_cierre"] or "", None), ("Cerrado por", f"{p['cerrado_por']} · {p['cerrado_at']}", None)]
        a = v["acta"]
        if a and a["imputada"]:
            filas += [(f"Acta N° {a['acta']['numero']} · bruto ({m})", a["bruto"], USD),
                      ("Descuento de combustible" + (" (editado)" if a["descuento"]["manual"] is not None else ""), a["descuento"]["aplicado"], USD),
                      (f"Neto a facturar ({m})", a["neto"], USD)]
    ws.append(["COMBUSTIBLE PROVISTO POR EL CLIENTE"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])
    for etiqueta, valor, fmt in filas:
        ws.append([etiqueta, valor])
        ws.cell(ws.max_row, 1).font = negrita
        if fmt:
            ws.cell(ws.max_row, 2).number_format = fmt
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 44, 48

    fecha = date.fromisoformat
    hoja("Entregas", ["Fecha", "Remito", "Observaciones", "Litros"],
         [[fecha(e["fecha"]), e["remito"], e["observaciones"], e["litros"]] for e in v["entregas"]], ["DD/MM/YYYY", None, None, L],
         ["Total", "", "", t["entregado"]])
    hoja("Egresos (partes)", ["Fecha", "CI", "Equipo", "N.º parte", "Legajo", "Maquinista", "Hs", "Km", "Gasoil (l)"],
         [[fecha(e["fecha"]), e["ci"], e["equipo"], e["nro_parte"], e["legajo"], e["maquinista"], e["uso"] if e["unidad"] == "hs" else None,
           e["uso"] if e["unidad"] == "km" else None, e["litros"]] for e in v["egresos"]],
         ["DD/MM/YYYY", None, None, None, None, None, "#,##0.##", L, L], ["Total", "", "", "", "", "", "", "", t["consumido"]])
    hoja("Consumo por equipo", ["CI", "Equipo", "Partes", "Horas", "Km", "Gasoil (l)", "Rendimiento", "Unidad", "% del consumo"],
         [[x["ci"], x["descripcion"], x["partes"], x["horas"] or None, x["km"] or None, x["litros"], x["rendimiento"],
           "l/100 km" if x["unidad"] == "km" else "l/h", x["pct"]] for x in v["equipos"]],
         [None, None, "0", "#,##0.##", L, L, USD, None, "0.0"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"Combustible_CC{cc_id}_{v['desde']}_{v['hasta']}.xlsx"
