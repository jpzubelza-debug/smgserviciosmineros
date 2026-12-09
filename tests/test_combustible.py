"""Pruebas de Operaciones › Combustible (entregas del cliente, consumo de partes, cierre, arrastre y descuento en el acta).

Se ejecutan sobre una COPIA de dashboard.db en una carpeta temporal (DATA_DIR se fija antes de importar main).
Los datos son los del prototipo (noviembre 2026, CC 209): 5 entregas de 1.000 l y 28 partes por 4.820 l.

    .venv-1\\Scripts\\python.exe -m unittest tests.test_combustible -v
"""
import io
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest

if "main" in sys.modules:
    raise unittest.SkipTest("main ya fue importado con otra DATA_DIR; ejecute este módulo por separado.")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_REAL = os.path.join(BASE_DIR, "dashboard.db")
TMP_DIR = tempfile.mkdtemp(prefix="smg_test_combustible_")
DB_COPIA = os.path.join(TMP_DIR, "dashboard.db")
_o = sqlite3.connect(f"file:{DB_REAL}?mode=ro", uri=True)
_d = sqlite3.connect(DB_COPIA)
_o.backup(_d)
_d.close()
_o.close()
os.environ["DATA_DIR"] = TMP_DIR
os.environ["APP_LOGIN_USER"] = "contingencia_test"
os.environ["APP_LOGIN_PASSWORD"] = "clave-contingencia-test"

import main  # noqa: E402
import combustible as cb  # noqa: E402
import httpx  # noqa: E402
import uvicorn  # noqa: E402

assert os.path.abspath(main.SQLITE_DB_PATH) == os.path.abspath(DB_COPIA), "Las pruebas no apuntan a la copia"
_s = socket.socket()
_s.bind(("127.0.0.1", 0))
PUERTO = _s.getsockname()[1]
_s.close()
_SRV = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=PUERTO, log_level="warning", lifespan="off"))
threading.Thread(target=_SRV.run, daemon=True).start()
for _ in range(100):
    if _SRV.started:
        break
    time.sleep(0.05)

API, AM = "/api/combustible", "/api/actas-medicion"
CC, OBRA = 209, "209 - MANTENIMIENTO DE CAMINO SSR"
DESDE, HASTA = "2026-11-01", "2026-11-30"
BRUTO = 386642.00
# día: (CI, parte, legajo, maquinista, uso en hs o km, litros)
PARTES = [
    (3, "M-09", 10452, 14, 240), (4, "M-30", 10461, 14, 205), (5, "V-31", 10470, 440, 48), (6, "M-09", 10478, 14, 255),
    (7, "M-42", 10486, 12, 210), (9, "M-30", 10495, 14, 200), (10, "M-09", 10503, 14, 260), (11, "V-36", 10512, 400, 44),
    (12, "M-42", 10520, 12, 215), (13, "M-30", 10529, 14, 210), (14, "M-09", 10537, 14, 245), (16, "V-31", 10546, 460, 50),
    (17, "M-30", 10554, 14, 195), (18, "M-09", 10563, 14, 250), (19, "M-42", 10571, 12, 208), (20, "V-36", 10580, 380, 42),
    (21, "M-30", 10588, 14, 205), (23, "M-09", 10597, 14, 235), (24, "V-31", 10605, 420, 46), (25, "M-42", 10614, 12, 212),
    (26, "M-30", 10622, 13, 200), (27, "M-09", 10631, 14, 255), (27, "V-31", 10632, 450, 49), (28, "V-36", 10640, 370, 42),
    (28, "M-30", 10641, 13, 205), (29, "M-42", 10649, 12, 207), (30, "M-09", 10658, 14, 240), (30, "V-31", 10666, 410, 47)]
ENTREGAS = [("2026-11-03", "0012-00045678"), ("2026-11-10", "0012-00045912"), ("2026-11-17", "0012-00046190"),
            ("2026-11-24", "0012-00046455"), ("2026-11-30", "0012-00046702")]


def db():
    conn = sqlite3.connect(DB_COPIA)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def preparar():
    """Deja el CC 209 con los partes del prototipo, sin períodos ni actas, y una OC cuyo acta da BRUTO."""
    with db() as c:
        for t in ("am_medicion_certificados", "am_medicion_equipos", "am_medicion_kpi", "am_mediciones", "combustible_entregas", "combustible_periodos"):
            c.execute(f"DELETE FROM {t}")
        c.execute("DELETE FROM horas_maquinas WHERE obra LIKE '209 -%'")
        c.execute("UPDATE centros_costos SET combustible_provisto_cliente = 1 WHERE id = ?", (CC,))
        c.execute("DELETE FROM seguimiento_cc WHERE id > 2")
        c.execute("UPDATE seguimiento_cc SET centro_costo_id = NULL WHERE id <> 1")
        c.execute("UPDATE seguimiento_cc SET centro_costo_id = ?, estado_seguimiento = 'En curso' WHERE id = 1", (CC,))
        c.execute("DELETE FROM items_oc_cliente WHERE numero = 99")
        ocs = [f[0] for f in c.execute("SELECT id FROM Orden_de_compra_cliente WHERE seguimiento_cc_id = 1 ORDER BY id").fetchall()]
        items = [c.execute("""INSERT INTO items_oc_cliente (orden_compra_cliente_id, numero, descripcion, unidad, cantidad, precio)
                              VALUES (?, 99, 'Motoniveladora', 'HS', 1000, ?)""", (oc, BRUTO / 112)).lastrowid for oc in ocs[:2]]
        for dia, ci, nro, uso, litros in PARTES:
            km = ci.startswith("V-")
            c.execute("""INSERT INTO horas_maquinas (ci, fecha_parte, nro_parte, legajo_empleado, maquinista, obra, turno, total_hs, km_total, gasoil, control)
                         VALUES (?, ?, ?, '1042', 'Operador de prueba', ?, 'DIA', ?, ?, ?, 'OK')""",
                      (ci, f"2026-11-{dia:02d}", str(nro), OBRA, 10 if km else uso, uso if km else 0, litros))
    return ocs, items


def cliente():
    c = httpx.Client(base_url=f"http://127.0.0.1:{PUERTO}", follow_redirects=False, timeout=60)
    r = c.post("/login", data={"username": "contingencia_test", "password": "clave-contingencia-test"})
    assert r.status_code == 302, r.text
    return c


class CombustibleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = cliente()

    def setUp(self):
        self.ocs, self.items = preparar()

    # ---- ayudas
    def pedir(self, metodo, url, estado=200, **kw):
        r = self.c.request(metodo, url, **kw)
        self.assertEqual(r.status_code, estado, f"{metodo} {url}: {r.text[:400]}")
        return r.json()

    def ver(self, desde=DESDE, hasta=HASTA):
        return self.pedir("GET", f"{API}/periodo?cc={CC}&desde={desde}&hasta={hasta}")

    def abrir(self, saldo=120):
        v = self.pedir("POST", f"{API}/periodos", json={"centro_costo_id": CC, "desde": DESDE, "hasta": HASTA})
        self.pedir("PUT", f"{API}/periodos/{v['periodo']['id']}/saldo-inicial", json={"litros": saldo})
        return v["periodo"]["id"]

    def entrega(self, fecha, litros=1000, remito="", estado=200):
        return self.pedir("POST", f"{API}/entregas", estado, json={"centro_costo_id": CC, "fecha": fecha, "remito": remito, "litros": litros})

    def mes(self):
        pid = self.abrir()
        for f, r in ENTREGAS:
            self.entrega(f, remito=r)
        return pid

    def cerrar(self, pid, estado=200, **kw):
        datos = {"modo_liquidacion": "precio", "litros_liquidados": 5000, "precio_litro": 1.54, "total_liquidado": None, "observacion_cierre": ""}
        return self.pedir("POST", f"{API}/periodos/{pid}/cerrar", estado, json={**datos, **kw})

    def acta(self, i=0, numero=1, desde=DESDE, hasta=HASTA, estado=200):
        return self.pedir("POST", f"{AM}/actas", estado, json={
            "orden_compra_cliente_id": self.ocs[i], "numero": numero, "periodo_desde": desde, "periodo_hasta": hasta, "campo_cantidad": "total_hs",
            "columnas": ["fecha_parte", "total_hs"], "equipos": [{"ci": "M-09", "item_oc_cliente_id": self.items[i], "centro_costo_id": CC}]})

    def ver_acta(self, aid):
        return self.pedir("GET", f"{AM}/actas/{aid}")

    # ---- criterios de aceptación (sección 7)
    def test_01_criterios_de_aceptacion(self):
        pid = self.mes()
        a = self.acta()
        self.assertEqual(a["resultado"]["total_importe"], BRUTO)
        v = self.ver()
        t = v["totales"]
        self.assertEqual((t["saldo_inicial"], t["entregado"], t["disponible"], t["consumido"], t["saldo_final"]), (120, 5000, 5120, 4820, 300))
        self.assertEqual(len(v["egresos"]), 28)
        self.assertEqual([e["fecha"] for e in v["egresos"]], sorted(e["fecha"] for e in v["egresos"]))
        self.assertEqual((t["litros_hs"], t["horas"], t["consumo_lh"]), (4452, 268, 16.61))
        eq = {x["ci"]: x for x in v["equipos"]}
        self.assertEqual((eq["M-09"]["litros"], eq["M-09"]["horas"], eq["M-09"]["rendimiento"], eq["M-09"]["unidad"]), (1980, 112, 17.68, "hs"))
        self.assertEqual((eq["V-31"]["litros"], eq["V-31"]["km"], eq["V-31"]["rendimiento"], eq["V-31"]["unidad"]), (240, 2180, 11.01, "km"))
        self.assertEqual(v["acta"]["bruto"], BRUTO)
        self.assertFalse(v["acta"]["imputada"])
        self.assertEqual(self.ver_acta(a["id"])["combustible"]["situacion"], "abierto")
        v = self.cerrar(pid)
        self.assertEqual((v["periodo"]["total_liquidado"], v["periodo"]["precio_litro"], v["periodo"]["modo_liquidacion"]), (7700, 1.54, "precio"))
        self.assertEqual(v["acta"]["neto"], 378942.00)
        comb = self.ver_acta(a["id"])["combustible"]
        self.assertEqual((comb["situacion"], comb["aplicado"], comb["periodos"][0]["id"]), ("imputado", 7700, pid))
        sig = v["periodo"]["siguiente"]
        self.assertEqual((sig["desde"], sig["hasta"], sig["estado"]), ("2026-12-01", "2026-12-31", "abierto"))
        self.assertEqual(self.ver("2026-12-01", "2026-12-31")["totales"]["saldo_inicial"], 300)

    def test_02_modo_total(self):
        v = self.cerrar(self.mes(), modo_liquidacion="total", total_liquidado=7700, precio_litro=None)
        self.assertEqual((v["periodo"]["precio_litro"], v["periodo"]["total_liquidado"], v["periodo"]["modo_liquidacion"]), (1.54, 7700, "total"))
        self.assertEqual(cb.liquidacion("total", 3000, None, 1000), (0.3333, 1000.0))
        self.assertEqual(cb.liquidacion("precio", 333, "1,005", None), (1.005, 334.67))  # 334,665 → centavo hacia arriba

    def test_03_diferencia_pide_observacion_pero_cierra(self):
        pid = self.mes()
        e = self.cerrar(pid, 400, litros_liquidados=5200)
        self.assertIn("200 l de más", e["detail"])
        self.assertEqual(self.ver()["periodo"]["estado"], "abierto")
        self.cerrar(pid, 400, litros_liquidados=4800)
        a = self.acta()
        v = self.cerrar(pid, litros_liquidados=5200, observacion_cierre="Reclamado al cliente el 02/12")
        self.assertEqual(round((v["periodo"]["litros_liquidados"] - v["totales"]["entregado"]) * v["periodo"]["precio_litro"], 2), 308.00)
        self.assertEqual(v["totales"]["saldo_final"], 300)  # el saldo del tanque usa los remitos, no lo liquidado
        self.assertEqual(self.ver_acta(a["id"])["combustible"]["periodos"][0]["observacion_cierre"], "Reclamado al cliente el 02/12")

    # ---- arrastre y períodos
    def test_04_arrastre_provisorio_y_orden_de_cierre(self):
        pid = self.mes()
        v = self.pedir("POST", f"{API}/periodos", json={"centro_costo_id": CC, "desde": "2026-12-01", "hasta": "2026-12-31"})
        self.assertEqual((v["totales"]["saldo_inicial"], v["periodo"]["arrastre_provisorio"]), (300, True))
        dic = v["periodo"]["id"]
        self.assertIn("anterior", self.cerrar(dic, 400)["detail"])
        self.pedir("PUT", f"{API}/periodos/{dic}/saldo-inicial", 400, json={"litros": 5})
        self.entrega("2026-11-29", 50)  # con noviembre abierto, diciembre lo refleja
        self.assertEqual(self.ver("2026-12-01", "2026-12-31")["totales"]["saldo_inicial"], 350)
        self.cerrar(pid, litros_liquidados=5050)
        v = self.ver("2026-12-01", "2026-12-31")
        self.assertEqual((v["totales"]["saldo_inicial"], v["periodo"]["arrastre_provisorio"]), (350, False))
        self.pedir("POST", f"{API}/periodos", 400, json={"centro_costo_id": CC, "desde": "2027-02-01", "hasta": "2027-02-28"})

    def test_05_parte_corregido_despues_del_cierre(self):
        pid = self.mes()
        self.cerrar(pid)
        with db() as c:
            c.execute("UPDATE horas_maquinas SET gasoil = 340 WHERE nro_parte = '10452' AND obra = ?", (OBRA,))
        v = self.ver()
        self.assertEqual((v["totales"]["consumido"], v["totales"]["saldo_final"]), (4920, 200))
        self.assertTrue(any("después del cierre" in a for a in v["avisos"]))
        self.assertEqual(self.ver("2026-12-01", "2026-12-31")["totales"]["saldo_inicial"], 300)
        self.pedir("POST", f"{API}/periodos/{pid}/reabrir")
        v = self.cerrar(pid)
        self.assertEqual(v["avisos"], [])
        self.assertEqual(self.ver("2026-12-01", "2026-12-31")["totales"]["saldo_inicial"], 200)

    def test_06_saldo_negativo(self):
        self.abrir(0)
        self.entrega("2026-11-03", 1000)
        self.assertEqual(self.ver()["totales"]["saldo_final"], -3820)

    def test_07_consulta_de_un_rango_que_no_es_periodo(self):
        self.mes()
        v = self.ver("2026-11-10", "2026-11-12")
        self.assertIsNone(v["periodo"])
        self.assertEqual((v["totales"]["entregado"], v["totales"]["consumido"]), (1000, 519))
        self.assertEqual(len(v["abrir"]["superpuestos"]), 1)

    def test_08_eliminar_periodo_solo_si_esta_vacio(self):
        pid = self.mes()
        self.pedir("DELETE", f"{API}/periodos/{pid}", 400)
        self.cerrar(pid)
        self.pedir("DELETE", f"{API}/periodos/{pid}", 409)
        dic = self.ver()["periodo"]["siguiente"]["id"]
        self.pedir("DELETE", f"{API}/periodos/{dic}")
        v = self.pedir("POST", f"{API}/periodos", json={"centro_costo_id": CC, "desde": "2026-12-01", "hasta": "2026-12-31"})
        self.assertEqual(v["totales"]["saldo_inicial"], 300)  # el arrastre no se pierde

    def test_08b_parte_con_centro_costo_id(self):
        """El centro sale de centro_costo_id si el parte lo tiene (aunque la obra sea texto libre); 2090 no es 209."""
        self.abrir()
        with db() as c:
            if "centro_costo_id" not in [f[1] for f in c.execute("PRAGMA table_info(horas_maquinas)")]:
                self.skipTest("esta base no tiene horas_maquinas.centro_costo_id")
            ids = [c.execute("INSERT INTO horas_maquinas (ci, fecha_parte, obra, centro_costo_id, gasoil) VALUES ('M-09', '2026-11-15', ?, ?, ?)", x).lastrowid
                   for x in (("Camino", CC, 100), ("2090 - OTRA", None, 1000), (OBRA, 1, 1000))]
        try:
            self.assertEqual(self.ver()["totales"]["consumido"], 4920)
        finally:
            with db() as c:
                c.executemany("DELETE FROM horas_maquinas WHERE id = ?", [(i,) for i in ids])

    # ---- entregas
    def test_09_entregas(self):
        self.entrega("2026-11-03", estado=400)  # sin período abierto
        pid = self.abrir()
        self.entrega("2026-11-03", 0, estado=400)
        self.entrega("2026-11-03", -5, estado=400)
        a = self.entrega("2026-11-03", remito="R-1")["id"]
        self.entrega("2026-11-04", remito="r-1", estado=409)
        b = self.entrega("2026-11-05")["id"]
        self.entrega("2026-11-06")  # remito vacío repetido: vale
        self.pedir("PUT", f"{API}/entregas/{b}", json={"fecha": "2026-11-07", "litros": "1.250,5", "remito": "R-2"})
        self.assertEqual(self.ver()["totales"]["entregado"], 3250.5)
        self.pedir("PUT", f"{API}/entregas/{b}", 400, json={"fecha": "2026-12-07", "litros": 10})
        self.pedir("DELETE", f"{API}/entregas/{a}")
        self.assertEqual(self.ver()["totales"]["entregado"], 2250.5)
        self.cerrar(pid, litros_liquidados=2250.5)
        self.entrega("2026-11-20", estado=409)
        self.pedir("DELETE", f"{API}/entregas/{b}", 409)
        self.pedir("PUT", f"{API}/entregas/{b}", 409, json={"fecha": "2026-12-07", "litros": 10})  # no se saca de un período cerrado
        with db() as c:
            self.assertEqual({f[0] for f in c.execute("SELECT periodo_id FROM combustible_entregas")}, {pid})

    def test_10_centro_sin_marca(self):
        with db() as c:
            c.execute("UPDATE centros_costos SET combustible_provisto_cliente = 0 WHERE id = ?", (CC,))
        self.pedir("GET", f"{API}/periodo?cc={CC}&desde={DESDE}&hasta={HASTA}", 400)
        self.assertEqual(self.pedir("GET", f"{API}/opciones")["centros"], [])
        self.assertIsNone(self.acta()["combustible"])

    # ---- acta
    def test_11_descuento_manual_y_restaurar(self):
        pid = self.mes()
        a = self.acta()
        self.cerrar(pid)
        url = f"{API}/periodos/{pid}/descuento"
        v = self.pedir("PUT", url, json={"importe": 7000})
        self.assertEqual((v["acta"]["descuento"], v["acta"]["neto"]), ({"automatico": 7700, "manual": 7000, "aplicado": 7000}, 379642.00))
        self.assertEqual(self.pedir("PUT", url, json={"importe": 0})["acta"]["neto"], BRUTO)  # 0 manual no es «sin editar»
        self.pedir("PUT", url, 400, json={})
        self.pedir("PUT", url, 400, json={"importe": -1})
        self.assertEqual(self.pedir("PUT", url, json={"importe": None})["acta"]["neto"], 378942.00)
        self.pedir("POST", f"{AM}/actas/{a['id']}/cerrar")
        self.pedir("PUT", url, 409, json={"importe": 1})
        self.pedir("POST", f"{API}/periodos/{pid}/reabrir", 409)
        self.pedir("POST", f"{AM}/actas/{a['id']}/reabrir")
        self.pedir("POST", f"{API}/periodos/{pid}/reabrir")
        self.assertEqual(self.ver_acta(a["id"])["combustible"]["situacion"], "abierto")

    def test_12_acta_creada_despues_del_cierre(self):
        pid = self.mes()
        self.cerrar(pid)
        a = self.acta()
        self.assertEqual((a["combustible"]["situacion"], a["combustible"]["aplicado"]), ("imputado", 7700))
        self.pedir("POST", f"{AM}/actas/{a['id']}/anular", json={"motivo": "prueba de anulación"})
        b = self.acta(numero=2)  # anulada la primera, la nueva toma el descuento
        self.assertEqual(b["combustible"]["situacion"], "imputado")

    def test_13_acta_cerrada_con_periodo_abierto(self):
        pid = self.mes()
        a = self.acta()
        cerrada = self.pedir("POST", f"{AM}/actas/{a['id']}/cerrar")  # advertencia, no bloqueo
        self.assertEqual((cerrada["estado"], cerrada["combustible"]["situacion"]), ("CERRADA", "abierto"))
        v = self.cerrar(pid)
        self.assertEqual((v["acta"]["imputada"], v["acta"]["neto"]), (True, 378942.00))

    def test_14_dos_actas_no_duplican_el_descuento(self):
        pid = self.mes()
        a, b = self.acta(0), self.acta(1)
        v = self.cerrar(pid)
        self.assertFalse(v["acta"]["imputada"])
        self.assertEqual(len(v["acta"]["candidatas"]), 2)
        self.assertEqual(self.ver_acta(a["id"])["combustible"]["situacion"], "sin_imputar")
        v = self.pedir("POST", f"{API}/periodos/{pid}/imputar", json={"acta_id": b["id"]})
        self.assertEqual((v["acta"]["acta"]["id"], v["acta"]["neto"]), (b["id"], 378942.00))
        self.assertEqual(self.ver_acta(a["id"])["combustible"]["situacion"], "en_otra_acta")
        self.assertEqual(self.ver_acta(a["id"])["combustible"]["aplicado"], 0)
        self.pedir("POST", f"{API}/periodos/{pid}/imputar", json={"acta_id": a["id"]})
        with db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM am_mediciones WHERE combustible_periodo_id = ?", (pid,)).fetchone()[0], 1)

    def test_15_acta_que_cambia_de_fechas(self):
        pid = self.mes()
        self.cerrar(pid)
        a = self.acta()
        cuerpo = {k: a[k] for k in ("orden_compra_cliente_id", "numero", "campo_cantidad", "columnas", "equipos")}
        x = self.pedir("PUT", f"{AM}/actas/{a['id']}", json={**cuerpo, "periodo_desde": "2026-10-01", "periodo_hasta": "2026-10-31"})
        self.assertEqual(x["combustible"]["situacion"], "sin_periodo")
        x = self.pedir("PUT", f"{AM}/actas/{a['id']}", json={**cuerpo, "periodo_desde": DESDE, "periodo_hasta": HASTA})
        self.assertEqual(x["combustible"]["aplicado"], 7700)

    def test_16_aviso_mas_de_un_seguimiento(self):
        self.abrir()
        self.assertEqual(self.ver()["avisos"], [])
        with db() as c:
            c.execute("UPDATE seguimiento_cc SET centro_costo_id = ?, estado_seguimiento = 'En curso' WHERE id = 2", (CC,))
        self.assertTrue(any("2 seguimientos" in a for a in self.ver()["avisos"]))

    def test_17_precarga_del_certificado(self):
        pid = self.mes()
        a = self.acta()
        self.pedir("POST", f"{AM}/actas/{a['id']}/cerrar")
        url = f"/operaciones/seguimiento-cliente/1/actas-medicion/{a['id']}/precarga"
        p = self.pedir("GET", url)
        self.assertEqual((p["descuentos"], p["combustible_pendiente"]), ([], True))
        self.cerrar(pid)
        p = self.pedir("GET", url)
        self.assertFalse(p["combustible_pendiente"])
        self.assertEqual([(d["concepto"], d["base"], d["importe"]) for d in p["descuentos"]], [("OTRO", "MANUAL", 7700)])

    # ---- integraciones
    def test_18_panel_centros_y_excel(self):
        from openpyxl import load_workbook
        pid = self.mes()
        d = self.pedir("GET", "/operaciones/dashboard-partes")["combustible"]
        self.assertEqual((d["centros"], d["vencidos"] + d["en_curso"], d["primero"]["id"]), (1, 1, pid))
        a = self.acta()
        self.cerrar(pid)
        r = self.c.get(f"{API}/excel?cc={CC}&desde={DESDE}&hasta={HASTA}")
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ["Resumen", "Entregas", "Egresos (partes)", "Consumo por equipo"])
        self.assertIn(378942, [f[1] for f in wb["Resumen"].iter_rows(values_only=True)])
        self.assertEqual(wb["Egresos (partes)"].max_row, 30)
        wb = load_workbook(io.BytesIO(self.c.get(f"{AM}/actas/{a['id']}/excel").content))
        filas = {f[0]: f[6] for f in wb["Resumen"].iter_rows(values_only=True) if f[0] in ("Total", "Combustible", "Neto a facturar")}
        self.assertEqual(filas, {"Total": BRUTO, "Combustible": -7700, "Neto a facturar": 378942})
        centro = next(x for x in self.pedir("GET", "/operaciones/centros-costos")["data"] if x["id"] == CC)
        self.pedir("PUT", f"/operaciones/centros-costos/{CC}", json={"nombre": centro["nombre"]})  # un formulario viejo no lo borra
        centro = next(x for x in self.pedir("GET", "/operaciones/centros-costos")["data"] if x["id"] == CC)
        self.assertEqual(centro["combustible_provisto_cliente"], 1)

    def test_19_permisos_y_migracion(self):
        anonimo = httpx.Client(base_url=f"http://127.0.0.1:{PUERTO}", follow_redirects=False)
        self.assertIn(anonimo.get(f"{API}/opciones").status_code, (302, 401, 403))
        with db() as c:
            antes = c.execute("SELECT COUNT(*) FROM horas_maquinas").fetchone()[0]
            columnas = [f[1] for f in c.execute("PRAGMA table_info(horas_maquinas)")]
            cb.migrar(c)
            cb.migrar(c)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM horas_maquinas").fetchone()[0], antes)
            self.assertEqual([f[1] for f in c.execute("PRAGMA table_info(horas_maquinas)")], columnas)


if __name__ == "__main__":
    unittest.main(verbosity=2)
