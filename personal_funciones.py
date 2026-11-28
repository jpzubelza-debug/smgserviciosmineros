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


# ============================================================================
# Informe de funciones / roles (Personal › Informe de roles). Solo lee.
# ============================================================================
SIN_ELEGIR = "Sin elegir"  # tiene varios roles y en la Tarja todavía no se eligió con cuál trabaja
SIN_ROL = "Sin rol"        # no tiene roles cargados en Personal
MAX_DIAS_INFORME = 370

# Ranking de operadores polivalentes: roles que NO son de equipo / operación y no suman en la cuenta (se muestran en
# gris). Se comparan sin mayúsculas ni acentos («Técnico HyS» = «Tecnico HyS»). Editar acá para cambiar la lista.
ROLES_NO_EQUIPO = ("Supervisor", "Jefe de Obra", "Tecnico HyS", "Mecánico", "Ayudante Tareas Generales")


def _plegar(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", " ".join(str(s or "").split()).lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def es_rol_de_equipo(nombre):
    return _plegar(nombre) not in {_plegar(x) for x in ROLES_NO_EQUIPO}


def _rol_en(roles_tarja, funciones, fecha):
    """Misma regla que la Tarja (tarja.js › rolEn): el último rol elegido en la tarja hasta esa fecha; si nunca se
    eligió y tiene un solo rol en Personal, ese. None = varios roles sin elegir o sin rol."""
    elegido = None
    for desde, fid in roles_tarja:  # ordenados por desde
        if desde > fecha:
            break
        elegido = fid
    if elegido is not None:
        return elegido
    return funciones[0]["id"] if len(funciones) == 1 else None


def informe(conn, desde, hasta, hoy, sitio=None):
    """Indicadores por función / rol.
    - Dotación (hoy, personal activo): cuántos tienen cada rol, cuántos solo ese, sin rol, con varios.
    - En obra hoy: operadores activos cargados en un centro de costo en la Tarja, por el rol con el que trabajan.
    - Período [desde, hasta]: días en obra (días de la Tarja con centro de costo), horas efectivas y operadores
      distintos, por rol con el que trabajaron cada día (incluye a los que hoy están inactivos).
    - Detalle por rol (roles[i].detalle): una fila por persona, que suma exactamente los números de la fila
      (ver verificar_detalle). Ranking de operadores polivalentes (ranking).
    sitio = clave de proyectos_habilitacion: solo el personal con habilitación cargada en ese sitio (vigente o no),
    igual que el filtro Sitio de la pantalla Personal. Sin sitio = todos (los números no cambian)."""
    if desde > hasta:
        desde, hasta = hasta, desde
    from datetime import date as _date
    if (_date.fromisoformat(hasta) - _date.fromisoformat(desde)).days > MAX_DIAS_INFORME:
        raise FuncionError(422, f"El período del informe puede tener hasta {MAX_DIAS_INFORME} días.")

    personas = {str(r[0]): {"legajo": str(r[0]), "nombre": r[1] or "", "activo": r[2]} for r in conn.execute(
        "SELECT legajo, nombre, UPPER(TRIM(COALESCE(activo, ''))) = 'ACTIVO' FROM personal").fetchall()}
    permitidos = None
    if sitio:
        permitidos = {str(r[0]) for r in conn.execute(
            """SELECT ph.legajo FROM personal_habilitaciones ph JOIN proyectos_habilitacion p ON p.id = ph.proyecto_id
                WHERE p.clave = ?""", (sitio,)).fetchall()}
        personas = {k: v for k, v in personas.items() if k in permitidos}
    funciones = por_legajo(conn)
    roles_tarja = {}
    for legajo, d, fid in conn.execute("SELECT legajo, desde, funcion_id FROM tarja_roles ORDER BY desde").fetchall():
        roles_tarja.setdefault(str(legajo), []).append((d, fid))
    catalogo = {f["id"]: f for f in listar(conn)}
    centros = {r[0]: r[1] or f"CC {r[0]}" for r in conn.execute("SELECT id, nombre FROM centros_costos").fetchall()}

    def fila(fid, nombre, activo=1):
        return {"id": fid, "nombre": nombre, "activo": activo, "asignados": 0, "unico": 0,
                "en_obra_hoy": 0, "obras_hoy": {}, "dias": 0, "horas": 0.0, "operadores": set(),
                "por_legajo": {}}  # legajo → {"dias", "horas"} con este rol en el período

    filas = {fid: fila(fid, f["nombre"], f["activo"]) for fid, f in catalogo.items()}
    filas[SIN_ELEGIR] = fila(None, SIN_ELEGIR)
    filas[SIN_ROL] = fila(None, SIN_ROL)

    def clave(legajo, fecha):
        fs = funciones.get(legajo, [])
        fid = _rol_en(roles_tarja.get(legajo, []), fs, fecha)
        if fid is not None and fid in filas:
            return fid
        return SIN_ELEGIR if fs else SIN_ROL

    activos = [p for p in personas.values() if p["activo"]]
    con_rol = varios = 0
    for p in activos:
        fs = funciones.get(p["legajo"], [])
        if fs:
            con_rol += 1
        if len(fs) > 1:
            varios += 1
        for f in fs:
            if f["id"] in filas:
                filas[f["id"]]["asignados"] += 1
                if len(fs) == 1:
                    filas[f["id"]]["unico"] += 1
    filas[SIN_ROL]["asignados"] = len(activos) - con_rol

    # Días en obra del período (y de hoy, aunque quede fuera del período).
    dias_periodo = 0
    obra_hoy = []
    hoy_de = {}     # legajo → {"obra", "clave"} (activos en obra hoy; la Tarja tiene un registro por legajo y día)
    totales = {}    # legajo → {"horas", "claves"}: todo el período, con cualquier rol (ranking)
    for legajo, fecha, cc, horas in conn.execute(
            """SELECT legajo, fecha, centro_costo_id, COALESCE(horas_efectivas, 0) FROM tarja_registros
                WHERE centro_costo_id IS NOT NULL AND ((fecha BETWEEN ? AND ?) OR fecha = ?)""",
            (desde, hasta, hoy)).fetchall():
        legajo = str(legajo)
        if permitidos is not None and legajo not in permitidos:
            continue
        k = clave(legajo, fecha)
        if desde <= fecha <= hasta:
            r = filas[k]
            r["dias"] += 1
            r["horas"] += float(horas or 0)
            r["operadores"].add(legajo)
            dias_periodo += 1
            d = r["por_legajo"].setdefault(legajo, {"dias": 0, "horas": 0.0})
            d["dias"] += 1
            d["horas"] += float(horas or 0)
            t = totales.setdefault(legajo, {"horas": 0.0, "claves": set()})
            t["horas"] += float(horas or 0)
            t["claves"].add(k)
        if fecha == hoy and personas.get(legajo, {}).get("activo"):
            r = filas[k]
            r["en_obra_hoy"] += 1
            obra = centros.get(cc, f"CC {cc}")
            r["obras_hoy"][obra] = r["obras_hoy"].get(obra, 0) + 1
            p = personas[legajo]
            hoy_de[legajo] = {"obra": obra, "clave": k}
            obra_hoy.append({"legajo": legajo, "nombre": p["nombre"], "obra": obra,
                             "rol": filas[k]["nombre"], "sin_definir": k in (SIN_ELEGIR, SIN_ROL),
                             "funciones": texto(funciones.get(legajo, []))})

    def detalle_de(k):
        """Personas de la fila k. grupo: «ficha» = activo con el rol cargado (Sin rol: activo sin roles; Sin elegir:
        con varios roles) → son «Con el rol»; «sin_cargar» = trabajó (o está hoy) con el rol en la Tarja y no lo tiene
        en Personal; «inactivo» = tiene el rol, hoy está inactivo y trabajó con él en el período."""
        r = filas[k]
        miembros = set(r["por_legajo"]) | {lg for lg, h in hoy_de.items() if h["clave"] == k}
        if k == SIN_ROL:
            miembros |= {p["legajo"] for p in activos if not funciones.get(p["legajo"])}
        elif k != SIN_ELEGIR:
            miembros |= {p["legajo"] for p in activos if any(f["id"] == k for f in funciones.get(p["legajo"], []))}
        salida = []
        for legajo in miembros:
            p = personas.get(legajo) or {"nombre": "", "activo": 0}
            fs = funciones.get(legajo, [])
            if k == SIN_ROL:
                tiene = not fs
            elif k == SIN_ELEGIR:
                tiene = len(fs) > 1
            else:
                tiene = any(f["id"] == k for f in fs)
            d = r["por_legajo"].get(legajo, {"dias": 0, "horas": 0.0})
            h = hoy_de.get(legajo)
            salida.append({
                "legajo": legajo, "nombre": p["nombre"], "activo": bool(p["activo"]),
                "grupo": "sin_cargar" if not tiene else ("ficha" if p["activo"] else "inactivo"),
                "solo_este": k not in (SIN_ELEGIR, SIN_ROL) and tiene and len(fs) == 1,
                "dias": d["dias"], "horas": round(d["horas"], 1),
                "obra_hoy": h["obra"] if h else None,
                "hoy_con_este_rol": bool(h and h["clave"] == k),
                "rol_hoy": filas[h["clave"]]["nombre"] if h else None,
                "otros_roles": [f["nombre"] for f in fs if f["id"] != k],
            })
        orden = {"ficha": 0, "sin_cargar": 1, "inactivo": 2}
        salida.sort(key=lambda x: (orden[x["grupo"]], -x["horas"], x["nombre"].lower(), x["legajo"]))
        return salida

    salida_roles = []
    for k, r in filas.items():
        if k in (SIN_ELEGIR, SIN_ROL) and not (r["asignados"] if k == SIN_ROL else 0) and not r["dias"] and not r["en_obra_hoy"]:
            continue
        if k not in (SIN_ELEGIR, SIN_ROL) and not r["activo"] and not (r["asignados"] or r["dias"] or r["en_obra_hoy"]):
            continue  # función desactivada y sin uso
        salida_roles.append({
            "id": r["id"], "nombre": r["nombre"], "activo": r["activo"], "especial": k in (SIN_ELEGIR, SIN_ROL),
            "asignados": r["asignados"], "unico": r["unico"], "en_obra_hoy": r["en_obra_hoy"],
            "obras_hoy": [{"obra": o, "cantidad": n} for o, n in sorted(r["obras_hoy"].items(), key=lambda x: (-x[1], x[0]))],
            "dias": r["dias"], "horas": round(r["horas"], 1), "operadores": len(r["operadores"]),
            "pct_dias": round(100.0 * r["dias"] / dias_periodo, 1) if dias_periodo else 0.0,
            "detalle": detalle_de(k),
        })
    salida_roles.sort(key=lambda x: (x["especial"], -x["dias"], -x["asignados"], x["nombre"].lower()))

    # Ranking de operadores polivalentes: personal activo; solo cuentan roles de equipo (fuera ROLES_NO_EQUIPO).
    nombres = {fid: f["nombre"] for fid, f in catalogo.items()}
    ranking = []
    for p in activos:
        fs = funciones.get(p["legajo"], [])
        t = totales.get(p["legajo"], {"horas": 0.0, "claves": set()})
        operados = {k for k in t["claves"] if k not in (SIN_ELEGIR, SIN_ROL)}
        habilitados = [f for f in fs if es_rol_de_equipo(f["nombre"])]
        operados_equipo = [k for k in operados if es_rol_de_equipo(nombres.get(k, ""))]
        if not habilitados and not operados_equipo:
            continue
        en_ficha = {f["id"] for f in fs}
        chips = [{"nombre": f["nombre"], "equipo": es_rol_de_equipo(f["nombre"]), "en_ficha": True,
                  "operado": f["id"] in operados} for f in fs]
        chips += [{"nombre": nombres[k], "equipo": es_rol_de_equipo(nombres[k]), "en_ficha": False, "operado": True}
                  for k in sorted(operados - en_ficha, key=lambda x: nombres[x].lower())]
        ranking.append({"legajo": p["legajo"], "nombre": p["nombre"], "roles_habilitados": len(habilitados),
                        "equipos_operados": len(operados_equipo), "horas": round(t["horas"], 1), "roles": chips})
    ranking.sort(key=lambda x: (-x["roles_habilitados"], -x["horas"], x["nombre"].lower(), x["legajo"]))

    dias_sin_rol = {}
    for legajo, n in conn.execute(
            """SELECT legajo, COUNT(*) FROM tarja_registros WHERE centro_costo_id IS NOT NULL AND fecha BETWEEN ? AND ?
                GROUP BY legajo""", (desde, hasta)).fetchall():
        dias_sin_rol[str(legajo)] = n
    sin_rol = sorted(({"legajo": p["legajo"], "nombre": p["nombre"], "dias": dias_sin_rol.get(p["legajo"], 0)}
                      for p in activos if not funciones.get(p["legajo"])),
                     key=lambda x: (-x["dias"], x["nombre"].lower()))
    obra_hoy.sort(key=lambda x: (not x["sin_definir"], x["obra"].lower(), x["rol"].lower(), x["nombre"].lower()))
    sin_definir = sum(1 for x in obra_hoy if x["sin_definir"])
    return {
        "desde": desde, "hasta": hasta, "hoy": hoy, "sitio": sitio or None,
        "resumen": {
            "activos": len(activos), "con_rol": con_rol, "sin_rol": len(activos) - con_rol, "varios_roles": varios,
            "en_obra_hoy": len(obra_hoy), "en_obra_hoy_sin_definir": sin_definir,
            "dias_periodo": dias_periodo,
            "dias_sin_definir": sum(r["dias"] for r in salida_roles if r["especial"]),
        },
        "roles": salida_roles,
        "sin_rol": sin_rol,
        "en_obra_hoy": obra_hoy,
        "ranking": ranking,
        "roles_no_equipo": list(ROLES_NO_EQUIPO),
    }


def verificar_detalle(resultado):
    """Comprueba que el detalle de cada fila coincide con los números de la fila. Devuelve las diferencias ([] = ok).
    «ficha» = Con el rol (salvo Sin elegir, que no lo muestra) · «ficha» con solo_este = Solo este · con días > 0 = Operadores ·
    suma de días = Días en obra · suma de horas ≈ Horas (redondeo) · hoy_con_este_rol = En obra hoy."""
    errores = []
    for r in resultado["roles"]:
        det = r["detalle"]
        chequeos = [
            ("operadores", r["operadores"], sum(1 for x in det if x["dias"] > 0)),
            ("dias", r["dias"], sum(x["dias"] for x in det)),
            ("en_obra_hoy", r["en_obra_hoy"], sum(1 for x in det if x["hoy_con_este_rol"])),
        ]
        if r["nombre"] != SIN_ELEGIR or not r["especial"]:
            chequeos.append(("asignados", r["asignados"], sum(1 for x in det if x["grupo"] == "ficha")))
        if not r["especial"]:
            chequeos.append(("unico", r["unico"], sum(1 for x in det if x["solo_este"] and x["grupo"] == "ficha")))
        for campo, esperado, obtenido in chequeos:
            if esperado != obtenido:
                errores.append(f"{r['nombre']}: {campo} = {esperado}, detalle = {obtenido}")
        horas = sum(x["horas"] for x in det)
        if abs(horas - r["horas"]) > 0.05 * len(det) + 0.051:
            errores.append(f"{r['nombre']}: horas = {r['horas']}, detalle = {round(horas, 1)}")
        if len({x["legajo"] for x in det}) != len(det):
            errores.append(f"{r['nombre']}: legajos repetidos en el detalle")
    return errores
