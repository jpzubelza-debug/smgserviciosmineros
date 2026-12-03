"""Operaciones › Tarja General › Próximos movimientos: datos del informe de cambio de turno (una fecha, un centro de costo).

Replica en el servidor el cálculo de tarja.js (procesar, permanecen, rolEn, relevos) para que el informe salga igual que
la pantalla, y arma el dict que esperan informe_cambio_turno.generar_pdf / generar_xlsx.

Solo lectura: no guarda el informe (la tarja se sigue editando, se genera en cada descarga) ni modifica registros.
"""
import re
import unicodedata
from datetime import date, datetime, timedelta

import tarja

ATRAS = 45          # días hacia atrás que se leen (igual que tarja.js): hace cuánto está cada uno en obra
MARGEN = 60         # días hacia adelante: hasta cuándo dura cada tramo
SIN_ROL = "Sin asignar"
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
REGIMEN_TXT = {"Rotativo": "Rotativos", "Diario": "Diarios", "": "Todos los regímenes"}


def _es_cc(c):
    return bool(re.fullmatch(r"\d+", c or ""))


def _orden(texto):
    """Clave de orden parecida a localeCompare('es'): sin tildes ni mayúsculas."""
    s = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()


def _corta(iso):
    return f"{iso[8:10]}/{iso[5:7]}"


def _dif(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# ---------------------------------------------------------------- port de tarja.js
def _tramos(fechas, dias):
    t = []
    for f in fechas:
        c = str((dias.get(f) or {}).get("c") or "").strip().upper()
        if t and t[-1]["c"] == c:
            t[-1]["fin"] = f
        else:
            t.append({"c": c, "ini": f, "fin": f})
    n = len(t)
    for i, x in enumerate(t):
        x["abierto"] = i == n - 1 or (i == n - 2 and t[i + 1]["c"] == "")
    return t


def _tipo_entrada(de, cat):
    if _es_cc(de):
        return "traslado_in"
    if not de or de == "NUE":
        return "ingreso"
    return "sube" if cat(de) == "DESCANSO" else "regresa"


def _tipo_salida(a, cat):
    if _es_cc(a):
        return "traslado_out"
    if a == "BAJA":
        return "egreso"
    return "baja" if cat(a) == "DESCANSO" else "sale_estado"


def procesar(g, desde, limite, cat):
    """tarja.js procesar(): movimientos (entra / sale) por centro de costo y fecha, y los tramos de cada operador."""
    fechas = [d["fecha"] for d in g["dias"]]
    primera = fechas[0] if fechas else None
    movs, ops = [], []
    for o in g["operadores"]:
        t = _tramos(fechas, o.get("dias") or {})
        roles = {"funciones": o.get("funciones") or [], "roles": o.get("roles") or []}
        ops.append({"legajo": o["legajo"], "nombre": o["nombre"], "regimen": o["regimen"], "dni": o.get("dni"), **roles, "t": t})
        for k in range(1, len(t)):
            cur = t[k]
            if cur["c"] == "":
                continue
            p = k - 1
            while p >= 0 and t[p]["c"] == "":
                p -= 1
            prev = t[p] if p >= 0 else None
            de = prev["c"] if prev else ""
            if de == cur["c"]:
                continue
            sigue = t[k + 1] if k + 1 < len(t) else None
            base = {"legajo": o["legajo"], "nombre": o["nombre"], "regimen": o["regimen"], "dni": o.get("dni"), **roles,
                    "de": de, "a": cur["c"]}
            if _es_cc(cur["c"]) and desde <= cur["ini"] <= limite:
                movs.append({**base, "cc": cur["c"], "lado": "entra", "tipo": _tipo_entrada(de, cat), "fecha": cur["ini"],
                             "hasta": cur["fin"], "hastaAbierto": cur["abierto"], "despues": sigue["c"] if sigue else None})
            if _es_cc(de) and desde <= prev["fin"] <= limite:
                prev["sale"] = True
                movs.append({**base, "cc": de, "lado": "sale", "tipo": _tipo_salida(cur["c"], cat), "fecha": prev["fin"],
                             "venia": prev["ini"], "veniaAbierto": prev["ini"] == primera,
                             "diasObra": _dif(prev["ini"], prev["fin"]) + 1})
    return movs, ops


def permanecen(ops, cc, f, incluir):
    """tarja.js permanecen(): en cc ese día, ya estaban el día anterior y no bajan ese día."""
    salida = []
    for o in ops:
        if not incluir(o):
            continue
        r = next((x for x in o["t"] if x["ini"] <= f <= x["fin"]), None)
        if not r or r["c"] != cc or not r["ini"] < f or (r.get("sale") and r["fin"] == f):
            continue
        salida.append({**o, "hasta": r["fin"], "abierto": r["abierto"], "desde": r["ini"], "fecha": f})
    return sorted(salida, key=lambda x: _orden(x["nombre"]))


def rol_en(x, f):
    """tarja.js rolEn(): rol elegido en la tarja hasta f; si nunca se eligió y tiene un solo rol en Personal, ese."""
    h = [r for r in (x.get("roles") or []) if r["desde"] <= f]
    if h:
        return h[-1]["nombre"]
    fs = x.get("funciones") or []
    return fs[0]["nombre"] if len(fs) == 1 else None


def relevos(ingresos, salidas):
    """tarja.js relevos(): empareja por rol, 1º con 1º por apellido; los sin rol van al final sin emparejar."""
    def orden(m):
        lg = str(m["legajo"])
        return (_orden(m["nombre"]), (0, int(lg)) if lg.isdigit() else (1, lg))

    grupos, sin_rol = {}, []
    for lado, lista in (("ingresa", ingresos), ("sale", salidas)):
        for m in lista:
            r = rol_en(m, m["fecha"])
            if not r:
                sin_rol.append({"rol": None, "ingresa": m if lado == "ingresa" else None,
                                "sale": m if lado == "sale" else None, "sinRol": True})
                continue
            grupos.setdefault(r, {"ingresa": [], "sale": []})[lado].append(m)
    filas = []
    for nombre in sorted(grupos, key=_orden):
        g = grupos[nombre]
        g["ingresa"].sort(key=orden)
        g["sale"].sort(key=orden)
        for i in range(max(len(g["ingresa"]), len(g["sale"]))):
            filas.append({"rol": nombre, "ingresa": g["ingresa"][i] if i < len(g["ingresa"]) else None,
                          "sale": g["sale"][i] if i < len(g["sale"]) else None, "sinRol": False})
    sin_rol.sort(key=lambda r: (0 if r["ingresa"] else 1, orden(r["ingresa"] or r["sale"])))
    return filas + sin_rol


# ---------------------------------------------------------------- armado del informe
def armar(conn, cc_id, fecha, regimen="Rotativo", hasta=None, usuario=""):
    """Datos del informe de cambio de turno de `fecha` (ISO) en el centro de costo `cc_id`, con la estructura de
    informe_cambio_turno.DATOS_DEMO. regimen: 'Rotativo' | 'Diario' | '' (todos), igual que el filtro de la pantalla.
    hasta: fin del rango consultado en pantalla (para la vigencia de la foto del turno); None = fecha + 60 días."""
    f = tarja._fecha(fecha)
    cc = str(int(cc_id))
    nombre_cc = tarja._centros(conn).get(int(cc))
    if nombre_cc is None:
        tarja._err("NO_EXISTE", "Centro de costo no encontrado.")
    if regimen not in REGIMEN_TXT:
        tarja._err("DATOS", "Régimen inválido.")
    lim = tarja._fecha(hasta, "Hasta") if hasta else f + timedelta(days=MARGEN)
    lim = max(f, min(lim, f + timedelta(days=tarja.MAX_DIAS_PERIODO - ATRAS - 1)))
    ini = f - timedelta(days=ATRAS)
    fin = min(lim + timedelta(days=MARGEN), ini + timedelta(days=tarja.MAX_DIAS_PERIODO - 1))

    codigos = {c["codigo"]: c for c in tarja._codigos(conn).values()}
    cat = lambda c: (codigos.get(c) or {}).get("categoria", "")  # noqa: E731

    def etiqueta(c):
        if not c:
            return "sin cargar"
        if _es_cc(c):
            return f"CC {c}"
        k = codigos.get(c)
        return f"{c} ({k['descripcion']})" if k else c

    g = tarja.grilla(conn, ini, fin)
    iso, iso_lim = f.isoformat(), lim.isoformat()
    movs, ops = procesar(g, iso, iso_lim, cat)
    incluir = lambda o: not regimen or o["regimen"] == regimen  # noqa: E731
    del_cc = [m for m in movs if m["cc"] == cc and incluir(m)]
    en = [m for m in del_cc if m["fecha"] == iso and m["lado"] == "entra"]
    sa = [m for m in del_cc if m["fecha"] == iso and m["lado"] == "sale"]
    pe = permanecen(ops, cc, iso, incluir)
    if not en and not sa:
        tarja._err("NO_EXISTE", f"No hay cambio de turno el {_corta(iso)} en el centro de costo {cc}.")

    def persona(m, rol):
        # dni: del maestro de personal (tarja.dni_de_cuil); None → el informe pone «—».
        return {"legajo": m["legajo"], "nombre": m["nombre"], "rol": rol, "rol_seleccionado": None, "dni": m.get("dni")}

    def sube(m):
        dias = _dif(m["fecha"], m["hasta"]) + 1
        destino = "—" if m["hastaAbierto"] or m["despues"] is None else etiqueta(m["despues"])
        if m["tipo"] == "traslado_in":
            destino = f"(viene de CC {m['de']}) {destino}"
        return {**persona(m, rol_en(m, m["fecha"])), "hasta": "abierto" if m["hastaAbierto"] else _corta(m["hasta"]),
                "dias": f"{dias}+" if m["hastaAbierto"] else dias, "destino": destino}

    def baja(m):
        return {**persona(m, rol_en(m, m["fecha"])), "en_obra": f"{m['diasObra']}+" if m["veniaAbierto"] else m["diasObra"],
                "destino": etiqueta(m["a"]), "egreso": m["tipo"] == "egreso"}

    movimientos = [{"rol": r["rol"] or SIN_ROL, "sube": sube(r["ingresa"]) if r["ingresa"] else None,
                    "baja": baja(r["sale"]) if r["sale"] else None} for r in relevos(en, sa)]
    perm = [{**persona(p, rol_en(p, iso)), "hasta": "sin fecha" if p["abierto"] else _corta(p["hasta"])} for p in pe]

    n_en = len({m["legajo"] for m in en})
    n_sa = len({m["legajo"] for m in sa})
    siguiente = min((m["fecha"] for m in del_cc if m["fecha"] > iso), default=None)
    ahora = datetime.now(tarja.ZONA_AR)
    return {
        "numero": f"CT-{cc}-{f.strftime('%Y%m%d')}",
        "fecha": iso,
        "fecha_label": f"{DIAS[f.weekday()]} {f.strftime('%d/%m/%Y')}",
        "cc_codigo": cc,
        "cc_nombre": nombre_cc,
        "regimen": REGIMEN_TXT[regimen],
        "vigencia_desde": _corta(iso),
        "vigencia_hasta": _corta(siguiente) if siguiente else "en adelante",
        "dotacion": n_en + len(pe),
        "cruce": n_en + len(pe) + n_sa,
        "ingresan": n_en,
        "salen": n_sa,
        "sin_par": sum(1 for m in movimientos if not (m["sube"] and m["baja"])),
        "sin_rol": sum(1 for m in movimientos if m["rol"] == SIN_ROL and not (m["sube"] and m["baja"])),
        "generado_en": ahora.strftime("%Y-%m-%d %H:%M"),
        "generado_por": usuario or "",
        "movimientos": movimientos,
        "permanecen": perm,
    }
