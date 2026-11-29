"""Novedades con varias fallas: posible_multiple, reporte con «sigue igual» y dividir (todo o nada).

Sobre una COPIA de dashboard.db en una carpeta temporal; no levanta servidor.

    .venv-1\\Scripts\\python.exe -m unittest tests.test_novedades_dividir -v
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
import mantenimiento as mt  # noqa: E402

DB_REAL = os.getenv("SMG_TEST_DB_ORIGEN") or os.path.join(BASE_DIR, "dashboard.db")
EJEMPLO = ("Cable de acelerador roto , vidrio trasero izq con acrílico , mangueras del brazo con bastantes desgaste , "
           "aire acondicionado no sirve , estabilizador derecho se baja solo , fallas electrónica")


class DividirNovedades(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="smg_test_div_")
        ruta = os.path.join(cls.tmp, "dashboard.db")
        origen = sqlite3.connect(f"file:{DB_REAL}?mode=ro", uri=True)
        destino = sqlite3.connect(ruta)
        origen.backup(destino)
        origen.close()
        destino.close()
        cls.conn = sqlite3.connect(ruta, isolation_level=None)
        cls.conn.row_factory = sqlite3.Row
        cls.conn.execute("PRAGMA foreign_keys = ON")
        mt.migrar(cls.conn)
        fila = cls.conn.execute(f"SELECT codigo FROM vehiculos WHERE {mt.VEHICULO_ACTIVO_SQL} AND TRIM(COALESCE(codigo, '')) <> '' "
                                "ORDER BY codigo LIMIT 1").fetchone()
        if not fila:
            raise unittest.SkipTest("La base no tiene equipos activos.")
        cls.ci = fila["codigo"].strip()

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.conn.execute("BEGIN")

    def tearDown(self):
        self.conn.execute("ROLLBACK")

    def _nueva(self, texto, prioridad="NORMAL"):
        return mt.crear_novedad(self.conn, {"ci": self.ci, "descripcion": texto, "prioridad": prioridad}, "Operador Test", "T-1", "APP")

    def test_migracion_agrega_columnas(self):
        columnas = {f[1] for f in self.conn.execute("PRAGMA table_info(mt_novedades)")}
        self.assertTrue({"posible_multiple", "dividida_de", "dividida_en"} <= columnas)

    def test_marca_posible_multiple(self):
        self.assertTrue(self._nueva(EJEMPLO)["posible_multiple"])
        self.assertFalse(self._nueva("Pinchadura cubierta delantera, vidrio roto")["posible_multiple"])  # 2 ítems: no
        self.assertFalse(self._nueva("1,5 litros de aceite de pérdida")["posible_multiple"])

    def test_reporte_con_sigue_igual(self):
        vieja = self._nueva("Luz de stop quemada")
        r = mt.crear_reporte(self.conn, [{"ci": self.ci, "descripcion": "Bocina no anda"}], "Operador Test", "T-2", "APP",
                             confirmar=[{"novedad_id": vieja["id"], "comentario": "Desde el parte"}])
        self.assertEqual(len(r["novedades"]), 1)
        self.assertEqual(r["confirmadas"][0]["confirmaciones"], vieja["confirmaciones"] + 1)
        solo = mt.crear_reporte(self.conn, None, "Operador Test", "T-3", "APP", confirmar=[{"novedad_id": vieja["id"]}])
        self.assertEqual(solo["novedades"], [])

    def test_reporte_todo_o_nada(self):
        antes = self.conn.execute("SELECT COUNT(*) FROM mt_novedades").fetchone()[0]
        self.conn.execute("SAVEPOINT s")
        with self.assertRaises(mt.MtError):
            mt.crear_reporte(self.conn, [{"ci": self.ci, "descripcion": "Bocina no anda"}, {"ci": self.ci, "descripcion": ""}],
                             "Operador Test", "T-1", "APP")
        self.conn.execute("ROLLBACK TO s")  # lo que hace _mt_ejecutar con la transacción
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM mt_novedades").fetchone()[0], antes)

    def test_dividir_hereda_y_cierra_original(self):
        orig = self._nueva(EJEMPLO, "URGENTE")
        mt.confirmar_novedad(self.conn, orig["id"], "Otro Operador", "T-9", "sigue")
        self.conn.execute("INSERT INTO mt_fotos (novedad_id, archivo, bytes, tipo, subida_por, subida_en) VALUES (?, 'x/a.jpg', 10, "
                          "'image/jpeg', 'Operador Test', '2026-11-01 10:00:00')", (orig["id"],))
        copias = []
        items = [{"descripcion": t} for t in mt.separar_novedades(EJEMPLO)]
        r = mt.dividir_novedad(self.conn, orig["id"], items, "Supervisor", lambda a, n: copias.append((a, n)) or f"x/copia{n}.jpg")
        self.assertEqual(len(r["novedades"]), 6)
        self.assertEqual(len(copias), 6)
        o = r["original"]
        self.assertEqual(o["estado"], "CERRADA")
        self.assertTrue(o["dividida"])
        self.assertEqual(json.loads(o["dividida_en"]), [n["id"] for n in r["novedades"]])
        f = self.conn.execute("SELECT * FROM mt_novedades WHERE id = ?", (orig["id"],)).fetchone()
        self.assertEqual(f["descripcion"], EJEMPLO)  # no se borra
        for n in r["novedades"]:
            self.assertEqual((n["ci"], n["prioridad"], n["estado"], n["reportada_por"], n["legajo_reporta"], n["creada_en"], n["dividida_de"]),
                             (orig["ci"], "URGENTE", "ABIERTA", "Operador Test", "T-1", orig["creada_en"], orig["id"]))
            self.assertEqual(n["confirmaciones"], 1)
            self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM mt_novedad_confirmaciones WHERE novedad_id = ?", (n["id"],)).fetchone()[0], 1)
            self.assertEqual(self.conn.execute("SELECT archivo FROM mt_fotos WHERE novedad_id = ?", (n["id"],)).fetchone()[0], f"x/copia{n['id']}.jpg")
        with self.assertRaises(mt.MtError):
            mt.dividir_novedad(self.conn, orig["id"], items, "Supervisor", lambda a, n: a)  # ya cerrada

    def test_dividir_en_ot_pasa_la_ot_a_la_primera(self):
        orig = self._nueva("Pérdida de aceite, luz de stop quemada, bocina no anda")
        legajo = self.conn.execute("SELECT TRIM(CAST(legajo AS TEXT)) FROM personal WHERE TRIM(COALESCE(legajo, '')) <> '' AND UPPER(COALESCE(activo, 'ACTIVO')) = 'ACTIVO' LIMIT 1").fetchone()
        if not legajo:
            self.skipTest("Sin personal para asignar mecánico.")
        res = mt.resolver_novedad(self.conn, orig["id"], {"decision": "OT", "mecanicos": [legajo[0]]}, "Supervisor")
        ot_id = res["ot"]["id"]
        r = mt.dividir_novedad(self.conn, orig["id"], ["Pérdida de aceite", "Luz de stop quemada", "Bocina no anda"], "Supervisor", lambda a, n: a)
        primera, *resto = r["novedades"]
        self.assertEqual((primera["estado"], primera["ot_id"]), ("EN_OT", ot_id))
        self.assertTrue(all(n["estado"] == "ABIERTA" and not n["ot_id"] for n in resto))
        self.assertEqual(self.conn.execute("SELECT novedad_id FROM mt_ordenes WHERE id = ?", (ot_id,)).fetchone()[0], primera["id"])
        self.assertIsNone(r["original"]["ot_id"])

    def test_dividir_pide_dos_items(self):
        orig = self._nueva(EJEMPLO)
        with self.assertRaises(mt.MtError):
            mt.dividir_novedad(self.conn, orig["id"], [{"descripcion": "Solo una"}, {"descripcion": "  "}], "Supervisor", lambda a, n: a)

    def test_listado_es_solo_lectura(self):
        orig = self._nueva(EJEMPLO)
        self.conn.execute("UPDATE mt_novedades SET posible_multiple = 0 WHERE id = ?", (orig["id"],))  # como una ya cargada
        lista = mt.listar_posibles_multiples(self.conn)
        self.assertIn(orig["id"], [x["id"] for x in lista])
        self.assertEqual(self.conn.execute("SELECT posible_multiple FROM mt_novedades WHERE id = ?", (orig["id"],)).fetchone()[0], 0)
        self.assertTrue(mt.detalle_novedad(self.conn, orig["id"])["posible_multiple"])  # la marca se calcula al mostrar


if __name__ == "__main__":
    unittest.main()
