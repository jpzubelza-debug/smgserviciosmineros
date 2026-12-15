"""Logística › Control documental: vencimientos que exportan los sistemas de control documental de los clientes
(SICOP, MINEXUS), por proyecto.

Flujo:
    1. Se importa un Excel y se elige el proyecto al que corresponde. El sistema lo propone (por la última importación del
       mismo origen, o por el nombre de la empresa del archivo), pero lo decide la persona: el cliente que contrata no
       siempre es el dueño del sitio (GEMAR puede contratar servicios en Sales de Jujuy o en Minera Exar). Por eso todo
       cuelga del proyecto y la empresa del archivo queda solo como dato de origen. Dos tipos de archivo:
         ESTADO    «Estado de Situación» de SICOP: todos los documentos de cada persona y vehículo. Con él se calcula la
                   habilitación y se puede aplicar al sistema. La vigente de cada proyecto es la última.
         PROXIMOS  «Próximos vencimientos» de MINEXUS: solo lo que vence en un período (una semana). Sirve de alerta; no
                   alcanza para calcular la habilitación y no se aplica. Vacío es la situación normal (nada vence).
       Las filas sin persona ni vehículo son de un proveedor: la propia SMG (F931, ART) o un subcontratista.
    2. Cada persona (por CUIL, o por DNI si el archivo solo trae DNI) y cada vehículo (por dominio / chasis / motor /
       código) se busca en el sistema. Lo que no se encuentra, aparece dos veces o apunta a un registro de baja queda como
       inconsistencia, hasta que alguien lo asigna a un legajo / vehículo, lo da de alta o lo ignora (sicop_vinculos).
       Los vínculos son globales: valen para todos los proyectos y para las importaciones siguientes.
    3. La habilitación (solo ESTADO) se calcula con la configuración de documentos del proyecto:
         OBLIGATORIO    si falta (sin fecha) deja sin habilitación; su fecha cuenta para el vencimiento.
         ALTERNATIVO    «alcanza con uno»: de todos los marcados así cuenta el de fecha más lejana (solicitud de
                        ingreso con o sin vehículo); si ninguno tiene fecha, deja sin habilitación.
         CONDICIONANTE  se muestra como aviso, no bloquea ni cuenta para el vencimiento.
         NO_CONTROLA    no se muestra en el cálculo.
       Vencimiento = la fecha más temprana de los obligatorios. Las fechas del año 2050 o posteriores son la forma en que
       SICOP marca «no vence» (no cuentan si hay otras); las del 2000 o anteriores son errores de carga (cuentan como
       falta de fecha y se informan).
    4. «Aplicar» escribe el resultado en el proyecto: la fecha en personal_habilitaciones (o la quita si queda sin
       habilitación) y SI / NO en vehiculos.habilitacion_<clave>. Solo registros activos. Cada cambio guarda el valor
       anterior (sicop_cambios) para poder deshacer.

Las funciones reciben una conexión SQLite abierta y no hacen commit. Los errores son SicopError(status, mensaje).
"""
import hashlib
import io
import re
import unicodedata
from datetime import date, datetime, timedelta

PANEL = "personal"
RECURSOS = ("Empleado", "Vehiculo")
TIPOS_VENCIMIENTO = RECURSOS + ("Proveedor",)   # el tablero de vencimientos separa personal, vehículos y proveedores
ALCANCES = ("ESTADO", "PROXIMOS")
CRITERIOS = ("OBLIGATORIO", "ALTERNATIVO", "CONDICIONANTE", "NO_CONTROLA")
DIAS_POR_VENCER = 30
DIAS_SEMANA = 7
ANIO_SIN_VENCIMIENTO = 2050
ANIO_FECHA_INVALIDA = 2000
# Por defecto todo documento nuevo es obligatorio, salvo estos (no bloquean el ingreso a planta).
CONDICIONANTES_POR_DEFECTO = ("INDUCCION", "ENTREGA DE ROPA", "E.P.P")
# Las solicitudes de ingreso con y sin vehículo: la persona presenta una de las dos.
ALTERNATIVOS_POR_DEFECTO = ("SOLICITUD DE INGRESO",)
MESES = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Setiembre", "Octubre",
         "Noviembre", "Diciembre")

DDL = (
    """
    CREATE TABLE IF NOT EXISTS sicop_documentos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        proyecto_id INTEGER NOT NULL,
        recurso TEXT NOT NULL CHECK (recurso IN ('Empleado', 'Vehiculo')),
        tipo_clave TEXT NOT NULL,
        tipo TEXT NOT NULL,
        criterio TEXT NOT NULL CHECK (criterio IN ('OBLIGATORIO', 'ALTERNATIVO', 'CONDICIONANTE', 'NO_CONTROLA')),
        updated_by TEXT, updated_at TEXT,
        UNIQUE (proyecto_id, recurso, tipo_clave),
        FOREIGN KEY (proyecto_id) REFERENCES proyectos_habilitacion (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sicop_importaciones (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        proyecto_id INTEGER NOT NULL,
        sistema TEXT NOT NULL,
        alcance TEXT NOT NULL CHECK (alcance IN ('ESTADO', 'PROXIMOS')),
        origen TEXT,
        archivo TEXT,
        actualizado TEXT,
        periodo TEXT,
        hash TEXT NOT NULL,
        filas INTEGER NOT NULL DEFAULT 0,
        importado_por TEXT,
        created_at TEXT NOT NULL,
        aplicada_por TEXT, aplicada_at TEXT,
        FOREIGN KEY (proyecto_id) REFERENCES proyectos_habilitacion (id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sicop_imp_proyecto ON sicop_importaciones (proyecto_id, alcance)",
    """
    CREATE TABLE IF NOT EXISTS sicop_filas (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        importacion_id INTEGER NOT NULL,
        recurso TEXT NOT NULL,
        descripcion TEXT,
        identificador TEXT,
        ident_clave TEXT,
        item TEXT,
        tipo_clave TEXT,
        tipo TEXT,
        periodo TEXT,
        fecha TEXT,
        motivo TEXT,
        estado TEXT,
        anomalia TEXT,
        FOREIGN KEY (importacion_id) REFERENCES sicop_importaciones (id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sicop_filas_imp ON sicop_filas (importacion_id, recurso, ident_clave)",
    """
    CREATE TABLE IF NOT EXISTS sicop_vinculos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        recurso TEXT NOT NULL CHECK (recurso IN ('Empleado', 'Vehiculo')),
        ident_clave TEXT NOT NULL,
        identificador TEXT,
        descripcion TEXT,
        accion TEXT NOT NULL CHECK (accion IN ('ASIGNADO', 'IGNORADO')),
        destino TEXT,
        cuil_anterior TEXT,
        nota TEXT,
        creado_por TEXT, created_at TEXT NOT NULL,
        UNIQUE (recurso, ident_clave),
        CHECK (accion = 'IGNORADO' OR destino IS NOT NULL)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sicop_cambios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        importacion_id INTEGER NOT NULL,
        recurso TEXT NOT NULL,
        destino TEXT NOT NULL,
        proyecto_id INTEGER NOT NULL,
        valor_anterior TEXT,
        valor_nuevo TEXT,
        aplicado_por TEXT, aplicado_at TEXT NOT NULL,
        revertido_por TEXT, revertido_at TEXT,
        FOREIGN KEY (importacion_id) REFERENCES sicop_importaciones (id) ON DELETE CASCADE
    )
    """,
)


class SicopError(Exception):
    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status
        self.mensaje = mensaje


def migrar(conn):
    for sentencia in DDL:
        conn.execute(sentencia)


def _ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def fold(texto):
    """Mayúsculas, sin tildes y con los espacios colapsados."""
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().upper()


def clave_ident(texto):
    """Identificador comparable: solo letras y números, en mayúsculas (CUIL sin guiones, dominio sin espacios)."""
    return re.sub(r"[^A-Z0-9]", "", fold(texto))


def cuil_valido(cuil):
    d = re.sub(r"\D", "", str(cuil or ""))
    if len(d) != 11:
        return False
    v = 11 - sum(int(a) * b for a, b in zip(d[:10], (5, 4, 3, 2, 7, 6, 5, 4, 3, 2))) % 11
    v = 0 if v == 11 else 9 if v == 10 else v
    return v == int(d[10])


def clave_dni(texto):
    """DNI comparable (sin ceros a la izquierda) si el identificador es un DNI de 6 a 8 dígitos; si no, None."""
    d = re.sub(r"\D", "", str(texto or ""))
    return str(int(d)) if 6 <= len(d) <= 8 and d == clave_ident(texto) else None


_RE_PERIODO = re.compile(r"^(.*?)[\s.,:]*\bPer[ií]odo\s*:\s*(.+)$", re.I)
_RE_CUOTA = re.compile(r"^(.*?)\s*-\s*Cuota\s*N(?:ro|°|º)?\.?\s*:?\s*(\d+)\s*$", re.I)
_RE_MES = re.compile(r"^(.*?)\s*\(\s*((?:%s)(?:\s+\d{4})?)\s*\)\s*$" % "|".join(MESES), re.I)


def separar_item(item):
    """«Pago de Haberes. Periodo: 2026-10» → («Pago de Haberes», «2026-10»); «Seguro R.C/Técnico - Cuota Nro:5» →
    («Seguro R.C/Técnico», «Cuota 5»); «Formulario 931 - DDJJ (Octubre)» → («Formulario 931 - DDJJ», «Octubre»).
    El tipo es la clave de configuración; el período cambia cada mes."""
    texto = re.sub(r"\s+", " ", str(item or "")).strip()
    m = _RE_PERIODO.match(texto)
    if m:
        return m.group(1).strip(" .,:-"), m.group(2).strip()
    m = _RE_CUOTA.match(texto)
    if m:
        return m.group(1).strip(" .,:-"), f"Cuota {int(m.group(2))}"
    m = _RE_MES.match(texto)
    if m:
        return m.group(1).strip(" .,:-"), m.group(2).strip().capitalize()
    return texto.strip(" .,:-"), None


def _estado_motivo(motivo):
    m = fold(motivo)
    if m in ("VENCIDO", "VENCIDA"):
        return "VENCIDO"
    if m == "A VENCER":
        return "VIGENTE"
    if m == "FALTA FECHA":
        return "FALTA"
    return "OTRO"


def _fecha(valor):
    if valor in (None, ""):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(texto[:10], formato).date()
        except ValueError:
            continue
    return "INVALIDA"


def _texto(valor):
    """Celda como texto; los números enteros que Excel guarda como 26751420.0 quedan sin decimales."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor if valor is not None else "").strip()


# ------------------------------------------------------------------------------------------------ lectura del Excel
def leer_excel(contenido):
    """Reconoce el formato y devuelve {sistema, alcance, origen, actualizado, periodo, datos}. datos: filas con recurso,
    descripcion, identificador, item, fecha y motivo."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception:
        raise SicopError(422, "El archivo no es un Excel válido (.xlsx).")
    filas = list(wb.worksheets[0].iter_rows(values_only=True))
    encabezados = [[fold(c) for c in (f or ())] for f in filas[:15]]
    if len(filas) >= 4 and {"RECURSO", "IDENTIFICADOR", "ITEM", "FECHA", "MOTIVO"} <= set(encabezados[3]):
        return _leer_sicop(filas)
    for i, enc in enumerate(encabezados):
        if "FECHA DE VENCIMIENTO" in enc and "REQUISITO" in enc:
            return _leer_minexus(filas, i)
    if encabezados and encabezados[0] and encabezados[0][0] == "PROXIMOS VENCIMIENTOS":
        return _leer_minexus(filas, None)   # semana sin vencimientos: puede venir sin la tabla
    raise SicopError(422, "No se reconoce el formato. Se espera el «Estado de Situación» de SICOP o los «Próximos "
                          "vencimientos» de MINEXUS, tal como los exporta cada sistema.")


def _leer_sicop(filas):
    meta = {fold(f[0]).rstrip(":"): (f[1] if len(f) > 1 else None) for f in filas[:3] if f and f[0]}
    encabezado = [fold(c) for c in filas[3]]
    esperadas = {"RECURSO": "recurso", "DESCRIPCION": "descripcion", "IDENTIFICADOR": "identificador",
                 "ITEM": "item", "FECHA": "fecha", "MOTIVO": "motivo"}
    falta = [n.title() for n in esperadas if n not in encabezado]
    if falta:
        raise SicopError(422, f"Falta la columna «{falta[0]}» en la fila 4 del Estado de Situación de SICOP.")
    indices = {campo: encabezado.index(nombre) for nombre, campo in esperadas.items()}
    datos = [{campo: f[i] if i < len(f) else None for campo, i in indices.items()}
             for f in filas[4:] if f and any(v not in (None, "") for v in f)]
    return {"sistema": "SICOP", "alcance": "ESTADO", "origen": _texto(meta.get("EMPRESA")),
            "actualizado": _texto(meta.get("ULTIMA ACTUALIZACION")), "periodo": None, "datos": datos}


def _leer_minexus(filas, fila_encabezado):
    """Próximos vencimientos de MINEXUS: arriba «Clave: valor» en una celda (Proveedor, Orden de compra, Período,
    Generado el); después Fecha de vencimiento | Día | Requisito | Recurso | DNI | Dominio. Con DNI es una persona, con
    dominio un vehículo y sin ninguno de los dos, un documento del proveedor (el que figura arriba: SMG).
    fila_encabezado None: archivo sin tabla (ningún vencimiento en el período)."""
    meta = {}
    for f in filas[:fila_encabezado if fila_encabezado is not None else 15]:
        celda = _texto(f[0]) if f else ""
        if ":" in celda:
            clave, valor = celda.split(":", 1)
            meta[fold(clave)] = valor.strip()
    proveedor = meta.get("PROVEEDOR", "")
    cuit = re.search(r"CUIT\s*:?\s*([\d-]+)", proveedor, re.I)
    prov_nombre = re.split(r"\s*[·•|–—]\s*|\s+CUIT", proveedor, maxsplit=1, flags=re.I)[0].strip() or "Proveedor"
    prov_ident = cuit.group(1) if cuit else ""
    oc = meta.get("ORDEN DE COMPRA", "")
    salida = {"sistema": "MINEXUS", "alcance": "PROXIMOS", "origen": f"OC {oc}" if oc else "",
              "actualizado": meta.get("GENERADO EL", ""), "periodo": meta.get("PERIODO", "") or None, "datos": []}
    if fila_encabezado is None:
        return salida
    encabezado = [fold(c) for c in filas[fila_encabezado]]
    columnas = {"FECHA DE VENCIMIENTO": "fecha", "REQUISITO": "item", "RECURSO": "descripcion", "DNI": "dni",
                "DOMINIO": "dominio"}
    falta = [n.title() for n in columnas if n not in encabezado]
    if falta:
        raise SicopError(422, f"Falta la columna «{falta[0]}» en los Próximos vencimientos de MINEXUS.")
    indices = {campo: encabezado.index(nombre) for nombre, campo in columnas.items()}
    datos = salida["datos"]
    for f in filas[fila_encabezado + 1:]:
        if not f or not any(v not in (None, "") for v in f):
            continue
        v = {campo: f[i] if i < len(f) else None for campo, i in indices.items()}
        dni, dominio = _texto(v["dni"]), _texto(v["dominio"])
        if dni or dominio:
            recurso, ident, desc = ("Empleado", dni, _texto(v["descripcion"])) if dni else ("Vehiculo", dominio, _texto(v["descripcion"]))
        else:
            recurso, ident, desc = "Proveedor", prov_ident, prov_nombre
        datos.append({"recurso": recurso, "descripcion": desc, "identificador": ident,
                      "item": v["item"], "fecha": v["fecha"], "motivo": ""})
    return salida


def _normalizar_fila(f):
    tipo, periodo = separar_item(f.get("item"))
    fecha = _fecha(f.get("fecha"))
    anomalia = None
    if fecha == "INVALIDA":
        anomalia, fecha = f"Fecha ilegible: {f.get('fecha')}", None
    elif fecha and fecha.year <= ANIO_FECHA_INVALIDA:
        anomalia, fecha = f"Fecha fuera de rango: {fecha.strftime('%d/%m/%Y')}", None
    return {
        "recurso": str(f.get("recurso") or "").strip(),
        "descripcion": str(f.get("descripcion") or "").strip(),
        "identificador": _texto(f.get("identificador")),
        "ident_clave": clave_ident(_texto(f.get("identificador"))),
        "item": str(f.get("item") or "").strip(),
        "tipo_clave": fold(tipo),
        "tipo": tipo,
        "periodo": periodo,
        "fecha": fecha.isoformat() if fecha else None,
        "motivo": str(f.get("motivo") or "").strip(),
        "estado": _estado_motivo(f.get("motivo")),
        "anomalia": anomalia,
    }


def _criterio_por_defecto(tipo_clave):
    if any(p in tipo_clave for p in ALTERNATIVOS_POR_DEFECTO):
        return "ALTERNATIVO"
    return "CONDICIONANTE" if any(p in tipo_clave for p in CONDICIONANTES_POR_DEFECTO) else "OBLIGATORIO"


def _leer_normalizado(contenido):
    leido = leer_excel(contenido)
    filas = [_normalizar_fila(f) for f in leido["datos"]]
    filas = [f for f in filas if f["recurso"] in TIPOS_VENCIMIENTO]
    # El período entra en la huella: dos semanas seguidas sin vencimientos son dos importaciones distintas.
    huella = hashlib.sha256(repr((leido["sistema"], leido["alcance"], leido["periodo"] or "", sorted(
        (f["recurso"], f["ident_clave"], f["item"], f["fecha"] or "", f["motivo"]) for f in filas))).encode()).hexdigest()
    return leido, filas, huella


def _proyectos(conn):
    return [dict(r) for r in conn.execute(
        "SELECT id, nombre, clave, COALESCE(activo, 1) AS activo FROM proyectos_habilitacion ORDER BY nombre").fetchall()]


def proponer_proyecto(conn, sistema, origen):
    """Propuesta (la decide la persona): el proyecto de la última importación del mismo sistema y origen; si no hay,
    el único proyecto cuya clave, nombre o iniciales aparecen en el origen (Minera Exar → Exar, Sales de Jujuy → SDJ)."""
    fila = conn.execute("SELECT proyecto_id FROM sicop_importaciones WHERE sistema = ? AND COALESCE(origen, '') = ? "
                        "ORDER BY id DESC LIMIT 1", (sistema, origen or "")).fetchone()
    if fila:
        return fila["proyecto_id"]
    texto = fold(origen)
    if not texto:
        return None
    palabras = re.findall(r"[A-Z0-9]+", texto)
    # Sin letras sueltas ni la forma societaria: «SALES DE JUJUY S.A.» → SDJ.
    iniciales = "".join(p[0] for p in palabras if len(p) > 1 and p not in ("SA", "SRL", "SAS", "SAU", "SAIC", "SACIF"))
    candidatos = []
    for p in _proyectos(conn):
        if not p["activo"]:
            continue
        clave, nombre = fold(p["clave"]), fold(p["nombre"])
        if (clave and (clave in palabras or clave == iniciales)) or (nombre and nombre in texto):
            candidatos.append(p["id"])
    return candidatos[0] if len(candidatos) == 1 else None


def revisar_archivo(conn, contenido, archivo):
    """Lo que se va a importar, sin escribir: formato, origen, cantidades y proyecto propuesto."""
    leido, filas, huella = _leer_normalizado(contenido)
    previa = conn.execute(
        """SELECT i.created_at, p.nombre FROM sicop_importaciones i JOIN proyectos_habilitacion p ON p.id = i.proyecto_id
           WHERE i.hash = ? ORDER BY i.id DESC LIMIT 1""", (huella,)).fetchone()
    return {"archivo": archivo, "sistema": leido["sistema"], "alcance": leido["alcance"], "origen": leido["origen"],
            "actualizado": leido["actualizado"], "periodo": leido["periodo"], "filas": len(filas),
            "personas": len({f["ident_clave"] for f in filas if f["recurso"] == "Empleado"}),
            "vehiculos": len({f["ident_clave"] for f in filas if f["recurso"] == "Vehiculo"}),
            "proveedor": sum(1 for f in filas if f["recurso"] == "Proveedor"),
            "proyecto_id": proponer_proyecto(conn, leido["sistema"], leido["origen"]),
            "ya_importado": {"created_at": previa["created_at"], "proyecto": previa["nombre"]} if previa else None}


def _validar_proyecto(conn, proyecto_id):
    if proyecto_id in (None, ""):
        return None
    fila = conn.execute("SELECT id, nombre, clave FROM proyectos_habilitacion WHERE id = ?", (int(proyecto_id),)).fetchone()
    if not fila:
        raise SicopError(404, "Proyecto no encontrado.")
    return dict(fila)


def _alta_documentos(conn, proyecto_id, importacion_id):
    """Documentos del Estado de Situación que el proyecto todavía no tiene: entran con el criterio por defecto."""
    nuevos = 0
    for r in conn.execute("SELECT DISTINCT recurso, tipo_clave, tipo FROM sicop_filas WHERE importacion_id = ? "
                          "AND recurso IN ('Empleado', 'Vehiculo')", (importacion_id,)).fetchall():
        cur = conn.execute(
            "INSERT OR IGNORE INTO sicop_documentos (proyecto_id, recurso, tipo_clave, tipo, criterio) VALUES (?, ?, ?, ?, ?)",
            (proyecto_id, r["recurso"], r["tipo_clave"], r["tipo"], _criterio_por_defecto(r["tipo_clave"])))
        nuevos += cur.rowcount
    return nuevos


def importar(conn, contenido, archivo, usuario, proyecto_id):
    leido, filas, huella = _leer_normalizado(contenido)
    proyecto = _validar_proyecto(conn, proyecto_id)
    if not proyecto:
        raise SicopError(422, f"Elegí el proyecto al que corresponde {archivo}.")
    base = {"archivo": archivo, "proyecto_id": proyecto["id"], "proyecto": proyecto["nombre"], "sistema": leido["sistema"],
            "alcance": leido["alcance"], "filas": len(filas), "actualizado": leido["actualizado"]}
    ultima = conn.execute("SELECT id, hash FROM sicop_importaciones WHERE proyecto_id = ? AND alcance = ? "
                          "ORDER BY id DESC LIMIT 1", (proyecto["id"], leido["alcance"])).fetchone()
    if ultima and ultima["hash"] == huella:
        return base | {"repetido": True, "importacion_id": ultima["id"]}
    cur = conn.execute(
        "INSERT INTO sicop_importaciones (proyecto_id, sistema, alcance, origen, archivo, actualizado, periodo, hash, filas, "
        "importado_por, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (proyecto["id"], leido["sistema"], leido["alcance"], leido["origen"], archivo, leido["actualizado"], leido["periodo"],
         huella, len(filas), usuario, _ahora()))
    imp_id = cur.lastrowid
    conn.executemany(
        "INSERT INTO sicop_filas (importacion_id, recurso, descripcion, identificador, ident_clave, item, tipo_clave, tipo, "
        "periodo, fecha, motivo, estado, anomalia) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(imp_id, f["recurso"], f["descripcion"], f["identificador"], f["ident_clave"], f["item"], f["tipo_clave"], f["tipo"],
          f["periodo"], f["fecha"], f["motivo"], f["estado"], f["anomalia"]) for f in filas])
    nuevos = _alta_documentos(conn, proyecto["id"], imp_id) if leido["alcance"] == "ESTADO" else 0
    return base | {"repetido": False, "importacion_id": imp_id, "documentos_nuevos": nuevos}


def cambiar_proyecto_importacion(conn, importacion_id, proyecto_id):
    """Corrige el proyecto elegido al importar. No se puede si la importación ya se aplicó (primero hay que deshacer)."""
    imp = conn.execute("SELECT * FROM sicop_importaciones WHERE id = ?", (importacion_id,)).fetchone()
    if not imp:
        raise SicopError(404, "Importación no encontrada.")
    proyecto = _validar_proyecto(conn, proyecto_id)
    if not proyecto:
        raise SicopError(422, "Elegí el proyecto.")
    if imp["aplicada_at"] or conn.execute("SELECT 1 FROM sicop_cambios WHERE importacion_id = ? AND revertido_at IS NULL",
                                          (importacion_id,)).fetchone():
        raise SicopError(409, "Esta importación ya se aplicó al sistema: deshacé la aplicación antes de cambiarla de proyecto.")
    conn.execute("UPDATE sicop_importaciones SET proyecto_id = ? WHERE id = ?", (proyecto["id"], importacion_id))
    if imp["alcance"] == "ESTADO":
        _alta_documentos(conn, proyecto["id"], importacion_id)
    return {"ok": True}


# ------------------------------------------------------------------------------------------------ conciliación
def _estado_fecha(fecha_iso, hoy):
    if not fecha_iso:
        return None
    f = date.fromisoformat(fecha_iso)
    if f < hoy:
        return "VENCIDO"
    if (f - hoy).days <= DIAS_POR_VENCER:
        return "POR_VENCER"
    return "VIGENTE"


def calcular_habilitacion(docs, criterios, hoy):
    """docs: filas de un recurso en un proyecto. criterios: {tipo_clave: criterio}.
    Devuelve estado (VIGENTE / POR_VENCER / VENCIDO / SIN_HABILITACION), vencimiento, faltantes y avisos."""
    obligatorios, condicionantes, alternativos = [], [], []
    for d in docs:
        criterio = criterios.get(d["tipo_clave"], _criterio_por_defecto(d["tipo_clave"]))
        if criterio == "OBLIGATORIO":
            obligatorios.append(d)
        elif criterio == "CONDICIONANTE":
            condicionantes.append(d)
        elif criterio == "ALTERNATIVO":
            alternativos.append(d)
    nombre = lambda d: d["tipo"] + (f" ({d['periodo']})" if d["periodo"] else "")  # noqa: E731
    faltantes = [nombre(d) for d in obligatorios if not d["fecha"]]
    if alternativos:
        # «Alcanza con uno»: cuenta el de fecha más lejana; los demás del grupo no bloquean ni vencen.
        con_fecha = [d for d in alternativos if d["fecha"]]
        if con_fecha:
            obligatorios.append(max(con_fecha, key=lambda d: d["fecha"]))
        else:
            obligatorios.append(alternativos[0])
            faltantes.append(" o ".join(sorted({nombre(d) for d in alternativos})))
    fechas = [d["fecha"] for d in obligatorios if d["fecha"]]
    con_vencimiento = [f for f in fechas if int(f[:4]) < ANIO_SIN_VENCIMIENTO]
    vencimiento = min(con_vencimiento or fechas) if fechas else None
    primero = None
    if vencimiento:
        primero = next((nombre(d) for d in obligatorios if d["fecha"] == vencimiento), None)
    avisos = []
    for d in condicionantes:
        est = "FALTA" if not d["fecha"] else _estado_fecha(d["fecha"], hoy)
        if est in ("FALTA", "VENCIDO", "POR_VENCER"):
            avisos.append({"documento": nombre(d), "estado": est, "fecha": d["fecha"]})
    if not obligatorios:
        estado, motivo = "SIN_HABILITACION", "No tiene documentos obligatorios en el archivo"
    elif faltantes:
        estado, motivo = "SIN_HABILITACION", "Falta " + ", ".join(faltantes)
    else:
        estado, motivo = _estado_fecha(vencimiento, hoy), None
    return {"estado": estado, "vencimiento": None if faltantes else vencimiento, "documento_vence": None if faltantes else primero,
            "faltantes": faltantes, "avisos": avisos, "motivo": motivo,
            "anomalias": [f"{nombre(d)}: {d['anomalia']}" for d in docs if d.get("anomalia")]}


def _ultimas_importaciones(conn):
    """{(proyecto_id, alcance): última importación}."""
    return {(r["proyecto_id"], r["alcance"]): dict(r) for r in conn.execute(
        """SELECT i.* FROM sicop_importaciones i
           WHERE i.id = (SELECT MAX(id) FROM sicop_importaciones x WHERE x.proyecto_id = i.proyecto_id
                         AND x.alcance = i.alcance)""").fetchall()}


def _indices_sistema(conn):
    personas = [dict(r) for r in conn.execute("SELECT legajo, nombre, cuil, activo FROM personal").fetchall()]
    por_cuil, por_dni = {}, {}
    for p in personas:
        p["activo_bool"] = fold(p["activo"] or "ACTIVO") == "ACTIVO"
        c = re.sub(r"\D", "", str(p["cuil"] or ""))
        if c:
            por_cuil.setdefault(c, []).append(p)
        if len(c) == 11:
            por_dni.setdefault(str(int(c[2:10])), []).append(p)
    vehiculos = [dict(r) for r in conn.execute(
        "SELECT codigo, marca, modelo, tipo, dominio, chasis, motor, COALESCE(activo, 'SI') AS activo FROM vehiculos").fetchall()]
    por_ident = {}
    for v in vehiculos:
        v["activo_bool"] = fold(v["activo"]) != "NO"
        for campo in ("dominio", "chasis", "motor", "codigo"):
            k = clave_ident(v.get(campo))
            if len(k) >= 4 and v not in por_ident.setdefault(k, []):
                por_ident[k].append(v)
    return {"personas": {p["legajo"]: p for p in personas}, "por_cuil": por_cuil, "por_dni": por_dni,
            "vehiculos": {v["codigo"]: v for v in vehiculos}, "por_ident": por_ident}


def _sugerencias_persona(nombre_origen, personas, limite=3):
    """Candidatos por nombre, SOLO como sugerencia para que la persona elija.
    «APELLIDO, NOMBRES» (SICOP): comparte todo el apellido y al menos un nombre.
    Sin coma (MINEXUS pone «NOMBRES APELLIDO»): comparte la última palabra (el apellido) y al menos otra más."""
    sz = lambda t: t.replace("Z", "S")  # noqa: E731  GONZALES / GONZALEZ
    texto = fold(nombre_origen)
    candidatos = []
    if "," in texto:
        apellidos, nombres = texto.split(",", 1)
        apellidos = {sz(t) for t in apellidos.split()}
        nombres = {sz(t) for t in nombres.split() if len(t) > 2}
        coincide = lambda tokens: bool(apellidos) and apellidos <= tokens and bool(nombres & tokens)  # noqa: E731
    else:
        lista = [sz(t) for t in texto.split() if len(t) > 2]
        ultima, palabras = (lista[-1] if lista else None), set(lista)
        coincide = lambda tokens: ultima in tokens and len(palabras & tokens) >= 2  # noqa: E731
    for p in personas.values():
        if coincide({sz(t) for t in fold(p["nombre"]).replace(",", " ").split()}):
            candidatos.append({"legajo": p["legajo"], "nombre": p["nombre"], "cuil": p["cuil"], "activo": p["activo"]})
    return candidatos[:limite]


def _conciliar(idx, vinculos, recurso, ident, descripcion):
    """Busca un identificador del archivo en el sistema. Devuelve (conciliacion, destino, candidatos, vinculo)."""
    vinc = vinculos.get((recurso, ident))
    if vinc and vinc["accion"] == "IGNORADO":
        return "IGNORADO", None, [], vinc
    destino, tipo, candidatos = None, None, []
    if vinc:
        destino = (idx["personas"] if recurso == "Empleado" else idx["vehiculos"]).get(vinc["destino"])
        tipo = None if destino else "VINCULO_ROTO"
    else:
        if recurso == "Empleado":
            dni = clave_dni(ident)
            encontrados = idx["por_dni"].get(dni, []) if dni else idx["por_cuil"].get(re.sub(r"\D", "", ident), [])
        else:
            encontrados = idx["por_ident"].get(ident, [])
        if len(encontrados) == 1:
            destino = encontrados[0]
        elif len(encontrados) > 1:
            tipo, candidatos = "DUPLICADO", encontrados
        else:
            tipo = "NO_ENCONTRADO"
            if recurso == "Empleado":
                candidatos = _sugerencias_persona(descripcion, idx["personas"])
    if destino and not destino["activo_bool"]:
        tipo = "INACTIVO"
    return tipo or "OK", destino, candidatos, vinc


def _datos_destino(conn, recurso, ident, destino, proyecto, actuales_hab):
    """Lo que tiene hoy el sistema para el registro conciliado, en el proyecto."""
    if not destino:
        return {}
    if recurso == "Empleado":
        datos = {"legajo": destino["legajo"], "nombre_sistema": destino["nombre"], "cuil_sistema": destino["cuil"],
                 "activo_sistema": destino["activo"] or "ACTIVO",
                 "vencimiento_sistema": actuales_hab.get((destino["legajo"], proyecto["id"]))}
        if len(ident) == 11 and re.sub(r"\D", "", str(destino["cuil"] or "")) != ident:
            datos["cuil_distinto"] = True
        return datos
    datos = {"codigo": destino["codigo"], "nombre_sistema": " ".join(x for x in (destino["marca"], destino["modelo"]) if x),
             "dominio_sistema": destino["dominio"], "activo_sistema": destino["activo"]}
    columna = proyecto.get("columna")
    if columna:
        fila = conn.execute(f"SELECT habilitacion_{columna} AS h FROM vehiculos WHERE codigo = ?",
                            (destino["codigo"],)).fetchone()
        datos["habilitacion_sistema"] = fila["h"] if fila else None
    return datos


def _inconsistencia(tipo, recurso, proyecto, fila, candidatos, vinc):
    return {"tipo": tipo, "recurso": recurso, "proyecto_id": proyecto["id"], "proyecto": proyecto["nombre"],
            "identificador": fila["identificador"], "ident_clave": fila["ident_clave"], "descripcion": fila["descripcion"],
            "es_dni": recurso == "Empleado" and clave_dni(fila["ident_clave"]) is not None,
            "cuil_valido": cuil_valido(fila["ident_clave"]) if recurso == "Empleado" else None,
            "destino": fila.get("legajo") or fila.get("codigo"), "nombre_sistema": fila.get("nombre_sistema"),
            "vinculo_id": vinc["id"] if vinc else None,
            "candidatos": [{k: c.get(k) for k in ("legajo", "codigo", "nombre", "cuil", "marca", "modelo", "dominio", "activo")}
                           for c in candidatos]}


def conciliacion(conn, hoy=None):
    """Todo lo que muestra la pantalla: proyectos con sus últimas importaciones, estado de cada persona y vehículo,
    próximos vencimientos e inconsistencias."""
    hoy = hoy or date.today()
    ultimas = _ultimas_importaciones(conn)
    idx = _indices_sistema(conn)
    vinculos = {(r["recurso"], r["ident_clave"]): dict(r) for r in conn.execute("SELECT * FROM sicop_vinculos").fetchall()}
    actuales_hab = {(r["legajo"], r["proyecto_id"]): r["fecha_vencimiento"] for r in conn.execute(
        "SELECT legajo, proyecto_id, fecha_vencimiento FROM personal_habilitaciones").fetchall()}

    proyectos, filas_personas, filas_vehiculos, inconsistencias = [], [], [], []
    grupos_venc = {}
    for proyecto in _proyectos(conn):
        est, prox = ultimas.get((proyecto["id"], "ESTADO")), ultimas.get((proyecto["id"], "PROXIMOS"))
        if not est and not prox:
            continue
        proyecto.update(estado_imp=est, proximos_imp=prox, columna=_columna_segura(proyecto["clave"], conn))
        criterios = {r["tipo_clave"]: r["criterio"] for r in conn.execute(
            "SELECT tipo_clave, criterio FROM sicop_documentos WHERE proyecto_id = ?", (proyecto["id"],)).fetchall()}
        proyecto["documentos"] = [dict(r) for r in conn.execute(
            "SELECT id, recurso, tipo, tipo_clave, criterio FROM sicop_documentos WHERE proyecto_id = ? ORDER BY recurso, tipo",
            (proyecto["id"],)).fetchall()]
        proyectos.append(proyecto)
        uso_docs = {}
        if est:
            grupos = {}
            for r in conn.execute("SELECT * FROM sicop_filas WHERE importacion_id = ? AND recurso IN ('Empleado', 'Vehiculo') "
                                  "ORDER BY id", (est["id"],)).fetchall():
                grupos.setdefault((r["recurso"], r["ident_clave"]), []).append(dict(r))
            for (recurso, ident), docs in grupos.items():
                hab = calcular_habilitacion(docs, criterios, hoy)
                for d in docs:
                    u = uso_docs.setdefault((recurso, d["tipo_clave"]), {"recursos": set(), "faltan": set()})
                    u["recursos"].add(ident)
                    if not d["fecha"]:
                        u["faltan"].add(ident)
                base = {"proyecto_id": proyecto["id"], "proyecto": proyecto["nombre"], "origen": est["origen"],
                        "sistema": est["sistema"], "recurso": recurso, "identificador": docs[0]["identificador"],
                        "ident_clave": ident, "descripcion": docs[0]["descripcion"],
                        "documentos": [{k: d[k] for k in ("item", "tipo", "periodo", "fecha", "motivo", "estado", "anomalia")}
                                       | {"criterio": criterios.get(d["tipo_clave"], _criterio_por_defecto(d["tipo_clave"]))}
                                       for d in docs], **hab}
                conc, destino, candidatos, vinc = _conciliar(idx, vinculos, recurso, ident, base["descripcion"])
                base.update(conciliacion=conc, vinculo_id=vinc["id"] if vinc else None, vinculo_manual=bool(vinc),
                            **_datos_destino(conn, recurso, ident, destino, proyecto, actuales_hab))
                if conc not in ("OK", "IGNORADO"):
                    inconsistencias.append(_inconsistencia(conc, recurso, proyecto, base, candidatos, vinc))
                (filas_personas if recurso == "Empleado" else filas_vehiculos).append(base)
                _sumar_vencimientos(grupos_venc, base, est["sistema"], _docs_a_vigilar(docs, criterios, hoy), hoy)
            proveedores = {}
            for r in conn.execute("SELECT * FROM sicop_filas WHERE importacion_id = ? AND recurso = 'Proveedor' ORDER BY id",
                                  (est["id"],)).fetchall():
                proveedores.setdefault(r["ident_clave"] or fold(r["descripcion"]), []).append(dict(r))
            for docs in proveedores.values():
                info = {"proyecto_id": proyecto["id"], "proyecto": proyecto["nombre"], "recurso": "Proveedor",
                        "identificador": docs[0]["identificador"], "ident_clave": docs[0]["ident_clave"],
                        "descripcion": docs[0]["descripcion"]}
                _sumar_vencimientos(grupos_venc, info, est["sistema"], _docs_a_vigilar(docs, None, hoy), hoy)
        for d in proyecto["documentos"]:
            u = uso_docs.get((d["recurso"], d["tipo_clave"]), {"recursos": set(), "faltan": set()})
            d["recursos"], d["faltan"] = len(u["recursos"]), len(u["faltan"])
        proyecto["resumen"] = _resumen(filas_personas, filas_vehiculos, proyecto["id"])
        if prox:
            propios = []
            for r in conn.execute("SELECT * FROM sicop_filas WHERE importacion_id = ? ORDER BY fecha, id",
                                  (prox["id"],)).fetchall():
                r = dict(r)
                fila = {"proyecto_id": proyecto["id"], "proyecto": proyecto["nombre"], "sistema": prox["sistema"],
                        "recurso": r["recurso"], "identificador": r["identificador"], "ident_clave": r["ident_clave"],
                        "descripcion": r["descripcion"], "item": r["item"], "tipo": r["tipo"], "periodo": r["periodo"],
                        "fecha": r["fecha"], "anomalia": r["anomalia"],
                        "estado": _estado_fecha(r["fecha"], hoy) or "FALTA", "conciliacion": None, "alerta": None}
                if r["recurso"] in RECURSOS and r["ident_clave"]:
                    conc, destino, candidatos, vinc = _conciliar(idx, vinculos, r["recurso"], r["ident_clave"], r["descripcion"])
                    fila.update(conciliacion=conc, vinculo_id=vinc["id"] if vinc else None,
                                **_datos_destino(conn, r["recurso"], r["ident_clave"], destino, proyecto, actuales_hab))
                    if conc not in ("OK", "IGNORADO"):
                        inconsistencias.append(_inconsistencia(conc, r["recurso"], proyecto, fila, candidatos, vinc))
                    fila["alerta"] = _alerta_proximo(fila)
                propios.append(fila)
                _sumar_vencimientos(grupos_venc, fila, prox["sistema"], [fila], hoy)
            hasta = _fin_periodo(prox["periodo"])
            proyecto["proximos_desactualizado"] = bool(hasta and hasta < hoy.isoformat())
            proyecto["resumen_proximos"] = {
                "total": len(propios),
                "personas": sum(1 for f in propios if f["recurso"] == "Empleado"),
                "vehiculos": sum(1 for f in propios if f["recurso"] == "Vehiculo"),
                "proveedores": sum(1 for f in propios if f["recurso"] == "Proveedor"),
                "inconsistencias": sum(1 for f in propios if f["conciliacion"] not in (None, "OK", "IGNORADO")),
                "alertas": sum(1 for f in propios if f["alerta"]),
                "vencidos": sum(1 for f in propios if f["estado"] == "VENCIDO")}

    # Un mismo identificador inconsistente en dos proyectos (o en los dos tipos de archivo) se muestra una sola vez:
    # el vínculo que lo resuelve es global.
    unicas = {}
    for inc in inconsistencias:
        k = (inc["tipo"], inc["recurso"], inc["ident_clave"])
        if k in unicas:
            if inc["proyecto"] not in unicas[k]["proyectos"]:
                unicas[k]["proyectos"].append(inc["proyecto"])
        else:
            unicas[k] = inc | {"proyectos": [inc["proyecto"]]}
    return {"hoy": hoy.isoformat(), "proyectos": proyectos, "personas": filas_personas, "vehiculos": filas_vehiculos,
            "vencimientos": _cerrar_vencimientos(grupos_venc), "dias_por_vencer": DIAS_POR_VENCER, "dias_semana": DIAS_SEMANA,
            "inconsistencias": list(unicas.values()),
            "vinculos": sorted(vinculos.values(), key=lambda v: v["created_at"], reverse=True),
            "todos_los_proyectos": [p for p in _proyectos(conn) if p["activo"]]}


# ------------------------------------------------------------------------------------------------ vencimientos
# Tablero de vencimientos: un renglón por persona / vehículo / proveedor y proyecto, con los documentos vencidos o que vencen
# pronto. Del Estado de Situación (SICOP) entran los que vencen dentro de DIAS_POR_VENCER; de los Próximos vencimientos
# (MINEXUS), todo lo que trae el archivo. Cuentan en los indicadores los registros cargados y activos en SMG y los
# proveedores; lo que no está en SMG o está de baja se muestra aparte (se resuelve en Inconsistencias).
_CAMPOS_VENC = ("proyecto_id", "proyecto", "recurso", "identificador", "ident_clave", "descripcion", "conciliacion", "legajo",
                "codigo", "nombre_sistema", "activo_sistema", "vencimiento_sistema", "habilitacion_sistema", "dominio_sistema")
_ORDEN_VENC = {"VENCIDO": 0, "FALTA": 1, "SEMANA": 2, "PROXIMO": 3}


def _estado_venc(fecha_iso, hoy):
    if not fecha_iso:
        return "FALTA"
    dias = (date.fromisoformat(fecha_iso) - hoy).days
    return "VENCIDO" if dias < 0 else "SEMANA" if dias <= DIAS_SEMANA else "PROXIMO"


def _docs_a_vigilar(docs, criterios, hoy):
    """Documentos del Estado de Situación con fecha vencida o dentro de DIAS_POR_VENCER. criterios None (proveedores):
    todos. Personas y vehículos: los que cuentan para la habilitación y los condicionantes; de los «alcanza con uno»,
    solo el que cuenta (el de fecha más lejana)."""
    elegidos, alternativos = [], []
    for d in docs:
        c = "OBLIGATORIO" if criterios is None else criterios.get(d["tipo_clave"], _criterio_por_defecto(d["tipo_clave"]))
        if c == "NO_CONTROLA":
            continue
        (alternativos if c == "ALTERNATIVO" else elegidos).append(d)
    con_fecha = [d for d in alternativos if d["fecha"]]
    if con_fecha:
        elegidos.append(max(con_fecha, key=lambda d: d["fecha"]))
    hasta = (hoy + timedelta(days=DIAS_POR_VENCER)).isoformat()
    return [d for d in elegidos if d["fecha"] and d["fecha"] <= hasta]


def _sumar_vencimientos(grupos, info, sistema, docs, hoy):
    if not docs:
        return
    k = (info["proyecto_id"], info["recurso"], info.get("ident_clave") or fold(info.get("descripcion")))
    g = grupos.get(k)
    if g is None:
        g = grupos[k] = {c: info.get(c) for c in _CAMPOS_VENC} | {"documentos": [], "sistemas": []}
    if sistema not in g["sistemas"]:
        g["sistemas"].append(sistema)
    for d in docs:
        g["documentos"].append({"tipo": d["tipo"], "periodo": d["periodo"], "fecha": d["fecha"], "sistema": sistema,
                                "estado": _estado_venc(d["fecha"], hoy), "alerta": d.get("alerta")})


def _cerrar_vencimientos(grupos):
    salida = []
    for g in grupos.values():
        g["documentos"].sort(key=lambda d: (d["fecha"] or "", d["tipo"]))
        g["estado"] = min((d["estado"] for d in g["documentos"]), key=_ORDEN_VENC.get)
        g["fecha"] = next((d["fecha"] for d in g["documentos"] if d["fecha"]), None)
        g["alerta"] = next((d["alerta"] for d in g["documentos"] if d["alerta"]), None)
        # Cuenta en los indicadores: proveedores y lo que está cargado y activo en SMG.
        g["cargado"] = g["recurso"] == "Proveedor" or g["conciliacion"] == "OK"
        salida.append(g)
    salida.sort(key=lambda g: (_ORDEN_VENC[g["estado"]], g["fecha"] or "", g["proyecto"], g["descripcion"] or ""))
    return salida


def _fin_periodo(periodo):
    """«28/12/2026 – 03/01/2027 (Semana 53)» → '2027-01-03'."""
    fechas = re.findall(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(periodo or ""))
    if not fechas:
        return None
    d, m, a = fechas[-1]
    try:
        return date(int(a), int(m), int(d)).isoformat()
    except ValueError:
        return None


def _alerta_proximo(f):
    """Diferencias entre el vencimiento informado y lo que tiene hoy el sistema (solo registros conciliados)."""
    if f["conciliacion"] != "OK" or not f["fecha"]:
        return None
    if f["recurso"] == "Empleado":
        vs = f.get("vencimiento_sistema")
        if vs and vs > f["fecha"]:
            return f"El sistema tiene la habilitación hasta {vs}, después de este vencimiento."
        if not vs:
            return "El sistema no tiene fecha de habilitación en este proyecto."
    elif f["estado"] == "VENCIDO" and fold(f.get("habilitacion_sistema")) == "SI":
        return "Vencido y el sistema lo tiene habilitado en este proyecto."
    return None


def _resumen(personas, vehiculos, proyecto_id):
    def contar(filas):
        filas = [f for f in filas if f["proyecto_id"] == proyecto_id]
        r = {"total": len(filas), "inconsistencias": sum(1 for f in filas if f["conciliacion"] not in ("OK", "IGNORADO"))}
        for e in ("VIGENTE", "POR_VENCER", "VENCIDO", "SIN_HABILITACION"):
            r[e.lower()] = sum(1 for f in filas if f["estado"] == e and f["conciliacion"] == "OK")
        return r
    return {"personas": contar(personas), "vehiculos": contar(vehiculos)}


def _columna_segura(clave, conn):
    """Sufijo de vehiculos.habilitacion_<clave>: solo si es un nombre seguro y la columna existe (hay cinco fijas)."""
    clave = str(clave or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_]+", clave):
        return None
    if f"habilitacion_{clave}" not in {r[1] for r in conn.execute("PRAGMA table_info(vehiculos)").fetchall()}:
        return None
    return clave


def importaciones(conn, limite=30):
    """Historial reciente, para corregir el proyecto elegido al importar."""
    return [dict(r) for r in conn.execute(
        """SELECT i.id, i.proyecto_id, p.nombre AS proyecto, i.sistema, i.alcance, i.origen, i.archivo, i.actualizado,
                  i.periodo, i.filas, i.importado_por, i.created_at, i.aplicada_at,
                  EXISTS (SELECT 1 FROM sicop_cambios c WHERE c.importacion_id = i.id AND c.revertido_at IS NULL) AS con_cambios
           FROM sicop_importaciones i LEFT JOIN proyectos_habilitacion p ON p.id = i.proyecto_id
           ORDER BY i.id DESC LIMIT ?""", (limite,)).fetchall()]


# ------------------------------------------------------------------------------------------------ configuración
def cambiar_criterio(conn, documento_id, criterio, usuario):
    criterio = str(criterio or "").upper()
    if criterio not in CRITERIOS:
        raise SicopError(422, "Criterio inválido: OBLIGATORIO, ALTERNATIVO, CONDICIONANTE o NO_CONTROLA.")
    cur = conn.execute("UPDATE sicop_documentos SET criterio = ?, updated_by = ?, updated_at = ? WHERE id = ?",
                       (criterio, usuario, _ahora(), documento_id))
    if not cur.rowcount:
        raise SicopError(404, "Documento no encontrado.")
    return {"ok": True}


# ------------------------------------------------------------------------------------------------ inconsistencias
def vincular(conn, datos, usuario):
    """Resuelve una inconsistencia: accion ASIGNADO (destino = legajo o código de vehículo) o IGNORADO.
    corregir_cuil: además reemplaza el CUIL del legajo por el del archivo (solo un CUIL válido que ningún otro legajo
    tenga; un DNI no alcanza para armar un CUIL)."""
    recurso = str(datos.get("recurso") or "")
    if recurso not in RECURSOS:
        raise SicopError(422, "Recurso inválido.")
    identificador = str(datos.get("identificador") or "").strip()
    ident = clave_ident(identificador)
    if not ident:
        raise SicopError(422, "Falta el identificador del archivo.")
    accion = str(datos.get("accion") or "").upper()
    if accion not in ("ASIGNADO", "IGNORADO"):
        raise SicopError(422, "Acción inválida.")
    destino = str(datos.get("destino") or "").strip() or None
    cuil_anterior = None
    if accion == "ASIGNADO":
        if not destino:
            raise SicopError(422, "Elegí a quién corresponde.")
        if recurso == "Empleado":
            fila = conn.execute("SELECT legajo, cuil, raw_json FROM personal WHERE legajo = ?", (destino,)).fetchone()
            if not fila:
                raise SicopError(404, f"No existe el legajo {destino}.")
            if datos.get("corregir_cuil"):
                if not cuil_valido(ident):
                    raise SicopError(422, f"{identificador} no es un CUIL válido: no se puede copiar al legajo. "
                                          "Si es un error del sistema del cliente, hay que reclamarlo allí.")
                otro = [r["legajo"] for r in conn.execute("SELECT legajo, cuil FROM personal WHERE legajo <> ?", (destino,))
                        if re.sub(r"\D", "", str(r["cuil"] or "")) == ident]
                if otro:
                    raise SicopError(409, f"El CUIL {ident} ya lo tiene el legajo {', '.join(otro)}. Corregí ese legajo primero.")
                cuil_anterior = fila["cuil"] or ""
                _set_cuil(conn, destino, ident, fila["raw_json"])
        else:
            if not conn.execute("SELECT 1 FROM vehiculos WHERE codigo = ?", (destino,)).fetchone():
                raise SicopError(404, f"No existe el vehículo {destino}.")
    else:
        destino = None
    conn.execute(
        """INSERT INTO sicop_vinculos (recurso, ident_clave, identificador, descripcion, accion, destino, cuil_anterior, nota,
                                       creado_por, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (recurso, ident_clave) DO UPDATE SET accion = excluded.accion, destino = excluded.destino,
               identificador = excluded.identificador, descripcion = excluded.descripcion,
               cuil_anterior = COALESCE(excluded.cuil_anterior, sicop_vinculos.cuil_anterior), nota = excluded.nota,
               creado_por = excluded.creado_por, created_at = excluded.created_at""",
        (recurso, ident, identificador, str(datos.get("descripcion") or "")[:200], accion, destino, cuil_anterior,
         str(datos.get("nota") or "")[:500] or None, usuario, _ahora()))
    return {"ok": True, "cuil_corregido": cuil_anterior is not None}


def _set_cuil(conn, legajo, cuil, raw_json):
    import json
    try:
        base = json.loads(raw_json or "{}")
    except ValueError:
        base = {}
    base["cuil"] = cuil
    conn.execute("UPDATE personal SET cuil = ?, raw_json = ? WHERE legajo = ?",
                 (cuil, json.dumps(base, ensure_ascii=False), legajo))


def quitar_vinculo(conn, vinculo_id):
    """Vuelve la inconsistencia a pendiente. Si al vincular se corrigió un CUIL, se restituye el anterior."""
    v = conn.execute("SELECT * FROM sicop_vinculos WHERE id = ?", (vinculo_id,)).fetchone()
    if not v:
        raise SicopError(404, "Vínculo no encontrado.")
    restituido = False
    if v["cuil_anterior"] is not None and v["destino"]:
        fila = conn.execute("SELECT cuil, raw_json FROM personal WHERE legajo = ?", (v["destino"],)).fetchone()
        if fila and re.sub(r"\D", "", str(fila["cuil"] or "")) == v["ident_clave"]:
            _set_cuil(conn, v["destino"], v["cuil_anterior"] or None, fila["raw_json"])
            restituido = True
    conn.execute("DELETE FROM sicop_vinculos WHERE id = ?", (vinculo_id,))
    return {"ok": True, "cuil_restituido": restituido}


# ------------------------------------------------------------------------------------------------ aplicar / deshacer
def plan_aplicacion(conn, proyecto_id, hoy=None):
    """Lo que cambiaría en el sistema al aplicar el proyecto (no escribe).

    Estado de Situación (SICOP): fija la habilitación calculada (fecha en personal, SI / NO en vehículos).
    Próximos vencimientos (MINEXUS): solo puede acortar, nunca alargar ni crear. A una persona con habilitación hasta una
    fecha posterior al vencimiento informado se le adelanta a ese vencimiento; a un vehículo con un vencimiento ya pasado
    que figura SI se le pone NO. Se usa si es más reciente que el Estado de Situación y su período no pasó."""
    hoy = hoy or date.today()
    datos = conciliacion(conn, hoy)
    proyecto = next((p for p in datos["proyectos"] if p["id"] == proyecto_id), None)
    est = proyecto["estado_imp"] if proyecto else None
    prox = proyecto["proximos_imp"] if proyecto else None
    usa_prox = bool(prox and not proyecto["proximos_desactualizado"] and (not est or prox["id"] > est["id"]))
    if not est and not usa_prox:
        raise SicopError(409, "Este proyecto no tiene nada para aplicar: falta el Estado de Situación, o los Próximos "
                              "vencimientos son de un período que ya pasó.")
    columna = proyecto["columna"]
    omitidos = {"inconsistencia": 0, "ignorado": 0, "sin_cambio": 0}
    propuestos = {}   # (recurso, destino) → cambio propuesto (todavía con los que no cambian)
    if est:
        destinos_vistos = {}
        for f in datos["personas"] + datos["vehiculos"]:
            if f["proyecto_id"] != proyecto_id:
                continue
            if f["conciliacion"] == "IGNORADO":
                omitidos["ignorado"] += 1
                continue
            if f["conciliacion"] != "OK":
                omitidos["inconsistencia"] += 1
                continue
            destinos_vistos.setdefault((f["recurso"], f.get("legajo") or f.get("codigo")), []).append(f)
        for (recurso, destino), filas in destinos_vistos.items():
            if len(filas) > 1:   # dos identificadores del archivo apuntan al mismo registro: no se adivina
                omitidos["inconsistencia"] += len(filas)
                continue
            f = filas[0]
            if recurso == "Empleado":
                anterior = f.get("vencimiento_sistema")
                nuevo = f["vencimiento"] if f["estado"] != "SIN_HABILITACION" else None
            else:
                if not columna:
                    continue
                anterior = f.get("habilitacion_sistema")
                nuevo = "SI" if f["estado"] in ("VIGENTE", "POR_VENCER") else "NO"
            propuestos[(recurso, destino)] = {
                "recurso": recurso, "destino": destino, "nombre": f.get("nombre_sistema") or f["descripcion"],
                "identificador": f["identificador"], "anterior": anterior, "nuevo": nuevo, "estado": f["estado"],
                "motivo": f.get("motivo"), "sistema": est["sistema"], "importacion_id": est["id"]}
    if usa_prox:
        for g in datos["vencimientos"]:
            docs = [d for d in g["documentos"] if d["sistema"] == prox["sistema"] and d["fecha"]]
            if g["proyecto_id"] != proyecto_id or g["recurso"] not in RECURSOS or g["conciliacion"] != "OK" or not docs:
                continue
            primero = docs[0]   # ordenados por fecha
            destino = g.get("legajo") or g.get("codigo")
            actual = propuestos.get((g["recurso"], destino))
            motivo = f"{prox['sistema']}: {primero['tipo']} vence el {date.fromisoformat(primero['fecha']).strftime('%d/%m/%Y')}"
            if g["recurso"] == "Empleado":
                base = actual["nuevo"] if actual else g.get("vencimiento_sistema")
                if not base or base <= primero["fecha"]:
                    continue
                nuevo, estado = primero["fecha"], _estado_fecha(primero["fecha"], hoy)
            else:
                base = actual["nuevo"] if actual else g.get("habilitacion_sistema")
                if not columna or primero["fecha"] >= hoy.isoformat() or fold(base) != "SI":
                    continue
                nuevo, estado = "NO", "VENCIDO"
            propuestos[(g["recurso"], destino)] = {
                "recurso": g["recurso"], "destino": destino, "nombre": g.get("nombre_sistema") or g["descripcion"],
                "identificador": g["identificador"],
                "anterior": actual["anterior"] if actual else (g.get("vencimiento_sistema") if g["recurso"] == "Empleado"
                                                                else g.get("habilitacion_sistema")),
                "nuevo": nuevo, "estado": estado, "motivo": motivo, "sistema": prox["sistema"], "importacion_id": prox["id"]}
    cambios = []
    for c in propuestos.values():
        if (c["anterior"] or None) == (c["nuevo"] or None):
            omitidos["sin_cambio"] += 1
        else:
            cambios.append(c)
    importaciones_usadas = [i["id"] for i in (est, prox if usa_prox else None) if i]
    return {"proyecto_id": proyecto_id, "proyecto": proyecto["nombre"], "importaciones": importaciones_usadas,
            "origen": (est or prox)["origen"], "columna": columna, "cambios": cambios, "omitidos": omitidos,
            "usa_estado": bool(est), "usa_proximos": usa_prox,
            "proximos_omitido": None if usa_prox or not prox else
            ("El período de los Próximos vencimientos ya pasó." if proyecto["proximos_desactualizado"]
             else "Los Próximos vencimientos son anteriores al Estado de Situación.")}


def aplicar(conn, proyecto_id, usuario, esperados=None, hoy=None):
    """esperados: cantidad de cambios que la persona vio en la vista previa; si no coincide, algo cambió en el medio."""
    plan = plan_aplicacion(conn, proyecto_id, hoy)
    if esperados is not None and int(esperados) != len(plan["cambios"]):
        raise SicopError(409, "Los datos cambiaron desde la vista previa. Volvé a revisar antes de aplicar.")
    ahora = _ahora()
    for c in plan["cambios"]:
        if c["recurso"] == "Empleado":
            if c["nuevo"]:
                conn.execute(
                    """INSERT INTO personal_habilitaciones (legajo, proyecto_id, fecha_vencimiento, updated_at)
                       VALUES (?, ?, ?, datetime('now'))
                       ON CONFLICT (legajo, proyecto_id) DO UPDATE SET fecha_vencimiento = excluded.fecha_vencimiento,
                           updated_at = datetime('now')""", (c["destino"], proyecto_id, c["nuevo"]))
            else:
                conn.execute("DELETE FROM personal_habilitaciones WHERE legajo = ? AND proyecto_id = ?",
                             (c["destino"], proyecto_id))
        else:
            conn.execute(f"UPDATE vehiculos SET habilitacion_{plan['columna']} = ? WHERE codigo = ?", (c["nuevo"], c["destino"]))
        conn.execute(
            "INSERT INTO sicop_cambios (importacion_id, recurso, destino, proyecto_id, valor_anterior, valor_nuevo, "
            "aplicado_por, aplicado_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (c["importacion_id"], c["recurso"], c["destino"], proyecto_id, c["anterior"], c["nuevo"], usuario, ahora))
    conn.executemany("UPDATE sicop_importaciones SET aplicada_por = ?, aplicada_at = ? WHERE id = ?",
                     [(usuario, ahora, i) for i in plan["importaciones"]])
    return {"aplicados": len(plan["cambios"]), "aplicado_at": ahora}


def ultima_aplicacion(conn, proyecto_id):
    fila = conn.execute(
        """SELECT aplicado_at, aplicado_por, COUNT(*) AS cambios FROM sicop_cambios
           WHERE proyecto_id = ? AND revertido_at IS NULL GROUP BY aplicado_at, aplicado_por
           ORDER BY aplicado_at DESC LIMIT 1""", (proyecto_id,)).fetchone()
    return dict(fila) if fila else None


def deshacer(conn, proyecto_id, usuario):
    """Restituye los valores anteriores de la última aplicación en el proyecto. Si alguien cambió el valor a mano
    después, ese registro no se toca y se informa."""
    ultima = ultima_aplicacion(conn, proyecto_id)
    if not ultima:
        raise SicopError(409, "No hay una aplicación para deshacer.")
    cambios = conn.execute(
        """SELECT c.*, p.clave FROM sicop_cambios c JOIN proyectos_habilitacion p ON p.id = c.proyecto_id
           WHERE c.proyecto_id = ? AND c.aplicado_at = ? AND c.revertido_at IS NULL""",
        (proyecto_id, ultima["aplicado_at"])).fetchall()
    revertidos, conflictos, ahora = 0, [], _ahora()
    for c in cambios:
        if c["recurso"] == "Empleado":
            fila = conn.execute("SELECT fecha_vencimiento FROM personal_habilitaciones WHERE legajo = ? AND proyecto_id = ?",
                                (c["destino"], c["proyecto_id"])).fetchone()
            actual = fila["fecha_vencimiento"] if fila else None
        else:
            columna = _columna_segura(c["clave"], conn)
            fila = conn.execute(f"SELECT habilitacion_{columna} AS h FROM vehiculos WHERE codigo = ?",
                                (c["destino"],)).fetchone()
            actual = fila["h"] if fila else None
        if (actual or None) != (c["valor_nuevo"] or None):
            conflictos.append(c["destino"])
            continue
        if c["recurso"] == "Empleado":
            if c["valor_anterior"]:
                conn.execute(
                    """INSERT INTO personal_habilitaciones (legajo, proyecto_id, fecha_vencimiento, updated_at)
                       VALUES (?, ?, ?, datetime('now'))
                       ON CONFLICT (legajo, proyecto_id) DO UPDATE SET fecha_vencimiento = excluded.fecha_vencimiento,
                           updated_at = datetime('now')""", (c["destino"], c["proyecto_id"], c["valor_anterior"]))
            else:
                conn.execute("DELETE FROM personal_habilitaciones WHERE legajo = ? AND proyecto_id = ?",
                             (c["destino"], c["proyecto_id"]))
        else:
            conn.execute(f"UPDATE vehiculos SET habilitacion_{columna} = ? WHERE codigo = ?", (c["valor_anterior"], c["destino"]))
        conn.execute("UPDATE sicop_cambios SET revertido_por = ?, revertido_at = ? WHERE id = ?", (usuario, ahora, c["id"]))
        revertidos += 1
    # Si ya no queda ningún cambio vigente de una importación, deja de figurar como aplicada.
    conn.execute(
        """UPDATE sicop_importaciones SET aplicada_por = NULL, aplicada_at = NULL
           WHERE proyecto_id = ? AND aplicada_at IS NOT NULL
             AND NOT EXISTS (SELECT 1 FROM sicop_cambios c WHERE c.importacion_id = sicop_importaciones.id
                             AND c.revertido_at IS NULL)""", (proyecto_id,))
    return {"revertidos": revertidos, "conflictos": conflictos}
