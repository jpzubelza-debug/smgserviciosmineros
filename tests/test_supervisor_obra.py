"""Pruebas de la vista del Supervisor de obra y de la sesión obligatoria en todas las rutas.

Se ejecutan sobre una COPIA de dashboard.db en una carpeta temporal (DATA_DIR se fija antes de importar main).
Los partes y el acta de prueba se cargan solo en esa copia, en enero de 2025.

    .venv-1\\Scripts\\python.exe -m unittest tests.test_supervisor_obra -v
"""
import hashlib
import io
import json
import os
import re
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
TMP_DIR = tempfile.mkdtemp(prefix="smg_test_supervisor_")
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

API = "/api/obra"
AM = "/api/actas-medicion"
R = {"desde": "2025-01-01", "hasta": "2025-01-31"}
OBRAS = {209: "209 - MANTENIMIENTO DE CAMINO SSR", 210: "210 - MANT. DE CAMINO SSR. TRAMO 2", 219: "219 - OBRA SALES DE JUJUY - COSECHA", 2: "2 - CONSTRUCCION"}
CORREO, CLAVE = "supervisor.prueba@example.com", "clave-supervisor"
ECONOMICO = re.compile(r"precio|importe|moneda|subtotal|costo|presupuesto|descuento|monto|tarifa|usd|ars\b|\$", re.I)


def db():
    conn = sqlite3.connect(DB_COPIA, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def cliente(usuario=None, clave=None):
    c = httpx.Client(base_url=f"http://127.0.0.1:{PUERTO}", follow_redirects=False, timeout=60)
    if usuario:
        r = c.post("/login", data={"username": usuario, "password": clave})
        assert r.status_code == 302 and "error" not in r.headers["location"], r.headers
    return c


def ok(r):
    assert r.status_code == 200, f"{r.status_code}: {r.text[:600]}"
    return r.json()


def parte(conn, ci, dia, cc, hs=0, control="OK", **extra):
    datos = {"ci": ci, "fecha_parte": f"2025-01-{dia:02d}", "nro_parte": f"{ci}-{dia}-{cc}", "turno": "DIA", "obra": OBRAS.get(cc, cc), "proyecto": OBRAS.get(cc, cc),
             "total_hs": hs, "control": control, "maquinista": "Operador de prueba", **extra}
    return conn.execute(f"INSERT INTO horas_maquinas ({', '.join(datos)}) VALUES ({', '.join('?' for _ in datos)})", list(datos.values())).lastrowid


def preparar():
    """Usuario con 209 y 210, equipos de cada familia, partes en varias obras y un acta que las mezcla."""
    ids = {}
    with db() as conn:
        for cod, tipo in (("ZM-1", "Motoniveladora"), ("ZT-1", "Tolva"), ("ZT-2", "Tolva"), ("ZR-1", "Regador"), ("ZE-1", "Excavadora"), ("ZC-1", "Camioneta"), ("ZX-9", "Motoniveladora")):
            conn.execute("INSERT INTO vehiculos (codigo, tipo, marca, modelo, activo, raw_json) VALUES (?, ?, 'MARCA', 'PRUEBA', 'SI', ?)",
                         (cod, tipo, json.dumps({"codigo": cod, "tipo": tipo, "marca": "MARCA", "modelo": "PRUEBA"})))
        ids["usuario"] = conn.execute(
            """INSERT INTO usuarios (nombre_apellido, correo, password_hash, estado, tipo_usuario, modulos_json, paneles_json, acciones_json)
               VALUES ('Supervisor Prueba', ?, ?, 'ACTIVO', 'SUPERVISOR_OBRA', '["facturacion", "administracion", "base_datos", "operaciones"]', '{"operaciones": ["centros_costos"]}', '{"operaciones": {"centros_costos": ["editar"]}}')""",
            (CORREO, hashlib.sha256(CLAVE.encode()).hexdigest())).lastrowid
        conn.executemany("INSERT INTO usuario_centros_costos VALUES (?, ?)", [(ids["usuario"], 209), (ids["usuario"], 210)])
        for d in range(1, 6):
            parte(conn, "ZM-1", d, 210, 8, gasoil=120, hs_disposicion=2)
            parte(conn, "ZT-1", d, 209, 10, viajes=12, gasoil=60)
            parte(conn, "ZR-1", d, 209, 6, viajes=4, km_total=40, gasoil=50)
        parte(conn, "ZT-2", 3, 209, 10, viajes=5, gasoil=30)
        parte(conn, "ZC-1", 3, 209, 0, km_total=200, gasoil=20)
        parte(conn, "ZE-1", 4, 210, 10, gasoil=180)
        ids["pendiente"] = parte(conn, "ZM-1", 6, 210, 7, control="", gasoil=100)
        # Otras obras y casos parecidos que no tienen que colarse
        ids["ajeno"] = parte(conn, "ZX-9", 2, 219, 9, control="", gasoil=90)
        parte(conn, "ZM-1", 7, 219, 5, gasoil=77)
        parte(conn, "ZX-9", 3, 2, 4)
        parte(conn, "ZX-9", 4, "2090 - otra cosa", 4)
        parte(conn, "ZX-9", 5, "Mantenimiento camino 209", 4)
        oc = conn.execute("INSERT INTO Orden_de_compra_cliente (seguimiento_cc_id, numero, orden_compra, moneda, monto_oc) VALUES (1, 95, 'OC-SUP', 'USD', 999)").lastrowid
        item = conn.execute("INSERT INTO items_oc_cliente (orden_compra_cliente_id, numero, descripcion, unidad, cantidad, moneda, precio, total) "
                            "VALUES (?, 1, 'Equipo con operador', 'hs', 100, 'USD', 178.03, 17803)", (oc,)).lastrowid
        ids.update(oc=oc, item=item)
    adm = cliente("contingencia_test", "clave-contingencia-test")
    eq = [{"ci": "ZM-1", "item_oc_cliente_id": item}, {"ci": "ZT-1", "item_oc_cliente_id": item, "centro_costo_id": 209},
          {"ci": "ZX-9", "item_oc_cliente_id": item, "centro_costo_id": 219}]
    base = {"orden_compra_cliente_id": oc, "periodo_desde": R["desde"], "periodo_hasta": R["hasta"], "campo_cantidad": "total_hs", "columnas": ["fecha_parte", "total_hs"]}
    ids["acta"] = ok(adm.post(f"{AM}/actas", json={**base, "numero": 1, "equipos": eq, "observaciones": "vale USD 500"}))["id"]
    ids["acta_ajena"] = ok(adm.post(f"{AM}/actas", json={**base, "numero": 2, "equipos": eq[2:]}))["id"]
    return ids, adm


class SupervisorObraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ids, cls.adm = preparar()
        cls.sup = cliente(CORREO, CLAVE)
        cls.lecturas = [("contexto", {}), ("panel", R), ("partes", R), ("combustible", R), ("rendimiento", R), ("indicadores", R), ("actas", {}), (f"actas/{cls.ids['acta']}", {}), ("equipos", {})]

    def obra(self, ruta, **params):
        return ok(self.sup.get(f"{API}/{ruta}", params={**R, **params}))

    def controlar(self, valor):
        with db() as conn:
            conn.execute("UPDATE horas_maquinas SET control = ? WHERE id = ?", (valor, self.ids["pendiente"]))

    # ---- criterio 1
    def test_01_ningun_campo_economico(self):
        for ruta, params in self.lecturas:
            texto = self.sup.get(f"{API}/{ruta}", params=params).text
            self.assertIsNone(ECONOMICO.search(texto.replace("centro de costos", "").replace("Centro de costos", "")), f"{ruta}: {ECONOMICO.search(texto)}")
            self.assertNotIn("178.03", texto)

    def test_02_todas_las_demas_rutas_dan_403(self):
        """Recorre TODAS las rutas de la aplicación: las que no son de su vista están cerradas."""
        abiertas = []
        for ruta in main.app.routes:
            path, metodos = getattr(ruta, "path", ""), getattr(ruta, "methods", None) or {"GET"}
            url = re.sub(r"\{[^}]+\}", "1", path)
            if main._RUTAS_PUBLICAS.match(url) or url == "/":
                continue
            for m in metodos - {"HEAD", "OPTIONS"}:
                if m == "GET" and main.supervisor_obra.RUTAS.match(url):
                    continue
                if m == "PUT" and main.supervisor_obra.RUTA_REVISION.match(url):
                    continue  # revisión de partes: la prueba test_16
                r = self.sup.request(m, url)
                if r.status_code != 403:
                    abiertas.append((m, url, r.status_code))
        self.assertEqual(abiertas, [])

    def test_03_permisos_fijos_aunque_tenga_otros_tildados(self):
        me = ok(self.sup.get("/me"))
        self.assertEqual((me["modulos"], me["centros_costos"]), (["operaciones"], [209, 210]))
        self.assertEqual(me["acciones"], {})
        self.assertEqual(self.sup.get("/").headers["location"], "/operaciones")
        html = self.sup.get("/operaciones").text
        self.assertIn("supervisor-obra.js", html)
        self.assertNotIn("actas-medicion.js", html)
        self.assertIn("actas-medicion.js", self.adm.get("/operaciones").text, "los demás perfiles siguen con su página")

    def test_03a_modulos_habilitados(self):
        """Los módulos tildados se abren con sus paneles; el resto de Operaciones y los no tildados siguen cerrados."""
        hash_ = hashlib.sha256(CLAVE.encode()).hexdigest()
        pan = {"logistica": ["solicitud_viaje", "vehiculos"], "compras": ["solicitudes_emitidas", "ordenes_compra_emitidas"], "operaciones": ["centros_costos"], "almacen": ["dashboard"], "mantenimiento": ["novedades"]}
        acc = {"compras": {"solicitudes_emitidas": ["consultar"], "ordenes_compra_emitidas": ["consultar"]}, "operaciones": {"centros_costos": ["editar"]}}

        def crear(correo, modulos):
            with db() as conn:
                conn.execute("""INSERT INTO usuarios (nombre_apellido, correo, password_hash, estado, tipo_usuario, modulos_json, paneles_json, acciones_json)
                                VALUES ('Con módulos', ?, ?, 'ACTIVO', 'SUPERVISOR_OBRA', ?, ?, ?)""", (correo, hash_, json.dumps(modulos), json.dumps(pan), json.dumps(acc)))
            return cliente(correo, CLAVE)
        s = crear("modulos.prueba@example.com", ["logistica", "compras", "facturacion", "administracion", "base_datos"])
        me = ok(s.get("/me"))
        self.assertEqual(me["modulos"], ["operaciones", "logistica", "compras"])
        self.assertEqual((me["paneles"]["operaciones"], list(me["acciones"])), (main.supervisor_obra.PANELES, ["compras"]))
        for url in ("/", "/form", "/vehiculos_form", "/viajes", "/vehiculos", "/personal", "/recursos/centros-costos", "/compras", "/compras/solicitudes", "/operaciones"):
            self.assertEqual(s.get(url).status_code, 200, url)
        for url in ("/compras/ordenes-compra", "/gestion_operativa/resumen", "/almacen/v2/stock", "/api/mantenimiento/resumen", "/facturacion", "/api/facturacion/tablero",
                    "/administracion", "/admin/usuarios", "/base_datos/tablas", "/operaciones/centros-costos", "/api/operaciones/centros-costos", f"{AM}/actas",
                    "/api/combustible/opciones", "/operaciones/horas-maquinas", "/api/horas-maquinas"):
            self.assertEqual(s.get(url).status_code, 403, url)
        a = crear("almacen.prueba@example.com", ["almacen", "mantenimiento"])
        for url, codigo in (("/almacen", 200), ("/almacen/v2/stock", 200), ("/personal", 200), ("/mantenimiento", 200), ("/vehiculos", 403), ("/compras", 403)):
            self.assertEqual(a.get(url).status_code, codigo, url)
        self.assertEqual(a.post("/personal", json={}).status_code, 403)
        # Cada ruta de la aplicación que se abre con todos los módulos es de alguno de ellos, nunca de los excluidos.
        perfil = main.supervisor_obra.permisos(list(main.supervisor_obra.MODULOS_EXTRA), {"logistica": ["gestion_operativa"]}, {})
        for ruta in main.app.routes:
            if re.match(r"/(api/(facturacion|actas-medicion|combustible|tarja|operaciones|horas-maquinas|admin)|operaciones/.+|facturacion|admin|base_datos)", ruta.path) and ruta.path != "/operaciones/supervisor-obra.js":
                self.assertFalse(main.supervisor_obra.permitida(perfil, "GET", ruta.path), ruta.path)

    def test_03b_administrador_tiene_la_misma_vista_con_todas_las_obras(self):
        ctx = ok(self.adm.get(f"{API}/contexto"))
        with db() as conn:
            self.assertEqual((ctx["todas"], len(ctx["obras"])), (True, conn.execute("SELECT COUNT(*) FROM centros_costos").fetchone()[0]))
        self.assertFalse(self.obra("contexto")["todas"])
        self.assertIn("supervisor-obra.js", self.adm.get("/operaciones/obras").text)
        for ruta, params in self.lecturas:
            ok(self.adm.get(f"{API}/{ruta}", params=params))
        self.assertIn("ZX-9", self.adm.get(f"{API}/combustible", params={**R, "cc": 219}).text)
        # Los demás tipos no entran, aunque tengan Operaciones.
        with db() as conn:
            conn.execute("""INSERT INTO usuarios (nombre_apellido, correo, password_hash, estado, tipo_usuario, modulos_json, paneles_json, acciones_json)
                            VALUES ('Otro', 'otro.prueba@example.com', ?, 'ACTIVO', 'OPERADOR', '["operaciones"]', '{}', '{}')""", (hashlib.sha256(CLAVE.encode()).hexdigest(),))
        otro = cliente("otro.prueba@example.com", CLAVE)
        self.assertEqual(otro.get(f"{API}/panel", params=R).status_code, 403)
        self.assertEqual(otro.get("/operaciones/obras").headers["location"], "/operaciones")

    def test_03c_estado_de_equipos_por_ultimo_parte(self):
        """Entran los equipos cuyo ÚLTIMO parte es de sus obras, con el estado y las novedades de Mantenimiento."""
        with db() as conn:
            conn.execute("INSERT OR REPLACE INTO mt_equipos (ci, estado, estado_desde, estado_motivo) VALUES ('ZT-1', 'FUERA_DE_SERVICIO', '2026-12-01 08:00:00', 'Rotura de caja')")
            def novedad(ci, texto, estado="ABIERTA", prioridad="NORMAL", resuelta=None):
                conn.execute("""INSERT INTO mt_novedades (tipo, ci, descripcion, prioridad, estado, origen, reportada_por, creada_en, resuelta_en, resolucion)
                                VALUES ('EQUIPO', ?, ?, ?, ?, 'WEB', 'Prueba', '2026-11-20 10:00:00', ?, ?)""", (ci, texto, prioridad, estado, resuelta, "Resuelta" if resuelta else None))
            novedad("ZT-1", "Pierde aceite la caja", prioridad="URGENTE")
            novedad("ZT-1", "Cubierta cortada", "CERRADA", resuelta=main.mt.ahora())
            novedad("ZT-1", "Vieja cerrada", "CERRADA", resuelta="2024-01-01 10:00:00")
            novedad("ZM-1", "No tiene que verse")
        d = self.obra("equipos")
        self.assertEqual([x["ci"] for x in d["equipos"]], ["ZT-1", "ZC-1", "ZE-1", "ZR-1", "ZT-2"], "ZM-1 tiene su último parte en 219; ZX-9 no tiene CC")
        zt = d["equipos"][0]
        self.assertEqual((zt["estado"], zt["estado_motivo"], zt["cc"], zt["ultimo_parte"]["fecha"]), ("FUERA_DE_SERVICIO", "Rotura de caja", 209, "2025-01-05"))
        self.assertEqual([(n["descripcion"], n["estado"]) for n in zt["novedades"]], [("Pierde aceite la caja", "ABIERTA"), ("Cubierta cortada", "CERRADA")])
        self.assertEqual((d["total"]["FUERA_DE_SERVICIO"], d["total"]["novedades_pendientes"], d["total"]["urgentes"]), (1, 1, 1))
        self.assertNotIn("No tiene que verse", self.sup.get(f"{API}/equipos").text)
        self.assertEqual([x["ci"] for x in self.obra("equipos", cc=210)["equipos"]], ["ZE-1"])
        self.assertEqual(self.sup.get(f"{API}/equipos", params={"cc": 219}).status_code, 403)
        self.assertEqual([x["ci"] for x in ok(self.adm.get(f"{API}/equipos", params={"cc": 219}))["equipos"]], ["ZM-1"])
        self.assertIn("estado_equipos", ok(self.sup.get("/me"))["paneles"]["operaciones"])

    # ---- criterio 2
    def test_04_excel_del_acta_403(self):
        self.assertEqual(self.sup.get(f"{AM}/actas/{self.ids['acta']}/excel").status_code, 403)
        self.assertEqual(self.adm.get(f"{AM}/actas/{self.ids['acta']}/excel").status_code, 200)

    # ---- criterio 3
    def test_05_solo_sus_obras(self):
        for ruta, params in self.lecturas:
            texto = self.sup.get(f"{API}/{ruta}", params=params).text
            self.assertNotIn("ZX-9", texto, ruta)
            self.assertNotIn("219", re.sub(r'"id":\d+', "", texto), ruta)
        p = self.obra("panel")
        self.assertEqual((p["total"]["partes"], p["total"]["hs"], p["total"]["equipos"]), (19, 5 * 24 + 10 + 10 + 7, 6))
        self.assertEqual([o["cc"] for o in p["obras"]], [209, 210])
        self.assertEqual(self.obra("panel", cc=209)["total"]["partes"], 12)
        self.assertEqual(self.sup.get(f"{API}/panel", params={**R, "cc": 219}).status_code, 403)
        self.assertEqual(self.sup.get(f"{API}/partes/{self.ids['ajeno']}/foto").status_code, 404)

    def test_06_acta_que_mezcla_obras(self):
        a = self.obra(f"actas/{self.ids['acta']}")
        self.assertEqual([(e["ci"], e["partes"], e["cantidad"]) for e in a["equipos"]], [("ZM-1", 6, 40), ("ZT-1", 5, 50)], "ZM-1 en 219 no se ve")
        self.assertEqual([x["id"] for x in self.obra("actas")["actas"] if x["orden_compra"] == "OC-SUP"], [self.ids["acta"]])
        self.assertEqual(self.sup.get(f"{API}/actas/{self.ids['acta_ajena']}").status_code, 404)
        solo = self.obra(f"actas/{self.ids['acta']}", cc=209)
        self.assertEqual(([e["ci"] for e in solo["equipos"]], solo["dato"]["estado"]), (["ZT-1"], "VERIFICADO"))

    def test_07_sin_obras_no_ve_nada(self):
        with db() as conn:
            conn.execute("DELETE FROM usuario_centros_costos WHERE usuario_id = ?", (self.ids["usuario"],))
        try:
            self.assertEqual(self.obra("panel")["total"]["partes"], 0)
            self.assertEqual((self.obra("partes")["partes"], self.obra("actas")["actas"]), ([], []))
        finally:
            with db() as conn:
                conn.executemany("INSERT INTO usuario_centros_costos VALUES (?, ?)", [(self.ids["usuario"], 209), (self.ids["usuario"], 210)])

    # ---- criterios 4 y 5
    def test_08_preliminar_y_verificado(self):
        acta = f"actas/{self.ids['acta']}"
        dato = self.obra("combustible")["dato"]
        self.assertEqual((dato["estado"], dato["pendientes"], dato["partes"]), ("PRELIMINAR", 1, 19))
        self.assertEqual(self.obra("combustible", cc=209)["dato"]["estado"], "VERIFICADO", "el pendiente es de la otra obra")
        self.assertEqual(self.obra("combustible", desde="2025-01-01", hasta="2025-01-05")["dato"]["estado"], "VERIFICADO")
        a = self.obra(acta)
        self.assertEqual((a["dato"]["estado"], a["cantidad_certificar"], a["cantidad_pendiente"], a["total"]["hs"]), ("PRELIMINAR", 90, 7, 97))
        self.assertIn("PRELIMINAR", self._excel(f"{AM}/actas/{self.ids['acta']}/excel"))
        self.controlar("OK")
        try:
            self.assertEqual(self.obra("combustible")["dato"]["estado"], "VERIFICADO")
            a = self.obra(acta)
            self.assertEqual((a["dato"]["estado"], a["cantidad_certificar"]), ("VERIFICADO", 97))
        finally:
            self.controlar("")

    def test_09_misma_cantidad_que_administracion(self):
        adm = ok(self.adm.get(f"{AM}/actas/{self.ids['acta']}"))["resultado"]
        t1 = next(e for e in adm["equipos"] if e["ci"] == "ZT-1")
        m1 = next(e for e in adm["equipos"] if e["ci"] == "ZM-1")
        sup = {e["ci"]: e for e in self.obra(f"actas/{self.ids['acta']}")["equipos"]}
        self.assertEqual(sup["ZT-1"]["cantidad"], t1["total"])
        self.assertEqual((m1["total"], m1["total_pendiente"]), (45, 7), "Administración ve además los 5 de la obra 219")
        self.assertEqual(sup["ZM-1"]["cantidad"], 40)

    def test_10_acta_cerrada_conserva_lo_guardado(self):
        acta = f"{AM}/actas/{self.ids['acta']}"
        ok(self.adm.post(f"{acta}/cerrar"))
        self.controlar("OK")
        try:
            a = self.obra(f"actas/{self.ids['acta']}")
            self.assertEqual((a["estado"], a["cantidad_certificar"], a["dato"]["pendientes"]), ("CERRADA", 90, 1))
            self.assertNotIn("ZX-9", str(a))
        finally:
            self.controlar("")
            ok(self.adm.post(f"{acta}/reabrir"))

    def _excel(self, url, **params):
        from openpyxl import load_workbook
        r = self.adm.get(url, params=params)
        self.assertEqual(r.status_code, 200, r.text[:300])
        wb = load_workbook(io.BytesIO(r.content))
        return " ".join(str(c) for ws in wb for f in ws.iter_rows(values_only=True) for c in f if c is not None)

    def test_11_exportaciones_con_leyenda(self):
        url = "/operaciones/horas-maquinas/exportar"
        f = {"fecha_desde": R["desde"], "fecha_hasta": R["hasta"], "ci": "ZM-1"}
        self.assertIn("PRELIMINAR: 1 de 7", self._excel(url, **f))
        self.assertIn("PRELIMINAR: 1 de 7", self._excel(url, **f, origen="todos", columnas="fecha_parte,ci,total_hs"))
        self.assertNotIn("PRELIMINAR", self._excel(url, **{**f, "ci": "ZT-1"}))

    # ---- criterio 6 y fórmulas
    def test_12_sin_capacidad_es_vacio_y_con_capacidad_calcula(self):
        filas = {x["ci"]: x for x in self.obra("rendimiento")["equipos"]}
        self.assertEqual(set(filas), {"ZT-1", "ZT-2"})
        self.assertIsNone(filas["ZT-1"]["volumen"])
        self.assertIsNone(self.obra("rendimiento")["total"]["volumen"])
        self.assertIn("error", ok(self.adm.put("/vehiculos/ZT-1", json={"capacidad_m3": "-3"})))
        ok(self.adm.put("/vehiculos/ZT-1", json={"capacidad_m3": "20", "capacidad_tn": "35", "factor_llenado": "0.9"}))
        ok(self.adm.put("/vehiculos/ZR-1", json={"capacidad_litros": "15000"}))
        ok(self.adm.put("/vehiculos/ZE-1", json={"capacidad_cucharon_m3": "1,2", "factor_llenado": "0,85"}))
        r = self.obra("rendimiento")
        t1 = next(x for x in r["equipos"] if x["ci"] == "ZT-1")
        self.assertEqual((t1["viajes"], t1["volumen"], t1["tonelaje"], t1["viajes_dia"], t1["m3_h"], t1["l_m3"]), (60, 1080, 2100, 12, 21.6, 0.28))
        self.assertEqual((r["total"]["volumen"], r["total"]["m3_h"], r["total"]["sin_volumen"]), (1080, 21.6, ["ZT-2"]), "ZT-2 no diluye el rendimiento")

        def kpis(tipo, **p):
            return {k["titulo"]: k["valor"] for k in next(t for t in self.obra("indicadores", **p)["tipos"] if t["tipo"] == tipo)["vistas"][0]["kpis"]}
        k = kpis("Regador")
        self.assertEqual((k["Ciclos de riego"], k["Agua regada"], k["Dosis de riego"], k["Gasoil por ciclo"]), (20, 300000, 1500, 12.5))
        self.assertEqual(kpis("Regador", desde="2025-01-02", hasta="2025-01-02")["Ciclos del día"], 4, "en un día se muestra el total")
        self.assertIsNone(kpis("Excavadora")["Volumen excavado"], "faltan los ciclos por hora de la obra")
        with db() as conn:
            conn.execute("UPDATE centros_costos SET ciclos_hora_excavadora = 45 WHERE id = 210")
        self.assertEqual(kpis("Excavadora")["Volumen excavado"], 459)
        m = kpis("Motoniveladora")
        self.assertEqual((m["Utilización"], m["Consumo"], m["Rendimiento"], m["Disponibilidad"]), (82.5, 14.89, None, 100))
        self.assertEqual(kpis("Camioneta")["Consumo"], 10)

    def test_13_combustible_desvio_contra_su_obra(self):
        filas = {x["ci"]: x for x in self.obra("combustible")["equipos"]}
        prom = round((5 * 120 + 100 + 180) / (5 * 8 + 7 + 10), 2)
        self.assertEqual(filas["ZM-1"]["promedio_obra"], prom)
        self.assertEqual(filas["ZM-1"]["desvio"], round((14.89 / prom - 1) * 100, 1))
        self.assertEqual((filas["ZC-1"]["l_h"], filas["ZC-1"]["l_100km"]), (None, 10))

    def test_14_filtros_y_validaciones(self):
        self.assertEqual(len(self.obra("partes", estado="pendientes")["partes"]), 1)
        self.assertEqual(len(self.obra("partes", ci="ZT-1")["partes"]), 5)
        self.assertEqual(self.obra("partes", ci="ZT-1")["dato"]["estado"], "VERIFICADO")
        self.assertEqual(self.sup.get(f"{API}/panel", params={"desde": "2025-02-01", "hasta": "2025-01-01"}).status_code, 400)
        self.assertEqual(self.sup.get(f"{API}/panel", params={"desde": "x", "hasta": "2025-01-01"}).status_code, 400)

    def test_15_administracion_asigna_obras(self):
        u = next(x for x in ok(self.adm.get("/admin/usuarios")) if x["id"] == self.ids["usuario"])
        self.assertEqual(u["centros_costos"], [209, 210])
        base = {k: u[k] for k in ("nombre_apellido", "correo", "tipo_usuario", "modulos", "paneles", "acciones")}
        ok(self.adm.put(f"/admin/usuarios/{u['id']}", json={**base, "centros_costos": [209, 999999]}))
        self.assertEqual(ok(self.sup.get("/me"))["centros_costos"], [209], "se aplica sin volver a ingresar")
        ok(self.adm.put(f"/admin/usuarios/{u['id']}", json=base))
        self.assertEqual(ok(self.sup.get("/me"))["centros_costos"], [209], "un guardado sin el campo no las borra")
        ok(self.adm.put(f"/admin/usuarios/{u['id']}", json={**base, "centros_costos": [209, 210]}))
        self.assertEqual(ok(self.adm.get("/admin/centros-costos"))[0].keys(), {"id", "nombre"})

    # ---- sesión obligatoria
    def test_16_revision_de_partes(self):
        """El supervisor corrige un parte sin controlar de su obra; queda registrado y Administración lo valida o lo deshace."""
        with db() as conn:
            pid = parte(conn, "ZT-1", 20, 209, 8, control="", gasoil=100, hs_inicio="1000", hs_final="1008", maquinista="Operador de prueba",
                        cliente="Cliente viejo sin código", descripcion_trabajos="Riego")
            controlado = parte(conn, "ZT-1", 21, 209, 8, control="OK", descripcion_trabajos="Riego")
            legajo, nombre = conn.execute("SELECT legajo, nombre FROM personal WHERE UPPER(COALESCE(activo, 'ACTIVO')) = 'ACTIVO' AND TRIM(nombre) <> '' LIMIT 1").fetchone()
        det = self.obra(f"partes/{pid}")
        self.assertEqual((det["parte"]["obra"], det["parte"]["gasoil"], det["revisiones"]), (OBRAS[209], 100, []))
        self.assertTrue({"equipos", "centros_costos", "clientes", "operadores"} <= set(self.obra("partes/opciones")))
        # Corrige gasoil, horómetro final y operador; el resto viaja igual (cliente viejo incluido).
        p = det["parte"]
        cuerpo = {**{k: p[k] for k in ("fecha_parte", "nro_parte", "ci", "obra", "cliente", "turno", "descripcion_trabajos", "hs_inicio")},
                  "gasoil": 110, "hs_final": "1009", "legajo_empleado": str(legajo), "maquinista": nombre}
        r = ok(self.sup.put(f"{API}/partes/{pid}", json=cuerpo))
        self.assertEqual({c["campo"] for c in r["cambios"]}, {"gasoil", "hs_final", "total_hs", "maquinista", "legajo_empleado"})
        with db() as conn:
            f = conn.execute("SELECT * FROM horas_maquinas WHERE id = ?", (pid,)).fetchone()
        self.assertEqual((f["gasoil"], f["total_hs"], f["maquinista"], f["cliente"], f["control"]), (110, 9, nombre, "Cliente viejo sin código", None))
        fila = next(x for x in self.obra("partes", desde="2025-01-20", hasta="2025-01-20")["partes"] if x["id"] == pid)
        self.assertEqual((fila["revision"]["usuario"], fila["revision"]["cambios"]), (CORREO, 5))
        self.assertEqual([x["id"] for x in self.obra("partes", desde="2025-01-20", hasta="2025-01-21", estado="revisados")["partes"]], [pid])
        # Sin cambios: queda marcado como revisado.
        self.assertIn("sin cambios", ok(self.sup.put(f"{API}/partes/{pid}", json=cuerpo))["mensaje"])
        # Controlado o de otra obra: no se toca. Un dato inválido no guarda nada.
        self.assertEqual(self.sup.put(f"{API}/partes/{controlado}", json=cuerpo).status_code, 409)
        self.assertEqual(self.sup.put(f"{API}/partes/{self.ids['ajeno']}", json=cuerpo).status_code, 404)
        self.assertEqual(self.sup.put(f"{API}/partes/{pid}", json={**cuerpo, "ci": "NO-EXISTE"}).status_code, 400)
        self.assertEqual(self.sup.put(f"{API}/partes/{pid}", json={**cuerpo, "hs_final": "1009,5"}).status_code, 400)
        # Administración ve las revisiones; solo se deshace la última vigente.
        revs = ok(self.adm.get(f"/operaciones/horas-maquinas/{pid}"))["data"]["revisiones"]
        self.assertEqual([len(x["cambios"]) for x in revs], [0, 5])
        self.assertEqual(self.adm.post(f"/operaciones/horas-maquinas/{pid}/revisiones/{revs[1]['id']}/deshacer").status_code, 409)
        ok(self.adm.post(f"/operaciones/horas-maquinas/{pid}/revisiones/{revs[0]['id']}/deshacer"))
        ok(self.adm.post(f"/operaciones/horas-maquinas/{pid}/revisiones/{revs[1]['id']}/deshacer"))
        with db() as conn:
            f = conn.execute("SELECT * FROM horas_maquinas WHERE id = ?", (pid,)).fetchone()
        self.assertEqual((f["gasoil"], f["total_hs"], f["hs_final"], f["maquinista"]), (100, 8, "1008", "Operador de prueba"))
        self.assertEqual(self.sup.post(f"/operaciones/horas-maquinas/{pid}/revisiones/{revs[1]['id']}/deshacer").status_code, 403)
        self.assertIsNone(ok(self.adm.get("/operaciones/horas-maquinas", params={"ci": "ZT-1", "fecha_desde": "2025-01-20", "fecha_hasta": "2025-01-20"}))["data"][0]["revision"])
        # Cambiar la obra lo saca de su vista (el parte no era de esa obra).
        ok(self.sup.put(f"{API}/partes/{pid}", json={**cuerpo, "obra": OBRAS[219]}))
        self.assertEqual(self.sup.get(f"{API}/partes/{pid}").status_code, 404)
        with db() as conn:
            self.assertEqual(conn.execute("SELECT obra, proyecto FROM horas_maquinas WHERE id = ?", (pid,)).fetchone()[:], (OBRAS[219], OBRAS[219]))

    def test_20_sin_sesion_no_responde_ninguna_ruta(self):
        anonimo, abiertas = cliente(), []
        for ruta in main.app.routes:
            path, metodos = getattr(ruta, "path", ""), getattr(ruta, "methods", None) or {"GET"}
            url = re.sub(r"\{[^}]+\}", "1", path)
            if main._RUTAS_PUBLICAS.match(url) or url == "/":
                continue
            for m in metodos - {"HEAD", "OPTIONS"}:
                r = anonimo.request(m, url)
                if r.status_code != 401:
                    abiertas.append((m, url, r.status_code))
        self.assertEqual(abiertas, [])
        self.assertEqual(anonimo.get("/Doc_Almacen/x.pdf").status_code, 401)
        self.assertEqual(anonimo.get("/vehiculos_form", headers={"accept": "text/html"}).headers["location"], "/login")

    def test_21_lo_publico_sigue_abierto(self):
        anonimo = cliente()
        for url in ("/login", "/ui/app.css", "/Imagenes/09-smg.png", "/imagenes/editadas/listado", "/verificar", "/operador", "/operador/manifest.webmanifest"):
            self.assertEqual(anonimo.get(url).status_code, 200, url)
        self.assertEqual(anonimo.get("/me").json(), {"autenticado": False})
        self.assertEqual(anonimo.get("/").status_code, 302)

    def test_22_operador_exige_su_propia_sesion(self):
        """/operador queda fuera del control general: cada endpoint de datos tiene que pedir el PIN."""
        anonimo, abiertas = cliente(), []
        for ruta in main.app.routes:
            path = getattr(ruta, "path", "")
            if not path.startswith("/operador/api/") or path.rsplit("/", 1)[1] in ("identificar", "registrar", "login", "logout"):
                continue
            for m in ruta.methods - {"HEAD", "OPTIONS"}:
                r = anonimo.request(m, re.sub(r"\{[^}]+\}", "1", path), params={"ci": "X", "descripcion": "x"}, **({"json": {}} if m != "GET" else {}))
                if r.status_code not in (401, 422):
                    abiertas.append((m, path, r.status_code))
        self.assertEqual(abiertas, [])


if __name__ == "__main__":
    unittest.main()
