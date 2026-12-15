"""Estado de la flota: Vehículos usa el estado de Mantenimiento (una sola fuente) y la Orden de Salida advierte, no bloquea.

Se ejecutan sobre una COPIA de dashboard.db en una carpeta temporal (DATA_DIR se fija antes de importar main).

    .venv-1\\Scripts\\python.exe -m unittest tests.test_estado_flota -v
"""
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone

if "main" in sys.modules:
    raise unittest.SkipTest("main ya fue importado con otra DATA_DIR; ejecute este módulo por separado.")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_REAL = os.getenv("SMG_TEST_DB_ORIGEN") or os.path.join(BASE_DIR, "dashboard.db")
TMP_DIR = tempfile.mkdtemp(prefix="smg_test_flota_")
DB_COPIA = os.path.join(TMP_DIR, "dashboard.db")
MTIME_REAL = os.path.getmtime(DB_REAL)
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

API = "/api/mantenimiento"
ID_VIAJE = 990001


def _db():
    conn = sqlite3.connect(DB_COPIA)
    conn.row_factory = sqlite3.Row
    return conn


def _ok(r, codigo=200):
    assert r.status_code == codigo, f"{r.status_code}: {r.text[:800]}"
    return r.json()


class EstadoFlotaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = httpx.Client(base_url=f"http://127.0.0.1:{PUERTO}", follow_redirects=False, timeout=60)
        r = cls.c.post("/login", data={"username": "contingencia_test", "password": "clave-contingencia-test"})
        assert r.status_code == 302, r.text

    @classmethod
    def tearDownClass(cls):
        assert os.path.getmtime(DB_REAL) == MTIME_REAL, "¡La base real fue modificada!"

    def _vehiculos(self):
        return _ok(self.c.get("/vehiculos", params={"incluir_inactivos": 1, "con_estado": 1}))

    def test_01_mismo_estado_que_mantenimiento(self):
        veh = self._vehiculos()
        mto = _ok(self.c.get(f"{API}/equipos"))
        por_ci = {e["ci"].upper(): e["estado"] for e in mto}
        activos = [v for v in veh if str(v.get("activo") or "SI").strip().upper() != "NO" and str(v.get("codigo") or "").strip()]
        self.assertEqual(len(activos), len(mto), "mismo universo de equipos")
        for v in activos:
            self.assertEqual(v["estado_mt"], por_ci[v["codigo"].strip().upper()], v["codigo"])
        cuenta = lambda lista, k: sum(1 for x in lista if x == k)  # noqa: E731
        for k in ("OPERATIVO", "FUNCIONAL", "FUERA_DE_SERVICIO"):
            self.assertEqual(cuenta([v["estado_mt"] for v in activos], k), cuenta(por_ci.values(), k), k)
        print("\n  Conteo (copia de la base):", {k: cuenta(por_ci.values(), k) for k in ("OPERATIVO", "FUNCIONAL", "FUERA_DE_SERVICIO")},
              "total", len(mto))
        # los inactivos no figuran en Mantenimiento
        for v in veh:
            if str(v.get("activo") or "SI").strip().upper() == "NO":
                self.assertIsNone(v["estado_mt"], v["codigo"])

    def test_02_sin_parametro_no_cambia_la_respuesta(self):
        veh = _ok(self.c.get("/vehiculos"))
        self.assertTrue(veh)
        self.assertNotIn("estado_mt", veh[0])

    def test_03_cambio_en_mantenimiento_se_ve_en_vehiculos(self):
        ci = next(e["ci"] for e in _ok(self.c.get(f"{API}/equipos")) if e["estado"] == "OPERATIVO")
        _ok(self.c.put(f"{API}/equipos/{ci}/estado", json={"estado": "FUNCIONAL", "motivo": "Prueba de estado de flota"}))
        v = next(x for x in self._vehiculos() if x["codigo"].strip().upper() == ci.upper())
        self.assertEqual((v["estado_mt"], v["estado_mt_motivo"]), ("FUNCIONAL", "Prueba de estado de flota"))

    def _orden(self, codigo, confirmar=False):
        with _db() as conn:  # viaje de prueba sin Orden de Salida
            conn.execute("DELETE FROM ordenes_salida WHERE id_viaje = ?", (ID_VIAJE,))
            conn.execute("DELETE FROM recursos_viaje WHERE id_viaje = ?", (ID_VIAJE,))
        with main.get_sqlite_connection() as conn:
            main.guardar_viaje_sql(conn, {"id": ID_VIAJE, "solicitante": "PRUEBA", "destino": "PRUEBA", "estado": "PENDIENTE"})
            conn.commit()
        return _ok(self.c.post("/recursos", json={"id_viaje": ID_VIAJE, "chofer": "CHOFER DE PRUEBA FLOTA", "vehiculo": f"{codigo} - X",
                                                  "destino": "PRUEBA", "confirmar_advertencias": confirmar}))

    def test_04_orden_de_salida_advierte_fuera_de_servicio_sin_bloquear(self):
        ci = next(e["ci"] for e in _ok(self.c.get(f"{API}/equipos")) if e["estado"] == "OPERATIVO")
        _ok(self.c.put(f"{API}/equipos/{ci}/estado", json={"estado": "FUERA_DE_SERVICIO", "motivo": "Motor fundido"}))
        r = self._orden(ci)
        self.assertNotIn("error", r)
        self.assertTrue(r["requiere_confirmacion"])
        self.assertEqual(len(r["advertencias_mantenimiento"]), 1)
        self.assertIn("Fuera de servicio", r["advertencias_mantenimiento"][0])
        self.assertIn("Motor fundido", r["advertencias_mantenimiento"][0])
        r = self._orden(ci, confirmar=True)
        self.assertNotIn("error", r, r)
        self.assertTrue(r["nro_orden"])
        self.assertEqual(len(r["advertencias_mantenimiento"]), 1)
        with _db() as conn:
            raw = conn.execute("SELECT raw_json FROM ordenes_salida WHERE id_viaje = ?", (ID_VIAJE,)).fetchone()[0]
        self.assertIn('"estado_mantenimiento": "FUERA_DE_SERVICIO"', raw)

    def test_05_campo_manual_no_operativo_ya_no_bloquea(self):
        # Antes: operativo = NO cortaba con «no esta operativo». Ahora manda Mantenimiento: si el equipo está Operativo
        # allí, no hay advertencia de Mantenimiento.
        ci = next(e["ci"] for e in _ok(self.c.get(f"{API}/equipos")) if e["estado"] == "OPERATIVO")
        with _db() as conn:
            conn.execute("UPDATE vehiculos SET operativo = 'NO' WHERE UPPER(TRIM(codigo)) = UPPER(?)", (ci,))
            if not conn.execute("SELECT 1 FROM mt_equipos WHERE UPPER(ci) = UPPER(?)", (ci,)).fetchone():
                conn.execute("INSERT INTO mt_equipos (ci, estado) VALUES (?, 'OPERATIVO')", (ci,))
        r = self._orden(ci, confirmar=True)
        self.assertNotIn("error", r, r)
        self.assertEqual(r["advertencias_mantenimiento"], [])

    def test_06_operativo_sin_advertencia_de_mantenimiento(self):
        ci = next(e["ci"] for e in _ok(self.c.get(f"{API}/equipos")) if e["estado"] == "OPERATIVO")
        r = self._orden(ci)  # sin advertencias: la orden sale directo, sin pedir confirmación
        self.assertNotIn("error", r, r)
        self.assertNotIn("requiere_confirmacion", r)
        self.assertEqual(r["advertencias_mantenimiento"], [])


    def test_07_ubicacion_y_ultimo_parte(self):
        """Ubicación = la de Mantenimiento (incluye el traslado manual); último parte y lecturas de partes sin verificar."""
        conn = _db()
        ci = conn.execute("SELECT codigo FROM vehiculos WHERE TRIM(COALESCE(codigo, '')) <> '' AND COALESCE(activo, 'SI') = 'SI' ORDER BY codigo LIMIT 1").fetchone()[0].strip()
        conn.execute("INSERT INTO horas_maquinas (ci, fecha_parte, obra, proyecto, hs_final, km_final, control) VALUES (?, date('now', '-3 hours'), 'X', 'X', '99999,5', 0, NULL)", (ci,))
        conn.execute("INSERT INTO horas_maquinas (ci, fecha_parte, hs_final, km_final) VALUES (?, '5023-01-01', 1, 1)", (ci,))  # fecha futura: se ignora
        conn.commit()
        conn.close()
        veh = {v["codigo"].strip(): v for v in _ok(self.c.get("/vehiculos", params={"con_estado": 1, "con_partes": 1}))}[ci]
        hoy = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%d")
        self.assertEqual((veh["ultimo_parte"], veh["hs_final"], veh["hs_final_fecha"]), (hoy, 99999.5, hoy))
        mto = {e["ci"]: e for e in _ok(self.c.get(f"{API}/equipos"))}[ci]
        self.assertEqual(veh["ubicacion_mt"], mto["ubicacion"])
        _ok(self.c.put(f"{API}/equipos/{ci}/ubicacion", json={"centro_costo_id": "2", "motivo": "A taller (prueba)"}))
        veh = {v["codigo"].strip(): v for v in _ok(self.c.get("/vehiculos", params={"con_estado": 1, "con_partes": 1}))}[ci]
        mto = {e["ci"]: e for e in _ok(self.c.get(f"{API}/equipos"))}[ci]
        self.assertEqual((veh["ubicacion_mt"], veh["ubicacion_mt_origen"]), (mto["ubicacion"], "MANUAL"))

if __name__ == "__main__":
    unittest.main()
