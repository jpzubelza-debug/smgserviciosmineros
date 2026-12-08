"""Pruebas de Dotación requerida por centro de costo (Centros de costos) y su control en la Tarja General.

1. requerido(): herencia base → turno, 0 explícito que no hereda, sin fila = 0; dotacion.js da lo mismo (Playwright).
2. GET / PUT /operaciones/centros-costos/{id}/dotacion: reemplazo completo, vacíos y ceros no se guardan, sin valores
   fantasma por turno, función inexistente rechazada, PUT sin permiso rechazado.
3. GET /api/tarja/dotacion: dotación al cierre del día con el mismo criterio que Próximos movimientos (los que bajan ese
   día no cuentan; coincide con tarja_cambio_turno), sin rol aparte, fuera de dotación, función dada de baja, centro
   sin dotación (configurada = false, sin líneas en cero).
4. Pantalla: pestaña Dotación requerida y panel lateral de la tarja que se recalcula al cambiar el rol del turno.

Se ejecuta sobre una COPIA de dashboard.db (reusa la preparación de tests/test_tarja.py):

    .venv-1\\Scripts\\python.exe -m unittest tests.test_dotacion_requerida -v
"""
import hashlib
import json
import os
import sys
import unittest
from datetime import date, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))

import test_tarja as t  # noqa: E402  (copia la base y levanta el servidor)
import dotacion_requerida as dr  # noqa: E402
import tarja_cambio_turno as ct  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

DOTACION_JS = os.path.join(os.path.dirname(AQUI), "dotacion.js")
CC, CC_VACIO = 99001, 99002
F = date(2027, 3, 10)
FI = F.isoformat()
EDITOR = ("editor.cc@test.local", "clave-editor-1")      # centros_costos con editar + tarja consultar
LECTOR = ("lector.cc@test.local", "clave-lector-1")      # centros_costos sin editar + tarja consultar
FN = {}  # nombre → id de las funciones de prueba


def _rango(d0, d1, codigo):
    """Celdas de d0 a d1 (desplazamientos desde F, inclusive) con el mismo código."""
    return [(F + timedelta(days=k)).isoformat() for k in range(d0, d1 + 1)], codigo


class DotacionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = t._cliente()
        with t._db() as conn:
            for cc in (CC, CC_VACIO):
                conn.execute("INSERT INTO centros_costos (id, nombre, activo) VALUES (?, ?, 1)", (cc, f"OBRA PRUEBA {cc}"))
            for nombre in ("ZZ Chofer", "ZZ Mecánico", "ZZ Supervisor", "ZZ Ayudante"):
                FN[nombre] = conn.execute("INSERT INTO personal_funciones (nombre, activo, orden) VALUES (?, 1, 0)", (nombre,)).lastrowid
            # legajo, nombre, roles en Personal
            gente = (("D901", "ZZ A SUBE", ["ZZ Chofer"]), ("D902", "ZZ B BAJA", ["ZZ Chofer"]),
                     ("D903", "ZZ C PERMANECE", ["ZZ Mecánico"]), ("D904", "ZZ D VARIOS ROLES", ["ZZ Mecánico", "ZZ Supervisor"]),
                     ("D905", "ZZ E SIN ROLES", []), ("D906", "ZZ G AYUDANTE", ["ZZ Ayudante"]),
                     ("D907", "ZZ H SUPERVISOR", ["ZZ Supervisor"]))
            for lg, nombre, roles in gente:
                conn.execute("INSERT INTO personal (legajo, nombre, activo, regimen_turno) VALUES (?, ?, 'ACTIVO', 'Rotativo')", (lg, nombre))
                for r in roles:
                    conn.execute("INSERT INTO personal_funcion_asignaciones (legajo, funcion_id) VALUES (?, ?)", (lg, FN[r]))
            for (usr, clave), acciones in ((EDITOR, ["consultar", "editar"]), (LECTOR, ["consultar"])):
                conn.execute("""INSERT INTO usuarios (nombre_apellido, dni, legajo, correo, password_hash, estado, tipo_usuario, modulos_json,
                    paneles_json, acciones_json, bloqueado, intentos_fallidos, password_temporal) VALUES
                    (?, '99999998', '', ?, ?, 'ACTIVO', 'USUARIO', '["operaciones"]', ?, ?, 0, 0, 0)""",
                             (usr, usr, hashlib.sha256(clave.encode()).hexdigest(),
                              json.dumps({"operaciones": ["centros_costos", "tarja_general"]}),
                              json.dumps({"operaciones": {"centros_costos": acciones, "tarja_general": ["consultar"]}})))
        # Tarja alrededor de F (A sube el día F, B baja el día F: los dos tienen el CC ese día).
        cambios = []
        for lg, tramos in (("D901", [(-3, -1, "D"), (0, 6, str(CC))]), ("D902", [(-6, 0, str(CC)), (1, 6, "D")]),
                           ("D903", [(-3, 3, str(CC))]), ("D904", [(-2, 2, str(CC))]), ("D905", [(0, 1, str(CC))]),
                           ("D906", [(-1, 1, str(CC))]), ("D907", [(0, 2, str(CC)), (3, 4, "D")])):
            for d0, d1, cod in tramos:
                fechas, codigo = _rango(d0, d1, cod)
                cambios += [{"legajo": lg, "fecha": f, "codigo": codigo} for f in fechas]
        t._ok(cls.c.post(f"{t.API}/celdas", json={"desde": (F - timedelta(days=7)).isoformat(),
                                                   "hasta": (F + timedelta(days=7)).isoformat(), "cambios": cambios}))

    def _put(self, cc, cuerpo, cliente=None, codigo=200):
        r = (cliente or self.c).put(f"/operaciones/centros-costos/{cc}/dotacion", json=cuerpo)
        return t._ok(r, codigo) if codigo == 200 else t._err(r, codigo)

    def _control(self, cc=CC, fecha=FI):
        return t._ok(self.c.get(f"{t.API}/dotacion", params={"cc": cc, "fecha": fecha}))

    # ------------------------------------------------------------------ 1. resolución
    def test_01_requerido_herencia_base_turno(self):
        filas = {(1, "todos"): 6, (1, "noche"): 4, (2, "todos"): 1, (2, "noche"): 0, (3, "dia"): 2}
        self.assertEqual(dr.requerido(filas, 1, "todos"), 6)
        self.assertEqual(dr.requerido(filas, 1, "noche", "split"), 4, "el turno pisa la base")
        self.assertEqual(dr.requerido(filas, 1, "dia", "split"), 6, "sin fila del turno hereda la base")
        self.assertEqual(dr.requerido(filas, 2, "noche", "split"), 0, "0 explícito no hereda")
        self.assertEqual(dr.requerido(filas, 2, "dia", "split"), 1)
        self.assertEqual(dr.requerido(filas, 1, "noche", "todos"), 6, "modo todos ignora las filas por turno")
        self.assertEqual(dr.requerido(filas, 3, "dia", "split"), 2)
        self.assertEqual(dr.requerido(filas, 3, "noche", "split"), 0, "sin base ni turno = 0")
        self.assertEqual(dr.requerido(filas, 9, "todos"), 0, "sin fila = 0")

    @unittest.skipIf(sync_playwright is None, "Playwright no instalado")
    def test_02_requerido_js_igual_al_servidor(self):
        filas = {(1, "todos"): 6, (1, "noche"): 4, (2, "todos"): 1, (2, "noche"): 0, (3, "dia"): 2}
        casos = [(f, tu, m) for f in (1, 2, 3, 9) for tu in ("todos", "dia", "noche") for m in ("todos", "split")]
        with sync_playwright() as p:
            nav = p.chromium.launch()
            pag = nav.new_page()
            pag.set_content("<html><body></body></html>")
            pag.add_script_tag(path=DOTACION_JS)
            js = pag.evaluate("""([filas, casos]) => casos.map(([f, t, m]) => window.TarjaDotacion.requerido(filas, f, t, m))""",
                              [{f"{k[0]}|{k[1]}": v for k, v in filas.items()}, casos])
            nav.close()
        self.assertEqual(js, [dr.requerido(filas, f, tu, m) for f, tu, m in casos])

    # ------------------------------------------------------------------ 2. configuración
    def test_03_get_y_put_reemplazo_completo(self):
        d = t._ok(self.c.get(f"/operaciones/centros-costos/{CC}/dotacion"))
        self.assertEqual(d["modo"], "todos")
        self.assertEqual(d["requerida"], [])
        self.assertTrue({FN["ZZ Chofer"], FN["ZZ Ayudante"]} <= {f["id"] for f in d["funciones"]})
        d = self._put(CC, {"modo": "todos", "requerida": [
            {"funcion_id": FN["ZZ Chofer"], "turno": "todos", "cantidad": 2},
            {"funcion_id": FN["ZZ Mecánico"], "cantidad": "1"},
            {"funcion_id": FN["ZZ Ayudante"], "cantidad": 0},       # 0 = sin requisito: no se guarda
            {"funcion_id": FN["ZZ Supervisor"], "cantidad": ""}]})  # vacío: no se guarda
        self.assertEqual({(r["funcion_id"], r["cantidad"]) for r in d["requerida"]}, {(FN["ZZ Chofer"], 2), (FN["ZZ Mecánico"], 1)})
        d = self._put(CC, {"requerida": [{"funcion_id": FN["ZZ Mecánico"], "cantidad": 3}]})
        self.assertEqual([(r["funcion_id"], r["cantidad"]) for r in d["requerida"]], [(FN["ZZ Mecánico"], 3)], "reemplazo completo")

    def test_04_sin_valores_fantasma_por_turno(self):
        with t._db() as conn:  # filas por turno que dejaría un esquema día / noche anterior
            conn.execute("""INSERT INTO dotacion_requerida (centro_costo_id, funcion_id, turno, cantidad, actualizado_en)
                            VALUES (?, ?, 'noche', 4, '2027-01-01')""", (CC, FN["ZZ Chofer"]))
        d = self._put(CC, {"modo": "todos", "requerida": [{"funcion_id": FN["ZZ Chofer"], "turno": "todos", "cantidad": 2},
                                                          {"funcion_id": FN["ZZ Chofer"], "turno": "noche", "cantidad": 1}]})
        self.assertEqual([(r["turno"], r["cantidad"]) for r in d["requerida"]], [("todos", 2)])
        with t._db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM dotacion_requerida WHERE centro_costo_id = ? AND turno <> 'todos'",
                                          (CC,)).fetchone()[0], 0)

    def test_05_validaciones(self):
        self.assertIn("no existe", self._put(CC, {"requerida": [{"funcion_id": 987654, "cantidad": 1}]}, codigo=422))
        self.assertIn("día / noche", self._put(CC, {"modo": "split", "requerida": []}, codigo=422))
        self._put(CC, {"requerida": [{"funcion_id": FN["ZZ Chofer"], "cantidad": -1}]}, codigo=422)
        self._put(CC, {"requerida": [{"funcion_id": FN["ZZ Chofer"], "cantidad": 1.5}]}, codigo=422)
        self._put(CC, {"requerida": [{"funcion_id": FN["ZZ Chofer"], "cantidad": 1}, {"funcion_id": FN["ZZ Chofer"], "cantidad": 2}]}, codigo=422)
        self._put(123456789, {"requerida": []}, codigo=404)

    def test_06_put_sin_permiso_rechazado(self):
        self._put(CC, {"requerida": [{"funcion_id": FN["ZZ Chofer"], "cantidad": 2}]})
        lector = t._cliente(*LECTOR)
        self._put(CC, {"requerida": []}, cliente=lector, codigo=403)
        self.assertEqual(len(t._ok(lector.get(f"/operaciones/centros-costos/{CC}/dotacion"))["requerida"]), 1, "nada cambió")
        t._ok(lector.get(f"{t.API}/dotacion", params={"cc": CC, "fecha": FI}))
        editor = t._cliente(*EDITOR)
        self._put(CC, {"requerida": [{"funcion_id": FN["ZZ Chofer"], "cantidad": 2}]}, cliente=editor)

    # ------------------------------------------------------------------ 3. control en la tarja
    def _configurar(self):
        self._put(CC, {"requerida": [{"funcion_id": FN["ZZ Chofer"], "cantidad": 2}, {"funcion_id": FN["ZZ Mecánico"], "cantidad": 1},
                                     {"funcion_id": FN["ZZ Supervisor"], "cantidad": 1}]})

    def test_07_centro_sin_dotacion(self):
        d = self._control(CC_VACIO)
        self.assertFalse(d["configurada"])
        self.assertEqual(d["lineas"], [], "sin dotación ni gente: ninguna línea en cero")
        self.assertEqual(d["totales"]["requerido"], 0)

    def test_08_dotacion_al_cierre_igual_que_la_tarja(self):
        self._configurar()
        d = self._control()
        self.assertTrue(d["configurada"])
        por = {x["funcion"]: x for x in d["lineas"]}
        self.assertEqual((por["ZZ Chofer"]["requerido"], por["ZZ Chofer"]["asignado"]), (2, 1), "B baja ese día: no cuenta")
        self.assertEqual([p["legajo"] for p in por["ZZ Chofer"]["personas"]], ["D901"])
        self.assertEqual((por["ZZ Mecánico"]["requerido"], por["ZZ Mecánico"]["asignado"]), (1, 1))
        self.assertEqual((por["ZZ Ayudante"]["requerido"], por["ZZ Ayudante"]["asignado"]), (0, 1), "fuera de la dotación")
        self.assertEqual(sorted(p["legajo"] for p in d["sin_rol_personas"]), ["D904", "D905"])
        self.assertEqual({p["legajo"]: p["tiene_roles"] for p in d["sin_rol_personas"]}, {"D904": True, "D905": False})
        self.assertEqual(d["totales"]["faltante"], 1)
        self.assertEqual(d["totales"]["fuera_dotacion"], 1)
        # Mismo criterio que Próximos movimientos / informe de cambio de turno (dotación = ingresan + permanecen).
        with t._db() as conn:
            informe = ct.armar(conn, CC, FI, regimen="")
        self.assertEqual(d["totales"]["asignado"], informe["dotacion"])
        # El día anterior B todavía está y A no llegó.
        antes = {x["funcion"]: x for x in self._control(fecha=(F - timedelta(days=1)).isoformat())["lineas"]}
        self.assertEqual([p["legajo"] for p in antes["ZZ Chofer"]["personas"]], ["D902"])

    def test_09_rol_del_turno_saca_de_sin_rol(self):
        self._configurar()
        t._ok(self.c.put(f"{t.API}/rol", json={"legajo": "D904", "fecha": FI, "funcion_id": FN["ZZ Supervisor"]}))
        try:
            d = self._control()
            sup = next(x for x in d["lineas"] if x["funcion"] == "ZZ Supervisor")
            self.assertEqual(sup["asignado"], 2)
            self.assertEqual([p["legajo"] for p in d["sin_rol_personas"]], ["D905"])
            self.assertEqual(d["totales"]["excedente"], 1)
        finally:
            t._ok(self.c.put(f"{t.API}/rol", json={"legajo": "D904", "fecha": FI, "funcion_id": None}))

    def test_10_funcion_dada_de_baja_con_dotacion(self):
        self._configurar()
        with t._db() as conn:
            conn.execute("UPDATE personal_funciones SET activo = 0 WHERE id = ?", (FN["ZZ Supervisor"],))
        try:
            cfg = t._ok(self.c.get(f"/operaciones/centros-costos/{CC}/dotacion"))
            sup = next(f for f in cfg["funciones"] if f["id"] == FN["ZZ Supervisor"])
            self.assertEqual(sup["activo"], 0, "se muestra marcada como inactiva")
            d = self._control()
            linea = next(x for x in d["lineas"] if x["funcion_id"] == FN["ZZ Supervisor"])
            self.assertEqual((linea["activo"], linea["requerido"]), (0, 1))
            # Se puede volver a guardar sin quitarla.
            self._put(CC, {"requerida": [{"funcion_id": f["funcion_id"], "cantidad": f["cantidad"]} for f in cfg["requerida"]]})
        finally:
            with t._db() as conn:
                conn.execute("UPDATE personal_funciones SET activo = 1 WHERE id = ?", (FN["ZZ Supervisor"],))

    def test_11_errores_de_la_consulta(self):
        t._err(self.c.get(f"{t.API}/dotacion", params={"cc": CC, "fecha": "no-es-fecha"}), 400)
        t._err(self.c.get(f"{t.API}/dotacion", params={"cc": 123456789, "fecha": FI}), 404)
        t._err(self.c.get(f"{t.API}/dotacion", params={"cc": CC, "fecha": FI, "turno": "noche"}), 422)

    # ------------------------------------------------------------------ 4. pantalla
    @unittest.skipIf(sync_playwright is None, "Playwright no instalado")
    def test_12_pantalla_configuracion_y_panel(self):
        self._put(CC, {"requerida": []})
        base = f"http://127.0.0.1:{t.PUERTO}"
        with sync_playwright() as p:
            nav = p.chromium.launch()
            ctx = nav.new_context(viewport={"width": 1400, "height": 900})
            pag = ctx.new_page()
            errores = []
            pag.on("pageerror", lambda ex: errores.append(str(ex)))
            ctx.request.post(f"{base}/login", form={"username": "contingencia_test", "password": "clave-contingencia-test"}, max_redirects=0)
            # Configuración
            pag.goto(f"{base}/operaciones#centros/dotacion?cc={CC}")
            pag.wait_for_selector(f"#ccd-cc option[value='{CC}']", state="attached")
            self.assertTrue(pag.is_hidden("#cc-listado"))
            pag.fill(f"[data-ccd-f='{FN['ZZ Chofer']}']", "2")
            pag.fill(f"[data-ccd-f='{FN['ZZ Mecánico']}']", "1")
            self.assertEqual(pag.text_content("#ccd-total"), "3")
            pag.click("#ccd-guardar")
            pag.wait_for_function("() => document.querySelector('#ccd-descartar') && document.querySelector('#ccd-descartar').hidden && !document.querySelector('#ccd-guardar').disabled")
            cfg = t._ok(self.c.get(f"/operaciones/centros-costos/{CC}/dotacion"))
            self.assertEqual({(r["funcion_id"], r["cantidad"]) for r in cfg["requerida"]}, {(FN["ZZ Chofer"], 2), (FN["ZZ Mecánico"], 1)})
            pag.screenshot(path=os.path.join(t.TMP_DIR, "dotacion_config.png"))
            # Panel en la tarja
            pag.goto(f"{base}/operaciones#tarja")
            pag.wait_for_selector("#tj-scroll")
            pag.click("#tjd-abrir")
            pag.wait_for_selector("#tjd-panel.open")
            pag.select_option("#tjd-cc", str(CC))
            pag.fill("#tjd-fecha", FI)
            pag.dispatch_event("#tjd-fecha", "change")
            pag.wait_for_selector(f"#tjd-body [data-dot-funcion='{FN['ZZ Chofer']}']")
            self.assertIn("Faltan 1", pag.text_content("#tjd-chips"))
            self.assertIn("2 sin rol", pag.text_content("#tjd-chips"))
            self.assertIn("Fuera de la dotación configurada", pag.text_content("#tjd-body"))
            pag.screenshot(path=os.path.join(t.TMP_DIR, "dotacion_panel.png"))
            # Cambio de rol desde la tarja (otra pestaña de la misma sesión) → el panel se recalcula al recibir el aviso.
            t._ok(self.c.put(f"{t.API}/rol", json={"legajo": "D904", "fecha": FI, "funcion_id": FN["ZZ Mecánico"]}))
            pag.evaluate("document.dispatchEvent(new CustomEvent('tarja:cambio'))")
            pag.wait_for_function("() => document.querySelector('#tjd-chips').textContent.includes('1 sin rol')")
            self.assertIn("Excedente 1", pag.text_content("#tjd-chips"))
            self.assertIn("1 por encima", pag.text_content("#tjd-body"))
            pag.keyboard.press("Escape")
            pag.wait_for_selector("#tjd-panel:not(.open)", state="attached")
            # Centro sin dotación: estado vacío.
            pag.click("#tjd-abrir")
            pag.select_option("#tjd-cc", str(CC_VACIO))
            pag.wait_for_function("() => document.querySelector('#tjd-body').textContent.includes('Sin dotación configurada')")
            nav.close()
            t._ok(self.c.put(f"{t.API}/rol", json={"legajo": "D904", "fecha": FI, "funcion_id": None}))
        self.assertEqual(errores, [])

    # ------------------------------------------------------------------ 5. combo agrupado y assets versionados
    def test_13_con_dotacion_igual_que_configurada(self):
        self._configurar()
        centros = t._ok(self.c.get(f"{t.API}/opciones"))["centros_costos"]
        self.assertTrue(all(isinstance(c["con_dotacion"], bool) for c in centros))
        con = {c["id"] for c in centros if c["con_dotacion"]}
        self.assertIn(CC, con)
        self.assertNotIn(CC_VACIO, con)
        for cc in con | {CC_VACIO}:
            self.assertEqual(self._control(cc)["configurada"], cc in con, f"CC {cc}")

    def test_14_assets_versionados_y_cache(self):
        r = self.c.get("/operaciones")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("cache-control"), "no-cache", "el HTML no se cachea")
        html = r.text
        for asset in ("/ui/app.css", "/ui/shell.js", "/operaciones/tarja.js", "/operaciones/dotacion.js"):
            self.assertIn(f'"{asset}?v={t.main.ASSETS_V}"', html, asset)
        self.assertNotRegex(html, r'(?:src|href)="/(?:ui/[^"?]+|operaciones/[\w-]+\.js)"', "ningún asset propio sin versión")
        # Local (sin RENDER_GIT_COMMIT) = "dev": revalida siempre. Con un commit real, caché larga solo con ?v=.
        self.assertEqual(t.main.ASSETS_V, "dev")
        self.assertEqual(self.c.get("/ui/app.css?v=dev").headers.get("cache-control"), "no-cache")
        original = t.main.ASSETS_V
        t.main.ASSETS_V = "abc12345"
        try:
            self.assertIn("immutable", self.c.get("/ui/app.css?v=abc12345").headers.get("cache-control"))
            self.assertEqual(self.c.get("/ui/app.css").headers.get("cache-control"), "no-cache")
        finally:
            t.main.ASSETS_V = original

    @unittest.skipIf(sync_playwright is None, "Playwright no instalado")
    def test_15_pantalla_combo_agrupado_y_foto_en_columnas(self):
        self._configurar()
        base = f"http://127.0.0.1:{t.PUERTO}"
        with sync_playwright() as p:
            nav = p.chromium.launch()
            ctx = nav.new_context(viewport={"width": 1400, "height": 900})
            ctx.request.post(f"{base}/login", form={"username": "contingencia_test", "password": "clave-contingencia-test"}, max_redirects=0)
            pag = ctx.new_page()
            errores = []
            pag.on("pageerror", lambda ex: errores.append(str(ex)))
            pag.goto(f"{base}/operaciones#tarja/movimientos")
            pag.wait_for_selector("#tjm-desde")
            # Control de dotación sin centro elegido en la tarja: grupos y cae en uno configurado.
            pag.click("#tjd-abrir")
            pag.wait_for_selector("#tjd-panel.open")
            grupos = pag.eval_on_selector_all("#tjd-cc optgroup", "gs => gs.map(g => g.label)")
            self.assertEqual(grupos, ["Con dotación configurada", "Sin configurar"])
            con = pag.eval_on_selector_all("#tjd-cc optgroup:first-child option", "os => os.map(o => o.value)")
            self.assertIn(str(CC), con)
            self.assertIn(pag.input_value("#tjd-cc"), con)
            pag.wait_for_function("() => !document.querySelector('#tjd-body').textContent.includes('Calculando')")
            self.assertNotIn("Sin dotación configurada", pag.text_content("#tjd-body"))
            pag.keyboard.press("Escape")
            pag.wait_for_selector("#tjd-panel:not(.open)", state="attached")
            # Foto del turno: 4 columnas alineadas (rol en selector o en texto), una línea por fila; cierres.
            pag.fill("#tjm-desde", F.strftime("%d/%m/%y"))
            pag.press("#tjm-desde", "Enter")
            pag.select_option("#tjm-reg", "")
            btn = f".tjm-foto-btn[data-foto='{CC}|{FI}']"
            pag.wait_for_selector(btn, state="attached")
            pag.click(f"details[data-fold='{CC}'] > summary")  # los proyectos arrancan plegados
            pag.wait_for_selector(btn)
            for cerrar in ("Escape", "#tjm-foto-scrim", "#tjm-foto-x", "#tjm-foto-cerrar"):
                pag.click(btn)
                pag.wait_for_selector("#tjm-foto-panel.open")
                if cerrar == "Escape":
                    pag.keyboard.press("Escape")
                elif cerrar == "#tjm-foto-scrim":
                    pag.mouse.click(200, 450)
                else:
                    pag.click(cerrar)
                pag.wait_for_function("() => getComputedStyle(document.querySelector('#tjm-foto-panel')).visibility === 'hidden'")
            pag.click(btn)
            pag.wait_for_selector("#tjm-foto-panel.open")
            pag.wait_for_timeout(300)
            filas = pag.eval_on_selector_all("#tjm-foto-panel .tjm-foto-op", """fs => fs.map(f => {
                const [lg, nom, rol, est] = [...f.children].map(c => c.getBoundingClientRect());
                return { x: [lg.right, nom.left, rol.left, rol.right, est.right].map(Math.round), alto: Math.round(f.getBoundingClientRect().height),
                         sel: !!f.querySelector('select') };
            })""")
            self.assertGreaterEqual(len(filas), 5)
            self.assertTrue(any(f["sel"] for f in filas) and any(not f["sel"] for f in filas), "hay filas con selector y con texto")
            self.assertEqual(len({tuple(f["x"]) for f in filas}), 1, f"columnas desalineadas: {filas}")
            self.assertLess(max(f["alto"] for f in filas), 2 * min(f["alto"] for f in filas), "ninguna fila en dos renglones")
            pag.screenshot(path=os.path.join(t.TMP_DIR, "foto_columnas.png"))
            nav.close()
        self.assertEqual(errores, [])


if __name__ == "__main__":
    unittest.main()
