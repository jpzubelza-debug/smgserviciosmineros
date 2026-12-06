"""Proyección del preventivo: ritmo, algoritmo, insumos por plan / variantes, consolidado y PDF.

Se ejecuta sobre una COPIA de dashboard.db en una carpeta temporal (DATA_DIR se fija antes de importar main).
"""
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from datetime import date
from urllib.parse import unquote

if "main" in sys.modules:
    raise unittest.SkipTest("main ya fue importado con otra DATA_DIR; ejecute este módulo por separado.")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
DB_REAL = os.getenv("SMG_TEST_DB_ORIGEN") or os.path.join(BASE_DIR, "dashboard.db")
TMP_DIR = tempfile.mkdtemp(prefix="smg_test_proy_")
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
import httpx  # noqa: E402
import uvicorn  # noqa: E402
import mantenimiento_proyeccion as mproy  # noqa: E402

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

API = "/api/mantenimiento/preventivo"


def _db():
    conn = sqlite3.connect(DB_COPIA)
    conn.row_factory = sqlite3.Row
    return conn


def _cliente():
    c = httpx.Client(base_url=f"http://127.0.0.1:{PUERTO}", follow_redirects=False, timeout=60)
    r = c.post("/login", data={"username": "contingencia_test", "password": "clave-contingencia-test"})
    assert r.status_code == 302, r.text
    return c


def _sembrar():
    """Un plan propio por horas con 3 equipos (uno vencido) y 3 artículos con stock. Nada de esto toca datos reales."""
    conn = _db()
    conn.execute("INSERT INTO unidades_medida (nombre, activo) VALUES ('Litro TEST', 1)")
    lt = conn.execute("SELECT id FROM unidades_medida WHERE nombre = 'Litro TEST'").fetchone()[0]
    ids = []
    for cod, desc in (("TST-ACE", "Aceite de prueba"), ("TST-FIL", "Filtro de prueba"), ("TST-ALT", "Filtro alternativo")):
        ids.append(conn.execute("INSERT INTO productos (codigo, descripcion, unidad_medida_id, id_unidad, punto_reposicion) VALUES (?, ?, ?, ?, 2)",
                                (cod, desc, lt, lt)).lastrowid)
    conn.execute("INSERT INTO stock (producto_id, stock_actual) VALUES (?, 50)", (ids[0],))
    plan = conn.execute("""INSERT INTO mt_prev_planes (nombre, intervalo_hs, aviso_pct, activo) VALUES ('TEST-250', 250, 15, 1)""").lastrowid
    vacio = conn.execute("""INSERT INTO mt_prev_planes (nombre, intervalo_hs, aviso_pct, activo) VALUES ('TEST-VACIO', 500, 10, 1)""").lastrowid
    # equipos con horómetro en los partes
    cis = [f[0] for f in conn.execute(
        """SELECT v.codigo FROM vehiculos v WHERE TRIM(COALESCE(v.codigo,'')) <> '' AND COALESCE(v.activo,'SI') <> 'NO'
             AND EXISTS (SELECT 1 FROM horas_maquinas h WHERE UPPER(TRIM(h.ci)) = UPPER(TRIM(v.codigo)) AND h.hs_final > 0
                         AND h.fecha_parte GLOB '20[0-9][0-9]-*')
           ORDER BY v.codigo LIMIT 4""")]
    assert len(cis) == 4, cis
    conn.commit()
    conn.close()
    return plan, vacio, ids, cis


class Proyeccion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = _cliente()
        cls.plan, cls.vacio, cls.prod, cls.cis = _sembrar()
        # asignación «desde el último service» con base manual
        r = cls.c.post(f"{API}/planes/{cls.plan}/equipos", json={"cis": cls.cis[:3], "base": "MANUAL", "hs": 0, "fecha": "2026-01-01"})
        assert r.status_code == 200, r.text
        r = cls.c.post(f"{API}/planes/{cls.vacio}/equipos", json={"cis": cls.cis[3:4], "base": "MANUAL", "hs": 0, "fecha": "2026-01-01"})
        assert r.status_code == 200, r.text

    def test_01_restante_coincide_con_vencimientos(self):
        estado = self.c.get(API).json()
        for base in ("manual", "d30", "d90"):
            r = self.c.get(f"{API}/proyeccion", params={"dias": 90, "base": base})
            self.assertEqual(r.status_code, 200, r.text)
            proy = {e["asignacion_id"]: e for e in r.json()["equipos"]}
            self.assertEqual(len(proy), len(estado))
            for fila in estado:
                self.assertEqual(proy[fila["id"]]["restante"], fila["restante"], fila["ci"])

    def test_02_manual_manda_y_sin_ritmo(self):
        ci = self.cis[0]
        r = self.c.put(f"{API}/ritmo/{ci}", json={"hs_dia": 10})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["hs_dia"], 10)
        for base in ("manual", "d30", "d90"):
            eq = {e["ci"]: e for e in self.c.get(f"{API}/proyeccion", params={"cis": ",".join(self.cis), "base": base}).json()["equipos"] if e["plan_id"] == self.plan}
            self.assertEqual(eq[ci.upper()]["ritmo"]["hs_dia"], 10)
            self.assertEqual(eq[ci.upper()]["ritmo"]["origen"], "MANUAL")
        eq = {e["ci"]: e for e in self.c.get(f"{API}/proyeccion", params={"cis": ",".join(self.cis), "base": "manual"}).json()["equipos"] if e["plan_id"] == self.plan}
        otro = eq[self.cis[1].upper()]
        if otro["ritmo"]["origen"] == "NINGUNO":
            self.assertTrue(otro["sin_ritmo"])
            self.assertEqual(otro["ciclos"], [])
        # vencido (base 0 h y la lectura actual muy por encima): primer servicio hoy, siguiente un período después
        e = eq[ci.upper()]
        if e["restante"] is not None and e["restante"] < 0:
            self.assertEqual(e["ciclos"][0]["dia"], 0)
            self.assertEqual(e["ciclos"][0]["estado"], "VENCIDO")
            self.assertEqual(e["ciclos"][1]["dia"], 25)
        self.assertIn(self.c.get(f"{API}/ritmo").status_code, (200,))
        self.assertTrue(any(x["ci"] == ci.upper() and x["hs_dia"] == 10 for x in self.c.get(f"{API}/ritmo").json()))
        r = self.c.put(f"{API}/ritmo/{ci}", json={"hs_dia": 30})
        self.assertEqual(r.status_code, 422)

    def test_03_insumos_variantes_y_consolidado(self):
        ace, fil, alt = self.prod
        ci = self.cis[0]
        self.c.put(f"{API}/ritmo/{ci}", json={"hs_dia": 10})
        for i, cis_ in enumerate(self.cis[1:3]):
            self.c.put(f"{API}/ritmo/{cis_}", json={"hs_dia": 5})
        r = self.c.post(f"{API}/planes/{self.plan}/insumos", json={"producto_id": ace, "cantidad": 40, "cada_ciclos": 1})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.c.post(f"{API}/planes/{self.plan}/insumos", json={"producto_id": fil, "cantidad": 1, "cada_ciclos": 2})
        self.assertEqual(len(r.json()), 2)
        self.assertEqual(self.c.post(f"{API}/planes/{self.plan}/insumos", json={"producto_id": fil, "cantidad": 1}).status_code, 422)
        r = self.c.post(f"{API}/planes/{self.plan}/equipos/{ci}/insumos", json={"producto_id": ace, "accion": "MOD", "cantidad": 38, "nota": "cárter 38 L"})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.c.post(f"{API}/planes/{self.plan}/equipos/{ci}/insumos", json={"producto_id": alt, "accion": "ADD", "cantidad": 1, "cada_ciclos": 1})
        self.assertEqual(len(r.json()), 2)
        d = self.c.get(f"{API}/proyeccion", params={"cis": ",".join(self.cis[:3]), "dias": 90}).json()
        d["equipos"] = [e for e in d["equipos"] if e["plan_id"] == self.plan]
        eq = {e["ci"]: e for e in d["equipos"]}
        e0 = eq[ci.upper()]
        n0 = len(e0["ciclos"])
        mio = {i["producto_id"]: i for i in e0["insumos"]}
        self.assertEqual(mio[ace]["requerido"], 38 * n0)
        self.assertEqual(mio[fil]["requerido"], (n0 + 1) // 2)
        self.assertEqual(mio[alt]["requerido"], n0)
        ins = {i["producto_id"]: i for i in d["insumos"]}
        esperado = sum((38 if e["ci"] == ci.upper() else 40) * len(e["ciclos"]) for e in d["equipos"])
        self.assertEqual(ins[ace]["requerido"], esperado)
        self.assertEqual(ins[ace]["stock_actual"], 50)
        self.assertEqual(ins[ace]["a_comprar"], max(0, esperado - 50))
        self.assertEqual(ins[ace]["unidad"], "Litro TEST")
        # editor
        ed = self.c.get(f"{API}/insumos").json()
        self.assertTrue(any(p["id"] == self.plan and len(p["lineas"]) == 2 for p in ed["planes"]))
        self.assertTrue(self.c.get(f"{API}/productos", params={"q": "TST-"}).json())
        # DEL quita la línea
        v = self.c.get(f"{API}/planes/{self.plan}/equipos/{ci}/insumos").json()
        vid = next(x["id"] for x in v if x["producto_id"] == ace)
        r = self.c.put(f"{API}/planes/{self.plan}/equipos/{ci}/insumos/{vid}", json={"producto_id": ace, "accion": "DEL"})
        self.assertEqual(r.status_code, 200, r.text)
        e0 = next(e for e in self.c.get(f"{API}/proyeccion", params={"cis": ci}).json()["equipos"] if e["plan_id"] == self.plan)
        self.assertNotIn(ace, {i["producto_id"] for i in e0["insumos"]})
        self.assertEqual(self.c.delete(f"{API}/planes/{self.plan}/equipos/{ci}/insumos/{vid}").status_code, 200)

    def test_04_plan_sin_insumos_no_falla(self):
        ci = self.cis[3]
        self.c.put(f"{API}/ritmo/{ci}", json={"hs_dia": 8})
        d = self.c.get(f"{API}/proyeccion", params={"cis": ci, "dias": 180})
        self.assertEqual(d.status_code, 200, d.text)
        e = next(x for x in d.json()["equipos"] if x["plan_id"] == self.vacio)
        self.assertTrue(e["sin_insumos"])
        self.assertEqual(e["insumos"], [])
        self.assertTrue(e["ciclos"])

    def test_05_pdf_numerado(self):
        r1 = self.c.get(f"{API}/proyeccion/informe", params={"cis": ",".join(self.cis), "dias": 90})
        self.assertEqual(r1.status_code, 200, r1.text[:300])
        self.assertTrue(r1.content.startswith(b"%PDF"))
        n1 = unquote(r1.headers["x-informe-nombre"])
        r2 = self.c.get(f"{API}/proyeccion/informe", params={"cis": ",".join(self.cis), "dias": 90})
        n2 = unquote(r2.headers["x-informe-nombre"])
        self.assertRegex(n1, r"^PR-\d{5} PROYECCIÓN DE MANTENIMIENTO PREVENTIVO\.PDF$")
        self.assertEqual(int(n2[3:8]), int(n1[3:8]) + 1)
        with open(os.path.join(TMP_DIR, "proyeccion.pdf"), "wb") as f:
            f.write(r2.content)

    def test_06_validaciones_y_sesion(self):
        self.assertEqual(self.c.get(f"{API}/proyeccion", params={"dias": 0}).status_code, 422)
        anon = httpx.Client(base_url=f"http://127.0.0.1:{PUERTO}", follow_redirects=False)
        self.assertIn(anon.get(f"{API}/proyeccion").status_code, (401, 403, 302, 303))

    def test_07_algoritmo_prototipo(self):
        """Datos del prototipo al 05/12/2026: 15 servicios para M-42, M-34, M-40, M-30 y M-09 a 90 días."""
        hoy = date(2026, 12, 5)
        datos = [("M-42", -202, "VENCIDO", 7.9), ("M-34", -15, "VENCIDO", 7.17), ("M-40", 3, "PROXIMO", 8.1),
                 ("M-30", 39, "AL_DIA", 6.6), ("M-09", 54, "AL_DIA", 6.43)]
        total = 0
        for ci, rest, est, hs in datos:
            fila = {"estado": est, "lectura": {"hs": 1000}, "componentes": [{"clave": "hs", "intervalo": 250, "restante": rest}]}
            pr = mproy.proyectar(fila, {"aviso_pct": 15}, hs, 0, 90, hoy)
            total += len(pr["ciclos"])
            if ci == "M-42":
                self.assertEqual((pr["ciclos"][0]["dia"], pr["ciclos"][0]["atraso"]), (0, 26))
                self.assertEqual(pr["ciclos"][1]["dia"], 32)
        self.assertEqual(total, 15)
        fila = {"estado": "AL_DIA", "lectura": {}, "componentes": [{"clave": "hs", "intervalo": 250, "restante": 100}]}
        self.assertTrue(mproy.proyectar(fila, {"aviso_pct": 10}, 0, 0, 90, hoy)["sin_ritmo"])
        # vencido por horas sin ritmo, pero el plan también vence por días: el primer servicio es hoy
        fila = {"estado": "VENCIDO", "lectura": {}, "componentes": [{"clave": "hs", "intervalo": 250, "restante": -40},
                                                                   {"clave": "dias", "intervalo": 30, "restante": 27}]}
        pr = mproy.proyectar(fila, {"aviso_pct": 10}, 0, 0, 90, hoy)
        self.assertEqual([(c["dia"], c["estado"]) for c in pr["ciclos"]], [(0, "VENCIDO"), (30, "PROGRAMADO"), (60, "PROGRAMADO"), (90, "PROGRAMADO")])
        self.assertEqual(pr["vence_por"], "horas")


if __name__ == "__main__":
    unittest.main(verbosity=2)
