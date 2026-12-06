"""Mantenimiento › Preventivo › Proyección.

Estima la fecha de cada servicio futuro cruzando el intervalo del plan con el ritmo diario del equipo y consolida los
insumos que van a hacer falta en el horizonte.

- Lee mt_prev_planes / mt_prev_equipos y el cálculo de vencimientos de mantenimiento_preventivo (no los modifica): el
  «restante» de cada asignación es exactamente el de GET /api/mantenimiento/preventivo.
- Ritmo diario (mt_prev_ritmo): es del equipo, no de la asignación. El valor manual manda siempre; si el equipo no tiene
  uno cargado se usa el ritmo por defecto que elige la pantalla (ninguno, real 30 d o real 90 d).
- Ritmo real: promedio sobre días CALENDARIO de los partes (horas_maquinas), acotando cada parte a 24 h. Es referencia.
- Lista de insumos por plan (mt_prev_plan_insumos) con variantes por equipo (mt_prev_equipo_insumos: MOD / ADD / DEL).
  Una línea se consume en el ciclo n cuando (n - 1) % cada_ciclos == 0; n = 1 es el PRÓXIMO servicio.
- consolidar_insumos() queda aparte para que una futura «solicitud de compra con el faltante» la reutilice.
"""
import json
import sqlite3
from datetime import timedelta

import mantenimiento as mt
import mantenimiento_preventivo as mpv

MAX_CICLOS = 40
MAX_HS_PARTE = 24      # un parte con más horas es una carga imposible: se acota al promediar
MAX_KM_PARTE = mpv.MAX_KM_JORNADA
BASES = ("manual", "d30", "d90")

DDL = (
    """
    CREATE TABLE IF NOT EXISTS mt_prev_ritmo (
        ci TEXT PRIMARY KEY,
        hs_dia REAL,
        km_dia REAL,
        nota TEXT,
        actualizado_por TEXT,
        actualizado_en TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mt_prev_plan_insumos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        plan_id INTEGER NOT NULL REFERENCES mt_prev_planes (id) ON DELETE CASCADE,
        producto_id INTEGER NOT NULL REFERENCES productos (id),
        cantidad REAL NOT NULL,
        cada_ciclos INTEGER NOT NULL DEFAULT 1,
        activo INTEGER NOT NULL DEFAULT 1,
        actualizado_por TEXT,
        actualizado_en TEXT,
        UNIQUE (plan_id, producto_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mt_prev_equipo_insumos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        plan_id INTEGER NOT NULL REFERENCES mt_prev_planes (id) ON DELETE CASCADE,
        ci TEXT NOT NULL,
        producto_id INTEGER NOT NULL REFERENCES productos (id),
        accion TEXT NOT NULL CHECK (accion IN ('MOD', 'ADD', 'DEL')),
        cantidad REAL,
        cada_ciclos INTEGER DEFAULT 1,
        nota TEXT,
        actualizado_por TEXT,
        actualizado_en TEXT,
        UNIQUE (plan_id, ci, producto_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_mt_prev_equipo_insumos ON mt_prev_equipo_insumos (plan_id, ci)",
    "CREATE INDEX IF NOT EXISTS ix_horas_maquinas_ci_fecha ON horas_maquinas (ci, fecha_parte)",
    # Contador de los informes PR-xxxxx (y registro de qué se emitió)
    """
    CREATE TABLE IF NOT EXISTS mt_prev_proyeccion_informes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        numero TEXT,
        parametros_json TEXT,
        generado_por TEXT NOT NULL,
        generado_en TEXT NOT NULL
    )
    """,
)


def migrar(conn):
    for sentencia in DDL:
        conn.execute(sentencia)


# ============================================================================
# Ritmo diario
# ============================================================================
def _real_num(col):
    return f"CAST(REPLACE(TRIM(CAST({col} AS TEXT)), ',', '.') AS REAL)"


def ritmo_real(conn, hoy_=None):
    """{CI: {hs_dia_30, km_dia_30, hs_dia_90, km_dia_90, dias_con_parte_90, ultimo_parte}} sobre días calendario."""
    hoy_ = hoy_ or mt.hoy()
    d30 = (hoy_ - timedelta(days=29)).isoformat()
    d90 = (hoy_ - timedelta(days=89)).isoformat()
    hs = f"MIN(MAX(COALESCE({_real_num('total_hs')}, 0), 0), {MAX_HS_PARTE})"
    km = f"MIN(MAX(COALESCE({_real_num('km_total')}, 0), 0), {MAX_KM_PARTE})"
    sql = f"""
        SELECT UPPER(TRIM(ci)) AS ci,
               SUM(CASE WHEN f >= :d30 THEN hs ELSE 0 END) / 30.0 AS hs_dia_30,
               SUM(CASE WHEN f >= :d30 THEN km ELSE 0 END) / 30.0 AS km_dia_30,
               SUM(hs) / 90.0 AS hs_dia_90,
               SUM(km) / 90.0 AS km_dia_90,
               COUNT(DISTINCT CASE WHEN hs > 0 OR km > 0 THEN f END) AS dias_con_parte_90
        FROM (SELECT ci, substr(fecha_parte, 1, 10) AS f, {hs} AS hs, {km} AS km FROM horas_maquinas
              WHERE TRIM(COALESCE(ci, '')) <> ''
                AND fecha_parte GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'
                AND substr(fecha_parte, 1, 10) >= :d90 AND substr(fecha_parte, 1, 10) <= :hoy)
        GROUP BY UPPER(TRIM(ci))"""
    salida = {}
    for f in conn.execute(sql, {"d30": d30, "d90": d90, "hoy": hoy_.isoformat()}):
        salida[f["ci"]] = {k: (round(f[k], 2) if isinstance(f[k], float) else f[k]) for k in f.keys() if k != "ci"}
    # último parte (cualquier fecha válida), aunque sea anterior a la ventana de 90 días
    for f in conn.execute(
            """SELECT UPPER(TRIM(ci)) AS ci, MAX(substr(fecha_parte, 1, 10)) AS ultimo FROM horas_maquinas
               WHERE TRIM(COALESCE(ci, '')) <> '' AND fecha_parte GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'
                 AND substr(fecha_parte, 1, 10) <= ? GROUP BY UPPER(TRIM(ci))""", (hoy_.isoformat(),)):
        salida.setdefault(f["ci"], {"hs_dia_30": 0.0, "km_dia_30": 0.0, "hs_dia_90": 0.0, "km_dia_90": 0.0,
                                    "dias_con_parte_90": 0})["ultimo_parte"] = f["ultimo"]
    return salida


def _manuales(conn):
    return {f["ci"].strip().upper(): dict(f) for f in conn.execute("SELECT * FROM mt_prev_ritmo")}


def _vehiculos(conn):
    return {f["codigo"].strip().upper(): f for f in conn.execute(
        "SELECT codigo, marca, modelo, tipo FROM vehiculos WHERE TRIM(COALESCE(codigo, '')) <> ''")}


def _cis_asignados(conn):
    return [f[0] for f in conn.execute(
        """SELECT DISTINCT UPPER(TRIM(a.ci)) FROM mt_prev_equipos a JOIN mt_prev_planes p ON p.id = a.plan_id
           WHERE a.activo = 1 AND p.activo = 1 ORDER BY 1""")]


def ritmos(conn):
    """Equipos con preventivo asignado: ritmo manual (None = no cargado) y los promedios reales de referencia."""
    real, man, veh = ritmo_real(conn), _manuales(conn), _vehiculos(conn)
    planes = {}
    for f in conn.execute("""SELECT UPPER(TRIM(a.ci)) AS ci, p.nombre FROM mt_prev_equipos a JOIN mt_prev_planes p ON p.id = a.plan_id
                             WHERE a.activo = 1 AND p.activo = 1 ORDER BY p.nombre"""):
        planes.setdefault(f["ci"], []).append(f["nombre"])
    salida = []
    for ci in _cis_asignados(conn):
        r, m = real.get(ci, {}), man.get(ci, {})
        salida.append({
            "ci": ci, "display": mt._equipo_display(veh[ci]) if ci in veh else ci, "planes": planes.get(ci, []),
            "hs_dia": m.get("hs_dia"), "km_dia": m.get("km_dia"), "nota": m.get("nota"),
            "actualizado_por": m.get("actualizado_por"), "actualizado_en": m.get("actualizado_en"),
            "hs_dia_30": r.get("hs_dia_30", 0.0), "km_dia_30": r.get("km_dia_30", 0.0),
            "hs_dia_90": r.get("hs_dia_90", 0.0), "km_dia_90": r.get("km_dia_90", 0.0),
            "dias_con_parte_90": r.get("dias_con_parte_90", 0), "ultimo_parte": r.get("ultimo_parte"),
        })
    return salida


def guardar_ritmo(conn, ci, datos, usuario):
    """Ritmo manual del equipo. hs_dia y km_dia vacíos = se quita el manual (vuelve al ritmo por defecto)."""
    ci = str(ci or "").strip().upper()
    if not ci:
        mt._err("VALIDACION", "Falta el equipo.")
    hs = mpv._num(datos.get("hs_dia"), "las horas por día", minimo=0)
    km = mpv._num(datos.get("km_dia"), "los km por día", minimo=0)
    if hs is not None and hs > 24:
        mt._err("VALIDACION", "Un equipo no puede trabajar más de 24 horas por día.")
    nota = mt._texto(datos.get("nota"), "la nota", obligatorio=False, maximo=300) or None
    if hs is None and km is None:
        conn.execute("DELETE FROM mt_prev_ritmo WHERE UPPER(ci) = ?", (ci,))
    else:
        conn.execute("""INSERT INTO mt_prev_ritmo (ci, hs_dia, km_dia, nota, actualizado_por, actualizado_en) VALUES (?, ?, ?, ?, ?, ?)
                        ON CONFLICT (ci) DO UPDATE SET hs_dia = excluded.hs_dia, km_dia = excluded.km_dia, nota = excluded.nota,
                          actualizado_por = excluded.actualizado_por, actualizado_en = excluded.actualizado_en""",
                     (ci, hs, km, nota, usuario, mt.ahora()))
    return next((r for r in ritmos(conn) if r["ci"] == ci), {"ci": ci, "hs_dia": hs, "km_dia": km})


def ritmo_efectivo(manual, real, base):
    """(hs_dia, km_dia, origen). El manual manda siempre; sin manual, el promedio real según la base elegida."""
    if manual and (manual.get("hs_dia") is not None or manual.get("km_dia") is not None):
        return float(manual.get("hs_dia") or 0), float(manual.get("km_dia") or 0), "MANUAL"
    if base in ("d30", "d90") and real:
        suf = "30" if base == "d30" else "90"
        return float(real.get(f"hs_dia_{suf}") or 0), float(real.get(f"km_dia_{suf}") or 0), "REAL_" + suf
    return 0.0, 0.0, "NINGUNO"


# ============================================================================
# Algoritmo de proyección
# ============================================================================
def proyectar(fila, plan, hs_dia, km_dia, horizonte, hoy_):
    """Ciclos de una asignación. fila = fila de mpv.estado() (componentes con el mismo «restante» de Vencimientos)."""
    comps = {c["clave"]: c for c in fila["componentes"]}
    candidatos, periodo = [], []
    c = comps.get("hs")
    if c and hs_dia > 0:
        if c["restante"] is not None:
            candidatos.append((c["restante"] / hs_dia, "horas"))
        periodo.append((c["intervalo"] / hs_dia, "horas"))
    c = comps.get("km")
    if c and km_dia > 0:
        if c["restante"] is not None:
            candidatos.append((c["restante"] / km_dia, "km"))
        periodo.append((c["intervalo"] / km_dia, "km"))
    c = comps.get("dias")
    if c:
        candidatos.append((float(c["restante"]), "días"))
        periodo.append((float(c["intervalo"]), "días"))
    if not candidatos:
        sin_ritmo = (comps.get("hs") and hs_dia <= 0) or (comps.get("km") and km_dia <= 0)
        motivo = "sin ritmo" if sin_ritmo else "sin lectura"
        return {"sin_ritmo": True, "motivo": motivo, "vence_por": None, "periodo": None, "ciclos": []}
    d0, vence_por = min(candidatos, key=lambda x: x[0])
    # Vencido por un componente sin ritmo (p. ej. horas pasadas, pero el equipo solo se proyecta por días): ya está
    # vencido, así que el primer servicio es hoy y no cuando venza el otro componente.
    for clave, ritmo_ in (("hs", hs_dia), ("km", km_dia)):
        c = comps.get(clave)
        if c and ritmo_ <= 0 and c["restante"] is not None and c["restante"] <= 0 and d0 > 0:
            d0, vence_por = 0.0, "horas" if clave == "hs" else "km"
    per, per_por = min(periodo, key=lambda x: x[0])
    aviso_pct = plan.get("aviso_pct") or 0
    ciclos, d, n = [], d0, 1
    while round(d) <= horizonte and n <= MAX_CICLOS:
        dia = max(0, round(d))
        if n == 1 and (d < 0 or fila["estado"] == "VENCIDO"):
            est = "VENCIDO"
        elif n == 1 and (fila["estado"] == "PROXIMO" or any(
                x["restante"] is not None and x["restante"] <= x["intervalo"] * aviso_pct / 100 for x in comps.values())):
            est = "AVISO"
        else:
            est = "PROGRAMADO"
        lect_hs = (fila.get("lectura") or {}).get("hs")
        ciclos.append({
            "n": n, "dia": dia, "vence_por": vence_por if n == 1 else per_por, "fecha": (hoy_ + timedelta(days=dia)).isoformat(),
            "atraso": round(-d) if n == 1 and d < 0 else 0, "estado": est,
            "horometro_estimado": round(lect_hs + dia * hs_dia) if lect_hs is not None else None,
        })
        d = max(0, d) + per  # un vencido se hace hoy: el siguiente cae un período completo después de hoy
        n += 1
    return {"sin_ritmo": False, "motivo": None, "vence_por": vence_por, "periodo": round(per, 2), "ciclos": ciclos}


# ============================================================================
# Lista de insumos (BOM)
# ============================================================================
def _productos_info(conn, ids):
    ids = [int(i) for i in set(ids) if i is not None]
    if not ids:
        return {}
    marcas = ",".join("?" for _ in ids)
    try:
        filas = conn.execute(f"""
            SELECT p.id, p.codigo, p.descripcion, p.punto_reposicion, c.nombre AS categoria, u.nombre AS unidad,
                   (SELECT COALESCE(SUM(s.stock_actual), 0) FROM stock s WHERE s.producto_id = p.id) AS stock_actual
            FROM productos p
            LEFT JOIN categorias c ON c.id = p.categoria_id
            LEFT JOIN unidades_medida u ON u.id = COALESCE(p.id_unidad, p.unidad_medida_id)
            WHERE p.id IN ({marcas})""", ids).fetchall()
    except sqlite3.OperationalError:  # instalación sin Almacén
        return {}
    return {f["id"]: dict(f) for f in filas}


def _producto(conn, producto_id):
    try:
        pid = int(producto_id)
    except (TypeError, ValueError):
        mt._err("VALIDACION", "Elegí un insumo del catálogo de Almacén.")
    if not conn.execute("SELECT 1 FROM productos WHERE id = ?", (pid,)).fetchone():
        mt._err("NO_EXISTE", "El insumo no existe en el catálogo de Almacén.")
    return pid


def _cada(valor):
    v = mpv._num(valor, "«cada»", minimo=1, entero=True)
    return v or 1


def _con_producto(conn, filas):
    info = _productos_info(conn, [f["producto_id"] for f in filas])
    for f in filas:
        p = info.get(f["producto_id"], {})
        f.update({"codigo": p.get("codigo"), "descripcion": p.get("descripcion"), "unidad": p.get("unidad"),
                  "stock_actual": p.get("stock_actual")})
    return filas


def lineas_plan(conn, plan_id):
    mpv._plan(conn, plan_id)
    return _con_producto(conn, [dict(f) for f in conn.execute(
        "SELECT * FROM mt_prev_plan_insumos WHERE plan_id = ? ORDER BY id", (int(plan_id),))])


def guardar_linea_plan(conn, plan_id, datos, usuario, linea_id=None):
    mpv._plan(conn, plan_id)
    pid = _producto(conn, datos.get("producto_id"))
    cant = mpv._num(datos.get("cantidad"), "la cantidad", minimo=0, obligatorio=True)
    cada = _cada(datos.get("cada_ciclos"))
    activo = 0 if datos.get("activo") is False else 1
    otra = conn.execute("SELECT id FROM mt_prev_plan_insumos WHERE plan_id = ? AND producto_id = ? AND id <> ?",
                        (int(plan_id), pid, linea_id or 0)).fetchone()
    if otra:
        mt._err("VALIDACION", "Ese insumo ya está en la lista del plan: modificá la línea existente.")
    if linea_id:
        if not conn.execute("SELECT 1 FROM mt_prev_plan_insumos WHERE id = ? AND plan_id = ?", (int(linea_id), int(plan_id))).fetchone():
            mt._err("NO_EXISTE", "La línea no existe.")
        conn.execute("""UPDATE mt_prev_plan_insumos SET producto_id = ?, cantidad = ?, cada_ciclos = ?, activo = ?,
                        actualizado_por = ?, actualizado_en = ? WHERE id = ?""", (pid, cant, cada, activo, usuario, mt.ahora(), int(linea_id)))
    else:
        conn.execute("""INSERT INTO mt_prev_plan_insumos (plan_id, producto_id, cantidad, cada_ciclos, activo, actualizado_por, actualizado_en)
                        VALUES (?, ?, ?, ?, ?, ?, ?)""", (int(plan_id), pid, cant, cada, activo, usuario, mt.ahora()))
    return lineas_plan(conn, plan_id)


def borrar_linea_plan(conn, plan_id, linea_id):
    if not conn.execute("DELETE FROM mt_prev_plan_insumos WHERE id = ? AND plan_id = ?", (int(linea_id), int(plan_id))).rowcount:
        mt._err("NO_EXISTE", "La línea no existe.")
    return lineas_plan(conn, plan_id)


def variantes(conn, plan_id=None, ci=None):
    sql, args = "SELECT * FROM mt_prev_equipo_insumos WHERE 1 = 1", []
    if plan_id is not None:
        sql += " AND plan_id = ?"
        args.append(int(plan_id))
    if ci:
        sql += " AND UPPER(ci) = UPPER(?)"
        args.append(str(ci).strip())
    return _con_producto(conn, [dict(f) for f in conn.execute(sql + " ORDER BY ci, id", args)])


def guardar_variante(conn, plan_id, ci, datos, usuario, var_id=None):
    mpv._plan(conn, plan_id)
    ci = mt._equipo(conn, str(ci or "").strip())["codigo"].strip().upper()
    pid = _producto(conn, datos.get("producto_id"))
    accion = str(datos.get("accion") or "MOD").upper()
    if accion not in ("MOD", "ADD", "DEL"):
        mt._err("VALIDACION", "La acción tiene que ser Reemplaza, Agrega o Quita.")
    cant = None if accion == "DEL" else mpv._num(datos.get("cantidad"), "la cantidad", minimo=0, obligatorio=True)
    cada = _cada(datos.get("cada_ciclos"))
    nota = mt._texto(datos.get("nota"), "la nota", obligatorio=False, maximo=300) or None
    otra = conn.execute("SELECT id FROM mt_prev_equipo_insumos WHERE plan_id = ? AND UPPER(ci) = ? AND producto_id = ? AND id <> ?",
                        (int(plan_id), ci, pid, var_id or 0)).fetchone()
    if otra:
        mt._err("VALIDACION", "Ya hay una variante de ese insumo para el equipo en este plan.")
    if var_id:
        if not conn.execute("SELECT 1 FROM mt_prev_equipo_insumos WHERE id = ? AND plan_id = ?", (int(var_id), int(plan_id))).fetchone():
            mt._err("NO_EXISTE", "La variante no existe.")
        conn.execute("""UPDATE mt_prev_equipo_insumos SET ci = ?, producto_id = ?, accion = ?, cantidad = ?, cada_ciclos = ?, nota = ?,
                        actualizado_por = ?, actualizado_en = ? WHERE id = ?""",
                     (ci, pid, accion, cant, cada, nota, usuario, mt.ahora(), int(var_id)))
    else:
        conn.execute("""INSERT INTO mt_prev_equipo_insumos (plan_id, ci, producto_id, accion, cantidad, cada_ciclos, nota, actualizado_por, actualizado_en)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (int(plan_id), ci, pid, accion, cant, cada, nota, usuario, mt.ahora()))
    return variantes(conn, plan_id, ci)


def borrar_variante(conn, plan_id, ci, var_id):
    if not conn.execute("DELETE FROM mt_prev_equipo_insumos WHERE id = ? AND plan_id = ? AND UPPER(ci) = UPPER(?)",
                        (int(var_id), int(plan_id), str(ci).strip())).rowcount:
        mt._err("NO_EXISTE", "La variante no existe.")
    return variantes(conn, plan_id, ci)


def editor_insumos(conn):
    """Todo lo que necesita la pestaña «Insumos del plan»: planes activos con sus líneas y todas las variantes."""
    salida = []
    for p in conn.execute("SELECT * FROM mt_prev_planes WHERE activo = 1 ORDER BY nombre"):
        d = dict(p)
        d["lineas"] = lineas_plan(conn, p["id"])
        salida.append(d)
    return {"planes": salida, "variantes": variantes(conn), "equipos": _cis_asignados(conn)}


def buscar_productos(conn, q=""):
    q = str(q or "").strip()
    try:
        filas = conn.execute("""SELECT id FROM productos WHERE (? = '' OR codigo LIKE ? OR descripcion LIKE ?)
                                ORDER BY descripcion LIMIT 40""", (q, f"%{q}%", f"%{q}%")).fetchall()
    except sqlite3.OperationalError:
        return []
    info = _productos_info(conn, [f["id"] for f in filas])
    return [info[f["id"]] for f in filas if f["id"] in info]


def bom_efectivo(lineas, variantes_eq):
    """Líneas activas del plan con las variantes del equipo aplicadas (MOD reemplaza, ADD agrega, DEL quita)."""
    bom = {l["producto_id"]: {"producto_id": l["producto_id"], "cantidad": float(l["cantidad"] or 0), "cada_ciclos": int(l["cada_ciclos"] or 1)}
           for l in lineas if l.get("activo", 1)}
    for v in variantes_eq:
        if v["accion"] == "DEL":
            bom.pop(v["producto_id"], None)
        else:
            bom[v["producto_id"]] = {"producto_id": v["producto_id"], "cantidad": float(v["cantidad"] or 0),
                                     "cada_ciclos": int(v["cada_ciclos"] or 1)}
    return list(bom.values())


def consumo_ciclos(bom, ciclos):
    """{producto_id: {requerido, servicios}} de un equipo en sus ciclos."""
    salida = {}
    for c in ciclos:
        for l in bom:
            if (c["n"] - 1) % (l["cada_ciclos"] or 1) != 0:
                continue
            s = salida.setdefault(l["producto_id"], {"requerido": 0.0, "servicios": 0})
            s["requerido"] += l["cantidad"]
            s["servicios"] += 1
    return salida


def consolidar_insumos(conn, equipos):
    """Consolidado del período sobre los equipos proyectados (reutilizable para generar una solicitud de compra)."""
    total = {}
    for e in equipos:
        for pid, s in (e.get("consumo") or {}).items():
            t = total.setdefault(pid, {"requerido": 0.0, "servicios": 0})
            t["requerido"] += s["requerido"]
            t["servicios"] += s["servicios"]
    info = _productos_info(conn, list(total))
    salida = []
    for pid, t in total.items():
        p = info.get(pid, {})
        stock = float(p.get("stock_actual") or 0)
        salida.append({
            "producto_id": pid, "codigo": p.get("codigo"), "descripcion": p.get("descripcion") or f"Producto #{pid}",
            "unidad": p.get("unidad") or "", "categoria": p.get("categoria"), "servicios": t["servicios"],
            "requerido": round(t["requerido"], 3), "stock_actual": stock, "punto_reposicion": p.get("punto_reposicion"),
            "a_comprar": round(max(0.0, t["requerido"] - stock), 3),
        })
    salida.sort(key=lambda x: (-x["requerido"], x["descripcion"]))
    return salida


# ============================================================================
# Proyección completa
# ============================================================================
def _cis_param(cis):
    if isinstance(cis, str):
        cis = cis.split(",")
    return {str(c).strip().upper() for c in (cis or []) if str(c).strip()}


def proyeccion(conn, cis=None, dias=90, base="manual"):
    try:
        horizonte = int(dias)
    except (TypeError, ValueError):
        mt._err("VALIDACION", "El horizonte tiene que ser un número de días.")
    if not 1 <= horizonte <= 730:
        mt._err("VALIDACION", "El horizonte va de 1 a 730 días.")
    base = base if base in BASES else "manual"
    hoy_ = mt.hoy()
    filtro = _cis_param(cis)
    real, man = ritmo_real(conn, hoy_), _manuales(conn)
    lineas = {}
    for l in conn.execute("SELECT * FROM mt_prev_plan_insumos WHERE activo = 1"):
        lineas.setdefault(l["plan_id"], []).append(dict(l))
    vars_ = {}
    for v in conn.execute("SELECT * FROM mt_prev_equipo_insumos"):
        vars_.setdefault((v["plan_id"], v["ci"].strip().upper()), []).append(dict(v))
    planes = {p["id"]: dict(p) for p in conn.execute("SELECT * FROM mt_prev_planes")}
    equipos = []
    for fila in mpv.estado(conn):
        ci = fila["ci"].strip().upper()
        if filtro and ci not in filtro:
            continue
        plan = planes[fila["plan_id"]]
        hs_dia, km_dia, origen = ritmo_efectivo(man.get(ci), real.get(ci), base)
        pr = proyectar(fila, plan, hs_dia, km_dia, horizonte, hoy_)
        bom = bom_efectivo(lineas.get(plan["id"], []), vars_.get((plan["id"], ci), []))
        consumo = consumo_ciclos(bom, pr["ciclos"])
        comp = next((c for c in fila["componentes"] if c["clave"] == "hs"), None)
        equipos.append({
            "asignacion_id": fila["id"], "ci": ci, "display": fila["display"], "plan": plan["nombre"], "plan_id": plan["id"],
            "intervalo_hs": plan["intervalo_hs"], "intervalo_km": plan["intervalo_km"], "intervalo_dias": plan["intervalo_dias"],
            "estado_actual": fila["estado"], "ritmo": {"hs_dia": round(hs_dia, 2), "km_dia": round(km_dia, 2), "origen": origen},
            "restante": fila["restante"], "restante_hs": comp["restante"] if comp else None,
            "vence_por_actual": fila["vence_por"], "componentes": fila["componentes"],
            "base_hs": fila["base_hs"], "base_km": fila["base_km"], "base_fecha": fila["base_fecha"], "lectura": fila["lectura"],
            "ultimo_parte": (real.get(ci) or {}).get("ultimo_parte"),
            "sin_insumos": not bom, "consumo": consumo, **pr,
        })
    insumos = consolidar_insumos(conn, equipos)
    for e in equipos:  # el consumo por equipo viaja con código y unidad para la pantalla y el PDF
        info = {i["producto_id"]: i for i in insumos}
        e["insumos"] = [{"producto_id": pid, "codigo": info[pid]["codigo"], "descripcion": info[pid]["descripcion"],
                         "unidad": info[pid]["unidad"], "requerido": round(s["requerido"], 3), "servicios": s["servicios"]}
                        for pid, s in e.pop("consumo").items()]
    return {"horizonte": horizonte, "base": base, "generado": mt.ahora(), "hoy": hoy_.isoformat(),
            "equipos": equipos, "insumos": insumos}


def registrar_informe(conn, parametros, usuario):
    """Numera el informe con el contador de la base: PR-00001, PR-00002…"""
    nuevo = conn.execute("INSERT INTO mt_prev_proyeccion_informes (parametros_json, generado_por, generado_en) VALUES (?, ?, ?)",
                         (json.dumps(parametros, ensure_ascii=False), usuario, mt.ahora())).lastrowid
    numero = f"PR-{nuevo:05d}"
    conn.execute("UPDATE mt_prev_proyeccion_informes SET numero = ? WHERE id = ?", (numero, nuevo))
    return numero


# ============================================================================
# PDF (ReportLab, formato SMG del informe de OT)
# ============================================================================
ESTADO_PDF = {"VENCIDO": "Atrasado", "AVISO": "Dentro del aviso", "PROGRAMADO": "Programado"}


def _ddmmaa(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[2:4]}" if iso else "—"


def informe_pdf(datos, numero, logo_path=None):
    from io import BytesIO
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle, KeepTogether
    import os
    import smg_pdf

    p, tabla, num = smg_pdf.parrafo, smg_pdf.tabla, smg_pdf.numero
    small, etq, small_num = smg_pdf.SMALL, smg_pdf.ETIQUETA, smg_pdf.SMALL_NUM
    rojo = smg_pdf.ParagraphStyle("PRAtrasado", parent=small, fontName="Helvetica-Bold", textColor=colors.HexColor("#B91C1C"))
    ambar = smg_pdf.ParagraphStyle("PRAviso", parent=small, fontName="Helvetica-Bold", textColor=colors.HexColor("#8A6100"))
    W = smg_pdf.ANCHO_UTIL
    titulo_der = f"PROYECCIÓN DE MANTENIMIENTO {numero}"
    pie = f"SMG · {numero}"

    class Numerado(rl_canvas.Canvas):
        """Encabezado y pie SMG con «Página N de M» (se dibujan al final, cuando se conoce M)."""
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._paginas = []

        def showPage(self):
            self._paginas.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._paginas)
            for estado in self._paginas:
                self.__dict__.update(estado)
                if logo_path and os.path.isfile(logo_path):
                    self.drawImage(logo_path, smg_pdf.MARGEN, A4[1] - 15 * mm, width=34 * mm, height=12 * mm,
                                   preserveAspectRatio=True, anchor="sw", mask="auto")
                self.setFont("Helvetica-Bold", 9)
                self.setFillColor(smg_pdf.NAVY)
                self.drawRightString(A4[0] - smg_pdf.MARGEN, A4[1] - 11 * mm, titulo_der)
                self.setStrokeColor(smg_pdf.BORDE)
                self.line(smg_pdf.MARGEN, A4[1] - 18 * mm, A4[0] - smg_pdf.MARGEN, A4[1] - 18 * mm)
                self.setFont("Helvetica", 7)
                self.setFillColor(smg_pdf.GRIS)
                self.drawString(smg_pdf.MARGEN, 9 * mm, pie)
                self.drawRightString(A4[0] - smg_pdf.MARGEN, 9 * mm, f"Página {self._pageNumber} de {total}")
                super().showPage()
            super().save()

    salida = BytesIO()
    doc = smg_pdf.documento(salida, f"{numero} Proyección de mantenimiento preventivo")
    H = datos["horizonte"]
    hoy_iso = datos["hoy"]
    from datetime import date as _date
    fin = (_date.fromisoformat(hoy_iso) + timedelta(days=H)).isoformat()
    proyectados = [e for e in datos["equipos"] if not e["sin_ritmo"] and e["ciclos"]]
    servicios = sum(len(e["ciclos"]) for e in proyectados)
    atrasados = sum(1 for e in proyectados if e["ciclos"][0]["estado"] == "VENCIDO")
    base_txt = {"manual": "Ritmo manual por equipo", "d30": "Manual o, si no hay, real 30 días",
                "d90": "Manual o, si no hay, real 90 días"}[datos["base"]]
    kv_anchos = [32 * mm, W / 2 - 32 * mm, 32 * mm, W / 2 - 32 * mm]
    kv = lambda filas: tabla([[p(a, etq), p(b, small), p(c, etq), p(d, small)] for a, b, c, d in filas], kv_anchos, encabezado=False)

    story = [Paragraph(f"{escape(numero)} PROYECCIÓN DE MANTENIMIENTO PREVENTIVO", smg_pdf.TITULO)]
    story.append(Paragraph("Datos generales", smg_pdf.SECCION))
    story.append(kv([
        ("Período", f"{_ddmmaa(hoy_iso)} al {_ddmmaa(fin)}", "Horizonte", f"{H} días"),
        ("Equipos incluidos", str(len(datos["equipos"])), "Servicios proyectados", str(servicios)),
        ("Atrasados a la fecha", str(atrasados), "Referencias a comprar", str(sum(1 for i in datos["insumos"] if i["a_comprar"] > 0))),
        ("Emitido", f"{_ddmmaa(hoy_iso)} · {datos.get('emitido_por') or ''}", "Base de cálculo", base_txt),
    ]))
    sin = [e for e in datos["equipos"] if e["sin_ritmo"]]
    if sin:
        story.append(p("Sin proyección (" + ("sin ritmo diario" if all(e["motivo"] == "sin ritmo" for e in sin) else "sin ritmo o sin lectura")
                       + "): " + ", ".join(e["ci"] for e in sin), small))

    for e in proyectados:
        r = e["ritmo"]
        bloque = [Paragraph(escape(f"{e['display']} — Plan {e['plan']}"), smg_pdf.SECCION)]
        intervalo = " / ".join(x for x in [f"{num(e['intervalo_hs'], 0)} h" if e["intervalo_hs"] else "",
                                           f"{num(e['intervalo_km'], 0)} km" if e["intervalo_km"] else "",
                                           f"{e['intervalo_dias']} días" if e["intervalo_dias"] else ""] if x)
        base = " · ".join(x for x in [f"{num(e['base_hs'], 0)} h" if e["base_hs"] is not None else "",
                                      f"{num(e['base_km'], 0)} km" if e["base_km"] is not None else "", _ddmmaa(e["base_fecha"])] if x)
        lec = e["lectura"] or {}
        actual = " · ".join(x for x in [f"{num(lec.get('hs'), 0)} h" if lec.get("hs") is not None else "",
                                        f"{num(lec.get('km'), 0)} km" if lec.get("km") is not None else ""] if x) or "—"
        ritmo = f"{num(r['hs_dia'])} h/día" + (f" · {num(r['km_dia'])} km/día" if r["km_dia"] else "")
        bloque.append(kv([("Último service", base, "Lectura actual", actual),
                          ("Ritmo aplicado", ritmo, "Intervalo del plan", f"cada {intervalo}")]))
        bloque.append(Spacer(1, 5))
        filas = [[p("#", etq), p("Fecha estimada", etq), p("Vence por", etq), p("Horómetro estimado", etq), p("Estado", etq)]]
        for c in e["ciclos"]:
            est = ESTADO_PDF[c["estado"]] + (f" ({c['atraso']} d)" if c["atraso"] else "")
            filas.append([p(str(c["n"]), small_num), p(_ddmmaa(c["fecha"]), small), p(c["vence_por"], small),
                          p(f"{num(c['horometro_estimado'], 0)} h" if c["horometro_estimado"] is not None else "—", small_num),
                          p(est, rojo if c["estado"] == "VENCIDO" else ambar if c["estado"] == "AVISO" else small)])
        bloque.append(tabla(filas, [10 * mm, 34 * mm, 30 * mm, 38 * mm, W - 112 * mm]))
        story.append(KeepTogether(bloque))
        story.append(Spacer(1, 5))
        if e["insumos"]:
            filas = [[p("Insumos del equipo en el período", etq), p("Cantidad", etq)]]
            filas += [[p(f"{i['codigo'] or ''} · {i['descripcion']}", small), p(f"{num(i['requerido'])} {i['unidad'] or ''}", small_num)]
                      for i in e["insumos"]]
            story.append(tabla(filas, [W - 32 * mm, 32 * mm]))
        else:
            story.append(p("El plan no tiene insumos cargados: los servicios se proyectan igual.", small))

    story.append(Paragraph("Insumos consolidados del período", smg_pdf.SECCION))
    filas = [[p("Código", etq), p("Insumo", etq), p("Requerido", etq), p("Stock", etq), p("A comprar", etq)]]
    for i in datos["insumos"]:
        filas.append([p(i["codigo"], small), p(i["descripcion"], small), p(f"{num(i['requerido'])} {i['unidad']}", small_num),
                      p(num(i["stock_actual"]), small_num),
                      p(f"{num(i['a_comprar'])} {i['unidad']}" if i["a_comprar"] > 0 else "—",
                        smg_pdf.ParagraphStyle("PRComprar", parent=small_num, fontName="Helvetica-Bold"))])
    story.append(tabla(filas, [28 * mm, W - 100 * mm, 26 * mm, 20 * mm, 26 * mm]) if len(filas) > 1
                 else p("Sin insumos: no hay servicios proyectados o los planes no tienen lista de insumos.", small))

    # firmas
    ancho = (W - 2 * 10 * mm) / 3
    firmas = Table([["", "", "", "", ""], ["Jefe de Mantenimiento", "", "Planificación", "", "Almacén / Compras"]],
                   colWidths=[ancho, 10 * mm, ancho, 10 * mm, ancho], rowHeights=[28 * mm / 2, None])
    firmas.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (0, 0), 0.6, colors.black), ("LINEBELOW", (2, 0), (2, 0), 0.6, colors.black),
        ("LINEBELOW", (4, 0), (4, 0), 0.6, colors.black),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica"), ("FONTSIZE", (0, 1), (-1, 1), 8),
        ("TEXTCOLOR", (0, 1), (-1, 1), smg_pdf.GRIS), ("ALIGN", (0, 1), (-1, 1), "CENTER"),
    ]))
    story.append(Spacer(1, 16))
    story.append(KeepTogether([firmas]))
    doc.build(story, canvasmaker=Numerado)
    return salida.getvalue()
