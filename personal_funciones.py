"""Personal › Funciones / Roles del operador (Pala Cargadora, Motoniveladora, Chofer, Mecánico, ...).

Catálogo editable desde la pantalla Personal (botón «Más acciones» › Funciones / roles) y la tabla
personal_funcion_asignaciones (legajo ↔ función): un empleado puede tener varios roles. Quedan fijos hasta que se
cambien: no dependen de la fecha ni del turno. Sin asignaciones = «Sin rol».
Las funciones no se borran: se desactivan (dejan de ofrecerse en la ficha; los empleados que la tienen la conservan).
La columna personal.funcion_id (primera versión, un solo rol) ya no se usa: su valor se pasa a la tabla de asignaciones.
"""
from datetime import datetime

FUNCIONES_INICIALES = (
    "Pala Cargadora", "Motoniveladora", "Retroexcavadora", "Excavadora", "Topadora", "Rodillo Compactador",
    "Camión Regador", "Camión Volcador", "Chofer", "Mecánico", "Supervisor",
)
SEPARADOR = ", "  # cómo se muestran varios roles juntos (Tarja, CSV)


class FuncionError(Exception):
    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status
        self.mensaje = mensaje


def _ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def migrar(conn):
    """Solo agrega: catálogo, tabla de asignaciones y funciones iniciales (solo si el catálogo está vacío, así una función
    renombrada o desactivada no vuelve a aparecer). Pasa el rol único de personal.funcion_id, si lo hay. Idempotente."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS personal_funciones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL UNIQUE COLLATE NOCASE,
            activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
            orden INTEGER NOT NULL DEFAULT 0,
            creado_por TEXT, creado_en TEXT, actualizado_por TEXT, actualizado_en TEXT
        )""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS personal_funcion_asignaciones (
            legajo TEXT NOT NULL,
            funcion_id INTEGER NOT NULL,
            asignado_por TEXT, asignado_en TEXT,
            PRIMARY KEY (legajo, funcion_id),
            FOREIGN KEY (legajo) REFERENCES personal (legajo) ON UPDATE CASCADE ON DELETE CASCADE,
            FOREIGN KEY (funcion_id) REFERENCES personal_funciones (id) ON DELETE RESTRICT
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_personal_funcion_asig_funcion ON personal_funcion_asignaciones (funcion_id)")
    if conn.execute("SELECT COUNT(*) FROM personal_funciones").fetchone()[0] == 0:
        ahora = _ahora()
        conn.executemany(
            "INSERT OR IGNORE INTO personal_funciones (nombre, activo, orden, creado_por, creado_en) VALUES (?, 1, ?, 'sistema', ?)",
            [(n, i, ahora) for i, n in enumerate(FUNCIONES_INICIALES, 1)])
    cols = {f[1] for f in conn.execute("PRAGMA table_info(personal)").fetchall()}
    if "funcion_id" in cols:
        conn.execute("""INSERT OR IGNORE INTO personal_funcion_asignaciones (legajo, funcion_id, asignado_por, asignado_en)
                        SELECT p.legajo, p.funcion_id, 'migracion', ? FROM personal p
                          JOIN personal_funciones f ON f.id = p.funcion_id""", (_ahora(),))
        conn.execute("UPDATE personal SET funcion_id = NULL WHERE funcion_id IS NOT NULL")


def listar(conn):
    filas = conn.execute("""
        SELECT f.id, f.nombre, f.activo, f.orden,
               (SELECT COUNT(*) FROM personal_funcion_asignaciones a WHERE a.funcion_id = f.id) AS empleados
          FROM personal_funciones f
         ORDER BY f.nombre COLLATE NOCASE""").fetchall()
    return [{"id": f[0], "nombre": f[1], "activo": f[2], "orden": f[3], "empleados": f[4]} for f in filas]


def por_legajo(conn, legajos=None):
    """{legajo: [{"id", "nombre"}, ...]} ordenado por nombre. legajos=None → todos."""
    sql = """SELECT a.legajo, f.id, f.nombre FROM personal_funcion_asignaciones a
               JOIN personal_funciones f ON f.id = a.funcion_id"""
    params = []
    if legajos is not None:
        legajos = [str(x) for x in legajos]
        if not legajos:
            return {}
        sql += f" WHERE a.legajo IN ({','.join('?' * len(legajos))})"
        params = legajos
    salida = {}
    for legajo, fid, nombre in conn.execute(sql + " ORDER BY f.nombre COLLATE NOCASE", params).fetchall():
        salida.setdefault(str(legajo), []).append({"id": fid, "nombre": nombre})
    return salida


def texto(funciones):
    """Lista de por_legajo → "Chofer, Pala Cargadora" o None (sin rol)."""
    return SEPARADOR.join(f["nombre"] for f in funciones) if funciones else None


def _nombre(conn, valor, id_actual=None):
    nombre = " ".join(str(valor or "").split())
    if not nombre:
        raise FuncionError(422, "Indique el nombre de la función.")
    if len(nombre) > 80:
        raise FuncionError(422, "El nombre de la función es demasiado largo (máximo 80 caracteres).")
    otra = conn.execute("SELECT id FROM personal_funciones WHERE nombre = ? COLLATE NOCASE", (nombre,)).fetchone()
    if otra and otra[0] != id_actual:
        raise FuncionError(409, f"Ya existe la función «{nombre}».")
    return nombre


def crear(conn, datos, usuario):
    nombre = _nombre(conn, (datos or {}).get("nombre"))
    cur = conn.execute(
        "INSERT INTO personal_funciones (nombre, activo, orden, creado_por, creado_en) VALUES (?, 1, 0, ?, ?)",
        (nombre, usuario, _ahora()))
    return {"id": cur.lastrowid, "nombre": nombre, "activo": 1}


def actualizar(conn, funcion_id, datos, usuario):
    datos = datos or {}
    fila = conn.execute("SELECT id, nombre, activo FROM personal_funciones WHERE id = ?", (funcion_id,)).fetchone()
    if not fila:
        raise FuncionError(404, "Función no encontrada.")
    nombre = _nombre(conn, datos["nombre"], funcion_id) if "nombre" in datos else fila[1]
    activo = (1 if datos["activo"] in (1, True, "1", "true") else 0) if "activo" in datos else fila[2]
    conn.execute("UPDATE personal_funciones SET nombre = ?, activo = ?, actualizado_por = ?, actualizado_en = ? WHERE id = ?",
                 (nombre, activo, usuario, _ahora(), funcion_id))
    return {"id": funcion_id, "nombre": nombre, "activo": activo}


def validar_ids(conn, valores):
    """Lista de ids marcados en la ficha → lista de ids sin repetir. [] / None = sin rol. Error si alguno no existe."""
    if valores in (None, ""):
        return []
    if not isinstance(valores, (list, tuple)):
        raise FuncionError(422, "Funciones / roles inválidas.")
    ids = []
    for v in valores:
        try:
            fid = int(v)
        except (TypeError, ValueError):
            raise FuncionError(422, "Funciones / roles inválidas.")
        if fid not in ids:
            ids.append(fid)
    if ids:
        existen = {r[0] for r in conn.execute(
            f"SELECT id FROM personal_funciones WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()}
        if set(ids) - existen:
            raise FuncionError(422, "Alguna de las funciones / roles elegidas no existe.")
    return ids


def asignar(conn, legajo, ids, usuario):
    """Reemplaza los roles del legajo por ids (ya validados con validar_ids)."""
    legajo = str(legajo)
    actuales = {r[0] for r in conn.execute("SELECT funcion_id FROM personal_funcion_asignaciones WHERE legajo = ?", (legajo,))}
    quitar = actuales - set(ids)
    if quitar:
        conn.execute(f"DELETE FROM personal_funcion_asignaciones WHERE legajo = ? AND funcion_id IN ({','.join('?' * len(quitar))})",
                     [legajo, *quitar])
    ahora = _ahora()
    conn.executemany("INSERT OR IGNORE INTO personal_funcion_asignaciones (legajo, funcion_id, asignado_por, asignado_en) VALUES (?, ?, ?, ?)",
                     [(legajo, fid, usuario, ahora) for fid in ids if fid not in actuales])
