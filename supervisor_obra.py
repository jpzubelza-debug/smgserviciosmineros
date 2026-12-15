"""Operaciones › vista del Supervisor de obra (tipo de usuario SUPERVISOR_OBRA).

Sigue el avance de SUS obras (centros de costos asignados en Administración, tabla usuario_centros_costos) sin ver dinero:
- Todas las consultas de partes llevan el filtro de centros de costos en el SQL (am._partes_periodo con ccs).
- Las respuestas se arman campo por campo: precio, moneda, importes y descuentos nunca se copian.
- En Operaciones solo entra a las rutas de RUTAS. Además usa los módulos de MODULOS_EXTRA que tenga tildados en Administración,
  con sus paneles y acciones, como cualquier usuario. Todo lo demás devuelve 403 (lo aplica el middleware de main.py).

Corrige partes sin controlar de sus obras (revisión): el cambio se aplica y queda registrado para que Administración lo valide.

Estado del dato: con un parte sin controlar en lo que se está mirando es PRELIMINAR; si no, VERIFICADO.
Los indicadores usan todos los partes; la cantidad a certificar del acta, solo los controlados (igual que Administración).
Un dato que falta (capacidad, ancho, horas) da None, que la pantalla muestra como «—»: nunca cero.
"""
import json
import re
from datetime import date, timedelta

import actas_medicion as am
import mantenimiento as mt
import mantenimiento_checklist as mck

TIPO = "SUPERVISOR_OBRA"
PANELES = ["dashboard", "estado_equipos", "carga_partes_diarios", "actas_medicion", "combustible", "rendimiento", "indicadores"]
API = "/api/obra"
MAX_DIAS = 1100

# Lo que siempre puede pedir este perfil (solo lectura). Lo público (login, imágenes, /ui) se resuelve antes.
RUTAS = re.compile(r"^(/|/operaciones/?|/operaciones/supervisor-obra\.js|/session/actividad|/api/obra/.*)$")

# Módulos que se le pueden sumar y las rutas de cada uno. Facturación, Administración y Base de datos no están a propósito:
# muestran los importes de las obras o permiten cambiar los propios permisos.
MODULOS_EXTRA = {
    "logistica": re.compile(r"^/(dashboard(\.html)?|form|viajes|analisis(_vehiculos|_personal)?|recursos(_form|/.*)?|estado/.*|ordenes(_view|/.*)?|print_viaje"
                            r"|print_orden_salida|personal(_form|/.*)?|vehiculos(_form|/.*)?|choferes|gestion_operativa(/.*)?|api/vehiculos/.*|Doc_Log_Viajes/.*)/?$"),
    "compras": re.compile(r"^/compras(/.*)?$"),
    "almacen": re.compile(r"^/(almacen(/.*)?|Doc_Almacen/.*|Doc_Almacen_Adjuntos/.*)$"),
    "mantenimiento": re.compile(r"^/(mantenimiento(/.*)?|api/mantenimiento/.*)$"),
}


def permisos(modulos, paneles, acciones):
    """Operaciones fijo (su vista) más los módulos extra tildados, con sus paneles y acciones."""
    extra = [m for m in MODULOS_EXTRA if m in modulos]
    return {"modulos": ["operaciones", *extra],
            "paneles": {"operaciones": PANELES, **{m: paneles[m] for m in extra if m in paneles}},
            "acciones": {m: acciones[m] for m in extra if m in acciones}}


def permitida(perfil, metodo, ruta):
    lectura = metodo in ("GET", "HEAD")
    if lectura and RUTAS.match(ruta):
        return True
    if metodo == "PUT" and RUTA_REVISION.match(ruta):
        return True  # revisión de un parte sin controlar de sus obras (el alcance lo controla el endpoint)
    if ruta.startswith("/gestion_operativa") and "gestion_operativa" not in (perfil["paneles"].get("logistica") or []):
        return False  # muestra costos: exige el panel también en sus datos
    if lectura and ruta == "/personal" and "almacen" in perfil["modulos"]:
        return True  # Almacén elige personas de esta lista
    return any(MODULOS_EXTRA[m].match(ruta) for m in perfil["modulos"] if m in MODULOS_EXTRA)

# Cómo se mide el rendimiento de cada tipo de equipo (mt_tipos_equipo.familia_indicador).
FAMILIAS = {
    "TRANSPORTE": "Capacidad × viajes (m³ y t)",
    "LITROS": "Capacidad × ciclos (litros)",
    "PRODUCCION": "Horas × producción (balde o cucharón)",
    "SUPERFICIE": "Horas × superficie (ancho de trabajo)",
    "KILOMETRAJE": "Kilometraje",
    "GENERAL": "Solo indicadores comunes",
}
_FAMILIA_TIPO = {
    "Tolva": "TRANSPORTE", "Camión fuera de ruta": "TRANSPORTE", "Camión mixer": "TRANSPORTE", "Camión con plato": "TRANSPORTE",
    "Carretón": "TRANSPORTE", "Regador": "LITROS", "Cisterna": "LITROS", "Excavadora": "PRODUCCION", "Cargadora": "PRODUCCION",
    "Retropala": "PRODUCCION", "Motoniveladora": "SUPERFICIE", "Rodillo": "SUPERFICIE", "Topadora": "SUPERFICIE",
    "Camioneta": "KILOMETRAJE", "Minibús": "KILOMETRAJE", "Auto / utilitario": "KILOMETRAJE",
}
CAPACIDADES = {
    "capacidad_m3": "Capacidad (m³)", "capacidad_litros": "Capacidad del tanque (L)", "capacidad_tn": "Carga útil (t)",
    "factor_llenado": "Factor de llenado", "capacidad_balde_m3": "Capacidad del balde (m³)",
    "capacidad_cucharon_m3": "Capacidad del cucharón (m³)", "ancho_trabajo_m": "Ancho de trabajo (m)",
}


# ============================================================================
# Estructura de base (solo agrega)
# ============================================================================
def migrar(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS usuario_centros_costos (
                        usuario_id INTEGER NOT NULL REFERENCES usuarios (id) ON DELETE CASCADE,
                        centro_costo_id INTEGER NOT NULL REFERENCES centros_costos (id) ON DELETE CASCADE,
                        PRIMARY KEY (usuario_id, centro_costo_id))""")

    def columnas(tabla):
        return {f[1] for f in conn.execute(f"PRAGMA table_info({tabla})")}
    actuales = columnas("vehiculos")
    for c in CAPACIDADES:
        if c not in actuales:
            conn.execute(f"ALTER TABLE vehiculos ADD COLUMN {c} REAL" + (" DEFAULT 1" if c == "factor_llenado" else ""))
    if "ciclos_hora_excavadora" not in columnas("centros_costos"):
        conn.execute("ALTER TABLE centros_costos ADD COLUMN ciclos_hora_excavadora REAL")
    if "familia_indicador" not in columnas("mt_tipos_equipo"):
        conn.execute("ALTER TABLE mt_tipos_equipo ADD COLUMN familia_indicador TEXT NOT NULL DEFAULT 'GENERAL'")
        por_nombre = {mck._norm(k): v for k, v in _FAMILIA_TIPO.items()}
        for t in conn.execute("SELECT id, nombre FROM mt_tipos_equipo").fetchall():
            conn.execute("UPDATE mt_tipos_equipo SET familia_indicador = ? WHERE id = ?", (por_nombre.get(mck._norm(t[1]), "GENERAL"), t[0]))
    # Revisión de partes por el supervisor: qué cambió (antes → después) y el parte completo de antes, para deshacer.
    conn.execute("""CREATE TABLE IF NOT EXISTS partes_revisiones (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        parte_id INTEGER NOT NULL,
                        usuario TEXT NOT NULL,
                        fecha TEXT NOT NULL,
                        cambios_json TEXT NOT NULL DEFAULT '[]',
                        antes_json TEXT NOT NULL DEFAULT '{}',
                        deshecha_en TEXT,
                        deshecha_por TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_partes_revisiones_parte ON partes_revisiones (parte_id, id)")


# ============================================================================
# Alcance y maestro
# ============================================================================
def centros_de(conn, usuario_id, solo_activos=True):
    """Obras asignadas. Las inactivas no se ven; la asignación se conserva por si se reactivan."""
    activo = " AND COALESCE(c.activo, 1) = 1" if solo_activos else ""
    return [f[0] for f in conn.execute(f"""SELECT u.centro_costo_id FROM usuario_centros_costos u JOIN centros_costos c ON c.id = u.centro_costo_id
                                          WHERE u.usuario_id = ?{activo} ORDER BY 1""", (usuario_id,))]


def centros_activos(conn):
    return [f[0] for f in conn.execute("SELECT id FROM centros_costos WHERE COALESCE(activo, 1) = 1 ORDER BY id")]


def asignar_centros(conn, usuario_id, centros):
    """Reemplaza las obras del usuario; ignora códigos que no existen."""
    validos = {f[0] for f in conn.execute("SELECT id FROM centros_costos")}
    pedidos = {int(c) for c in centros or [] if str(c).strip().isdigit()}
    conn.execute("DELETE FROM usuario_centros_costos WHERE usuario_id = ?", (usuario_id,))
    conn.executemany("INSERT INTO usuario_centros_costos (usuario_id, centro_costo_id) VALUES (?, ?)",
                     [(usuario_id, c) for c in sorted(pedidos & validos)])


def numero_positivo(valor, etiqueta):
    """Vacío → None. Texto, cero o negativo → error."""
    if valor is None or str(valor).strip() == "":
        return None
    v = am.num(valor)
    if v is None or v <= 0:
        am._err("DATOS", f"{etiqueta}: ingrese un número mayor que cero o deje el campo vacío")
    return v


def guardar_capacidades(conn, codigo, datos):
    """Guarda las capacidades que vengan en datos (las demás quedan como están)."""
    valores = {c: numero_positivo(datos[c], nombre) for c, nombre in CAPACIDADES.items() if c in datos}
    if "factor_llenado" in valores and valores["factor_llenado"] is None:
        valores["factor_llenado"] = 1.0
    if valores:
        conn.execute(f"UPDATE vehiculos SET {', '.join(f'{c} = ?' for c in valores)} WHERE codigo = ?", [*valores.values(), codigo])


def _alcance(ccs, cc):
    """Centros a consultar: los asignados o, si se eligió una obra, esa (que tiene que ser suya)."""
    if not cc:
        return list(ccs)
    if int(cc) not in ccs:
        am._err("PERMISO", "la obra no está entre las asignadas a su usuario")
    return [int(cc)]


def _rango(desde, hasta):
    d0, d1 = am._iso(desde, "desde"), am._iso(hasta, "hasta")
    if d0 > d1:
        am._err("DATOS", "el período termina antes de empezar")
    if (date.fromisoformat(d1) - date.fromisoformat(d0)).days >= MAX_DIAS:
        am._err("DATOS", "el período es demasiado largo (máximo 3 años)")
    return d0, d1


def _dias(desde, hasta):
    """Días del período ya transcurridos (los futuros no cuentan como horas calendario)."""
    d0 = date.fromisoformat(desde)
    return (min(date.fromisoformat(hasta), max(date.today(), d0)) - d0).days + 1


def _equipos(conn, cis):
    """Ficha de cada CI: descripción, tipo estándar (o el propuesto por el texto), familia y capacidades."""
    vacio = {"descripcion": "", "tipo": "Sin tipo", "familia": "GENERAL", **{c: None for c in CAPACIDADES}, "factor_llenado": 1.0}
    tipos, salida = mck._tipos(conn), {ci: dict(vacio) for ci in cis}
    for v in am._filas(conn, "SELECT * FROM vehiculos"):
        ci = am._texto(v["codigo"]).upper()
        if ci not in salida:
            continue
        t = mck.tipo_por_nombre(conn, v["tipo"], tipos) or mck.proponer_tipo(conn, v["tipo"], tipos)
        salida[ci] = {"descripcion": " ".join(x for x in (am._texto(v["marca"]), am._texto(v["modelo"])) if x),
                      "tipo": t["nombre"] if t else (am._texto(v["tipo"]) or "Sin tipo"),
                      "familia": t["familia_indicador"] if t else "GENERAL",
                      **{c: v[c] or None for c in CAPACIDADES}}
        salida[ci]["factor_llenado"] = salida[ci]["factor_llenado"] or 1.0
    return salida


def _estado(partes, pendientes):
    return {"estado": "SIN_PARTES" if not partes else "PRELIMINAR" if pendientes else "VERIFICADO", "pendientes": pendientes, "partes": partes}


def estado_dato(partes):
    return _estado(len(partes), sum(1 for p in partes if not am.controlado(p)))


# ============================================================================
# Sumas
# ============================================================================
_SUMAS = {"hs": "total_hs", "km": "km_total", "gasoil": "gasoil", "aceite": "aceite", "viajes": "viajes",
          "hs_disposicion": "hs_disposicion", "hs_reparaciones": "hs_reparaciones"}


def _n(p, campo):
    return max(am.num(p.get(campo)) or 0.0, 0.0)


def _div(a, b, dec=2):
    """a ÷ b; None si falta el dato o el divisor es cero."""
    return am._r(a / b, dec) if a and b else None


def _sumar(partes):
    s = {k: am._r(sum(_n(p, c) for p in partes), 2) for k, c in _SUMAS.items()}
    s.update(partes=len(partes), pendientes=sum(1 for p in partes if not am.controlado(p)), dias=len({p["_fecha"] for p in partes}))
    s["l_h"] = _div(s["gasoil"], s["hs"])
    return s


def _agrupar(partes, clave):
    g = {}
    for p in partes:
        g.setdefault(clave(p), []).append(p)
    return g


def _serie(partes, valores):
    """[{fecha, ...}] de los días con partes; la pantalla completa los días sin actividad."""
    return [{"fecha": f, **{k: am._r(sum(fn(p) for p in ps), 2) for k, fn in valores.items()}}
            for f, ps in sorted(_agrupar(partes, lambda p: p["_fecha"]).items())]


def _viajes(partes):
    """Viajes por día: se promedia sobre los días que tuvieron viajes."""
    por_dia = [x["viajes"] for x in _serie(partes, {"viajes": lambda p: _n(p, "viajes")}) if x["viajes"]]
    return {"dias_viajes": len(por_dia), "viajes_dia": _div(sum(por_dia), len(por_dia), 1), "viajes_max": max(por_dia, default=0)}


def _leer(conn, ccs, desde, hasta, cc):
    desde, hasta = _rango(desde, hasta)
    partes = am._partes_periodo(conn, desde, hasta, ccs=_alcance(ccs, cc))
    return partes, {"desde": desde, "hasta": hasta, "dias": _dias(desde, hasta), **estado_dato(partes)}


# ============================================================================
# Panel, partes y combustible
# ============================================================================
def contexto(conn, ccs):
    centros = am._centros(conn)
    return {"obras": [{"id": c, "nombre": centros.get(c, "")} for c in ccs]}


def _parte(p):
    """Un parte para la pantalla: solo campos operativos."""
    numeros = {"hs_inicio": "hs_inicio", "hs_final": "hs_final", "hs": "total_hs", "km_inicio": "km_inicio", "km_final": "km_final",
               "km": "km_total", "viajes": "viajes", "gasoil": "gasoil", "aceite": "aceite", "hs_disposicion": "hs_disposicion",
               "hs_mantenimiento": "hs_mantenimiento", "hs_reparaciones": "hs_reparaciones"}
    textos = {"nro_parte": "nro_parte", "turno": "turno", "legajo": "legajo_empleado", "operador": "maquinista",
              "trabajos": "descripcion_trabajos", "novedades": "novedades"}
    return {"id": p["id"], "fecha": p["_fecha"], "ci": p["_ci"], "cc": p["_cc"], "controlado": am.controlado(p),
            **{k: am._texto(p.get(c)) for k, c in textos.items()}, **{k: am.num(p.get(c)) for k, c in numeros.items()}}


def panel(conn, ccs, desde, hasta, cc=None):
    partes, dato = _leer(conn, ccs, desde, hasta, cc)
    centros, por_cc = am._centros(conn), _agrupar(partes, lambda p: p["_cc"])
    obras = []
    for c in _alcance(ccs, cc):
        ps = por_cc.get(c, [])
        obras.append({"cc": c, "nombre": centros.get(c, ""), "equipos": len({p["_ci"] for p in ps}), **_sumar(ps)})
    return {"dato": dato, "total": {**_sumar(partes), "equipos": len({p["_ci"] for p in partes})}, "obras": obras,
            "sin_controlar": [_parte(p) for p in partes if not am.controlado(p)][:50],
            "serie": _serie(partes, {"hs": lambda p: _n(p, "total_hs"), "partes": lambda p: 1})}


def partes_lista(conn, ccs, desde, hasta, cc=None, ci="", estado="", q="", pagina=1, por_pagina=50):
    partes, dato = _leer(conn, ccs, desde, hasta, cc)
    equipos = sorted({p["_ci"] for p in partes})
    if ci:
        partes = [p for p in partes if p["_ci"] == ci.strip().upper()]
        dato.update(estado_dato(partes))
    revision = revisados(conn, [p["id"] for p in partes if not am.controlado(p)])
    if estado in ("pendientes", "controlados"):
        partes = [p for p in partes if am.controlado(p) == (estado == "controlados")]
    elif estado in ("revisados", "sin_revisar"):  # entre los sin controlar
        partes = [p for p in partes if not am.controlado(p) and (p["id"] in revision) == (estado == "revisados")]
    if q.strip():
        campos = ("nro_parte", "ci", "maquinista", "legajo_empleado", "descripcion_trabajos", "novedades")
        partes = [p for p in partes if mck._norm(q) in mck._norm(" ".join(am._texto(p.get(c)) for c in campos))]
    partes = partes[::-1]  # lo último primero
    fotos = {f[0] for f in conn.execute("SELECT parte_id FROM partes_fotos WHERE archivo IS NOT NULL")}
    return {"dato": dato, "equipos": equipos, "total": _sumar(partes), "pagina": pagina, "paginas": max(1, -(-len(partes) // por_pagina)),
            "partes": [{**_parte(p), "foto": p["id"] in fotos, "revision": revision.get(p["id"])} for p in partes[(pagina - 1) * por_pagina:pagina * por_pagina]]}


def parte_para_foto(conn, ccs, parte_id):
    condicion, valores = am.filtro_ccs(conn, ccs)
    f = am._fila(conn, f"SELECT id, nro_parte, ci, fecha_parte FROM horas_maquinas WHERE id = ? AND {condicion}", [parte_id, *valores])
    return f or am._err("NO_EXISTE", "parte diario no encontrado")


# ============================================================================
# Revisión de partes: el supervisor corrige un parte que todavía no se controló. El cambio se aplica al parte y queda
# registrado (antes → después) en partes_revisiones; Administración lo valida al controlarlo o deshace la última revisión.
# La validación de cada campo es la del escritorio (main._actualizar_parte_diario).
# ============================================================================
RUTA_REVISION = re.compile(r"^/api/obra/partes/\d+$")
CAMPOS_PARTE = [
    ("fecha_parte", "Fecha"), ("nro_parte", "N.º de parte"), ("ci", "CI"), ("obra", "Centro de costos"), ("cliente", "Cliente"),
    ("orden_compra", "Orden de compra"), ("turno", "Turno"), ("legajo_empleado", "Legajo"), ("maquinista", "Operador"),
    ("acoplado", "Acoplado"), ("descripcion_trabajos", "Trabajos"), ("hs_inicio", "Horómetro inicial"), ("hs_final", "Horómetro final"),
    ("total_hs", "Hs efectivas"), ("km_inicio", "Km inicial"), ("km_final", "Km final"), ("km_total", "Km recorridos"),
    ("hs_desplazamiento", "Hs desplazamiento"), ("hs_mantenimiento", "Hs mantenimiento"), ("hs_reparaciones", "Hs reparaciones"),
    ("hs_disposicion", "Hs a disposición"), ("no_programadas", "No programadas"), ("viajes", "Viajes"), ("gasoil", "Gasoil (L)"),
    ("aceite", "Aceite (L)"), ("novedades", "Novedades"), ("firma_parte", "Firma del parte"), ("control_supervisor", "Supervisor SMG"),
]
_NUMERICOS = {"hs_inicio", "hs_final", "total_hs", "km_inicio", "km_final", "km_total", "hs_desplazamiento", "hs_mantenimiento",
              "hs_reparaciones", "hs_disposicion", "viajes", "gasoil", "aceite"}
# Al deshacer se restauran, además de los campos cambiados, los que el servidor calcula a partir de ellos.
_DERIVADOS = ("proyecto", "total_hs", "km_total", "total_hs_control", "centro_costo_id")


def _mostrar(campo, valor):
    if campo in _NUMERICOS:
        return am.num(valor)
    if campo == "no_programadas" and am.num(valor) == 0:
        return ""  # la columna nace con 0 por defecto: es «sin dato»
    return am._texto(valor)


def _obra(p, centros):
    """La obra del parte como «209 - Nombre» (la que lo ubica en un centro de costos, sea Obra o Proyecto); si no tiene, el texto cargado."""
    cc = am._cc_de_parte(p, centros)
    return am._cc_txt(centros, cc) if cc is not None else am._texto(p.get("obra"))


def _diferencias(antes, despues, centros):
    """Campos que cambiaron. Vacío y cero valen lo mismo en los números (el parte guarda 0 por defecto).
    La obra se compara por centro de costos: pasar de «Mantenimiento…» con Proyecto «209 - …» a «209 - …» no es un cambio."""
    cambios = []
    for campo, etiqueta in CAMPOS_PARTE:
        if campo == "obra":
            a, d = _obra(antes, centros), _obra(despues, centros)
        else:
            a, d = _mostrar(campo, antes.get(campo)), _mostrar(campo, despues.get(campo))
        distinto = (a or 0) != (d or 0) if campo in _NUMERICOS else a != d
        if distinto:
            cambios.append({"campo": campo, "etiqueta": etiqueta, "antes": a, "despues": d})
    return cambios


def _parte_de(conn, ccs, parte_id):
    condicion, valores = am.filtro_ccs(conn, ccs)
    return am._fila(conn, f"SELECT * FROM {am.TABLA_PARTES} WHERE id = ? AND {condicion}", [parte_id, *valores]) \
        or am._err("NO_EXISTE", "parte diario no encontrado")


def revisiones(conn, parte_id):
    filas = am._filas(conn, "SELECT * FROM partes_revisiones WHERE parte_id = ? ORDER BY id DESC", (parte_id,))
    return [{"id": f["id"], "usuario": f["usuario"], "fecha": f["fecha"], "cambios": json.loads(f["cambios_json"] or "[]"),
             "deshecha_en": f["deshecha_en"], "deshecha_por": f["deshecha_por"]} for f in filas]


def revisados(conn, ids):
    """Última revisión vigente de cada parte: {id: {usuario, fecha, cambios}}."""
    ids, salida = sorted(set(ids)), {}
    for i in range(0, len(ids), 400):
        lote = ids[i:i + 400]
        for f in conn.execute(f"""SELECT parte_id, usuario, fecha, cambios_json FROM partes_revisiones
                                  WHERE deshecha_en IS NULL AND parte_id IN ({','.join('?' for _ in lote)}) ORDER BY id""", lote):
            salida[f[0]] = {"usuario": f[1], "fecha": f[2], "cambios": len(json.loads(f[3] or "[]"))}
    return salida


def parte_detalle(conn, ccs, parte_id):
    """El parte completo para revisarlo, con su foto (si sigue en el servidor) y las revisiones anteriores."""
    p, centros = _parte_de(conn, ccs, parte_id), am._centros(conn)
    foto = conn.execute("SELECT 1 FROM partes_fotos WHERE parte_id = ? AND archivo IS NOT NULL", (parte_id,)).fetchone() is not None
    return {"parte": {"id": p["id"], **{c: _mostrar(c, p.get(c)) for c, _ in CAMPOS_PARTE}, "obra": _obra(p, centros), "cc": am._cc_de_parte(p, centros),
                      "control": am._texto(p.get("control")), "controlado": am.controlado(p)},
            "foto": foto, "revisiones": revisiones(conn, parte_id)}


def parte_para_revisar(conn, ccs, parte_id):
    p = _parte_de(conn, ccs, parte_id)
    if am.controlado(p):
        am._err("INMUTABLE", f"El parte N.º {am._texto(p['nro_parte']) or parte_id} ya fue controlado por {am._texto(p['control'])}: no se puede modificar.")
    return p


def datos_revision(conn, actual, payload):
    """El parte actual con los campos que mandó el supervisor. Control, certificado y sub-alquiler no se tocan.
    La obra va como «209 - Nombre»: Obra y Proyecto quedan iguales, como al editar en el escritorio."""
    datos = {**actual, "obra": _obra(actual, am._centros(conn))}
    for campo, _ in CAMPOS_PARTE:
        if campo in payload:
            datos[campo] = payload[campo]
    datos["proyecto"] = datos["obra"]
    return datos


def registrar_revision(conn, parte_id, usuario, fecha, antes, despues):
    """Guarda la revisión aunque no haya cambios: «revisado sin cambios» también le sirve a quien controla."""
    cambios = _diferencias(antes, despues, am._centros(conn))
    conn.execute("INSERT INTO partes_revisiones (parte_id, usuario, fecha, cambios_json, antes_json) VALUES (?, ?, ?, ?, ?)",
                 (parte_id, usuario, fecha, am._dump(cambios), am._dump(antes)))
    return cambios


def deshacer_revision(conn, parte_id, revision_id, usuario, fecha):
    """Vuelve el parte a como estaba antes de su última revisión vigente. Solo con el parte sin controlar.
    Restaura los valores guardados tal cual (sin volver a validarlos: son los que el parte ya tenía)."""
    p = am._fila(conn, f"SELECT * FROM {am.TABLA_PARTES} WHERE id = ?", (parte_id,)) or am._err("NO_EXISTE", "parte diario no encontrado")
    if am.controlado(p):
        am._err("INMUTABLE", "El parte ya fue controlado: para cambiarlo, editalo desde Partes diarios.")
    ultima = am._fila(conn, "SELECT * FROM partes_revisiones WHERE parte_id = ? AND deshecha_en IS NULL ORDER BY id DESC LIMIT 1", (parte_id,))
    if not ultima or ultima["id"] != revision_id:
        am._err("INMUTABLE", "Solo se puede deshacer la última revisión vigente del parte.")
    cambios, antes = json.loads(ultima["cambios_json"] or "[]"), json.loads(ultima["antes_json"] or "{}")
    columnas = [c for c in [*(x["campo"] for x in cambios), *_DERIVADOS] if c in antes and c in p]
    if columnas:
        conn.execute(f"UPDATE {am.TABLA_PARTES} SET {', '.join(f'{c} = ?' for c in columnas)} WHERE id = ?",
                     [*(antes[c] for c in columnas), parte_id])
    conn.execute("UPDATE partes_revisiones SET deshecha_en = ?, deshecha_por = ? WHERE id = ?", (fecha, usuario, revision_id))
    return {"ok": True, "restaurados": len(cambios),
            "mensaje": "Revisión deshecha: el parte volvió a como estaba antes." if cambios else "Se quitó la marca de revisado."}


def combustible(conn, ccs, desde, hasta, cc=None):
    """Litros y rendimiento por equipo y obra; el desvío compara cada equipo con el promedio de su obra."""
    partes, dato = _leer(conn, ccs, desde, hasta, cc)
    fichas = _equipos(conn, {p["_ci"] for p in partes})
    promedio = {c: _sumar(ps)["l_h"] for c, ps in _agrupar(partes, lambda p: p["_cc"]).items()}
    filas = []
    for (ci, c), ps in sorted(_agrupar(partes, lambda p: (p["_ci"], p["_cc"])).items()):
        s = _sumar(ps)
        filas.append({"ci": ci, "cc": c, "tipo": fichas[ci]["tipo"], "descripcion": fichas[ci]["descripcion"], **s,
                      "l_100km": _div(s["gasoil"] * 100, s["km"], 1), "promedio_obra": promedio[c],
                      "desvio": am._r((s["l_h"] / promedio[c] - 1) * 100, 1) if s["l_h"] and promedio[c] else None,
                      "detalle": [_parte(p) for p in ps]})
    return {"dato": dato, "equipos": filas, "promedios": [{"cc": c, "l_h": v} for c, v in sorted(promedio.items())],
            "total": {**_sumar(partes), "equipos": len(fichas), **{f"con_{k}": sorted({f["ci"] for f in filas if f[k]}) for k in ("gasoil", "aceite", "km")}}}


# ============================================================================
# Rendimiento de transporte
# ============================================================================
def _transporte(s, e):
    """Volumen, tonelaje y rendimientos de un equipo. Sin capacidad cargada quedan en None."""
    m3 = am._r(s["viajes"] * e["capacidad_m3"] * e["factor_llenado"], 2) if e["capacidad_m3"] else None
    return {"volumen": m3, "tonelaje": am._r(s["viajes"] * e["capacidad_tn"], 2) if e["capacidad_tn"] else None,
            "m3_h": _div(m3, s["hs"]), "l_m3": _div(s["gasoil"], m3)}


def _total_transporte(filas):
    """Suma lo que se puede calcular; los cocientes usan solo las horas y el gasoil de los equipos con capacidad cargada."""
    con_m3, con_tn = [f for f in filas if f["volumen"] is not None], [f for f in filas if f["tonelaje"] is not None]
    m3 = am._r(sum(f["volumen"] for f in con_m3), 2) if con_m3 else None
    return {"volumen": m3, "tonelaje": am._r(sum(f["tonelaje"] for f in con_tn), 2) if con_tn else None,
            "m3_h": _div(m3, sum(f["hs"] for f in con_m3)), "l_m3": _div(sum(f["gasoil"] for f in con_m3), m3),
            "sin_volumen": sorted(f["ci"] for f in filas if f["volumen"] is None),
            "sin_tonelaje": sorted(f["ci"] for f in filas if f["tonelaje"] is None)}


def rendimiento(conn, ccs, desde, hasta, cc=None):
    partes, dato = _leer(conn, ccs, desde, hasta, cc)
    fichas = _equipos(conn, {p["_ci"] for p in partes})
    partes = [p for p in partes if fichas[p["_ci"]]["familia"] == "TRANSPORTE"]
    filas = []
    for ci, ps in _agrupar(partes, lambda p: p["_ci"]).items():
        e, s = fichas[ci], _sumar(ps)
        m3 = e["capacidad_m3"] * e["factor_llenado"] if e["capacidad_m3"] else None
        filas.append({"ci": ci, "ccs": sorted({p["_cc"] for p in ps}),
                      **{k: e[k] for k in ("tipo", "descripcion", "capacidad_m3", "capacidad_tn", "factor_llenado")},
                      **s, **_transporte(s, e), **_viajes(ps),
                      "serie": [{**x, "m3": am._r(x["viajes"] * m3, 2) if m3 else None} for x in _serie(ps, {"viajes": lambda p: _n(p, "viajes")})]})
    filas.sort(key=lambda f: (-(f["volumen"] or 0), -f["viajes"], f["ci"]))
    return {"dato": dato, "equipos": filas, "total": {**_sumar(partes), **_total_transporte(filas), **_viajes(partes), "equipos": len(filas)}}


# ============================================================================
# Indicadores por tipo de equipo
# ============================================================================
_CALC_UTIL = "Utilización = hs efectivas ÷ (efectivas + a disposición)"
_CALC_DISP = "Disponibilidad = 1 − hs de reparación ÷ hs calendario (24 h por día y equipo)"
_CALC_CONS = "Consumo = gasoil ÷ hs efectivas"


def _plural(n, palabra):
    return f"{n} {palabra}{'' if n == 1 else 's'}"


def _kpi(titulo, valor, unidad="", nota="", dec=0):
    return {"titulo": titulo, "valor": valor, "unidad": unidad, "nota": nota, "dec": dec}


def _g(v):
    return f"{v:g}".replace(".", ",")


def _tarjetas(tipo, familia, partes, fichas, dias_rango, ciclos):
    """(6 indicadores, cómo se calculan, datos que faltan) de un tipo o de un solo equipo, según su familia."""
    grupos = _agrupar(partes, lambda p: p["_ci"])
    s, v = _sumar(partes), _viajes(partes)
    sumas = {ci: _sumar(ps) for ci, ps in grupos.items()}
    norm = mck._norm(tipo)
    calendario = 24 * dias_rango * len(grupos)
    hs = _kpi("Hs efectivas", s["hs"], "hs", f"{_plural(s['partes'], 'parte')} en el período", 1)
    utilizacion = _kpi("Utilización", _div(s["hs"] * 100, s["hs"] + s["hs_disposicion"], 1), "%", f"{_g(s['hs_disposicion'])} hs a disposición", 1)
    disponibilidad = _kpi("Disponibilidad", am._r(max(0.0, 1 - s["hs_reparaciones"] / calendario) * 100, 1), "%",
                          f"{_g(s['hs_reparaciones'])} hs de reparación" if s["hs_reparaciones"] else "sin horas de reparación", 1)
    consumo = _kpi("Consumo", s["l_h"], "L/h", "gasoil ÷ hs efectivas", 2)
    km = _kpi("Km recorridos", s["km"] or None, "km", "km del parte diario" if s["km"] else "sin odómetro cargado")

    def sin(campo):
        return sorted(ci for ci in grupos if not fichas[ci][campo])

    def falta(campo):
        return [f"{CAPACIDADES[campo]} en el maestro de equipos: {', '.join(sin(campo))}"] if sin(campo) else []

    def por_dia(titulo):  # en un solo día se muestra el total, no un promedio
        if dias_rango == 1:
            return _kpi(f"{titulo} del día", s["viajes"], "", "total del día")
        return _kpi(f"{titulo} / día", v["viajes_dia"], "", f"máximo {_g(v['viajes_max'])}", 1)

    if familia == "TRANSPORTE":
        t = _total_transporte([{"ci": ci, **x, **_transporte(x, fichas[ci])} for ci, x in sumas.items()])
        return ([_kpi("Viajes", s["viajes"], "", f"{_plural(v['dias_viajes'], 'día')} con actividad"),
                 _kpi("Volumen", t["volumen"], "m³", f"sin capacidad: {', '.join(t['sin_volumen'])}" if t["sin_volumen"] else "viajes × capacidad × factor"),
                 _kpi("Tonelaje", t["tonelaje"], "t", f"sin carga útil: {', '.join(t['sin_tonelaje'])}" if t["sin_tonelaje"] else "viajes × carga útil"),
                 por_dia("Viajes"), _kpi("Rendimiento", t["m3_h"], "m³/h", "volumen ÷ hs efectivas", 1), _kpi("Gasoil por m³", t["l_m3"], "L", "gasoil ÷ volumen", 2)],
                ["Volumen = viajes × capacidad de caja × factor de llenado", "Tonelaje = viajes × carga útil del equipo",
                 "Rendimiento = volumen ÷ hs efectivas", "Gasoil por m³ = gasoil ÷ volumen transportado"],
                falta("capacidad_m3") + falta("capacidad_tn"))
    if familia == "LITROS":
        riego, con = "regador" in norm, [ci for ci in grupos if fichas[ci]["capacidad_litros"]]
        litros = am._r(sum(sumas[ci]["viajes"] * fichas[ci]["capacidad_litros"] * fichas[ci]["factor_llenado"] for ci in con), 0) if con else None
        nota = f"sin capacidad: {', '.join(sin('capacidad_litros'))}" if sin("capacidad_litros") else "ciclos × tanque × factor"
        gasoil = _div(s["gasoil"], s["viajes"], 1)
        calc = ["Litros = ciclos × capacidad del tanque × factor de llenado", "Un ciclo es una descarga completa: se cuenta en el campo Viajes del parte"]
        if riego:
            return ([_kpi("Ciclos de riego", s["viajes"], "", f"{_plural(v['dias_viajes'], 'día')} con actividad"), _kpi("Agua regada", litros, "L", nota),
                     {**km, "titulo": "Km regados"}, por_dia("Ciclos"),
                     _kpi("Dosis de riego", _div(litros, sum(sumas[ci]["km"] for ci in con), 0), "L/km", "litros ÷ km regados"),
                     _kpi("Gasoil por ciclo", gasoil, "L", "gasoil ÷ ciclos", 1)],
                    calc + ["Dosis = litros regados ÷ km de camino regado"],
                    falta("capacidad_litros") + ["Km regados: se toma el km total del parte como aproximación"])
        return ([_kpi("Viajes", s["viajes"], "", f"{_plural(v['dias_viajes'], 'día')} con actividad"), _kpi("Litros transportados", litros, "L", nota), km, por_dia("Viajes"),
                 consumo, _kpi("Gasoil por viaje", gasoil, "L", "gasoil ÷ viajes", 1)], calc + [_CALC_CONS], falta("capacidad_litros"))
    if familia == "PRODUCCION" and norm == "excavadora":
        utiles = [p for p in partes if fichas[p["_ci"]]["capacidad_cucharon_m3"] and ciclos.get(p["_cc"])]
        volumen = am._r(sum(fichas[p["_ci"]]["capacidad_cucharon_m3"] * ciclos[p["_cc"]] * fichas[p["_ci"]]["factor_llenado"] * _n(p, "total_hs")
                            for p in utiles), 0) if utiles else None
        obras = sorted({p["_cc"] for p in partes})
        valores, sin_ciclos = {ciclos.get(c) for c in obras}, [str(c) for c in obras if not ciclos.get(c)]
        return ([hs, utilizacion, consumo, _kpi("Ciclos por hora", valores.pop() if len(valores) == 1 else None, "", "parámetro de la obra"),
                 _kpi("Volumen excavado", volumen, "m³", "cucharón × ciclos/h × factor × hs"),
                 _kpi("Gasoil por m³", _div(sum(_n(p, "gasoil") for p in utiles), volumen), "L", "gasoil ÷ volumen", 2)],
                ["Volumen = cucharón × ciclos/h × factor de llenado × hs efectivas", "Los ciclos por hora dependen del material: se configuran por obra",
                 _CALC_UTIL, _CALC_CONS],
                falta("capacidad_cucharon_m3") + ([f"Ciclos por hora de excavadora en el centro de costos {', '.join(sin_ciclos)}"] if sin_ciclos else []))
    if familia == "PRODUCCION":
        return ([hs, utilizacion, consumo, disponibilidad, _kpi("Volumen cargado", None, "m³", "sin conteo de baldes en el parte"),
                 _kpi("Gasoil por m³", None, "L", "se deriva del volumen")],
                ["Volumen = baldes × capacidad del balde × factor de llenado", _CALC_UTIL, _CALC_DISP, _CALC_CONS],
                falta("capacidad_balde_m3") + ["Conteo de baldes en el parte diario"])
    if familia == "SUPERFICIE":
        return ([hs, utilizacion, consumo, disponibilidad, km, _kpi("Rendimiento", None, "m²/h", "requiere pasadas y tramo")],
                [_CALC_UTIL, _CALC_DISP, _CALC_CONS, "Superficie = pasadas × ancho de trabajo × longitud del tramo"],
                falta("ancho_trabajo_m") + ["Pasadas y tramo intervenido en el parte diario"])
    if familia == "KILOMETRAJE":
        km_dia = (_kpi("Km del día", s["km"] or None, "km", "total del día") if dias_rango == 1
                  else _kpi("Km / día", _div(s["km"], s["dias"], 1), "km", f"{_plural(s['dias'], 'día')} con parte", 1))
        return ([km, km_dia, _kpi("Consumo", _div(s["gasoil"] * 100, s["km"], 1), "L/100 km", "gasoil ÷ km × 100", 1), hs, utilizacion, disponibilidad],
                ["Consumo cada 100 km = gasoil ÷ km × 100", _CALC_UTIL, _CALC_DISP], [])
    return [hs, utilizacion, disponibilidad, consumo, km, _kpi("Gasoil", s["gasoil"], "L", "litros cargados")], [_CALC_UTIL, _CALC_DISP, _CALC_CONS], []


def _capacidad(tipo, familia, ficha):
    """Parámetro de capacidad que se muestra en la ficha del equipo: [{nombre, valor, unidad}]."""
    campos = {"TRANSPORTE": (("capacidad_m3", "Caja", "m³"), ("capacidad_tn", "Carga útil", "t")), "LITROS": (("capacidad_litros", "Tanque", "L"),),
              "SUPERFICIE": (("ancho_trabajo_m", "Ancho", "m"),)}.get(familia, ())
    if familia == "PRODUCCION":
        campos = (("capacidad_cucharon_m3", "Cucharón", "m³"),) if mck._norm(tipo) == "excavadora" else (("capacidad_balde_m3", "Balde", "m³"),)
    return [{"nombre": n, "valor": ficha[c], "unidad": u} for c, n, u in campos]


def indicadores(conn, ccs, desde, hasta, cc=None):
    """Por tipo: la vista de todo el tipo (la primera) y la de cada equipo."""
    partes, dato = _leer(conn, ccs, desde, hasta, cc)
    fichas = _equipos(conn, {p["_ci"] for p in partes})
    ciclos = {f["id"]: f["ciclos_hora_excavadora"] for f in am._filas(conn, "SELECT id, ciclos_hora_excavadora FROM centros_costos")}

    def vista(tipo, familia, lista, ci="", descripcion="", capacidad=()):
        kpis, calculo, falta = _tarjetas(tipo, familia, lista, fichas, dato["dias"], ciclos)
        return {"ci": ci, "descripcion": descripcion, "capacidad": list(capacidad), "kpis": kpis, "calculo": calculo, "falta": falta}
    tipos = []
    for tipo, ps in sorted(_agrupar(partes, lambda p: fichas[p["_ci"]]["tipo"]).items()):
        familia, equipos = fichas[ps[0]["_ci"]]["familia"], _agrupar(ps, lambda p: p["_ci"])
        tipos.append({"tipo": tipo, "familia": familia, "vistas": [
            vista(tipo, familia, ps, descripcion=f"{len(equipos)} equipo{'' if len(equipos) == 1 else 's'} del tipo"),
            *(vista(tipo, familia, x, ci, fichas[ci]["descripcion"], _capacidad(tipo, familia, fichas[ci])) for ci, x in sorted(equipos.items()))]})
    return {"dato": dato, "tipos": tipos}


# ============================================================================
# Estado de equipos: los que tienen su último parte en sus obras, con el estado y las novedades de Mantenimiento
# ============================================================================
NOVEDADES_CERRADAS_DIAS = 30  # además de las pendientes, las cerradas en este plazo


def _ultimos_partes(conn):
    """Último parte de cada CI, con el mismo criterio que la ubicación de Mantenimiento (fecha válida y no futura)."""
    tiene_cc = any(f[1] == "centro_costo_id" for f in conn.execute(f"PRAGMA table_info({am.TABLA_PARTES})"))
    filas = am._filas(conn, f"""
        SELECT * FROM (
            SELECT id, UPPER(TRIM(ci)) AS ci_n, obra, proyecto, {'centro_costo_id' if tiene_cc else 'NULL AS centro_costo_id'}, fecha_parte,
                   nro_parte, maquinista, hs_final, km_final, novedades, control,
                   ROW_NUMBER() OVER (PARTITION BY UPPER(TRIM(ci)) ORDER BY fecha_parte DESC, id DESC) AS n
            FROM {am.TABLA_PARTES} WHERE TRIM(COALESCE(ci, '')) <> ''
              AND fecha_parte GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'
              AND substr(fecha_parte, 1, 10) <= date('now', '-3 hours')
        ) WHERE n = 1""")
    return {f["ci_n"]: f for f in filas}


def _novedad(f, ots):
    """Una novedad para la pantalla, campo por campo (la OT, solo número y estado)."""
    ot = ots.get(f["ot_id"]) if f["ot_id"] else None
    return {"id": f["id"], "descripcion": am._texto(f["descripcion"]), "prioridad": f["prioridad"], "estado": f["estado"],
            "creada": (f["creada_en"] or "")[:10], "reportada_por": am._texto(f["reportada_por"]), "confirmaciones": f["confirmaciones"] or 0,
            "dias": mt._dias_desde(f["creada_en"], mt._fecha_fin_novedad(f)), "resuelta": (f["resuelta_en"] or "")[:10] or None,
            "resolucion": am._texto(f["resolucion"]) if f["estado"] == "CERRADA" else "",
            "ot": {"numero": ot["numero"], "estado": ot["estado"]} if ot else None}


def equipos(conn, ccs, cc=None):
    """Equipos activos cuyo último parte es de las obras elegidas: estado de Mantenimiento, último parte y novedades.
    El estado y la ubicación manual son los de Mantenimiento; la pertenencia a la obra la decide el último parte."""
    alcance, centros = set(_alcance(ccs, cc)), am._centros(conn)
    ultimos = {ci: p for ci, p in _ultimos_partes(conn).items() if am._cc_de_parte(p, centros) in alcance}
    estados = {e["ci"].upper(): e for e in mt.listar_equipos(conn) if e["ci"].upper() in ultimos}
    cis = sorted(estados)
    novedades = {}
    if cis:
        desde = (mt.hoy() - timedelta(days=NOVEDADES_CERRADAS_DIAS)).isoformat()
        filas = am._filas(conn, f"""SELECT * FROM mt_novedades WHERE tipo = 'EQUIPO' AND UPPER(TRIM(ci)) IN ({','.join('?' for _ in cis)})
                                    AND (estado <> 'CERRADA' OR substr(COALESCE(resuelta_en, creada_en), 1, 10) >= ?)
                                    ORDER BY CASE estado WHEN 'CERRADA' THEN 1 ELSE 0 END, CASE prioridad WHEN 'URGENTE' THEN 0 ELSE 1 END, creada_en""",
                          [*cis, desde])
        ids_ot = sorted({f["ot_id"] for f in filas if f["ot_id"]})
        ots = {o["id"]: o for o in am._filas(conn, f"SELECT id, numero, estado FROM mt_ordenes WHERE id IN ({','.join('?' for _ in ids_ot)})", ids_ot)} if ids_ot else {}
        for f in filas:
            novedades.setdefault(am._texto(f["ci"]).upper(), []).append(_novedad(f, ots))
    fichas = _equipos(conn, set(cis))
    salida = []
    for ci in cis:
        e, p = estados[ci], ultimos[ci]
        c = am._cc_de_parte(p, centros)
        salida.append({
            "ci": e["ci"], "tipo": fichas[ci]["tipo"], "descripcion": fichas[ci]["descripcion"], "cc": c, "obra": centros.get(c, ""),
            "estado": e["estado"], "estado_desde": e["estado_desde"], "estado_motivo": am._texto(e["estado_motivo"]), "dias_estado": e["dias_estado"],
            "ubicacion_manual": e["ubicacion"] if e["ubicacion_origen"] == "MANUAL" else None, "ubicacion_desde": e["ubicacion_desde"],
            "ultimo_parte": {"fecha": p["fecha_parte"][:10], "nro_parte": am._texto(p["nro_parte"]), "operador": am._texto(p["maquinista"]),
                             "hs_final": am.num(p["hs_final"]), "km_final": am.num(p["km_final"]), "novedades": am._texto(p["novedades"]),
                             "controlado": am.controlado(p)},
            "dias_sin_parte": e["dias_sin_parte"], "ot_activas": e["ot_activas"], "novedades": novedades.get(ci, []),
            "novedades_pendientes": sum(1 for n in novedades.get(ci, []) if n["estado"] != "CERRADA")})
    orden = {"FUERA_DE_SERVICIO": 0, "FUNCIONAL": 1, "OPERATIVO": 2}
    salida.sort(key=lambda x: (orden.get(x["estado"], 3), -x["novedades_pendientes"], x["ci"]))
    cuenta = {k: sum(1 for x in salida if x["estado"] == k) for k in orden}
    return {"equipos": salida, "total": {"equipos": len(salida), **cuenta, "novedades_pendientes": sum(x["novedades_pendientes"] for x in salida),
                                         "urgentes": sum(1 for x in salida for n in x["novedades"] if n["estado"] != "CERRADA" and n["prioridad"] == "URGENTE"),
                                         "ot_activas": sum(x["ot_activas"] for x in salida)},
            "cerradas_dias": NOVEDADES_CERRADAS_DIAS}


# ============================================================================
# Actas de medición (solo lectura, sin dinero)
# ============================================================================
_SQL_ACTAS = """SELECT m.*, o.orden_compra, o.numero AS oc_numero, cl.razon_social AS cliente, s.centro_costo_id AS seg_cc
                FROM am_mediciones m JOIN Orden_de_compra_cliente o ON o.id = m.orden_compra_cliente_id
                LEFT JOIN seguimiento_cc s ON s.id = m.seguimiento_cc_id LEFT JOIN clientes cl ON cl.codigo = s.cliente_codigo
                WHERE m.estado IN ('BORRADOR', 'CERRADA') """


def _partes_por_id(conn, ccs, ids):
    """Partes por id, siempre dentro de los centros del supervisor."""
    condicion, valores = am.filtro_ccs(conn, ccs)
    centros, ids, salida = am._centros(conn), sorted(ids), {}
    for i in range(0, len(ids), 400):
        lote = ids[i:i + 400]
        for p in am._filas(conn, f"SELECT * FROM horas_maquinas WHERE id IN ({','.join('?' for _ in lote)}) AND {condicion}", [*lote, *valores]):
            d = am.parse_fecha(p["fecha_parte"])
            p.update(_fecha=d.isoformat() if d else "", _ci=am._texto(p["ci"]).upper(), _cc=am._cc_de_parte(p, centros))
            salida[p["id"]] = p
    return salida


def _filas_acta(conn, a, ccs):
    """Renglones del acta que tocan a esas obras: [(equipo del resultado, [(renglón del acta, parte)])].
    En borrador se calcula en vivo con el filtro de obras en la consulta; cerrada, vale lo guardado al cerrar."""
    equipos = [e for e in am._equipos(conn, a["id"]) if e["centro_costo_id"] is None or e["centro_costo_id"] in ccs]
    if not equipos:
        return []
    if a["resultado_json"]:
        res = [e for e in json.loads(a["resultado_json"])["equipos"] if e.get("centro_costo_id") is None or e["centro_costo_id"] in ccs]
    else:
        res = am.calcular(conn, {**a, "columnas": []}, equipos, ccs=ccs)["equipos"]
    partes = _partes_por_id(conn, ccs, {p["id"] for e in res for p in e["partes"]})
    salida = []
    for e in res:
        propio = e.get("centro_costo_id") is not None
        renglones = [(r, partes.get(r["id"])) for r in e["partes"] if propio or r["id"] in partes]
        if propio or renglones:  # un equipo sin centro de costos aparece solo si trabajó en sus obras
            salida.append((e, renglones))
    return salida


def _pendiente(renglon, parte):
    """Lo dice el resultado del acta; las cerradas antes de este criterio no lo guardaron y se mira el parte."""
    return not renglon["controlado"] if "controlado" in renglon else bool(parte) and not am.controlado(parte)


def _estado_acta(filas):
    renglones = [r for _, rs in filas for r in rs]
    return _estado(len(renglones), sum(1 for r in renglones if _pendiente(*r)))


def _cabecera(a):
    return {"id": a["id"], "numero": a["numero"], "estado": a["estado"], "desde": a["periodo_desde"], "hasta": a["periodo_hasta"],
            "cliente": a["cliente"], "orden_compra": a["orden_compra"] or a["oc_numero"]}


def actas_lista(conn, ccs):
    actas = [(a, _filas_acta(conn, a, ccs)) for a in am._filas(conn, _SQL_ACTAS + "ORDER BY m.periodo_hasta DESC, m.id DESC")]
    return {"actas": [{**_cabecera(a), "equipos": len(filas), "dato": _estado_acta(filas)} for a, filas in actas if filas]}


def acta(conn, ccs, acta_id, cc=None):
    a = am._fila(conn, _SQL_ACTAS + "AND m.id = ?", (acta_id,))
    filas = _filas_acta(conn, a, _alcance(ccs, cc)) if a else []
    if not filas and not (cc and a and _filas_acta(conn, a, ccs)):  # igual que si no existiera: no revela actas de otras obras
        am._err("NO_EXISTE", "acta inexistente")
    centros, fichas = am._centros(conn), _equipos(conn, {e["ci"] for e, _ in filas})
    items = {f["id"]: f for f in am._filas(conn, "SELECT id, numero, descripcion, unidad FROM items_oc_cliente WHERE orden_compra_cliente_id = ?",
                                           (a["orden_compra_cliente_id"],))}
    equipos = []
    for e, renglones in filas:
        item = items.get(e["item_oc_cliente_id"])
        suman = [r for r, _ in renglones if r.get("controlado", True)]
        ccs_fila = [e["centro_costo_id"]] if e.get("centro_costo_id") is not None else sorted({p["_cc"] for _, p in renglones if p})
        equipos.append({
            "ci": e["ci"], "tipo": fichas[e["ci"]]["tipo"], "descripcion": fichas[e["ci"]]["descripcion"],
            "ccs": [{"id": c, "nombre": centros.get(c, "")} for c in ccs_fila],
            "item": " · ".join(x for x in (am._texto(item["numero"]), am._texto(item["descripcion"])) if x) if item else None,
            "unidad": item["unidad"] if item else None, "columna": e["etiqueta_cantidad"], "partes": len(renglones),
            "cantidad": am._r(sum(r["cantidad"] for r in suman)), "partes_pendientes": sum(1 for r in renglones if _pendiente(*r)),
            "cantidad_pendiente": am._r(sum(r["cantidad"] for r, _ in renglones if not r.get("controlado", True))),
            "detalle": [{**_parte(p), "cantidad": r["cantidad"], "controlado": not _pendiente(r, p)} for r, p in renglones if p]})
    partes = [p for _, renglones in filas for _, p in renglones if p]
    certifican = [f for f in equipos if f["item"]]
    return {**_cabecera(a), "obra": centros.get(a["seg_cc"]) if a["seg_cc"] in ccs else None,
            "dato": {"desde": a["periodo_desde"], "hasta": a["periodo_hasta"], **_estado_acta(filas)},
            "total": {**_sumar(partes), "equipos": len(equipos), "con_partes": sum(1 for f in equipos if f["partes"])},
            "cantidad_certificar": am._r(sum(f["cantidad"] for f in certifican)), "cantidad_pendiente": am._r(sum(f["cantidad_pendiente"] for f in certifican)),
            "equipos": equipos}
