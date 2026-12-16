"""Moneda de las órdenes de compra (ARS / USD) y tipo de cambio cargado después de emitir.

Reglas:
- La moneda es un dato cerrado (ARS | USD) e inmutable una vez emitida la OC.
- Las OC históricas cuya moneda no se puede deducir del texto quedan con moneda NULL
  («a revisar»): no entran en ningún indicador hasta que un administrador les asigna moneda.
- El tipo de cambio (tc_*) se carga después de emitir, solo en OC en USD. Nunca se estima:
  una OC en USD sin tc_valor queda fuera del consolidado y se ve en la cobertura.
- Nunca se suman ARS y USD sin convertir.
"""
from datetime import datetime
from decimal import Decimal
import re
import unicodedata

MONEDAS = ("ARS", "USD")
SIMBOLO = {"ARS": "$", "USD": "US$"}
NOMBRE = {"ARS": "Pesos argentinos", "USD": "Dólares estadounidenses"}
TC_TIPOS = ("DIVISA", "BILLETE")
TC_FUENTES = ("A3500", "BNA", "OTRA")

COLUMNAS = {
    "moneda_original": "TEXT",       # texto libre previo a la migración (NULL = fila aún sin migrar)
    "clausula_tc": "TEXT",
    "tc_valor": "REAL",
    "tc_tipo": "TEXT",
    "tc_fuente": "TEXT",
    "tc_fecha": "TEXT",
    "tc_cargado_por": "TEXT",
    "tc_cargado_en": "TEXT",
}


def etiqueta(moneda):
    return f"{NOMBRE[moneda]} ({SIMBOLO[moneda]})" if moneda in NOMBRE else "Sin definir (a revisar)"


def _plano(texto):
    texto = unicodedata.normalize("NFD", str(texto or "").upper())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").strip()


def clasificar_texto(texto):
    """Moneda deducida del texto libre histórico: 'ARS', 'USD' o None si es dudosa.

    vacío / PESO / ARS / "$"          -> ARS
    DOLAR / USD / "US$" / "U$S"       -> USD
    ambas señales o ninguna           -> None (no se asume nada)
    """
    t = _plano(texto)
    if not t:
        return "ARS"
    dolar = any(s in t for s in ("DOLAR", "USD", "US$", "U$S", "U$D"))
    sin_dolar = t
    for s in ("US$", "U$S", "U$D"):
        sin_dolar = sin_dolar.replace(s, "")
    peso = "PESO" in t or re.search(r"(?<![A-Z])ARS(?![A-Z])", t) is not None or "$" in sin_dolar
    if dolar and not peso:
        return "USD"
    if peso and not dolar:
        return "ARS"
    return None


def normalizar(moneda):
    m = str(moneda or "").strip().upper()
    if m not in MONEDAS:
        raise ValueError("La moneda debe ser ARS o USD.")
    return m


def fmt_importe(valor, moneda):
    """Importe con el símbolo de su moneda ('$ 1.234,56' / 'US$ 1.234,56'); sin moneda, sin símbolo."""
    numero = f"{float(valor or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    simbolo = SIMBOLO.get(moneda)
    return f"{simbolo} {numero}" if simbolo else numero


def formato_excel(moneda):
    simbolo = SIMBOLO.get(moneda)
    return f'"{simbolo}" #,##0.00' if simbolo else "#,##0.00"


def migrar(conn):
    """Agrega las columnas y clasifica las OC que todavía tienen la moneda como texto libre.

    Idempotente: solo toca las filas con moneda_original NULL (nunca migradas). Devuelve
    {'ARS': n, 'USD': n, 'revisar': n} con lo clasificado en esta corrida."""
    existentes = {fila[1] for fila in conn.execute("PRAGMA table_info(OrdenCompra)").fetchall()}
    if not existentes:
        return {}
    for nombre, tipo in COLUMNAS.items():
        if nombre not in existentes:
            conn.execute(f"ALTER TABLE OrdenCompra ADD COLUMN {nombre} {tipo}")
    conteo = {"ARS": 0, "USD": 0, "revisar": 0}
    filas = conn.execute("SELECT id, moneda FROM OrdenCompra WHERE moneda_original IS NULL").fetchall()
    for fila in filas:
        original = fila[1] if fila[1] is not None else ""
        moneda = original.strip().upper() if str(original).strip().upper() in MONEDAS else clasificar_texto(original)
        conn.execute(
            "UPDATE OrdenCompra SET moneda = ?, moneda_original = ? WHERE id = ?",
            (moneda, str(original), fila[0]),
        )
        conteo[moneda or "revisar"] += 1
    conn.execute("CREATE INDEX IF NOT EXISTS idx_orden_compra_moneda ON OrdenCompra (moneda)")
    conn.commit()
    if filas:
        print(f"OrdenCompra: moneda clasificada en {len(filas)} OC -> {conteo}")
    return conteo


def validar_tc(payload):
    """Valida la carga del tipo de cambio. Devuelve los valores listos para guardar."""
    try:
        valor = float(str(payload.get("tc_valor")).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError("El tipo de cambio debe ser un número.")
    if not valor > 0:
        raise ValueError("El tipo de cambio debe ser mayor que cero.")
    tipo = str(payload.get("tc_tipo") or "DIVISA").strip().upper()
    if tipo not in TC_TIPOS:
        raise ValueError("El tipo de cambio debe ser divisa o billete.")
    fuente = str(payload.get("tc_fuente") or "").strip().upper()
    if fuente not in TC_FUENTES:
        raise ValueError("Indicá la fuente del tipo de cambio (A3500, BNA u otra).")
    fecha = str(payload.get("tc_fecha") or "").strip()[:10]
    try:
        datetime.strptime(fecha, "%Y-%m-%d")
    except ValueError:
        raise ValueError("Indicá la fecha del tipo de cambio.")
    return {"tc_valor": valor, "tc_tipo": tipo, "tc_fuente": fuente, "tc_fecha": fecha}


def indicadores(conn, desde=None, hasta=None, centro_costo_id=None, moneda=None):
    """Totales netos (sin IVA, sin anuladas) separados por moneda y consolidado en ARS.

    Con filtro de centro de costo se suman solo las líneas de ese centro (igual que antes).
    moneda: None (todas), 'ARS' o 'USD'."""
    where = ["UPPER(COALESCE(oc.estado, '')) <> 'ANULADA'"]
    params = []
    if desde:
        where.append("substr(oc.fecha, 1, 10) >= ?")
        params.append(desde)
    if hasta:
        where.append("substr(oc.fecha, 1, 10) <= ?")
        params.append(hasta)
    if centro_costo_id is not None:
        where.append("ocd.centro_costo_id = ?")
        params.append(centro_costo_id)
    if moneda:
        where.append("oc.moneda = ?")
        params.append(moneda)
    filas = conn.execute(
        f'''
        SELECT oc.id, oc.moneda, oc.tc_valor, oc.tc_tipo, COALESCE(SUM(ocd.subtotal), 0) AS total
        FROM OrdenCompra oc
        INNER JOIN OrdenCompraDetalle ocd ON ocd.orden_compra_id = oc.id
        WHERE {' AND '.join(where)}
        GROUP BY oc.id, oc.moneda, oc.tc_valor, oc.tc_tipo
        ''',
        params,
    ).fetchall()
    cero = Decimal("0")
    ars = {"total": cero, "cantidad": 0}
    usd = {"total": cero, "cantidad": 0}
    revisar = {"total": cero, "cantidad": 0}
    usd_convertido, usd_con_tc_original, usd_con_tc, usd_sin_tc_importe = cero, cero, 0, cero
    mix = {tipo: 0 for tipo in TC_TIPOS}
    for fila in filas:
        total = Decimal(str(fila["total"] or 0))
        if fila["moneda"] == "ARS":
            ars["total"] += total
            ars["cantidad"] += 1
        elif fila["moneda"] == "USD":
            usd["total"] += total
            usd["cantidad"] += 1
            if fila["tc_valor"]:
                usd_con_tc += 1
                usd_con_tc_original += total
                usd_convertido += total * Decimal(str(fila["tc_valor"]))
                mix[fila["tc_tipo"] if fila["tc_tipo"] in mix else "DIVISA"] += 1
            else:
                usd_sin_tc_importe += total
        else:
            revisar["total"] += total
            revisar["cantidad"] += 1

    def redondo(x):
        return float(x.quantize(Decimal("0.01")))

    return {
        "ars": {"total": redondo(ars["total"]), "cantidad": ars["cantidad"]},
        "usd": {"total": redondo(usd["total"]), "cantidad": usd["cantidad"]},
        "consolidado": {
            "total": redondo(ars["total"] + usd_convertido),
            "ars": redondo(ars["total"]),
            "usd_convertido": redondo(usd_convertido),
            "usd_con_tc_original": redondo(usd_con_tc_original),
            "usd_con_tc": usd_con_tc,
            "usd_total": usd["cantidad"],
            "usd_sin_tc": usd["cantidad"] - usd_con_tc,
            "usd_sin_tc_importe": redondo(usd_sin_tc_importe),
            "mix_tc_tipo": mix,
        },
        "a_revisar": {"total": redondo(revisar["total"]), "cantidad": revisar["cantidad"]},
    }
