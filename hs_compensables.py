"""Gestión operativa › Resolución de horas compensables.

El cálculo sigue en el cierre de la OS (gestion_operativa.horas_compensables, contra una jornada base configurable).
Este módulo agrega la decisión, separada del cálculo:

- hs_comp_linea: una fila por OS cerrada × empleado (chofer y cada acompañante), con sus horas compensables.
  Nace PENDIENTE; un borrador de resolución la toma (EN_RESOLUCION) y al confirmar queda RESUELTA (aplicada o no).
  Se sincroniza desde gestion_operativa, que se rearma entera en cada consulta: por eso el estado vive acá.
- hs_comp_resolucion: cabecera (período, divisor y jornada base congelados, N.º correlativo al confirmar).
- hs_comp_resolucion_empleado: resultado por persona (aplica, por qué, saldo anterior, horas, jornadas, arrastre).
  Todo lo calculado se guarda: una resolución confirmada muestra siempre los mismos números.
- hs_comp_ajuste: renglones sin OS (horas de taller, descuentos). La tabla existe; la carga llega en la etapa 4.
- hs_comp_resolucion_evento: asiento de cada paso (creada, confirmada, reabierta, anulada, eliminada), con usuario y
  fecha. No tiene FK: el asiento de un borrador eliminado sobrevive a la resolución.

Estados: BORRADOR → (confirmar) CONFIRMADA → (anular) ANULADA, final. Una CONFIRMADA puede reabrirse (vuelve a
BORRADOR con el mismo N.º y se recalcula). Reabrir y anular solo valen para la última confirmada: la siguiente toma
su arrastre como saldo anterior. Un borrador nunca confirmado se elimina de verdad; uno reabierto no (ya tiene N.º).

Regla por defecto: aplica quien tenga la función «Mecánico» entre sus funciones de Personal, salvo la marca manual
personal.aplica_hs_comp_override (NULL = regla, 1 = aplica siempre, 0 = nunca).
Arrastre en horas (no en jornadas): jornadas = parte entera de total ÷ divisor (piso 0); arrastre = total − jornadas × divisor.
Arranque limpio: las líneas que terminaron antes de FECHA_ARRANQUE quedan resueltas sin detalle (se liquidaron a mano);
personal.saldo_comp_inicial_hs es el saldo que toma la primera resolución.
Empleado = su legajo; si la OS trae un nombre que no está en Personal, «nombre:<nombre normalizado>».
"""
import math
import unicodedata
from datetime import date, datetime, timedelta

FECHA_ARRANQUE = "2026-11-17"
CONFIG_INICIAL = {"jornada_base_hs": "10", "divisor_jornada": "9"}
PARAMETROS = {"jornada_base_hs": "Jornada base (h)", "divisor_jornada": "Divisor de jornada (h)"}
ESTADOS_LINEA = ("PENDIENTE", "EN_RESOLUCION", "RESUELTA")
ORIGEN_REGLA, ORIGEN_MARCA, ORIGEN_AJUSTE = "REGLA_MECANICO", "MARCA_MANUAL", "AJUSTE_EN_RESOLUCION"


class HsCompError(Exception):
    def __init__(self, status, mensaje, extra=None):
        super().__init__(mensaje)
        self.status = status
        self.mensaje = mensaje
        self.extra = extra or {}


def _ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _r2(valor):
    return round(float(valor or 0) + 0.0, 2) + 0.0   # + 0.0: sin «-0.0»


def _fold(texto):
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(t.upper().split())


def clave_empleado(legajo, nombre):
    legajo = str(legajo or "").strip()
    return legajo if legajo else f"nombre:{_fold(nombre)}"


def _fecha_valida(valor, campo):
    try:
        return datetime.strptime(str(valor or "").strip()[:10], "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise HsCompError(422, f"{campo}: fecha inválida (use AAAA-MM-DD).")


# ------------------------------------------------------------------------------------------------ migración
def migrar(conn):
    """Solo agrega tablas y columnas. Idempotente."""
    cols = {f[1] for f in conn.execute("PRAGMA table_info(personal)").fetchall()}
    if "aplica_hs_comp_override" not in cols:
        conn.execute("ALTER TABLE personal ADD COLUMN aplica_hs_comp_override INTEGER")   # NULL regla · 1 sí · 0 no
    if "saldo_comp_inicial_hs" not in cols:
        conn.execute("ALTER TABLE personal ADD COLUMN saldo_comp_inicial_hs REAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hs_comp_config (
            clave TEXT PRIMARY KEY, valor TEXT, actualizado_por TEXT, actualizado_en TEXT)""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hs_comp_config_historial (
            id INTEGER PRIMARY KEY AUTOINCREMENT, clave TEXT NOT NULL, valor_anterior TEXT, valor_nuevo TEXT,
            usuario TEXT, fecha TEXT)""")
    for clave, valor in {**CONFIG_INICIAL, "arranque_hasta": FECHA_ARRANQUE, "arranque_aplicado": "0"}.items():
        conn.execute("INSERT OR IGNORE INTO hs_comp_config (clave, valor, actualizado_por, actualizado_en) VALUES (?, ?, 'sistema', ?)",
                     (clave, valor, _ahora()))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hs_comp_resolucion (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            numero INTEGER UNIQUE,
            periodo_desde TEXT NOT NULL, periodo_hasta TEXT NOT NULL,
            divisor_jornada REAL NOT NULL, jornada_base_hs REAL NOT NULL,
            estado TEXT NOT NULL DEFAULT 'BORRADOR' CHECK (estado IN ('BORRADOR', 'CONFIRMADA', 'ANULADA')),
            observaciones TEXT,
            creada_por TEXT, creada_en TEXT, actualizada_en TEXT,
            confirmada_por TEXT, confirmada_en TEXT,
            anulada_por TEXT, anulada_en TEXT, motivo_anulacion TEXT)""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hs_comp_linea (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nro_orden TEXT NOT NULL,
            empleado_clave TEXT NOT NULL,
            legajo TEXT, nombre TEXT, rol_viaje TEXT,
            fecha_inicio TEXT, fecha_fin TEXT,
            jornadas REAL DEFAULT 0, hh REAL DEFAULT 0,
            horas_compensables REAL DEFAULT 0,
            sin_horas INTEGER NOT NULL DEFAULT 0,
            estado TEXT NOT NULL DEFAULT 'PENDIENTE' CHECK (estado IN ('PENDIENTE', 'EN_RESOLUCION', 'RESUELTA')),
            resolucion_id INTEGER REFERENCES hs_comp_resolucion (id),
            origen_resolucion TEXT,
            aplicada INTEGER, motivo_no_aplica TEXT,
            creado_en TEXT, actualizado_en TEXT,
            UNIQUE (nro_orden, empleado_clave))""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_hs_comp_linea_estado ON hs_comp_linea (estado, fecha_fin)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_hs_comp_linea_res ON hs_comp_linea (resolucion_id)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hs_comp_resolucion_empleado (
            resolucion_id INTEGER NOT NULL REFERENCES hs_comp_resolucion (id) ON DELETE CASCADE,
            empleado_clave TEXT NOT NULL,
            legajo TEXT, nombre TEXT, funciones TEXT, activo INTEGER,
            aplica INTEGER NOT NULL, aplica_regla INTEGER NOT NULL, decision_manual INTEGER,
            origen_decision TEXT NOT NULL, origen_regla TEXT, motivo TEXT,
            saldo_anterior_hs REAL DEFAULT 0, horas_periodo_hs REAL DEFAULT 0, ajustes_hs REAL DEFAULT 0,
            total_hs REAL DEFAULT 0, jornadas_pagadas INTEGER DEFAULT 0, saldo_arrastre_hs REAL DEFAULT 0,
            lineas INTEGER DEFAULT 0, lineas_sin_horas INTEGER DEFAULT 0,
            PRIMARY KEY (resolucion_id, empleado_clave))""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hs_comp_ajuste (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resolucion_id INTEGER NOT NULL REFERENCES hs_comp_resolucion (id) ON DELETE CASCADE,
            empleado_clave TEXT NOT NULL, legajo TEXT,
            fecha TEXT, concepto TEXT NOT NULL, horas REAL NOT NULL DEFAULT 0,
            creado_por TEXT, creado_en TEXT)""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hs_comp_resolucion_evento (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resolucion_id INTEGER NOT NULL, numero INTEGER,
            accion TEXT NOT NULL, usuario TEXT, fecha TEXT NOT NULL, detalle TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_hs_comp_evento_res ON hs_comp_resolucion_evento (resolucion_id)")


# ------------------------------------------------------------------------------------------------ configuración
def config(conn):
    try:
        filas = {r["clave"]: r["valor"] for r in conn.execute("SELECT clave, valor FROM hs_comp_config")}
    except Exception:   # tabla todavía no migrada
        filas = {}
    out = {}
    for clave, inicial in CONFIG_INICIAL.items():
        try:
            out[clave] = float(filas.get(clave, inicial))
        except (TypeError, ValueError):
            out[clave] = float(inicial)
    out["arranque_hasta"] = filas.get("arranque_hasta", FECHA_ARRANQUE)
    return out


def jornada_base(conn):
    return config(conn)["jornada_base_hs"]


def config_con_historial(conn):
    return {
        **config(conn),
        "historial": [dict(r) for r in conn.execute(
            "SELECT clave, valor_anterior, valor_nuevo, usuario, fecha FROM hs_comp_config_historial ORDER BY id DESC LIMIT 50")],
    }


def guardar_config(conn, datos, usuario):
    actual = config(conn)
    for clave, etiqueta in PARAMETROS.items():
        if clave not in (datos or {}):
            continue
        try:
            valor = float(str(datos[clave]).replace(",", "."))
        except (TypeError, ValueError):
            raise HsCompError(422, f"{etiqueta}: ingresá un número.")
        if not 0 < valor <= 24:
            raise HsCompError(422, f"{etiqueta}: tiene que estar entre 0 y 24 horas.")
        if abs(valor - actual[clave]) < 1e-9:
            continue
        nuevo = f"{valor:g}"
        conn.execute("UPDATE hs_comp_config SET valor = ?, actualizado_por = ?, actualizado_en = ? WHERE clave = ?",
                     (nuevo, usuario, _ahora(), clave))
        conn.execute("INSERT INTO hs_comp_config_historial (clave, valor_anterior, valor_nuevo, usuario, fecha) VALUES (?, ?, ?, ?, ?)",
                     (clave, f"{actual[clave]:g}", nuevo, usuario, _ahora()))
    return config_con_historial(conn)


# ------------------------------------------------------------------------------------------------ líneas (OS × empleado)
def sincronizar_lineas(conn):
    """Pone hs_comp_linea al día con las OS cerradas de gestion_operativa. Las líneas RESUELTAS no se tocan."""
    agrupadas = {}
    for r in conn.execute("""
            SELECT nro_orden, legajo, nombre, rol, fecha_salida, fecha_regreso, fecha_cierre,
                   jornadas, horas_totales, horas_compensables
              FROM gestion_operativa
             WHERE UPPER(COALESCE(estado_orden, '')) = 'CERRADO' AND TRIM(COALESCE(nro_orden, '')) <> ''
               AND TRIM(COALESCE(nombre, '')) <> ''"""):
        nro = str(r["nro_orden"]).strip()
        clave = clave_empleado(r["legajo"], r["nombre"])
        fin = str(r["fecha_regreso"] or "").strip()[:10] or str(r["fecha_cierre"] or "").strip()[:10]
        if (nro, clave) in agrupadas:   # la misma persona dos veces en una OS: una sola línea
            continue
        hh = _r2(r["horas_totales"])
        agrupadas[(nro, clave)] = {
            "nro_orden": nro, "empleado_clave": clave, "legajo": str(r["legajo"] or "").strip() or None,
            "nombre": str(r["nombre"] or "").strip(), "rol_viaje": str(r["rol"] or "").strip().upper(),
            "fecha_inicio": str(r["fecha_salida"] or "").strip()[:10], "fecha_fin": fin,
            "jornadas": float(r["jornadas"] or 0), "hh": hh,
            "horas_compensables": 0.0 if hh == 0 else _r2(r["horas_compensables"]),
            "sin_horas": 1 if hh == 0 else 0,
        }

    existentes = {(r["nro_orden"], r["empleado_clave"]): dict(r) for r in conn.execute("SELECT * FROM hs_comp_linea")}
    por_nombre = {(k[0], _fold(v["nombre"])): k for k, v in existentes.items()}
    ahora = _ahora()
    campos = ("legajo", "nombre", "rol_viaje", "fecha_inicio", "fecha_fin", "jornadas", "hh", "horas_compensables", "sin_horas")
    vistas = set()
    for k, nueva in agrupadas.items():
        actual = existentes.get(k)
        if actual is None:
            # La persona ya tenía línea con otra clave (se le encontró el legajo después): se reasigna, no se duplica.
            previa = por_nombre.get((k[0], _fold(nueva["nombre"])))
            if previa and previa not in agrupadas and previa not in vistas:
                conn.execute("UPDATE hs_comp_linea SET empleado_clave = ? WHERE nro_orden = ? AND empleado_clave = ?",
                             (k[1], previa[0], previa[1]))
                actual = {**existentes.pop(previa), "empleado_clave": k[1]}
        vistas.add(k)
        if actual is None:
            conn.execute(f"""INSERT INTO hs_comp_linea (nro_orden, empleado_clave, {", ".join(campos)}, estado, creado_en, actualizado_en)
                             VALUES (?, ?, {", ".join("?" for _ in campos)}, 'PENDIENTE', ?, ?)""",
                         (nueva["nro_orden"], nueva["empleado_clave"], *(nueva[c] for c in campos), ahora, ahora))
        elif actual["estado"] != "RESUELTA" and any(actual.get(c) != nueva[c] for c in campos):
            conn.execute(f"""UPDATE hs_comp_linea SET {", ".join(f"{c} = ?" for c in campos)}, actualizado_en = ?
                              WHERE nro_orden = ? AND empleado_clave = ?""",
                         (*(nueva[c] for c in campos), ahora, k[0], k[1]))
    # Personas que ya no están en la OS (se cambió la tripulación): se van, salvo que ya estén resueltas.
    for k, actual in existentes.items():
        if k not in vistas and actual["estado"] != "RESUELTA":
            conn.execute("DELETE FROM hs_comp_linea WHERE id = ?", (actual["id"],))

    # Arranque limpio (una sola vez): lo que terminó antes del corte ya se liquidó a mano.
    marca = conn.execute("SELECT valor FROM hs_comp_config WHERE clave = 'arranque_aplicado'").fetchone()
    if marca is not None and str(marca["valor"]) != "1":
        corte = config(conn)["arranque_hasta"]
        conn.execute("""UPDATE hs_comp_linea SET estado = 'RESUELTA', origen_resolucion = 'ARRANQUE', actualizado_en = ?
                         WHERE estado = 'PENDIENTE' AND fecha_fin <> '' AND fecha_fin < ?""", (ahora, corte))
        conn.execute("UPDATE hs_comp_config SET valor = '1', actualizado_en = ? WHERE clave = 'arranque_aplicado'", (ahora,))


def estado_lineas(conn):
    """(nro_orden, empleado_clave) → estado de resolución, para el Resumen operativo."""
    out = {}
    for r in conn.execute("""
            SELECT l.nro_orden, l.empleado_clave, l.estado, l.origen_resolucion, l.aplicada, l.sin_horas,
                   l.resolucion_id, r.numero, r.estado AS estado_resolucion
              FROM hs_comp_linea l LEFT JOIN hs_comp_resolucion r ON r.id = l.resolucion_id"""):
        if r["estado"] == "RESUELTA":
            estado = "PREVIA" if r["origen_resolucion"] == "ARRANQUE" else "RESUELTA"
        else:
            estado = r["estado"]
        out[(r["nro_orden"], r["empleado_clave"])] = {
            "res_estado": estado, "res_id": r["resolucion_id"], "res_numero": r["numero"],
            "aplicada": None if r["aplicada"] is None else bool(r["aplicada"]), "sin_horas": bool(r["sin_horas"]),
        }
    return out


def anotar_filas(conn, filas):
    """Agrega a cada fila del Resumen operativo (OS × empleado) su estado de resolución. Sin línea = OS sin cerrar."""
    estados = estado_lineas(conn)
    for f in filas:
        e = estados.get((str(f.get("nro_orden") or "").strip(), clave_empleado(f.get("legajo"), f.get("empleado"))))
        f.update(e or {"res_estado": "SIN_CIERRE", "res_id": None, "res_numero": None, "aplicada": None, "sin_horas": False})
    return filas


# ------------------------------------------------------------------------------------------------ personal / regla
def _personal(conn):
    """legajo → {nombre, activo, funciones, mecanico, override, saldo_inicial}."""
    out = {}
    for r in conn.execute("""SELECT legajo, nombre, activo, aplica_hs_comp_override, saldo_comp_inicial_hs FROM personal"""):
        out[str(r["legajo"]).strip()] = {
            "nombre": r["nombre"], "activo": str(r["activo"] or "ACTIVO").strip().upper() != "INACTIVO",
            "funciones": [], "override": r["aplica_hs_comp_override"], "saldo_inicial": float(r["saldo_comp_inicial_hs"] or 0),
        }
    for r in conn.execute("""SELECT a.legajo, f.nombre FROM personal_funcion_asignaciones a
                               JOIN personal_funciones f ON f.id = a.funcion_id ORDER BY f.orden, f.nombre"""):
        p = out.get(str(r["legajo"]).strip())
        if p is not None:
            p["funciones"].append(r["nombre"])
    for p in out.values():
        p["mecanico"] = any("MECANICO" in _fold(f) for f in p["funciones"])
    return out


def _regla(p):
    """(aplica, origen) por defecto para un empleado de Personal (None si no está en Personal)."""
    if p is None:
        return False, ORIGEN_REGLA
    if p["override"] is not None:
        return bool(p["override"]), ORIGEN_MARCA
    return p["mecanico"], ORIGEN_REGLA


def calcular(saldo_anterior, horas_periodo, ajustes, divisor, aplica):
    """Total, jornadas a pagar y arrastre (horas). Si no aplica, las horas del período no se cuentan."""
    total = _r2(saldo_anterior + ajustes + (horas_periodo if aplica else 0))
    jornadas = max(0, math.floor(total / divisor + 1e-9)) if aplica and divisor > 0 else 0
    return total, jornadas, _r2(total - jornadas * divisor)


# ------------------------------------------------------------------------------------------------ resoluciones
def _resolucion(conn, rid):
    r = conn.execute("SELECT * FROM hs_comp_resolucion WHERE id = ?", (rid,)).fetchone()
    if r is None:
        raise HsCompError(404, "Resolución no encontrada.")
    return dict(r)


def _asentar(conn, res, accion, usuario, detalle=None):
    conn.execute("""INSERT INTO hs_comp_resolucion_evento (resolucion_id, numero, accion, usuario, fecha, detalle)
                    VALUES (?, ?, ?, ?, ?, ?)""", (res["id"], res.get("numero"), accion, usuario, _ahora(), detalle))


def _posterior_confirmada(conn, res):
    """La primera resolución confirmada con N.º mayor (la que tomó el arrastre de esta), o None."""
    r = conn.execute("""SELECT numero FROM hs_comp_resolucion WHERE estado = 'CONFIRMADA' AND numero > ?
                         ORDER BY numero LIMIT 1""", (res["numero"] or 0,)).fetchone()
    return r["numero"] if r else None


def _exigir_ultima(conn, res, verbo):
    posterior = _posterior_confirmada(conn, res)
    if posterior:
        raise HsCompError(409, f"No se puede {verbo} la Resolución N.º {res['numero']}: la N.º {posterior} ya tomó su "
                               f"arrastre como saldo anterior. Primero reabrí o anulá la N.º {posterior}.")


def _fmt(v):
    return f"{float(v or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _dia(v, con_hora=False):
    """«2026-12-02 21:09:46» → «02/12/2026 21:09» (o solo la fecha)."""
    t = str(v or "").strip()
    if len(t) < 10:
        return t or "—"
    dia = f"{t[8:10]}/{t[5:7]}/{t[0:4]}"
    return f"{dia} {t[11:16]}" if con_hora and len(t) >= 16 else dia


def _n(cantidad, singular, plural=None):
    return f"{cantidad} {singular if cantidad == 1 else (plural or singular + 's')}"


def _saldos_anteriores(conn, personal, excluir_id):
    """empleado → arrastre de la última resolución confirmada en la que figura; si no figura en ninguna, su saldo inicial."""
    saldos = {}
    for r in conn.execute("""SELECT e.empleado_clave, e.saldo_arrastre_hs FROM hs_comp_resolucion_empleado e
                               JOIN hs_comp_resolucion r ON r.id = e.resolucion_id
                              WHERE r.estado = 'CONFIRMADA' AND r.id <> ? ORDER BY r.numero""", (excluir_id,)):
        saldos[r["empleado_clave"]] = float(r["saldo_arrastre_hs"] or 0)
    for legajo, p in personal.items():
        if legajo not in saldos and p["saldo_inicial"]:
            saldos[legajo] = p["saldo_inicial"]
    return saldos


def _refrescar(conn, res):
    """Rearma un borrador: toma las líneas pendientes que terminaron hasta el fin del período, suelta las que ya no
    entran y recalcula cada empleado. Conserva las decisiones tomadas a mano."""
    if res["estado"] != "BORRADOR":
        return
    rid, hasta, ahora = res["id"], res["periodo_hasta"], _ahora()
    conn.execute("""UPDATE hs_comp_linea SET estado = 'PENDIENTE', resolucion_id = NULL, actualizado_en = ?
                     WHERE resolucion_id = ? AND estado = 'EN_RESOLUCION' AND COALESCE(fecha_fin, '') > ?""", (ahora, rid, hasta))
    conn.execute("""UPDATE hs_comp_linea SET estado = 'EN_RESOLUCION', resolucion_id = ?, actualizado_en = ?
                     WHERE estado = 'PENDIENTE' AND COALESCE(fecha_fin, '') <= ?""", (rid, ahora, hasta))

    personal = _personal(conn)
    saldos = _saldos_anteriores(conn, personal, rid)
    previos = {r["empleado_clave"]: dict(r) for r in conn.execute(
        "SELECT * FROM hs_comp_resolucion_empleado WHERE resolucion_id = ?", (rid,))}
    ajustes = {r["empleado_clave"]: float(r["horas"] or 0) for r in conn.execute(
        "SELECT empleado_clave, SUM(horas) AS horas FROM hs_comp_ajuste WHERE resolucion_id = ? GROUP BY empleado_clave", (rid,))}

    empleados = {}
    for l in conn.execute("SELECT * FROM hs_comp_linea WHERE resolucion_id = ? AND estado = 'EN_RESOLUCION'", (rid,)):
        e = empleados.setdefault(l["empleado_clave"], {"legajo": l["legajo"], "nombre": l["nombre"], "horas": 0.0, "lineas": 0, "sin_horas": 0})
        e["horas"] += float(l["horas_compensables"] or 0)
        e["lineas"] += 1
        e["sin_horas"] += int(l["sin_horas"] or 0)
    for clave, saldo in list(saldos.items()) + [(k, 0.0) for k in ajustes]:
        if (saldo or clave in ajustes) and clave not in empleados:   # sin viajes en el período pero con saldo o ajustes
            p = personal.get(clave)
            empleados[clave] = {"legajo": clave if p else None, "nombre": p["nombre"] if p else clave.replace("nombre:", ""),
                                "horas": 0.0, "lineas": 0, "sin_horas": 0}

    divisor = float(res["divisor_jornada"])
    conn.execute("DELETE FROM hs_comp_resolucion_empleado WHERE resolucion_id = ?", (rid,))
    for clave, e in empleados.items():
        p = personal.get(clave)
        aplica_regla, origen_regla = _regla(p)
        previo = previos.get(clave) or {}
        manual = previo.get("decision_manual")
        aplica = bool(manual) if manual is not None else aplica_regla
        origen = ORIGEN_AJUSTE if aplica != aplica_regla else origen_regla
        motivo = previo.get("motivo") if origen == ORIGEN_AJUSTE else None
        if origen != ORIGEN_AJUSTE:
            manual = None
        anterior = _r2(saldos.get(clave, 0.0))
        horas = _r2(e["horas"])
        aj = _r2(ajustes.get(clave, 0.0))
        total, jornadas, arrastre = calcular(anterior, horas, aj, divisor, aplica)
        conn.execute("""INSERT INTO hs_comp_resolucion_empleado (
                            resolucion_id, empleado_clave, legajo, nombre, funciones, activo,
                            aplica, aplica_regla, decision_manual, origen_decision, origen_regla, motivo,
                            saldo_anterior_hs, horas_periodo_hs, ajustes_hs, total_hs, jornadas_pagadas, saldo_arrastre_hs,
                            lineas, lineas_sin_horas)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                     (rid, clave, e["legajo"], (p or {}).get("nombre") or e["nombre"],
                      ", ".join((p or {}).get("funciones", [])), None if p is None else int(p["activo"]),
                      int(aplica), int(aplica_regla), manual, origen, origen_regla, motivo,
                      anterior, horas, aj, total, jornadas, arrastre, e["lineas"], e["sin_horas"]))
    conn.execute("UPDATE hs_comp_resolucion SET actualizada_en = ? WHERE id = ?", (ahora, rid))


def _periodo_sugerido(conn):
    ultima = conn.execute("SELECT MAX(periodo_hasta) AS h FROM hs_comp_resolucion WHERE estado = 'CONFIRMADA'").fetchone()["h"]
    if ultima:
        desde = (date.fromisoformat(ultima) + timedelta(days=1)).isoformat()
    else:
        desde = config(conn)["arranque_hasta"]
    return desde, date.today().isoformat()


def crear_borrador(conn, datos, usuario):
    """Abre el borrador del período. Hay uno solo a la vez: si ya existe, se devuelve ese (existente = True)."""
    abierto = conn.execute("SELECT id FROM hs_comp_resolucion WHERE estado = 'BORRADOR' ORDER BY id LIMIT 1").fetchone()
    if abierto:
        return {"id": abierto["id"], "existente": True}
    desde_sug, hasta_sug = _periodo_sugerido(conn)
    desde = _fecha_valida(datos.get("desde"), "Desde") if datos.get("desde") else desde_sug
    hasta = _fecha_valida(datos.get("hasta"), "Hasta") if datos.get("hasta") else hasta_sug
    if desde > hasta:
        raise HsCompError(422, "El período está invertido: «Desde» es posterior a «Hasta».")
    cfg = config(conn)
    cur = conn.execute("""INSERT INTO hs_comp_resolucion (periodo_desde, periodo_hasta, divisor_jornada, jornada_base_hs,
                                                         estado, observaciones, creada_por, creada_en, actualizada_en)
                          VALUES (?, ?, ?, ?, 'BORRADOR', ?, ?, ?, ?)""",
                       (desde, hasta, cfg["divisor_jornada"], cfg["jornada_base_hs"],
                        str(datos.get("observaciones") or "").strip() or None, usuario, _ahora(), _ahora()))
    _refrescar(conn, _resolucion(conn, cur.lastrowid))
    _asentar(conn, _resolucion(conn, cur.lastrowid), "CREADA", usuario, f"Período {_dia(desde)} al {_dia(hasta)}")
    return {"id": cur.lastrowid, "existente": False}


def actualizar_borrador(conn, rid, datos, usuario):
    """Período, divisor, observaciones y decisiones [{empleado_clave, aplica, motivo}] de un borrador."""
    res = _resolucion(conn, rid)
    if res["estado"] != "BORRADOR":
        raise HsCompError(409, "La resolución no está en borrador: no se puede editar. Si está confirmada, reabrila.")
    cambios = {}
    if "desde" in datos:
        cambios["periodo_desde"] = _fecha_valida(datos["desde"], "Desde")
    if "hasta" in datos:
        cambios["periodo_hasta"] = _fecha_valida(datos["hasta"], "Hasta")
    if (cambios.get("periodo_desde", res["periodo_desde"])) > (cambios.get("periodo_hasta", res["periodo_hasta"])):
        raise HsCompError(422, "El período está invertido: «Desde» es posterior a «Hasta».")
    if "divisor_jornada" in datos:
        try:
            divisor = float(str(datos["divisor_jornada"]).replace(",", "."))
        except (TypeError, ValueError):
            raise HsCompError(422, "Divisor de jornada: ingresá un número.")
        if not 0 < divisor <= 24:
            raise HsCompError(422, "Divisor de jornada: tiene que estar entre 0 y 24 horas.")
        cambios["divisor_jornada"] = divisor
    if "observaciones" in datos:
        cambios["observaciones"] = str(datos.get("observaciones") or "").strip() or None
    if cambios:
        conn.execute(f"UPDATE hs_comp_resolucion SET {', '.join(f'{k} = ?' for k in cambios)} WHERE id = ?", (*cambios.values(), rid))
    for d in datos.get("decisiones") or []:
        clave = str(d.get("empleado_clave") or "")
        fila = conn.execute("SELECT aplica_regla FROM hs_comp_resolucion_empleado WHERE resolucion_id = ? AND empleado_clave = ?",
                            (rid, clave)).fetchone()
        if fila is None:
            raise HsCompError(404, "El empleado no está en esta resolución.")
        aplica = bool(d.get("aplica"))
        if aplica == bool(fila["aplica_regla"]):
            conn.execute("""UPDATE hs_comp_resolucion_empleado SET decision_manual = NULL, motivo = NULL
                             WHERE resolucion_id = ? AND empleado_clave = ?""", (rid, clave))
        else:
            conn.execute("""UPDATE hs_comp_resolucion_empleado SET decision_manual = ?, motivo = ?
                             WHERE resolucion_id = ? AND empleado_clave = ?""",
                         (int(aplica), str(d.get("motivo") or "").strip() or None, rid, clave))
    _refrescar(conn, _resolucion(conn, rid))
    return obtener(conn, rid, refrescar=False)


def eliminar_borrador(conn, rid, usuario):
    """Borrado real de un borrador nunca confirmado: sus líneas vuelven a PENDIENTE. Queda el asiento."""
    res = _resolucion(conn, rid)
    if res["estado"] != "BORRADOR":
        raise HsCompError(409, "Solo se puede eliminar un borrador. Una resolución confirmada se anula.")
    if res["numero"]:
        raise HsCompError(409, f"Este borrador es la Resolución N.º {res['numero']} reabierta: no se puede eliminar. "
                               "Confirmala de nuevo y, si no corresponde, anulala.")
    lineas = conn.execute("""SELECT COUNT(*) AS n, COALESCE(SUM(horas_compensables), 0) AS h FROM hs_comp_linea
                              WHERE resolucion_id = ? AND estado = 'EN_RESOLUCION'""", (rid,)).fetchone()
    empleados = conn.execute("SELECT COUNT(*) FROM hs_comp_resolucion_empleado WHERE resolucion_id = ?", (rid,)).fetchone()[0]
    _asentar(conn, res, "ELIMINADA", usuario,
             f"Borrador del período {_dia(res['periodo_desde'])} al {_dia(res['periodo_hasta'])} · {_n(empleados, 'empleado')} · "
             f"{_n(lineas['n'], 'línea')} de OS ({_fmt(lineas['h'])} h) {'vuelve' if lineas['n'] == 1 else 'vuelven'} a pendiente")
    conn.execute("""UPDATE hs_comp_linea SET estado = 'PENDIENTE', resolucion_id = NULL, actualizado_en = ?
                     WHERE resolucion_id = ? AND estado = 'EN_RESOLUCION'""", (_ahora(), rid))
    conn.execute("DELETE FROM hs_comp_ajuste WHERE resolucion_id = ?", (rid,))
    conn.execute("DELETE FROM hs_comp_resolucion_empleado WHERE resolucion_id = ?", (rid,))
    conn.execute("DELETE FROM hs_comp_resolucion WHERE id = ?", (rid,))
    return {"ok": True}


def reabrir(conn, rid, usuario, motivo=None):
    """CONFIRMADA → BORRADOR con el mismo N.º: las líneas vuelven a EN_RESOLUCION y todo se recalcula al refrescar."""
    res = _resolucion(conn, rid)
    if res["estado"] != "CONFIRMADA":
        raise HsCompError(409, "Solo se puede reabrir una resolución confirmada.")
    _exigir_ultima(conn, res, "reabrir")
    abierto = conn.execute("SELECT id, numero FROM hs_comp_resolucion WHERE estado = 'BORRADOR' LIMIT 1").fetchone()
    if abierto:
        raise HsCompError(409, "Ya hay un borrador abierto: confirmalo o eliminalo antes de reabrir otra resolución.")
    ahora = _ahora()
    detalle = f"Estaba confirmada el {_dia(res['confirmada_en'], True)} por {res['confirmada_por'] or '—'}"
    motivo = str(motivo or "").strip()
    _asentar(conn, res, "REABIERTA", usuario, f"{detalle}. Motivo: {motivo}" if motivo else detalle)
    conn.execute("""UPDATE hs_comp_resolucion SET estado = 'BORRADOR', confirmada_por = NULL, confirmada_en = NULL,
                                                  actualizada_en = ? WHERE id = ?""", (ahora, rid))
    conn.execute("""UPDATE hs_comp_linea SET estado = 'EN_RESOLUCION', aplicada = NULL, motivo_no_aplica = NULL, actualizado_en = ?
                     WHERE resolucion_id = ? AND estado = 'RESUELTA'""", (ahora, rid))
    return obtener(conn, rid)


def anular(conn, rid, usuario, motivo):
    """CONFIRMADA → ANULADA. El registro y sus números quedan; las líneas vuelven a PENDIENTE para la próxima."""
    motivo = str(motivo or "").strip()
    if not motivo:
        raise HsCompError(422, "Indicá el motivo de la anulación.")
    res = _resolucion(conn, rid)
    if res["estado"] != "CONFIRMADA":
        raise HsCompError(409, "Solo se puede anular una resolución confirmada. Un borrador se elimina.")
    _exigir_ultima(conn, res, "anular")
    ahora = _ahora()
    lineas = conn.execute("""SELECT COUNT(*) AS n, COALESCE(SUM(horas_compensables), 0) AS h FROM hs_comp_linea
                              WHERE resolucion_id = ? AND estado = 'RESUELTA'""", (rid,)).fetchone()
    conn.execute("""UPDATE hs_comp_linea SET estado = 'PENDIENTE', resolucion_id = NULL, aplicada = NULL, motivo_no_aplica = NULL,
                                             actualizado_en = ? WHERE resolucion_id = ? AND estado = 'RESUELTA'""", (ahora, rid))
    conn.execute("""UPDATE hs_comp_resolucion SET estado = 'ANULADA', anulada_por = ?, anulada_en = ?, motivo_anulacion = ?,
                                                  actualizada_en = ? WHERE id = ?""", (usuario, ahora, motivo, ahora, rid))
    _asentar(conn, res, "ANULADA", usuario,
             f"Motivo: {motivo} · {_n(lineas['n'], 'línea')} de OS ({_fmt(lineas['h'])} h) {'vuelve' if lineas['n'] == 1 else 'vuelven'} a pendiente")
    return obtener(conn, rid, refrescar=False)


def _controles(conn, res, empleados):
    """(bloqueos, avisos) antes de confirmar."""
    bloqueos, avisos = [], []
    sin_motivo = [e["nombre"] for e in empleados if e["origen_decision"] == ORIGEN_AJUSTE and not (e["motivo"] or "").strip()]
    if sin_motivo:
        bloqueos.append(f"Falta el motivo de la decisión tomada a mano para: {', '.join(sin_motivo)}.")
    solapa = conn.execute("""SELECT numero, periodo_desde, periodo_hasta FROM hs_comp_resolucion
                              WHERE estado = 'CONFIRMADA' AND id <> ? AND periodo_desde <= ? AND periodo_hasta >= ?
                              ORDER BY numero LIMIT 1""", (res["id"], res["periodo_hasta"], res["periodo_desde"])).fetchone()
    if solapa:
        bloqueos.append(f"El período se superpone con la Resolución N.º {solapa['numero']} "
                        f"({solapa['periodo_desde']} al {solapa['periodo_hasta']}).")
    if not empleados:
        bloqueos.append("No hay horas compensables pendientes hasta el fin del período.")
    sin_horas = sum(int(e["lineas_sin_horas"] or 0) for e in empleados)
    if sin_horas:
        avisos.append(f"{sin_horas} {'línea' if sin_horas == 1 else 'líneas'} de OS cerradas sin horas cargadas: valen 0 h. "
                      "Revisá si falta completar el cierre.")
    claves = {e["empleado_clave"] for e in empleados}
    fuera = [p["nombre"] for leg, p in _personal(conn).items()
             if p["activo"] and _regla(p)[0] and leg not in claves]
    if fuera:
        avisos.append(f"Aplican por regla pero no tienen horas en el período: {', '.join(sorted(fuera))}.")
    inactivos = [e["nombre"] for e in empleados if e["activo"] == 0]
    if inactivos:
        avisos.append(f"Dados de baja con horas o saldo: {', '.join(inactivos)}.")
    return bloqueos, avisos


def obtener(conn, rid, refrescar=True):
    res = _resolucion(conn, rid)
    if refrescar:
        _refrescar(conn, res)
        res = _resolucion(conn, rid)
    empleados = [dict(r) for r in conn.execute(
        "SELECT * FROM hs_comp_resolucion_empleado WHERE resolucion_id = ? ORDER BY aplica DESC, total_hs DESC, nombre", (rid,))]
    datos_os = {}
    for r in conn.execute("""SELECT nro_orden, MAX(proyecto) AS proyecto, MAX(centro_costo) AS centro_costo,
                                    MAX(origen) AS origen, MAX(destino) AS destino
                               FROM gestion_operativa GROUP BY nro_orden"""):
        datos_os[r["nro_orden"]] = dict(r)
    lineas = {}
    for l in conn.execute("""SELECT nro_orden, empleado_clave, rol_viaje, fecha_inicio, fecha_fin, jornadas, hh,
                                    horas_compensables, sin_horas, aplicada, motivo_no_aplica
                               FROM hs_comp_linea WHERE resolucion_id = ? ORDER BY fecha_fin, nro_orden""", (rid,)):
        lineas.setdefault(l["empleado_clave"], []).append({**dict(l), **{k: v for k, v in datos_os.get(l["nro_orden"], {}).items() if k != "nro_orden"}})
    for e in empleados:
        e["detalle"] = lineas.get(e["empleado_clave"], [])
        for k in ("aplica", "aplica_regla"):
            e[k] = bool(e[k])
    aplican = [e for e in empleados if e["aplica"]]
    totales = {
        "empleados": len(empleados), "aplican": len(aplican),
        "horas_periodo_hs": _r2(sum(e["horas_periodo_hs"] for e in aplican)),
        "saldo_anterior_hs": _r2(sum(e["saldo_anterior_hs"] for e in aplican)),
        "total_hs": _r2(sum(e["total_hs"] for e in aplican)),
        "ajustes_hs": _r2(sum(e["ajustes_hs"] for e in aplican)),
        "jornadas_pagadas": sum(int(e["jornadas_pagadas"] or 0) for e in aplican),
        "saldo_arrastre_hs": _r2(sum(e["saldo_arrastre_hs"] for e in aplican)),
        "lineas": sum(int(e["lineas"] or 0) for e in empleados),
        "lineas_hs": _r2(sum(float(l["horas_compensables"] or 0) for ls in lineas.values() for l in ls)),
    }
    bloqueos, avisos = _controles(conn, res, empleados) if res["estado"] == "BORRADOR" else ([], [])
    eventos = [dict(r) for r in conn.execute(
        "SELECT accion, usuario, fecha, detalle FROM hs_comp_resolucion_evento WHERE resolucion_id = ? ORDER BY id", (rid,))]
    return {"resolucion": res, "empleados": empleados, "totales": totales, "bloqueos": bloqueos, "avisos": avisos,
            "eventos": eventos, "acciones": _acciones(conn, res)}


def _acciones(conn, res):
    """Qué transiciones admite la resolución (sin mirar permisos del usuario) y, si no, por qué."""
    out = {"eliminar": False, "reabrir": False, "anular": False, "bloqueo": None}
    if res["estado"] == "BORRADOR":
        out["eliminar"] = not res["numero"]
        if res["numero"]:
            out["bloqueo"] = f"Es la N.º {res['numero']} reabierta: no se elimina; confirmala y, si no corresponde, anulala."
    elif res["estado"] == "CONFIRMADA":
        posterior = _posterior_confirmada(conn, res)
        if posterior:
            out["bloqueo"] = f"La N.º {posterior} ya tomó su arrastre: para reabrir o anular esta, primero reabrí o anulá la N.º {posterior}."
        else:
            out["anular"] = True
            hay_borrador = conn.execute("SELECT 1 FROM hs_comp_resolucion WHERE estado = 'BORRADOR' LIMIT 1").fetchone()
            out["reabrir"] = not hay_borrador
            if hay_borrador:
                out["bloqueo"] = "Hay un borrador abierto: confirmalo o eliminalo para poder reabrir esta."
    return out


def confirmar(conn, rid, usuario):
    res = _resolucion(conn, rid)
    if res["estado"] != "BORRADOR":
        raise HsCompError(409, "La resolución ya está confirmada.")
    detalle = obtener(conn, rid)
    if detalle["bloqueos"]:
        raise HsCompError(409, " ".join(detalle["bloqueos"]))
    numero = res["numero"] or int(conn.execute("SELECT COALESCE(MAX(numero), 0) + 1 FROM hs_comp_resolucion").fetchone()[0])
    ahora = _ahora()
    conn.execute("""UPDATE hs_comp_resolucion SET estado = 'CONFIRMADA', numero = ?, confirmada_por = ?, confirmada_en = ?,
                                                  actualizada_en = ? WHERE id = ?""", (numero, usuario, ahora, ahora, rid))
    for e in detalle["empleados"]:
        if e["aplica"]:
            motivo = None
        elif e["origen_decision"] == ORIGEN_AJUSTE:
            motivo = e["motivo"]
        elif e["origen_decision"] == ORIGEN_MARCA:
            motivo = "Marca manual en el legajo: no aplica"
        else:
            motivo = "Sin función Mecánico"
        conn.execute("""UPDATE hs_comp_linea SET estado = 'RESUELTA', aplicada = ?, motivo_no_aplica = ?, actualizado_en = ?
                         WHERE resolucion_id = ? AND empleado_clave = ? AND estado = 'EN_RESOLUCION'""",
                     (int(e["aplica"]), motivo, ahora, rid, e["empleado_clave"]))
    t = detalle["totales"]
    _asentar(conn, _resolucion(conn, rid), "CONFIRMADA", usuario,
             f"{'Reconfirmada' if res['numero'] else 'Confirmada'}: {_n(t['jornadas_pagadas'], 'jornada')} a {_n(t['aplican'], 'empleado')} · "
             f"arrastre {_fmt(t['saldo_arrastre_hs'])} h")
    return obtener(conn, rid, refrescar=False)


def listar(conn):
    filas = [dict(r) for r in conn.execute("""
        SELECT r.*, COUNT(e.empleado_clave) AS empleados, COALESCE(SUM(e.aplica), 0) AS aplican,
               COALESCE(SUM(CASE WHEN e.aplica = 1 THEN e.jornadas_pagadas END), 0) AS jornadas_pagadas,
               COALESCE(SUM(CASE WHEN e.aplica = 1 THEN e.saldo_arrastre_hs END), 0) AS saldo_arrastre_hs,
               COALESCE(SUM(CASE WHEN e.aplica = 1 THEN e.horas_periodo_hs END), 0) AS horas_periodo_hs,
               (SELECT COUNT(*) FROM hs_comp_linea l WHERE l.resolucion_id = r.id) AS lineas,
               (SELECT COALESCE(SUM(l.horas_compensables), 0) FROM hs_comp_linea l WHERE l.resolucion_id = r.id) AS lineas_hs
          FROM hs_comp_resolucion r LEFT JOIN hs_comp_resolucion_empleado e ON e.resolucion_id = r.id
         GROUP BY r.id
         ORDER BY CASE r.estado WHEN 'BORRADOR' THEN 0 ELSE 1 END, r.numero DESC, r.id DESC""")]
    for f in filas:
        f["saldo_arrastre_hs"] = _r2(f["saldo_arrastre_hs"])
        f["horas_periodo_hs"] = _r2(f["horas_periodo_hs"])
        f["lineas_hs"] = _r2(f["lineas_hs"])
        f["acciones"] = _acciones(conn, f)
    pend = conn.execute("""SELECT COUNT(*) AS n, COALESCE(SUM(horas_compensables), 0) AS h, MIN(fecha_fin) AS desde, MAX(fecha_fin) AS hasta
                             FROM hs_comp_linea WHERE estado = 'PENDIENTE'""").fetchone()
    desde, hasta = _periodo_sugerido(conn)
    return {"resoluciones": filas, "config": config(conn),
            "pendientes": {"lineas": pend["n"], "horas": _r2(pend["h"]), "desde": pend["desde"], "hasta": pend["hasta"]},
            "periodo_sugerido": {"desde": desde, "hasta": hasta}}
