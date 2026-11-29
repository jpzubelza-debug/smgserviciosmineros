"""separarNovedades (ui/separar-novedades.js) y su espejo mantenimiento.separar_novedades con los mismos casos.

    .venv-1\Scripts\python.exe -m unittest tests.test_separar_novedades -v

La parte JS corre en Edge vía Playwright (no hay Node); si no está disponible, esa parte se saltea.
"""
import json
import os
import sys
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
import mantenimiento  # noqa: E402

with open(os.path.join(BASE_DIR, "tests", "fixtures", "separar_novedades.json"), encoding="utf-8") as _f:
    CASOS = json.load(_f)


class SepararNovedadesPython(unittest.TestCase):
    def test_casos(self):
        for caso in CASOS:
            with self.subTest(caso["nombre"]):
                self.assertEqual(mantenimiento.separar_novedades(caso["texto"]), caso["esperado"])

    def test_ejemplo_da_seis(self):
        self.assertEqual(len(mantenimiento.separar_novedades(CASOS[0]["texto"])), 6)


class SepararNovedadesJs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise unittest.SkipTest("Playwright no está instalado.")
        cls._pw = sync_playwright().start()
        try:
            cls._nav = cls._pw.chromium.launch(channel="msedge", headless=True)
        except Exception as exc:  # sin Edge
            cls._pw.stop()
            raise unittest.SkipTest(f"No se pudo abrir el navegador: {exc}")
        cls.page = cls._nav.new_page()
        with open(os.path.join(BASE_DIR, "ui", "separar-novedades.js"), encoding="utf-8") as f:
            cls.page.add_script_tag(content=f.read())

    @classmethod
    def tearDownClass(cls):
        cls._nav.close()
        cls._pw.stop()

    def test_casos(self):
        for caso in CASOS:
            with self.subTest(caso["nombre"]):
                self.assertEqual(self.page.evaluate("t => separarNovedades(t)", caso["texto"]), caso["esperado"])


if __name__ == "__main__":
    unittest.main()
