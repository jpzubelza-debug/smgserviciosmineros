"""Operaciones › Centros de costos › Dotación requerida, y su control en la Tarja General.

Por centro de costo se define cuántas personas hacen falta de cada función (catálogo personal_funciones de Personal:
acá no se crean funciones, solo se cargan cantidades). La tarja compara esa dotación contra la asignada en una fecha.

Turnos: la tarja no distingue día / noche (una celda por persona y día), así que hoy la dotación es una cantidad única
por función (turno = 'todos'). La columna turno y requerido() ya contemplan 'dia' / 'noche' (con herencia de la base)
por si más adelante la tarja los registra; mientras tanto el PUT solo acepta el esquema 'todos'.

Asignado en una fecha = dotación al cierre del día, el mismo criterio que Próximos movimientos y la Foto del turno
(tarja.js / tarja_cambio_turno.py): quienes tienen ese centro de costo ese día, sin los que bajan ese día. El rol de cada
uno es el elegido para el turno en la tarja o, si nunca se eligió y tiene uno solo en Personal, ese. Sin rol → sin_rol.
Una persona tiene un solo código por día (tarja_registros UNIQUE legajo+fecha): no puede contar en dos centros.

Faltantes y roles fuera de la dotación son solo aviso: no bloquean nada.
"""
from datetime import datetime, timedelta

import tarja
import tarja_cambio_turno as ct

TURNOS = ("todos", "dia", "noche")
MODOS = ("todos",)          # 'split' (día / noche) queda reservado hasta que la tarja registre turnos
MAX_CANTIDAD = 999

DDL = (
    """
    CREATE TABLE IF NOT EXISTS dotacion_requerida (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        centro_costo_id INTEGER NOT NULL,
        funcion_id INTEGER NOT NULL,
        turno TEXT NOT NULL DEFAULT 'todos' CHECK (turno IN ('todos', 'dia', 'noche')),
        cantidad INTEGER NOT NULL CHECK (cantidad >= 0),
        actualizado_en TEXT NOT NULL,
        actualizado_por TEXT,
        UNIQUE (centro_costo_id, funcion_id, turno),
        FOREIGN KEY (centro_costo_id) REFERENCES centros_costos (id) ON DELETE CASCADE,
        FOREIGN KEY (funcion_id) REFERENCES personal_funciones (id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_dotacion_requerida_cc ON dotacion_requerida (centro_costo_id)",
)


class DotacionError(Exception):
    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status
        self.mensaje = mensaje


def migrar(conn):
    """Solo agrega la tabla y su índice. Idempotente."""
    for sentencia in DDL:
        conn.execute(sentencia)


def _ahora():
    return datetime.now(tarja.ZONA_AR).strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------- resolución del requerido
def requerido(filas, funcion_id, turno="todos", modo="todos"):
    """Cantidad requerida de una función. filas: {(funcion_id, turno): cantidad}, solo las guardadas.
    modo 'todos' → la de turno 'todos'. modo 'split' → la del turno pedido; sin fila para ese turno, la de 'todos'.
    Sin fila → 0. Un 0 guardado para un turno es un requisito ("esa noche no va") y no hereda de la base.
    Espejo exacto de requerido() en dotacion.js."""
    if modo == "split" and turno in ("dia", "noche"):
        propio = filas.get((funcion_id, turno))
        if propio is not None:
            return propio
    return filas.get((funcion_id, "todos")) or 0


def _centro(conn, cc_id):
    fila = conn.execute("SELECT id, nombre FROM centros_costos WHERE id = ?", (cc_id,)).fetchone()
    if not fila:
        raise DotacionError(404, "Centro de costo no encontrado.")
    return {"id": fila[0], "nombre": tarja._texto(fila[1])}


def _filas(conn, cc_id):
    return {(r[0], r[1]): r[2] for r in conn.execute(
        "SELECT funcion_id, turno, cantidad FROM dotacion_requerida WHERE centro_costo_id = ?", (cc_id,)).fetchall()}


def centros_con_dotacion(conn, cc_id=None):
    """Centros de costo con dotación configurada: al menos una fila con cantidad > 0 (de cualquier turno).
    Único criterio para «configurada» (/api/tarja/dotacion) y «con_dotacion» (/api/tarja/opciones)."""
    sql = "SELECT DISTINCT centro_costo_id FROM dotacion_requerida WHERE cantidad > 0"
    params = ()
    if cc_id is not None:
        sql += " AND centro_costo_id = ?"
        params = (cc_id,)
    return {r[0] for r in conn.execute(sql, params).fetchall()}


def _funciones(conn, ids_con_dotacion=()):
    """Funciones activas + las dadas de baja que todavía tienen dotación cargada (se muestran marcadas)."""
    ids = set(ids_con_dotacion)
    salida = []
    for fid, nombre, activo in conn.execute(
            "SELECT id, nombre, activo FROM personal_funciones ORDER BY nombre COLLATE NOCASE").fetchall():
        if activo or fid in ids:
            salida.append({"id": fid, "nombre": nombre, "activo": int(activo)})
    return salida


# ---------------------------------------------------------------- configuración
def obtener(conn, cc_id):
    centro = _centro(conn, cc_id)
    filas = _filas(conn, cc_id)
    return {
        "centro_costo_id": centro["id"],
        "centro": centro,
        "modo": "todos",
        "funciones": _funciones(conn, {fid for fid, _ in filas}),
        "requerida": [{"funcion_id": fid, "turno": t, "cantidad": c}
                      for (fid, t), c in sorted(filas.items())],
    }


def guardar(conn, cc_id, datos, usuario):
    """Reemplazo completo del set del centro (la transacción la abre quien llama). Vacíos y ceros no se guardan
    (ausencia = sin requisito); con modo 'todos' se descartan las filas 'dia' / 'noche'."""
    _centro(conn, cc_id)
    datos = datos or {}
    modo = datos.get("modo") or "todos"
    if modo not in MODOS:
        raise DotacionError(422, "Esquema de turnos no disponible: la tarja no distingue día / noche, se carga una cantidad única por función.")
    filas = datos.get("requerida")
    if not isinstance(filas, list):
        raise DotacionError(422, "Falta la lista de dotación requerida.")
    existentes = {r[0] for r in conn.execute("SELECT id FROM personal_funciones").fetchall()}
    nuevas = {}
    for fila in filas:
        if not isinstance(fila, dict):
            raise DotacionError(422, "Fila de dotación inválida.")
        turno = fila.get("turno") or "todos"
        if turno not in TURNOS:
            raise DotacionError(422, f"Turno inválido: {turno}.")
        if modo == "todos" and turno != "todos":
            continue
        try:
            fid = int(fila.get("funcion_id"))
        except (TypeError, ValueError):
            raise DotacionError(422, "Función inválida.")
        if fid not in existentes:
            raise DotacionError(422, f"La función {fid} no existe en el catálogo de Personal.")
        valor = fila.get("cantidad")
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            continue
        try:
            cantidad = int(valor)
        except (TypeError, ValueError):
            raise DotacionError(422, "La cantidad debe ser un número entero.")
        if cantidad != float(valor) or cantidad < 0 or cantidad > MAX_CANTIDAD:
            raise DotacionError(422, f"La cantidad debe ser un entero entre 0 y {MAX_CANTIDAD}.")
        if (fid, turno) in nuevas:
            raise DotacionError(422, "Hay una función repetida en la dotación.")
        nuevas[(fid, turno)] = cantidad
    ahora = _ahora()
    conn.execute("DELETE FROM dotacion_requerida WHERE centro_costo_id = ?", (cc_id,))
    conn.executemany(
        """INSERT INTO dotacion_requerida (centro_costo_id, funcion_id, turno, cantidad, actualizado_en, actualizado_por)
           VALUES (?, ?, ?, ?, ?, ?)""",
        [(cc_id, fid, t, c, ahora, usuario) for (fid, t), c in sorted(nuevas.items())
         if not (t == "todos" and c == 0)])
    return obtener(conn, cc_id)


# ---------------------------------------------------------------- control en la tarja
def _rol(o, iso):
    """tarja.js rolEn() con el id: rol elegido en la tarja hasta iso; si nunca se eligió y tiene uno solo, ese."""
    h = [r for r in (o.get("roles") or []) if r["desde"] <= iso]
    if h:
        return h[-1]["funcion_id"], h[-1]["nombre"]
    fs = o.get("funciones") or []
    return (fs[0]["id"], fs[0]["nombre"]) if len(fs) == 1 else None


def en_obra(conn, cc_id, fecha):
    """Personas en el centro de costo al cierre de `fecha` (date): ingresan + permanecen, sin los que bajan ese día."""
    iso = fecha.isoformat()
    g = tarja.grilla(conn, fecha - timedelta(days=1), fecha + timedelta(days=ct.MARGEN))
    codigos = {c["codigo"]: c for c in tarja._codigos(conn).values()}
    _, ops = ct.procesar(g, iso, iso, lambda c: (codigos.get(c) or {}).get("categoria", ""))
    cc = str(int(cc_id))
    gente = []
    for o in ops:
        r = next((x for x in o["t"] if x["ini"] <= iso <= x["fin"]), None)
        if not r or r["c"] != cc or (r.get("sale") and r["fin"] == iso):
            continue
        gente.append(o)
    return gente


def control(conn, cc_id, fecha, turno="todos"):
    """Requerido contra asignado de un centro de costo en una fecha (ISO)."""
    centro = _centro(conn, cc_id)
    f = tarja._fecha(fecha)
    iso = f.isoformat()
    filas = _filas(conn, cc_id)
    funciones = {x["id"]: x for x in _funciones(conn, {fid for fid, _ in filas})}
    nombres = {r[0]: (r[1], int(r[2])) for r in conn.execute("SELECT id, nombre, activo FROM personal_funciones").fetchall()}

    asignados, sin_rol = {}, []
    for o in en_obra(conn, cc_id, f):
        persona = {"legajo": o["legajo"], "nombre": o["nombre"]}
        rol = _rol(o, iso)
        if rol is None:
            sin_rol.append({**persona, "tiene_roles": bool(o.get("funciones"))})
        else:
            asignados.setdefault(rol[0], []).append(persona)

    ids = set(funciones) | set(asignados)
    lineas = []
    for fid in ids:
        req = requerido(filas, fid, turno)
        gente = sorted(asignados.get(fid, []), key=lambda p: ct._orden(p["nombre"]))
        if not req and not gente:
            continue
        nombre, activo = nombres.get(fid, (f"Función {fid}", 0))
        lineas.append({"funcion_id": fid, "funcion": nombre, "activo": activo, "requerido": req,
                       "asignado": len(gente), "personas": gente})
    lineas.sort(key=lambda x: ct._orden(x["funcion"]))
    sin_rol.sort(key=lambda p: ct._orden(p["nombre"]))
    total_req = sum(x["requerido"] for x in lineas)
    return {
        "centro_costo_id": centro["id"],
        "centro": centro,
        "fecha": iso,
        "turno": turno,
        "modo": "todos",
        "configurada": centro["id"] in centros_con_dotacion(conn, centro["id"]),
        "lineas": lineas,
        "sin_rol": len(sin_rol),
        "sin_rol_personas": sin_rol,
        "totales": {
            "requerido": total_req,
            "asignado": sum(x["asignado"] for x in lineas) + len(sin_rol),
            "cubierto": sum(min(x["asignado"], x["requerido"]) for x in lineas),
            "faltante": sum(max(0, x["requerido"] - x["asignado"]) for x in lineas),
            "excedente": sum(max(0, x["asignado"] - x["requerido"]) for x in lineas if x["requerido"] > 0),
            "fuera_dotacion": sum(x["asignado"] for x in lineas if x["requerido"] == 0),
        },
    }
