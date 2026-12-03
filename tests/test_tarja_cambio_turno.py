"""Pruebas de Tarja General › Próximos movimientos: Permanecen agrupados por rol, Foto del turno e informe de cambio de
turno (PDF / Excel).

1. Agrupación y foto (tarja.js: agruparPorRol, fotoTurno) con los datos reales del 02/12/2026, CC 107 (spec): 23
   permanentes, dotación 39 = 23 en obra + 16 ingresan, Chofer Liviano y Mecánico sin movimientos.
2. El cálculo del servidor (tarja_cambio_turno) da lo mismo que tarja.js sobre la base copiada, en todas las fechas y
   centros de costo del período.
3. GET /api/tarja/cambio-turno/{cc}/{fecha}?formato=pdf|xlsx: archivos válidos, 4 páginas, sin guardar nada.

Se ejecuta sobre una COPIA de dashboard.db (reusa la preparación de tests/test_tarja.py):

    .venv-1\\Scripts\\python.exe -m unittest tests.test_tarja_cambio_turno -v
"""
import io
import os
import sqlite3
import sys
import unittest
from datetime import date, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))

import test_tarja as t  # noqa: E402  (copia la base y levanta el servidor)
import informe_cambio_turno  # noqa: E402
import tarja  # noqa: E402
import tarja_cambio_turno as ct  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

TARJA_JS = os.path.join(os.path.dirname(AQUI), "tarja.js")
F = "2026-12-02"
IDS = {}


def _fn(nombre):
    return {"id": IDS.setdefault(nombre, len(IDS) + 1), "nombre": nombre}


def persona(legajo, nombre, rol=None, sel=None, **extra):
    """rol: único rol en Personal. sel: tiene varios y en el combo quedó elegido sel («Sin asignar» resuelto)."""
    if rol:
        fs, roles = [_fn(rol)], []
    else:
        fs = [_fn(sel), _fn("Ayudante Tareas Generales")]
        roles = [{"desde": "2026-11-18", "funcion_id": IDS[sel], "nombre": sel}]
    return {"legajo": str(legajo), "nombre": nombre, "fecha": F, "funciones": fs, "roles": roles, "regimen": "Rotativo", **extra}


def S(lg, nm, rol=None, sel=None):
    return persona(lg, nm, rol, sel, lado="entra", hasta="2026-12-16", hastaAbierto=False)


def B(lg, nm, rol=None, sel=None):
    return persona(lg, nm, rol, sel, lado="sale")


def P(lg, nm, rol=None, sel=None):
    return persona(lg, nm, rol, sel, hasta="2026-12-09", abierto=False)


# Datos de la vista el mié 02/12/2026, CC 107 (spec-permanecen-por-rol, sección 3)
INGRESAN = [S(518, "SALVA CAMILO DAMIAN", "Camión Regador"), S(1036, "TOLEDO FABIAN ALFREDO", "Camión Regador"),
            S(1040, "TORRES FRANCO GABRIEL", "Camión Regador"), S(515, "COCA SOCOMPE HUGO VICTOR", "Camión Volcador"),
            S(512, "CRUZ WALTER", "Camión Volcador"), S(1030, "GUTIERREZ MARIO DARIO", "Camión Volcador"),
            S(508, "LUNA ANGEL RODRIGO", "Camión Volcador"), S(1019, "MAMANI LOPEZ SERGIO", "Camión Volcador"),
            S(1033, "JURADO JULIO AGUSTIN", "Cargas Peligrosas"), S(450, "SANCHEZ ANTONIO ISMAEL", sel="Excavadora"),
            S(511, "SORUCO OMAR ELBER", "Excavadora"), S(1005, "CARABAJAL ANGEL CLEMENTE", "Motoniveladora"),
            S(513, "ARANCIBIA JAIRO MARTIN", sel="Pala Cargadora"), S(541, "ALANCAY SERBANDO", "Rodillo Compactador"),
            S(1034, "ENRIQUEZ EDGAR", "Rodillo Compactador"), S(1035, "SOSSA JAIME", "Rodillo Compactador")]
SALEN = [B(1002, "APARICIO ESTEBAN CRISTIAN", "Camión Regador"), B(1006, "CAUCOTA DAVID", "Camión Regador"),
         B(533, "QUISPE GABRIEL CRISPIN", "Camión Regador"), B(1045, "CRUZ ALBERTO", "Camión Volcador"),
         B(1012, "FARFAN ANGELO EMANUEL", "Camión Volcador"), B(330, "GUARI ARISTIDES GUSTAVO", "Camión Volcador"),
         B(520, "LIQUIN EMILIO FRANCISCO", "Camión Volcador"), B(1032, "MECHULAN BRUNO IGNACIO", "Camión Volcador"),
         B(1029, "ZABALA JOSE LUIS", "Camión Volcador"), B(1013, "FLORES ALEX MAXIMILIANO", "Cargas Peligrosas"),
         B(335, "ALANCAY HECTOR ANDRES", "Excavadora"), B(560, "QUISPE JOSE FABRICIO", "Excavadora"),
         B(1047, "GONZALES LUIS ALBERTO", "Motoniveladora"), B(1003, "ALANCAY RAMON", "Pala Cargadora"),
         B(1046, "CRUZ MARCELO DANIEL", "Rodillo Compactador"), B(1026, "VASQUEZ MARIO GUSTAVO", "Rodillo Compactador"),
         B(1027, "VELASQUEZ CARLOS SAUL", "Rodillo Compactador"), B(76, "MAMANI JULIO ANIBAL", sel="Supervisor"),
         B(1000, "BENITEZ MAXIMILIANO", sel="Tecnico HyS")]
PERMANECEN = [P(390, "ALANCAY MISAEL DANTE EZEQUIE", sel="Chofer Liviano"), P(461, "BRITO MARTIN ARNALDO", sel="Excavadora"),
              P(1044, "CORSO JOSE ANTONIO", "Camión Volcador"), P(540, "COSTILLA JOSUE RODRIGO LEONARDO", "Camión Volcador"),
              P(441, "CRUZ ALDO RUBEN", "Rodillo Compactador"), P(524, "CUSSI CARLOS SAUL", "Camión Volcador"),
              P(1048, "GONZALES ROBERTO CARLOS", "Camión Regador"), P(1049, "HOYOS CAYETANO DARIO", "Rodillo Compactador"),
              P(1050, "LAMAS LEONEL ERNESTO", "Camión Volcador"), P(1016, "LIQUIN ANTONIO WALTER", "Excavadora"),
              P(439, "LOPEZ JUAN RENE", "Camión Volcador"), P(1051, "MAIDANA MARIO JAVIER", "Camión Regador"),
              P(453, "QUISPE MILTON RODRIGO", sel="Rodillo Compactador"), P(1021, "ROMERO CLAUDIO SEBASTIAN", "Excavadora"),
              P(457, "ROMERO NESTOR DAVID", "Pala Cargadora"), P(1022, "SANCHEZ MIGUEL", "Camión Regador"),
              P(519, "SENGER RUBEN DARIO", sel="Mecánico"), P(1023, "SILVA JUAN SEBASTIAN", "Cargas Peligrosas"),
              P(416, "TRUJILLO BRUNO ISRAEL", sel="Tecnico HyS"), P(501, "VALDIVIEZO FILEMON SATURNINO", "Excavadora"),
              P(1028, "VALERIANO JUAN MOISES", "Camión Volcador"), P(1052, "ZALAZAR GERMAN LEOPOLDO", "Motoniveladora"),
              P(215, "ZUBELZA SANDRO", sel="Supervisor")]

# rol: (permanecen, ingresan) — spec, criterios de aceptación
ESPERADO = {"Camión Regador": (3, 3), "Camión Volcador": (6, 5), "Cargas Peligrosas": (1, 1), "Chofer Liviano": (1, 0),
            "Excavadora": (4, 2), "Mecánico": (1, 0), "Motoniveladora": (1, 1), "Pala Cargadora": (1, 1),
            "Rodillo Compactador": (3, 3), "Supervisor": (1, 0), "Tecnico HyS": (1, 0)}


@unittest.skipIf(sync_playwright is None, "Playwright no instalado")
class CambioTurnoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.nav = cls.pw.chromium.launch(channel="msedge", headless=True)
        cls.pag = cls.nav.new_page()
        cls.errores = []
        cls.pag.on("pageerror", lambda e: cls.errores.append(str(e)))
        cls.pag.set_content("<!doctype html><html><body></body></html>")
        cls.pag.add_script_tag(path=TARJA_JS)

    @classmethod
    def tearDownClass(cls):
        cls.nav.close()
        cls.pw.stop()

    def tearDown(self):
        self.assertEqual(self.errores, [])

    def js(self, codigo, *args):
        return self.pag.evaluate(codigo, list(args))

    # ------------------------------------------------------------- 1. agrupación y foto (pantalla)
    def test_02_12_cc107_permanecen_por_rol(self):
        grupos = self.js("""([i, s, p]) => { const T = window.TarjaMovimientos;
            return T.agruparPorRol(T.relevos(i, s), p).map((g) => ({ rol: g.rol, filas: g.movs.length,
              suben: g.movs.filter((r) => r.ingresa).length, bajan: g.movs.filter((r) => r.sale).length,
              perm: g.permanecen.map((x) => x.legajo) })); }""", INGRESAN, SALEN, PERMANECEN)
        self.assertEqual([g["rol"] for g in grupos], list(ESPERADO))  # alfabético ('es')
        self.assertEqual({g["rol"]: (len(g["perm"]), g["suben"]) for g in grupos}, ESPERADO)
        todos = [lg for g in grupos for lg in g["perm"]]
        self.assertEqual(len(todos), 23)
        self.assertEqual(sorted(todos), sorted(p["legajo"] for p in PERMANECEN))  # ni se pierde ni se duplica nadie
        self.assertEqual(sum(len(g["perm"]) + g["suben"] for g in grupos), 39)
        self.assertEqual(sum(g["suben"] for g in grupos), 16)
        self.assertEqual(sum(g["bajan"] for g in grupos), 19)
        sin_movs = [g["rol"] for g in grupos if not g["filas"]]
        self.assertEqual(sin_movs, ["Chofer Liviano", "Mecánico"])
        por_rol = {g["rol"]: g for g in grupos}
        self.assertIn("461", por_rol["Excavadora"]["perm"])   # «Sin asignar» resuelto en el combo
        self.assertEqual(por_rol["Supervisor"]["perm"], ["215"])
        # 3 sin par: Volcador (egreso ZABALA), Supervisor y Técnico HyS
        sin_par = self.js("""([i, s]) => window.TarjaMovimientos.relevos(i, s).filter((r) => !r.sinRol && !(r.ingresa && r.sale)).length""",
                          INGRESAN, SALEN)
        self.assertEqual(sin_par, 3)

    def test_sin_rol_va_al_final_y_rol_elegido_mueve_de_grupo(self):
        sin = P(900, "AAA SIN ROL ELEGIDO")
        sin["roles"] = []
        sin["funciones"] = [_fn("Excavadora"), _fn("Mecánico")]
        grupos = self.js("([p]) => window.TarjaMovimientos.agruparPorRol([], p).map((g) => [g.rol, g.permanecen.map((x) => x.legajo)])",
                         PERMANECEN[:3] + [sin])
        self.assertEqual(grupos[-1], ["Sin asignar", ["900"]])
        # Elegir «Mecánico» en el selector (rolLocal agrega el rol del turno): pasa al grupo Mecánico.
        sin["roles"] = [{"desde": "2026-11-25", "funcion_id": IDS["Mecánico"], "nombre": "Mecánico"}]
        grupos = dict(self.js("([p]) => window.TarjaMovimientos.agruparPorRol([], p).map((g) => [g.rol, g.permanecen.map((x) => x.legajo)])",
                              PERMANECEN[:3] + [sin]))
        self.assertNotIn("Sin asignar", grupos)
        self.assertEqual(grupos["Mecánico"], ["900"])

    def test_foto_del_turno(self):
        foto = self.js("""([i, p]) => window.TarjaMovimientos.fotoTurno(i, p).map((g) => ({ rol: g.rol,
              gente: g.gente.map((x) => [x.legajo, x.origen]) }))""", INGRESAN, PERMANECEN)
        gente = [x for g in foto for x in g["gente"]]
        self.assertEqual(len(gente), 39)
        self.assertEqual(sum(1 for _, o in gente if o == "En obra"), 23)
        self.assertEqual(sum(1 for _, o in gente if o == "Ingresa"), 16)
        self.assertEqual({g["rol"]: len(g["gente"]) for g in foto}, {r: a + b for r, (a, b) in ESPERADO.items()})
        salen = {s["legajo"] for s in SALEN}
        self.assertFalse(salen & {lg for lg, _ in gente})  # los que bajan ese día no están

    def test_python_empareja_igual_que_la_pantalla(self):
        js = self.js("""([i, s]) => window.TarjaMovimientos.relevos(i, s).map((r) => [r.rol, r.ingresa && r.ingresa.legajo,
              r.sale && r.sale.legajo, r.sinRol])""", INGRESAN, SALEN)
        py = [[r["rol"], r["ingresa"] and r["ingresa"]["legajo"], r["sale"] and r["sale"]["legajo"], r["sinRol"]]
              for r in ct.relevos(INGRESAN, SALEN)]
        self.assertEqual(py, js)

    # ------------------------------------------------------------- 2. servidor = pantalla, sobre la base copiada
    def test_servidor_calcula_igual_que_tarja_js(self):
        conn = t._db()
        try:
            hoy = tarja.hoy()
            desde, limite = hoy.isoformat(), (hoy + timedelta(days=29)).isoformat()
            ini = hoy - timedelta(days=45)
            fin = min(hoy + timedelta(days=29 + 60), ini + timedelta(days=tarja.MAX_DIAS_PERIODO - 1))
            g = tarja.grilla(conn, ini, fin)
            cats = {c["codigo"]: c["categoria"] for c in tarja._codigos(conn).values()}
            pantalla = self.js("""([g, desde, limite, cats]) => { const T = window.TarjaMovimientos;
                const { movs, ops } = T.procesar(g, desde, limite, (c) => cats[c] || '');
                const rot = (x) => x.regimen === 'Rotativo';
                const claves = [...new Set(movs.filter(rot).map((m) => m.cc + '|' + m.fecha))];
                return claves.map((k) => { const [cc, f] = k.split('|');
                  const del = movs.filter((m) => rot(m) && m.cc === cc && m.fecha === f);
                  const en = del.filter((m) => m.lado === 'entra'), sa = del.filter((m) => m.lado === 'sale');
                  const pe = T.permanecen(ops, cc, f, rot);
                  return { cc, f, ingresan: new Set(en.map((m) => m.legajo)).size, salen: new Set(sa.map((m) => m.legajo)).size,
                    perm: pe.map((p) => p.legajo).sort(),
                    pares: T.relevos(en, sa).map((r) => [r.rol || 'Sin asignar', r.ingresa && r.ingresa.legajo, r.sale && r.sale.legajo]) }; }); }""",
                               g, desde, limite, cats)
            self.assertTrue(pantalla, "la base copiada no tiene cambios de turno en el período")
            for x in pantalla:
                d = ct.armar(conn, x["cc"], x["f"], "Rotativo", limite)
                with self.subTest(cc=x["cc"], fecha=x["f"]):
                    self.assertEqual((d["ingresan"], d["salen"]), (x["ingresan"], x["salen"]))
                    self.assertEqual(sorted(p["legajo"] for p in d["permanecen"]), x["perm"])
                    self.assertEqual(d["dotacion"], x["ingresan"] + len(x["perm"]))
                    self.assertEqual([[m["rol"], m["sube"] and m["sube"]["legajo"], m["baja"] and m["baja"]["legajo"]]
                                      for m in d["movimientos"]], x["pares"])
        finally:
            conn.close()


class InformeTests(unittest.TestCase):
    """Endpoint y archivos (no necesita Playwright)."""

    @classmethod
    def setUpClass(cls):
        cls.c = t._cliente()
        conn = t._db()
        try:
            hoy = tarja.hoy()
            g = tarja.grilla(conn, hoy - timedelta(days=45), hoy + timedelta(days=89))
            cats = {c["codigo"]: c["categoria"] for c in tarja._codigos(conn).values()}
            movs, _ = ct.procesar(g, hoy.isoformat(), (hoy + timedelta(days=29)).isoformat(), lambda c: cats.get(c, ""))
        finally:
            conn.close()
        rot = sorted({(m["cc"], m["fecha"]) for m in movs if m["regimen"] == "Rotativo"})
        if not rot:
            raise unittest.SkipTest("la base copiada no tiene cambios de turno en el período")
        cls.cc, cls.fecha = rot[0]

    def url(self, **q):
        return f"{t.API}/cambio-turno/{self.cc}/{self.fecha}", q

    def test_pdf(self):
        antes = self.conteos()
        u, q = self.url(formato="pdf")
        r = self.c.get(u, params=q)
        self.assertEqual(r.status_code, 200, r.text[:300])
        self.assertEqual(r.headers["content-type"], "application/pdf")
        nombre = f"CT-{self.cc}-{self.fecha.replace('-', '')}.pdf"
        self.assertIn(nombre, r.headers["content-disposition"])
        self.assertEqual(r.headers["cache-control"], "no-store")
        from pypdf import PdfReader
        texto = "".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
        for sec in ("Datos generales", "Resumen por rol", "Ingresan al turno", "Salen del turno", "Permanecen en obra",
                    "Foto del turno", "Jefe de Obra"):
            self.assertIn(sec, texto)
        self.assertEqual(self.conteos(), antes)  # no guarda nada (no hay informe_archivo ni historial)
        for pag in PdfReader(io.BytesIO(r.content)).pages:
            self.assertIn(informe_cambio_turno.LEYENDA_PIE, pag.extract_text())

    def test_xlsx(self):
        u, q = self.url(formato="xlsx")
        r = self.c.get(u, params=q)
        self.assertEqual(r.status_code, 200, r.text[:300])
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ["Cambio de turno", "Foto del turno", "Datos"])
        datos = list(wb["Datos"].iter_rows(min_row=2, values_only=True))
        self.assertTrue(datos)
        self.assertTrue({fila[3] for fila in datos} <= {"INGRESA", "SALE", "PERMANECE"})
        foto = list(wb["Foto del turno"].iter_rows(values_only=True))
        self.assertEqual(foto[0][0], "Rol en el turno")
        self.assertTrue(all(fila[0] for fila in foto[1:]))  # cada operador con su rol
        for hoja in wb.worksheets:
            self.assertEqual(hoja.oddFooter.center.text, informe_cambio_turno.LEYENDA_PIE)

    def test_errores(self):
        u, _ = self.url()
        self.assertEqual(self.c.get(u, params={"formato": "docx"}).status_code, 422)
        sin_cambio = (date.fromisoformat(self.fecha) + timedelta(days=1)).isoformat()
        r = self.c.get(f"{t.API}/cambio-turno/{self.cc}/{sin_cambio}", params={"formato": "pdf"})
        self.assertIn(r.status_code, (404, 200))  # 404 salvo que justo haya otro cambio al día siguiente
        self.assertEqual(self.c.get(f"{t.API}/cambio-turno/999999/{self.fecha}").status_code, 404)
        anonimo = t.httpx.Client(base_url=f"http://127.0.0.1:{t.PUERTO}", follow_redirects=False)
        self.assertIn(anonimo.get(u).status_code, (302, 303, 401, 403))

    def test_muestra_de_la_spec_tiene_4_paginas(self):
        from pypdf import PdfReader
        salida = io.BytesIO()
        informe_cambio_turno.generar_pdf(informe_cambio_turno.DATOS_DEMO, salida, demo=True)
        paginas = PdfReader(io.BytesIO(salida.getvalue())).pages
        self.assertEqual(len(paginas), 4)
        ultima = paginas[-1].extract_text()
        self.assertIn("Foto del turno — del 02/12 al 09/12 (39 operadores)", ultima)
        self.assertIn("Recursos Humanos", ultima)
        self.assertIn("Camión Volcador (11)", ultima)
        self.assertGreater(ultima.count("Camión Volcador"), 1)  # el rol va en cada fila, no solo en la primera

    @staticmethod
    def conteos():
        conn = sqlite3.connect(t.DB_COPIA)
        try:
            return tuple(conn.execute(f"SELECT COUNT(*) FROM {x}").fetchone()[0]
                         for x in ("tarja_registros", "tarja_historial", "tarja_roles"))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
