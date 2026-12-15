"""Centros de costos activos / inactivos: un centro inactivo no se ofrece en ningún listado de los demás módulos.

Se ejecuta sobre una COPIA de dashboard.db en una carpeta temporal (DATA_DIR se fija antes de importar main).

    .venv-1\\Scripts\\python.exe -m unittest tests.test_centros_activos -v
"""
import hashlib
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
TMP_DIR = tempfile.mkdtemp(prefix="smg_test_cc_activos_")
DB_COPIA = os.path.join(TMP_DIR, "dashboard.db")
_o = sqlite3.connect(f"file:{os.path.join(BASE_DIR, 'dashboard.db')}?mode=ro", uri=True)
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

CC, OTRO = 106, 1
CLAVE = "clave-supervisor"


def db():
    conn = sqlite3.connect(DB_COPIA, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def cliente(usuario, clave):
    c = httpx.Client(base_url=f"http://127.0.0.1:{PUERTO}", follow_redirects=False, timeout=60)
    r = c.post("/login", data={"username": usuario, "password": clave})
    assert r.status_code == 302 and "error" not in r.headers["location"], r.headers
    return c


def ok(r):
    assert r.status_code == 200, f"{r.status_code}: {r.text[:600]}"
    return r.json()


class CentrosActivosTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with db() as conn:
            cls.sup_id = conn.execute(
                """INSERT INTO usuarios (nombre_apellido, correo, password_hash, estado, tipo_usuario, modulos_json, paneles_json, acciones_json)
                   VALUES ('Sup CC', 'sup.cc@example.com', ?, 'ACTIVO', 'SUPERVISOR_OBRA', '["operaciones"]', '{}', '{}')""",
                (hashlib.sha256(CLAVE.encode()).hexdigest(),)).lastrowid
            conn.executemany("INSERT INTO usuario_centros_costos VALUES (?, ?)", [(cls.sup_id, CC), (cls.sup_id, OTRO)])
            cls.nombre = conn.execute("SELECT nombre FROM centros_costos WHERE id = ?", (CC,)).fetchone()[0]
            cls.parte = conn.execute("SELECT id FROM horas_maquinas WHERE obra LIKE ? LIMIT 1", (f"{CC} -%",)).fetchone()
        cls.adm = cliente("contingencia_test", "clave-contingencia-test")
        cls.sup = cliente("sup.cc@example.com", CLAVE)

    def activar(self, activo):
        return ok(self.adm.put(f"/api/operaciones/centros-costos/{CC}/activo", json={"activo": activo}))

    def listados(self):
        """{listado: True si el centro CC aparece}"""
        a = self.adm
        texto = f"{CC} - {self.nombre}"
        tarja = ok(a.get("/api/tarja/opciones"))["centros_costos"]
        return {
            "operaciones": any(f["id"] == CC for f in ok(a.get("/operaciones/centros-costos"))["data"]),
            "partes y app de operadores": texto in ok(a.get("/operaciones/metadata"))["centros_costos"],
            "logistica": any(f["id"] == CC for f in ok(a.get("/recursos/centros-costos"))),
            "compras": any(f["id"] == CC for f in ok(a.get("/compras/metadata"))["centros_costos"]),
            "facturacion": any(f["id"] == CC for f in ok(a.get("/api/facturacion/catalogos"))["centros_costos"]),
            "administracion": any(f["id"] == CC for f in ok(a.get("/admin/centros-costos"))),
            "mantenimiento": any(f["id"] == CC for f in ok(a.get("/api/mantenimiento/opciones"))["centros_costos"]),
            "actas": any(f["id"] == CC for f in ok(a.get("/api/actas-medicion/opciones"))["centros_costos"]),
            "obra (administrador)": any(o["id"] == CC for o in ok(a.get("/api/obra/contexto"))["obras"]),
            "obra (supervisor)": any(o["id"] == CC for o in ok(self.sup.get("/api/obra/contexto"))["obras"]),
            "tarja (activo)": next(c["activo"] for c in tarja if c["id"] == CC) != 0,
        }

    def test_inactivo_desaparece_de_todos_los_listados_y_vuelve_al_reactivar(self):
        self.assertTrue(all(self.listados().values()), self.listados())
        self.assertIn("inactivo", self.activar(False)["mensaje"])
        self.assertEqual([k for k, v in self.listados().items() if v], [], "el inactivo no se ofrece en ningún módulo")
        # La pantalla de Centros de costos lo sigue mostrando (marcado) para poder reactivarlo.
        fila = next(f for f in ok(self.adm.get("/operaciones/centros-costos", params={"todos": 1}))["data"] if f["id"] == CC)
        self.assertEqual(fila["activo"], 0)
        # No se puede crear otro con el mismo código: el mensaje dice que está inactivo.
        r = self.adm.post("/api/operaciones/centros-costos", json={"id": CC, "nombre": "Otro nombre"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("inactivo", r.json()["detail"])
        # El supervisor deja de ver esa obra, pero la asignación se conserva.
        self.assertEqual(ok(self.sup.get("/me"))["centros_costos"], [OTRO])
        self.assertEqual(self.sup.get("/api/obra/panel", params={"desde": "2026-01-01", "hasta": "2026-01-31", "cc": CC}).status_code, 403)
        usuario = next(u for u in ok(self.adm.get("/admin/usuarios")) if u["id"] == self.sup_id)
        self.assertEqual(sorted(usuario["centros_costos"]), [OTRO, CC])

        self.activar(True)
        self.assertTrue(all(self.listados().values()), self.listados())
        self.assertEqual(ok(self.sup.get("/me"))["centros_costos"], [OTRO, CC])

    def test_parte_viejo_de_un_centro_inactivo_se_puede_corregir(self):
        if not self.parte:
            self.skipTest(f"la base no tiene partes del CC {CC}")
        with db() as conn:
            p = dict(conn.execute("SELECT * FROM horas_maquinas WHERE id = ?", (self.parte[0],)).fetchone())
        self.activar(False)
        try:
            r = self.adm.put(f"/api/horas-maquinas/{p['id']}", json={**{k: v for k, v in p.items() if v is not None},
                                                                     "descripcion_trabajos": (p["descripcion_trabajos"] or "") + " (corregido)"})
            self.assertNotIn("Centro de Costos", r.text if r.status_code != 200 else "", r.text[:300])
            # Un parte nuevo no puede usar el centro inactivo.
            nuevo = self.adm.put(f"/api/horas-maquinas/{p['id']}", json={**{k: v for k, v in p.items() if v is not None}, "obra": f"{OTRO} - X"})
            self.assertIn("no es válido", nuevo.text)
        finally:
            self.activar(True)

    def test_permisos(self):
        with db() as conn:
            conn.execute("""INSERT INTO usuarios (nombre_apellido, correo, password_hash, estado, tipo_usuario, modulos_json, paneles_json, acciones_json)
                            VALUES ('Solo consulta', 'consulta.cc@example.com', ?, 'ACTIVO', 'OPERADOR', '["operaciones"]',
                                    '{"operaciones": ["centros_costos"]}', '{"operaciones": {"centros_costos": ["consultar"]}}')""",
                         (hashlib.sha256(CLAVE.encode()).hexdigest(),))
        c = cliente("consulta.cc@example.com", CLAVE)
        self.assertEqual(c.put(f"/api/operaciones/centros-costos/{CC}/activo", json={"activo": False}).status_code, 403)
        self.assertEqual(self.adm.put("/api/operaciones/centros-costos/999999/activo", json={"activo": False}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
