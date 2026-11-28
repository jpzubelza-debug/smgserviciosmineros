"""Personal › Informe de roles: el detalle de operadores por rol coincide con los números de cada fila, y el ranking
de polivalentes cuenta solo roles de equipo.

No importa main ni toca dashboard.db: arma una base en memoria y, si existe dashboard.db, verifica también una COPIA.

    .venv-1\\Scripts\\python.exe -m unittest tests.test_personal_funciones_informe -v
"""
import os
import sqlite3
import sys
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
import personal_funciones as pf  # noqa: E402

HOY = "2026-11-28"


def base_sintetica():
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE personal (legajo TEXT PRIMARY KEY, nombre TEXT, activo TEXT);
        CREATE TABLE centros_costos (id INTEGER PRIMARY KEY, nombre TEXT);
        CREATE TABLE proyectos_habilitacion (id INTEGER PRIMARY KEY, nombre TEXT, clave TEXT, activo INTEGER DEFAULT 1);
        CREATE TABLE personal_habilitaciones (legajo TEXT, proyecto_id INTEGER, fecha_vencimiento TEXT);
        CREATE TABLE tarja_roles (legajo TEXT, desde TEXT, funcion_id INTEGER, PRIMARY KEY (legajo, desde));
        CREATE TABLE tarja_registros (id INTEGER PRIMARY KEY, legajo TEXT, fecha TEXT, centro_costo_id INTEGER,
                                      horas_efectivas REAL, UNIQUE (legajo, fecha));
    """)
    pf.migrar(conn)
    for n in ("Jefe de Obra", "Técnico HyS"):
        pf.crear(conn, {"nombre": n}, "test")
    fid = {f["nombre"]: f["id"] for f in pf.listar(conn)}
    conn.executemany("INSERT INTO personal VALUES (?, ?, ?)", [
        ("1", "ANA POLIVALENTE", "ACTIVO"),    # Excavadora + Pala + Motoniveladora + Mecánico; elige en la Tarja
        ("2", "BETO EXCAVADORA", "ACTIVO"),    # solo Excavadora
        ("3", "CARLA SIN CARGAR", "ACTIVO"),   # tiene Chofer, pero en la Tarja se le eligió Excavadora
        ("4", "DANI INACTIVO", "INACTIVO"),    # Excavadora, trabajó en el período y hoy está inactivo
        ("5", "EMA SIN ROL", "ACTIVO"),        # sin roles, trabajó
        ("6", "FEDE SIN ELEGIR", "ACTIVO"),    # dos roles, nunca eligió
        ("7", "GABI JEFE", "ACTIVO"),          # solo roles que no son de equipo
        ("8", "HUGO OTRO SITIO", "ACTIVO"),    # Excavadora, habilitado en otro sitio
    ])
    asig = {"1": ["Excavadora", "Pala Cargadora", "Motoniveladora", "Mecánico"], "2": ["Excavadora"], "3": ["Chofer"],
            "4": ["Excavadora"], "6": ["Topadora", "Retroexcavadora"], "7": ["Jefe de Obra", "Técnico HyS"],
            "8": ["Excavadora"]}
    for legajo, roles in asig.items():
        pf.asignar(conn, legajo, [fid[n] for n in roles], "test")
    conn.executemany("INSERT INTO centros_costos VALUES (?, ?)", [(10, "Obra Norte"), (20, "Obra Sur")])
    conn.executemany("INSERT INTO proyectos_habilitacion (id, nombre, clave) VALUES (?, ?, ?)", [(1, "Uno", "uno"), (2, "Dos", "dos")])
    conn.executemany("INSERT INTO personal_habilitaciones VALUES (?, ?, '2027-01-01')",
                     [(l, 1) for l in ("1", "2", "3", "4", "5", "6", "7")] + [("8", 2)])
    conn.executemany("INSERT INTO tarja_roles VALUES (?, ?, ?)", [
        ("1", "2026-11-01", fid["Excavadora"]), ("1", "2026-11-03", fid["Pala Cargadora"]),
        ("1", "2026-11-05", fid["Mecánico"]), ("1", HOY, fid["Excavadora"]),
        ("3", "2026-11-01", fid["Excavadora"]),
    ])
    reg = [("1", "2026-11-01", 10, 8), ("1", "2026-11-02", 10, 8), ("1", "2026-11-03", 10, 9), ("1", "2026-11-05", 10, 7),
           ("1", HOY, 20, 8),
           ("2", "2026-11-02", 10, 10), ("2", HOY, 10, 10),
           ("3", "2026-11-04", 20, 6),
           ("4", "2026-11-02", 10, 5),
           ("5", "2026-11-02", 10, 4), ("5", HOY, 10, 4),
           ("6", "2026-11-03", 20, 9),
           ("8", "2026-11-02", 20, 11),
           ("2", "2026-10-15", 10, 99)]  # fuera del período
    conn.executemany("INSERT INTO tarja_registros (legajo, fecha, centro_costo_id, horas_efectivas) VALUES (?, ?, ?, ?)", reg)
    conn.commit()
    return conn


def fila(res, nombre):
    return next(r for r in res["roles"] if r["nombre"] == nombre)


class InformeDetalleSintetico(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = base_sintetica()
        cls.res = pf.informe(cls.conn, "2026-11-01", HOY, HOY)

    def test_detalle_coincide_con_la_fila(self):
        self.assertEqual(pf.verificar_detalle(self.res), [])

    def test_excavadora(self):
        r = fila(self.res, "Excavadora")
        self.assertEqual((r["asignados"], r["unico"], r["operadores"]), (3, 2, 5))  # activos 1, 2, 8; operan 1, 2, 3, 4, 8
        det = {x["legajo"]: x for x in r["detalle"]}
        self.assertEqual(det["3"]["grupo"], "sin_cargar")
        self.assertEqual(det["4"]["grupo"], "inactivo")
        self.assertEqual(det["1"]["otros_roles"], ["Mecánico", "Motoniveladora", "Pala Cargadora"])
        self.assertTrue(det["1"]["hoy_con_este_rol"])
        self.assertEqual(det["1"]["obra_hoy"], "Obra Sur")
        self.assertEqual((det["1"]["dias"], det["1"]["horas"]), (3, 24.0))
        self.assertEqual(det["2"]["horas"], 20.0)  # el registro de octubre queda afuera
        # orden: con el rol (por horas desc), después los que no lo tienen cargado, después los inactivos
        self.assertEqual([x["legajo"] for x in r["detalle"]], ["1", "2", "8", "3", "4"])

    def test_filas_especiales(self):
        self.assertEqual([x["legajo"] for x in fila(self.res, "Sin rol")["detalle"]], ["5"])
        sin_elegir = fila(self.res, "Sin elegir")
        self.assertEqual([x["legajo"] for x in sin_elegir["detalle"]], ["6"])
        self.assertEqual(sin_elegir["detalle"][0]["otros_roles"], ["Retroexcavadora", "Topadora"])

    def test_rol_sin_operadores(self):
        r = fila(self.res, "Camión Regador")
        self.assertEqual((r["asignados"], r["detalle"]), (0, []))

    def test_ranking(self):
        rk = {x["legajo"]: x for x in self.res["ranking"]}
        self.assertNotIn("7", rk)   # solo roles excluidos
        self.assertNotIn("4", rk)   # inactivo
        self.assertEqual(rk["1"]["roles_habilitados"], 3)   # Mecánico no cuenta
        self.assertEqual(rk["1"]["equipos_operados"], 2)    # Excavadora y Pala (Mecánico no cuenta)
        self.assertEqual(rk["1"]["horas"], 40.0)            # todas las horas del período, con cualquier rol
        mec = next(c for c in rk["1"]["roles"] if c["nombre"] == "Mecánico")
        self.assertFalse(mec["equipo"])
        self.assertEqual(rk["3"]["equipos_operados"], 1)    # operó Excavadora sin tenerla cargada
        self.assertIn({"nombre": "Excavadora", "equipo": True, "en_ficha": False, "operado": True}, rk["3"]["roles"])
        self.assertEqual(self.res["ranking"][0]["legajo"], "1")
        self.assertEqual(rk["6"]["equipos_operados"], 0)    # sin elegir no cuenta como equipo operado

    def test_excluidos_sin_acentos(self):
        self.assertFalse(pf.es_rol_de_equipo("Técnico HyS"))
        self.assertFalse(pf.es_rol_de_equipo("mecanico"))
        self.assertTrue(pf.es_rol_de_equipo("Excavadora"))

    def test_sitio(self):
        uno = pf.informe(self.conn, "2026-11-01", HOY, HOY, "uno")
        self.assertEqual(pf.verificar_detalle(uno), [])
        exc = fila(uno, "Excavadora")
        self.assertNotIn("8", [x["legajo"] for x in exc["detalle"]])
        self.assertEqual((exc["asignados"], exc["operadores"]), (2, 4))
        dos = pf.informe(self.conn, "2026-11-01", HOY, HOY, "dos")
        self.assertEqual(pf.verificar_detalle(dos), [])
        self.assertEqual([x["legajo"] for x in dos["ranking"]], ["8"])
        self.assertEqual(dos["resumen"]["dias_periodo"], 1)


DB_REAL = os.getenv("SMG_TEST_DB_ORIGEN") or os.path.join(BASE_DIR, "dashboard.db")


@unittest.skipUnless(os.path.exists(DB_REAL), "sin dashboard.db")
class InformeDetalleBaseReal(unittest.TestCase):
    """Sobre una copia en memoria de la base: el detalle coincide con la tabla en varios períodos y sitios."""

    def test_detalle_coincide(self):
        origen = sqlite3.connect(f"file:{DB_REAL}?mode=ro", uri=True)
        conn = sqlite3.connect(":memory:")
        origen.backup(conn)
        origen.close()
        sitios = [None] + [r[0] for r in conn.execute("SELECT clave FROM proyectos_habilitacion")]
        for desde, hasta in (("2026-11-01", HOY), ("2026-01-01", HOY), ("2025-12-01", "2026-06-30")):
            for sitio in sitios:
                with self.subTest(desde=desde, hasta=hasta, sitio=sitio):
                    res = pf.informe(conn, desde, hasta, HOY, sitio)
                    self.assertEqual(pf.verificar_detalle(res), [])
                    self.assertTrue(all(x["roles_habilitados"] or x["equipos_operados"] for x in res["ranking"]))


if __name__ == "__main__":
    unittest.main()
