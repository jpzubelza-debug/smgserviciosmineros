"""Pruebas de la tabla de relevos de Tarja General › Próximos movimientos (función pura `relevos` de tarja.js).

Carga tarja.js en una página vacía de Edge (Playwright) y llama a window.TarjaMovimientos.relevos; no usa la base.

    .venv-1\\Scripts\\python.exe -m unittest tests.test_tarja_relevos -v
"""
import json
import os
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARJA_JS = os.path.join(BASE_DIR, "tarja.js")

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

# Roles de Personal (id, nombre)
AYU, REG, EXC, MOTO, ROD = (1, "Ayudante Tareas Generales"), (2, "Camión Regador"), (3, "Excavadora"), (4, "Motoniveladora"), (5, "Rodillo Compactador")
F = "2026-12-09"


def mov(legajo, nombre, lado, rol=None, funciones=None, fecha=F):
    """Movimiento como los arma procesar(): rol elegido en la tarja (roles) y roles posibles de Personal (funciones)."""
    fs = [{"id": i, "nombre": n} for i, n in (funciones or ([rol] if rol else []))]
    roles = [{"desde": "2026-11-01", "funcion_id": rol[0], "nombre": rol[1]}] if rol and len(fs) > 1 else []
    return {"legajo": legajo, "nombre": nombre, "lado": lado, "fecha": fecha, "funciones": fs, "roles": roles}


@unittest.skipIf(sync_playwright is None, "Playwright no instalado")
class RelevosTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.nav = cls.pw.chromium.launch(channel="msedge", headless=True)
        cls.pag = cls.nav.new_page()
        errores = []
        cls.pag.on("pageerror", lambda e: errores.append(str(e)))
        cls.pag.set_content("<!doctype html><html><body></body></html>")
        cls.pag.add_script_tag(path=TARJA_JS)
        assert not errores, errores
        cls.errores = errores

    @classmethod
    def tearDownClass(cls):
        cls.nav.close()
        cls.pw.stop()

    def relevos(self, ingresos, salidas):
        return self.pag.evaluate("([i, s]) => window.TarjaMovimientos.relevos(i, s)", [ingresos, salidas])

    @staticmethod
    def resumen(filas):
        """[(rol, legajo que ingresa, legajo que sale, sinRol)]"""
        return [(f["rol"], f["ingresa"] and f["ingresa"]["legajo"], f["sale"] and f["sale"]["legajo"], f["sinRol"]) for f in filas]

    def test_pares_completos_por_rol_y_apellido(self):
        ing = [mov("499", "Vasquez Ivan Jairo", "entra", AYU), mov("430", "Calisaya Daniel David", "entra", AYU),
               mov("364", "Flores Eugenio Nicolas", "entra", REG), mov("522", "Alancay Eliseo Yordan", "entra", REG)]
        sal = [mov("1054", "Valdiviezo Elian", "sale", AYU), mov("537", "Olivera Daniel Francisco", "sale", AYU),
               mov("331", "Tinte Reinaldo Wilfredo", "sale", REG), mov("369", "Bautista Jose Bernardo", "sale", REG)]
        self.assertEqual(self.resumen(self.relevos(ing, sal)), [
            (AYU[1], "430", "537", False), (AYU[1], "499", "1054", False),
            (REG[1], "522", "369", False), (REG[1], "364", "331", False)])

    def test_sobran_ingresos(self):
        ing = [mov("413", "Bejarano Carlos Daniel", "entra", EXC), mov("389", "Valle Lazaro Eugenio", "entra", EXC)]
        sal = [mov("1055", "Alarcon Diego", "sale", EXC)]
        self.assertEqual(self.resumen(self.relevos(ing, sal)), [(EXC[1], "413", "1055", False), (EXC[1], "389", None, False)])

    def test_sobran_salidas(self):
        ing = [mov("261", "Juarez Ponce Sergio", "entra", MOTO)]
        sal = [mov("460", "Llampa Silvio Abelardo", "sale", ROD), mov("307", "Machuca Matias Nicolas", "sale", MOTO)]
        self.assertEqual(self.resumen(self.relevos(ing, sal)), [(MOTO[1], "261", "307", False), (ROD[1], None, "460", False)])

    def test_sin_rol_en_ambos_lados_va_al_final(self):
        # Varios roles en Personal y ninguno elegido en la tarja → sin rol ("Elegir rol…")
        ing = [mov("32", "Cruz David Humberto", "entra", funciones=[AYU, REG]), mov("430", "Calisaya Daniel David", "entra", AYU)]
        sal = [mov("537", "Olivera Daniel Francisco", "sale", AYU), mov("99", "Abalos Juan", "sale", funciones=[EXC, MOTO])]
        self.assertEqual(self.resumen(self.relevos(ing, sal)), [
            (AYU[1], "430", "537", False), (None, "32", None, True), (None, None, "99", True)])

    def test_reempareja_al_elegir_el_rol(self):
        ing = [mov("32", "Cruz David Humberto", "entra", funciones=[REG, ROD])]
        sal = [mov("460", "Llampa Silvio Abelardo", "sale", ROD)]
        self.assertEqual(self.resumen(self.relevos(ing, sal)), [(ROD[1], None, "460", False), (None, "32", None, True)])
        # Se elige "Rodillo Compactador" para su turno: queda en el mismo renglón que el que no tenía reemplazo.
        ing[0]["roles"] = [{"desde": F, "funcion_id": ROD[0], "nombre": ROD[1]}]
        self.assertEqual(self.resumen(self.relevos(ing, sal)), [(ROD[1], "32", "460", False)])
        # Y al cambiarlo a otro rol vuelve a quedar sin par cada uno en su grupo.
        ing[0]["roles"] = [{"desde": F, "funcion_id": REG[0], "nombre": REG[1]}]
        self.assertEqual(self.resumen(self.relevos(ing, sal)), [(REG[1], "32", None, False), (ROD[1], None, "460", False)])

    def test_sin_asignar_saca_del_par(self):
        ing = [mov("430", "Calisaya Daniel David", "entra", AYU, funciones=[AYU, REG])]
        sal = [mov("537", "Olivera Daniel Francisco", "sale", AYU)]
        self.assertEqual(self.resumen(self.relevos(ing, sal)), [(AYU[1], "430", "537", False)])
        # "Sin asignar" en el selector: se borra la elección del turno (funcion_id null) → sin rol al final de la fecha,
        # y el que salía queda "sin reemplazo".
        ing[0]["roles"] = []
        self.assertEqual(self.resumen(self.relevos(ing, sal)), [(AYU[1], None, "537", False), (None, "430", None, True)])

    def test_sin_movimientos(self):
        self.assertEqual(self.relevos([], []), [])
        self.assertEqual(self.errores, [])


if __name__ == "__main__":
    unittest.main()
