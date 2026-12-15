"""Control documental (sicop.py): lectura de SICOP y MINEXUS, proyecto por importación, conciliación, cálculo,
aplicar y deshacer. Usa una base SQLite en memoria con las tablas mínimas; no toca dashboard.db."""
import io
import os
import sqlite3
import sys
import unittest
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sicop  # noqa: E402
from openpyxl import Workbook  # noqa: E402

HOY = date(2026, 12, 14)


def excel(empresa, filas):
    """Estado de Situación de SICOP: Empresa / Usuario / Última actualización arriba, encabezado en la fila 4."""
    wb = Workbook()
    ws = wb.active
    ws.append(["Empresa:", empresa])
    ws.append(["Usuario:", "prueba"])
    ws.append(["Ultima Actualizacion:", "9/12/2026, 09:39:02"])
    ws.append(["Recurso", "Descripción", "Identificador", "Ítem", "Fecha", "Motivo", "Contratista Principal"])
    for f in filas:
        ws.append(list(f) + [""])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def minexus(filas, oc="", periodo="28/12/2026 – 03/01/2027 (Semana 53)", tabla=True):
    """Próximos vencimientos de MINEXUS: título y datos arriba en una celda, encabezado en la fila 8."""
    wb = Workbook()
    ws = wb.active
    for t in ("Próximos vencimientos", "Proveedor: S M G - S.R.L. · CUIT: 30711023832", f"Orden de compra: {oc}",
              f"Período: {periodo}", f"Total de vencimientos: {len(filas)}",
              "Generado el: 14/12/2026 23:45", None):
        ws.append([t])
    if tabla:
        ws.append(["Fecha de vencimiento", "Día", "Requisito", "Recurso", "DNI", "Dominio"])
    for f in filas:
        ws.append(list(f))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def base():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE personal (legajo TEXT PRIMARY KEY, nombre TEXT, cuil TEXT, fecha_nacimiento TEXT,
                               activo TEXT DEFAULT 'ACTIVO', raw_json TEXT);
        CREATE TABLE proyectos_habilitacion (id INTEGER PRIMARY KEY, nombre TEXT, clave TEXT, activo INTEGER DEFAULT 1);
        CREATE TABLE personal_habilitaciones (id INTEGER PRIMARY KEY, legajo TEXT, proyecto_id INTEGER, fecha_vencimiento TEXT,
                               created_at TEXT, updated_at TEXT, UNIQUE (legajo, proyecto_id));
        CREATE TABLE vehiculos (codigo TEXT PRIMARY KEY, marca TEXT, modelo TEXT, tipo TEXT, dominio TEXT, chasis TEXT,
                               motor TEXT, activo TEXT, habilitacion_exar TEXT, habilitacion_pirquitas TEXT,
                               habilitacion_sdj TEXT);
        INSERT INTO proyectos_habilitacion (id, nombre, clave) VALUES (1, 'Pirquitas', 'pirquitas'), (2, 'Exar', 'exar'),
                                                                      (3, 'SDJ', 'sdj');
        INSERT INTO personal (legajo, nombre, cuil, activo, raw_json) VALUES
            ('10', 'PEREZ JUAN', '20-12345678-6', 'ACTIVO', '{"cuil": "20-12345678-6"}'),
            ('11', 'GOMEZ ANA', '27-23456789-4', 'INACTIVO', '{}'),
            ('12', 'LOPEZ LUIS', '20-34567890-6', 'ACTIVO', '{}'),
            ('13', 'OTRO LOPEZ', '20-34567890-6', 'ACTIVO', '{}'),
            ('14', 'GONZALES CARLOS ALBERTO', '20-11111111-0', 'ACTIVO', '{"cuil": "20-11111111-0"}');
        INSERT INTO vehiculos (codigo, marca, modelo, dominio, chasis, activo, habilitacion_exar) VALUES
            ('C-1', 'IVECO', 'TRAKKER', 'AB 123 CD', 'CH999', 'SI', 'NO'),
            ('C-2', 'FORD', 'RANGER', 'XYZ789', NULL, 'NO', NULL);
    """)
    sicop.migrar(c)
    return c


FILAS = [
    # Pérez: completo; vence primero el apto (2027-03-01); CUIL «no vence» (2050).
    ("Empleado", "PEREZ, JUAN", "20123456786", "DNI", "01/01/2030", "A Vencer"),
    ("Empleado", "PEREZ, JUAN", "20123456786", "Apto Medico General", "01/03/2027", "A Vencer"),
    ("Empleado", "PEREZ, JUAN", "20123456786", "Constancia CUIL", "31/12/2050", "A Vencer"),
    ("Empleado", "PEREZ, JUAN", "20123456786", "Curso de Inducción: Proyecto", "", "Falta Fecha"),
    ("Empleado", "PEREZ, JUAN", "20123456786", "Solicitud de ingreso a sitio c/vehiculo: Proyecto", "01/02/2025", "Vencido"),
    ("Empleado", "PEREZ, JUAN", "20123456786", "Solicitud de ingreso a sitio SIN Vehiculo: Proyecto", "01/06/2027", "A Vencer"),
    ("Empleado", "PEREZ, JUAN", "20123456786", "Pago de Haberes. Periodo: 2026-10", "10/12/2026", "A Vencer"),
    # Gómez: de baja en SMG.
    ("Empleado", "GOMEZ, ANA", "27234567894", "DNI", "01/01/2030", "A Vencer"),
    # López: CUIL repetido en dos legajos.
    ("Empleado", "LOPEZ, LUIS", "20345678906", "DNI", "01/01/2030", "A Vencer"),
    # González: no está por CUIL (CUIL distinto en SICOP), le falta el apto.
    ("Empleado", "GONZALEZ, CARLOS", "20111111120", "DNI", "01/01/2030", "A Vencer"),
    ("Empleado", "GONZALEZ, CARLOS", "20111111120", "Apto Medico General", "", "Falta Fecha"),
    # Vehículos: C-1 por dominio sin espacios; uno inexistente; C-2 inactivo.
    ("Vehiculo", "IVECO - TRAKKER", "ab123cd", "Vencimiento V.T.V", "01/05/2027", "A Vencer"),
    ("Vehiculo", "IVECO - TRAKKER", "ab123cd", "Seguro R.C/Técnico - Cuota Nro:3", "28/01/2027", "A Vencer"),
    ("Vehiculo", "IVECO - TRAKKER", "ab123cd", "Seguro R.C/Técnico - Cuota Nro:2", "28/12/2026", "A Vencer"),
    ("Vehiculo", "CAT - 140", "B9D05042", "Seguro R.C", "01/01/2027", "A Vencer"),
    ("Vehiculo", "FORD - RANGER", "XYZ789", "Licencia", "01/01/2000", "Vencido"),
    ("Proveedor", "GE.MAR SRL", "33714716099", "Plan Anual", "", "Falta Fecha"),
]

MINEXUS = [
    (datetime(2026, 12, 28), "Lunes", "Seguro Responsabilidad Civil - Contrato o Póliza", "IVECO TRAKKER", None, "AB123CD"),
    (datetime(2026, 12, 31), "Jueves", "Formulario 931 - DDJJ (Octubre)", None, None, None),
    (datetime(2027, 1, 1), "Viernes", "Constancia de Alta temprana", "JUAN PEREZ", 12345678, None),
    (datetime(2027, 1, 1), "Viernes", "Constancia de Alta temprana", "CARLOS ALBERTO GONZALES", "29729759", None),
]


class SicopTest(unittest.TestCase):
    def setUp(self):
        self.c = base()
        contenido = excel("MINERA EXAR SA", FILAS)
        propuesto = sicop.revisar_archivo(self.c, contenido, "exar.xlsx")["proyecto_id"]
        sicop.importar(self.c, contenido, "exar.xlsx", "test", propuesto)
        self.pid = 2

    def datos(self):
        return sicop.conciliacion(self.c, HOY)

    def persona(self, ident):
        return next(p for p in self.datos()["personas"] if p["ident_clave"] == ident)

    def test_separar_item(self):
        self.assertEqual(sicop.separar_item("Pago de Haberes. Periodo: 2026-10"), ("Pago de Haberes", "2026-10"))
        self.assertEqual(sicop.separar_item("Seguro R.C/Técnico - Cuota Nro:5"), ("Seguro R.C/Técnico", "Cuota 5"))
        self.assertEqual(sicop.separar_item("Formulario F931 Periodo: 10-2026"), ("Formulario F931", "10-2026"))
        self.assertEqual(sicop.separar_item("Manejo Defensivo "), ("Manejo Defensivo", None))
        self.assertEqual(sicop.separar_item("Formulario 931 - Nómina (Octubre)"), ("Formulario 931 - Nómina", "Octubre"))
        self.assertEqual(sicop.separar_item("Vtv (Pickups)"), ("Vtv (Pickups)", None))

    def test_cuil_y_dni(self):
        self.assertTrue(sicop.cuil_valido("20-12345678-6"))
        self.assertFalse(sicop.cuil_valido("2039782727"))
        self.assertEqual(sicop.clave_dni("07575563"), "7575563")
        self.assertIsNone(sicop.clave_dni("20123456786"))
        self.assertIsNone(sicop.clave_dni("AB123CD"))

    def test_propuesta_de_proyecto(self):
        self.assertEqual(self.datos()["proyectos"][0]["id"], 2)                  # Minera Exar → Exar
        revisar = lambda empresa: sicop.revisar_archivo(self.c, excel(empresa, FILAS[:1]), "x.xlsx")  # noqa: E731
        self.assertEqual(revisar("SALES DE JUJUY S.A.")["proyecto_id"], 3)      # por iniciales
        self.assertIsNone(revisar("GE.MAR SRL")["proyecto_id"])                  # la persona elige
        self.assertTrue(sicop.revisar_archivo(self.c, excel("MINERA EXAR SA", FILAS), "x.xlsx")["ya_importado"])
        # El cliente que contrata no es el sitio: GEMAR se importa en SDJ y la próxima vez se propone SDJ.
        sicop.importar(self.c, excel("GE.MAR SRL", FILAS[:1]), "gemar.xlsx", "test", 3)
        self.assertEqual(revisar("GE.MAR SRL")["proyecto_id"], 3)
        with self.assertRaises(sicop.SicopError) as e:
            sicop.importar(self.c, excel("OTRA", FILAS[:1]), "otra.xlsx", "test", None)
        self.assertEqual(e.exception.status, 422)

    def test_reimportar_igual_no_duplica(self):
        r = sicop.importar(self.c, excel("MINERA EXAR SA", FILAS), "exar (1).xlsx", "test", 2)
        self.assertTrue(r["repetido"])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM sicop_importaciones").fetchone()[0], 1)

    def test_formato_invalido(self):
        with self.assertRaises(sicop.SicopError):
            sicop.importar(self.c, b"no es excel", "x.xlsx", "test", 2)
        wb = Workbook()
        wb.active.append(["Otra cosa"])
        buf = io.BytesIO()
        wb.save(buf)
        with self.assertRaises(sicop.SicopError) as e:
            sicop.revisar_archivo(self.c, buf.getvalue(), "otro.xlsx")
        self.assertIn("No se reconoce el formato", e.exception.mensaje)

    def test_calculo_persona_completa(self):
        p = self.persona("20123456786")
        self.assertEqual(p["conciliacion"], "OK")
        self.assertEqual(p["legajo"], "10")
        # Pago de haberes 10/12 es el primero obligatorio; la solicitud vieja con vehículo no cuenta (alcanza con uno);
        # la inducción falta pero es condicionante.
        self.assertEqual(p["vencimiento"], "2026-12-10")
        self.assertEqual(p["estado"], "VENCIDO")
        self.assertEqual([a["documento"] for a in p["avisos"]], ["Curso de Inducción: Proyecto"])

    def test_criterio_configurable(self):
        doc = next(d for d in self.datos()["proyectos"][0]["documentos"] if d["tipo"] == "Pago de Haberes")
        sicop.cambiar_criterio(self.c, doc["id"], "NO_CONTROLA", "test")
        self.assertEqual(self.persona("20123456786")["vencimiento"], "2027-03-01")
        ind = next(d for d in self.datos()["proyectos"][0]["documentos"] if d["tipo"].startswith("Curso de Ind"))
        sicop.cambiar_criterio(self.c, ind["id"], "OBLIGATORIO", "test")
        p = self.persona("20123456786")
        self.assertEqual(p["estado"], "SIN_HABILITACION")
        self.assertIsNone(p["vencimiento"])
        with self.assertRaises(sicop.SicopError):
            sicop.cambiar_criterio(self.c, ind["id"], "CUALQUIERA", "test")

    def test_inconsistencias(self):
        tipos = {(i["recurso"], i["identificador"]): i["tipo"] for i in self.datos()["inconsistencias"]}
        self.assertEqual(tipos[("Empleado", "27234567894")], "INACTIVO")
        self.assertEqual(tipos[("Empleado", "20345678906")], "DUPLICADO")
        self.assertEqual(tipos[("Empleado", "20111111120")], "NO_ENCONTRADO")
        self.assertEqual(tipos[("Vehiculo", "B9D05042")], "NO_ENCONTRADO")
        self.assertEqual(tipos[("Vehiculo", "XYZ789")], "INACTIVO")
        self.assertNotIn(("Vehiculo", "ab123cd"), tipos)               # encontrado por dominio sin espacios
        self.assertFalse(any(r == "Proveedor" for r, _ in tipos))
        gonz = next(i for i in self.datos()["inconsistencias"] if i["identificador"] == "20111111120")
        self.assertEqual([c["legajo"] for c in gonz["candidatos"]], ["14"])   # GONZALEZ ~ GONZALES, solo sugerencia
        self.assertEqual(gonz["proyectos"], ["Exar"])

    def test_fecha_anomala_es_falta(self):
        v = next(x for x in self.datos()["vehiculos"] if x["ident_clave"] == "XYZ789")
        self.assertEqual(v["estado"], "SIN_HABILITACION")
        self.assertTrue(v["anomalias"])

    def test_vincular_con_correccion_de_cuil_y_deshacer(self):
        sicop.vincular(self.c, {"recurso": "Empleado", "identificador": "20111111120", "accion": "ASIGNADO",
                                "destino": "14", "corregir_cuil": True}, "test")
        self.assertEqual(self.c.execute("SELECT cuil FROM personal WHERE legajo='14'").fetchone()[0], "20111111120")
        p = self.persona("20111111120")
        self.assertEqual((p["conciliacion"], p["legajo"], p["estado"]), ("OK", "14", "SIN_HABILITACION"))
        v = self.datos()["vinculos"][0]
        r = sicop.quitar_vinculo(self.c, v["id"])
        self.assertTrue(r["cuil_restituido"])
        self.assertEqual(self.c.execute("SELECT cuil FROM personal WHERE legajo='14'").fetchone()[0], "20-11111111-0")

    def test_corregir_cuil_ya_usado_falla(self):
        with self.assertRaises(sicop.SicopError) as e:
            sicop.vincular(self.c, {"recurso": "Empleado", "identificador": "20345678906", "accion": "ASIGNADO",
                                    "destino": "10", "corregir_cuil": True}, "test")
        self.assertEqual(e.exception.status, 409)

    def test_aplicar_y_deshacer(self):
        sicop.vincular(self.c, {"recurso": "Empleado", "identificador": "20345678906", "accion": "ASIGNADO", "destino": "12"}, "test")
        self.c.execute("INSERT INTO personal_habilitaciones (legajo, proyecto_id, fecha_vencimiento) VALUES ('14', 2, '2027-01-01')")
        sicop.vincular(self.c, {"recurso": "Empleado", "identificador": "20111111120", "accion": "ASIGNADO", "destino": "14"}, "test")
        plan = sicop.plan_aplicacion(self.c, self.pid, HOY)
        cambios = {(c["recurso"], c["destino"]): c for c in plan["cambios"]}
        self.assertEqual(cambios[("Empleado", "10")]["nuevo"], "2026-12-10")
        self.assertEqual(cambios[("Empleado", "12")]["nuevo"], "2030-01-01")
        self.assertIsNone(cambios[("Empleado", "14")]["nuevo"])            # falta el apto: se quita la fecha
        self.assertEqual(cambios[("Vehiculo", "C-1")]["nuevo"], "SI")
        self.assertNotIn(("Empleado", "11"), cambios)                       # inactivo: no se toca
        with self.assertRaises(sicop.SicopError):
            sicop.aplicar(self.c, self.pid, "test", esperados=len(plan["cambios"]) + 1, hoy=HOY)
        sicop.aplicar(self.c, self.pid, "test", esperados=len(plan["cambios"]), hoy=HOY)
        habs = dict(self.c.execute("SELECT legajo, fecha_vencimiento FROM personal_habilitaciones WHERE proyecto_id=2").fetchall())
        self.assertEqual(habs, {"10": "2026-12-10", "12": "2030-01-01"})
        self.assertEqual(self.c.execute("SELECT habilitacion_exar FROM vehiculos WHERE codigo='C-1'").fetchone()[0], "SI")
        self.assertEqual(sicop.plan_aplicacion(self.c, self.pid, HOY)["cambios"], [])
        # Un cambio manual posterior no se pisa al deshacer.
        self.c.execute("UPDATE personal_habilitaciones SET fecha_vencimiento='2028-01-01' WHERE legajo='12'")
        r = sicop.deshacer(self.c, self.pid, "test")
        self.assertEqual(r["conflictos"], ["12"])
        habs = dict(self.c.execute("SELECT legajo, fecha_vencimiento FROM personal_habilitaciones WHERE proyecto_id=2").fetchall())
        self.assertEqual(habs, {"12": "2028-01-01", "14": "2027-01-01"})
        self.assertEqual(self.c.execute("SELECT habilitacion_exar FROM vehiculos WHERE codigo='C-1'").fetchone()[0], "NO")

    def test_cambiar_proyecto_de_la_importacion(self):
        imp = sicop.importaciones(self.c)[0]
        sicop.cambiar_proyecto_importacion(self.c, imp["id"], 1)
        with self.assertRaises(sicop.SicopError):
            sicop.plan_aplicacion(self.c, 2, HOY)
        plan = sicop.plan_aplicacion(self.c, 1, HOY)
        self.assertTrue(plan["cambios"])
        self.assertTrue(any(d["tipo"] == "Pago de Haberes" for d in self.datos()["proyectos"][0]["documentos"]))
        sicop.aplicar(self.c, 1, "test", hoy=HOY)
        with self.assertRaises(sicop.SicopError) as e:                        # aplicada: primero hay que deshacer
            sicop.cambiar_proyecto_importacion(self.c, imp["id"], 2)
        self.assertEqual(e.exception.status, 409)
        sicop.deshacer(self.c, 1, "test")
        sicop.cambiar_proyecto_importacion(self.c, imp["id"], 2)

    def test_minexus_proximos_vencimientos(self):
        contenido = minexus(MINEXUS)
        rev = sicop.revisar_archivo(self.c, contenido, "ProximosVencimientos.xlsx")
        self.assertEqual((rev["sistema"], rev["alcance"], rev["personas"], rev["vehiculos"], rev["proveedor"]),
                         ("MINEXUS", "PROXIMOS", 2, 1, 1))
        self.assertIsNone(rev["proyecto_id"])                                   # el archivo no dice el proyecto
        r = sicop.importar(self.c, contenido, "ProximosVencimientos.xlsx", "test", 3)
        self.assertEqual(r["documentos_nuevos"], 0)
        d = self.datos()
        prox = {f["identificador"]: f for f in d["vencimientos"] if f["proyecto_id"] == 3}
        self.assertEqual((prox["12345678"]["conciliacion"], prox["12345678"]["legajo"]), ("OK", "10"))   # DNI dentro del CUIL
        self.assertEqual(prox["AB123CD"]["codigo"], "C-1")
        prov = prox["30711023832"]                                              # sin DNI ni dominio: el proveedor (SMG)
        self.assertEqual((prov["recurso"], prov["descripcion"], prov["cargado"]), ("Proveedor", "S M G - S.R.L.", True))
        self.assertEqual((prov["documentos"][0]["tipo"], prov["documentos"][0]["periodo"]), ("Formulario 931 - DDJJ", "Octubre"))
        self.assertIn("no tiene fecha", prox["12345678"]["alerta"])
        self.assertFalse(prox["29729759"]["cargado"])                           # no está en SMG: no cuenta en los indicadores
        inc = next(i for i in d["inconsistencias"] if i["identificador"] == "29729759")
        self.assertEqual((inc["tipo"], inc["es_dni"], inc["proyectos"]), ("NO_ENCONTRADO", True, ["SDJ"]))
        self.assertEqual([c["legajo"] for c in inc["candidatos"]], ["14"])      # «NOMBRES APELLIDO», solo sugerencia
        sdj = next(p for p in d["proyectos"] if p["id"] == 3)
        self.assertEqual(sdj["resumen_proximos"]["total"], 4)
        plan = sicop.plan_aplicacion(self.c, 3, HOY)                          # solo acorta: sin habilitaciones, nada
        self.assertEqual((plan["usa_proximos"], plan["usa_estado"], plan["cambios"]), (True, False, []))
        with self.assertRaises(sicop.SicopError) as e:                          # con un DNI no se arma un CUIL
            sicop.vincular(self.c, {"recurso": "Empleado", "identificador": "29729759", "accion": "ASIGNADO",
                                    "destino": "14", "corregir_cuil": True}, "test")
        self.assertEqual(e.exception.status, 422)
        sicop.vincular(self.c, {"recurso": "Empleado", "identificador": "29729759", "accion": "ASIGNADO", "destino": "14"}, "test")
        prox = {f["identificador"]: f for f in self.datos()["vencimientos"] if f["proyecto_id"] == 3}
        self.assertEqual((prox["29729759"]["legajo"], prox["29729759"]["cargado"]), ("14", True))
        # La semana siguiente se propone el mismo proyecto.
        self.assertEqual(sicop.revisar_archivo(self.c, minexus(MINEXUS[:1]), "x.xlsx")["proyecto_id"], 3)

    def test_vencimientos_del_estado(self):
        venc = {g["ident_clave"]: g for g in self.datos()["vencimientos"]}
        # Pérez: vencido el pago de haberes; la solicitud c/vehículo vencida no cuenta (alcanza con la otra, vigente).
        self.assertEqual([(d["tipo"], d["estado"]) for d in venc["20123456786"]["documentos"]], [("Pago de Haberes", "VENCIDO")])
        self.assertEqual((venc["20123456786"]["estado"], venc["20123456786"]["cargado"]), ("VENCIDO", True))
        # C-1: la cuota 2 vence dentro de 30 días; la 3, no.
        self.assertEqual([d["periodo"] for d in venc["AB123CD"]["documentos"]], ["Cuota 2"])
        self.assertEqual(venc["AB123CD"]["estado"], "PROXIMO")
        self.assertFalse(venc["B9D05042"]["cargado"])                           # no está en SMG
        self.assertNotIn("XYZ789", venc)                                        # sin fecha válida: no es un vencimiento
        self.assertNotIn("33714716099", venc)                                   # proveedor sin fecha
        # Proveedores del Estado de Situación: todos sus documentos con fecha cercana.
        sicop.importar(self.c, excel("MINA PIRQUITAS S.A.", [
            ("Proveedor", "S M G - S.R.L.", "30711023832", "Certificado de Cobertura de la ART", "19/12/2026", "A Vencer"),
            ("Proveedor", "S M G - S.R.L.", "30711023832", "Contrato ART", "28/02/2027", "A Vencer")]), "p.xlsx", "test", 1)
        prov = next(g for g in self.datos()["vencimientos"] if g["proyecto_id"] == 1)
        self.assertEqual((prov["recurso"], prov["estado"], [d["tipo"] for d in prov["documentos"]]),
                         ("Proveedor", "SEMANA", ["Certificado de Cobertura de la ART"]))

    def test_minexus_vacio_y_desactualizado(self):
        # Semana sin vencimientos, con o sin la tabla: se importa igual y deja el proyecto sin vencimientos.
        for tabla in (True, False):
            rev = sicop.revisar_archivo(self.c, minexus([], tabla=tabla), "v.xlsx")
            self.assertEqual((rev["sistema"], rev["filas"]), ("MINEXUS", 0))
        sicop.importar(self.c, minexus([]), "v.xlsx", "test", 3)
        d = self.datos()
        sdj = next(p for p in d["proyectos"] if p["id"] == 3)
        self.assertEqual((sdj["resumen_proximos"]["total"], sdj["proximos_desactualizado"]), (0, False))
        self.assertFalse([g for g in d["vencimientos"] if g["proyecto_id"] == 3])
        # Otra semana vacía no es «repetido» (cambia el período); una semana que ya pasó queda marcada.
        r = sicop.importar(self.c, minexus([], periodo="30/11/2026 – 06/12/2026 (Semana 49)"), "v.xlsx", "test", 3)
        self.assertFalse(r["repetido"])
        sdj = next(p for p in self.datos()["proyectos"] if p["id"] == 3)
        self.assertTrue(sdj["proximos_desactualizado"])

    def test_minexus_solo_acorta(self):
        self.c.execute("INSERT INTO personal_habilitaciones (legajo, proyecto_id, fecha_vencimiento) VALUES "
                       "('10', 3, '2027-03-01'), ('14', 3, '2026-12-31')")
        self.c.execute("UPDATE vehiculos SET habilitacion_sdj = 'SI' WHERE codigo = 'C-1'")
        sicop.importar(self.c, minexus([
            (datetime(2026, 12, 10), "Jueves", "Vtv", "IVECO TRAKKER", None, "AB123CD"),              # ya vencido
            (datetime(2027, 1, 1), "Viernes", "Constancia de Alta temprana", "JUAN PEREZ", 12345678, None),
            (datetime(2027, 1, 1), "Viernes", "Constancia de Alta temprana", "GONZALES", 11111111, None)]), "m.xlsx", "test", 3)
        plan = sicop.plan_aplicacion(self.c, 3, HOY)
        cambios = {c["destino"]: c for c in plan["cambios"]}
        self.assertEqual((cambios["10"]["anterior"], cambios["10"]["nuevo"]), ("2027-03-01", "2027-01-01"))   # se adelanta
        self.assertIn("MINEXUS", cambios["10"]["motivo"])
        self.assertEqual((cambios["C-1"]["anterior"], cambios["C-1"]["nuevo"]), ("SI", "NO"))
        self.assertNotIn("14", cambios)                                         # ya vence antes: no se alarga
        sicop.aplicar(self.c, 3, "test", esperados=2, hoy=HOY)
        hab = lambda leg: self.c.execute("SELECT fecha_vencimiento FROM personal_habilitaciones WHERE legajo = ? "  # noqa: E731
                                         "AND proyecto_id = 3", (leg,)).fetchone()[0]
        self.assertEqual((hab("10"), hab("14")), ("2027-01-01", "2026-12-31"))
        self.assertEqual(self.c.execute("SELECT habilitacion_sdj FROM vehiculos WHERE codigo = 'C-1'").fetchone()[0], "NO")
        self.assertEqual(sicop.plan_aplicacion(self.c, 3, HOY)["cambios"], [])   # aplicar de nuevo no cambia nada
        sicop.deshacer(self.c, 3, "test")
        self.assertEqual(hab("10"), "2027-03-01")
        # Un período que ya pasó no se aplica (y sin Estado de Situación no queda nada para aplicar).
        sicop.importar(self.c, minexus(MINEXUS, periodo="30/11/2026 – 06/12/2026 (Semana 49)"), "v.xlsx", "test", 3)
        with self.assertRaises(sicop.SicopError) as e:
            sicop.plan_aplicacion(self.c, 3, HOY)
        self.assertEqual(e.exception.status, 409)

    def test_minexus_con_estado(self):
        # Exar con Estado de Situación y Próximos vencimientos más recientes: el SICOP fija, el MINEXUS acorta.
        self.c.execute("UPDATE vehiculos SET habilitacion_exar = 'NO' WHERE codigo = 'C-1'")
        plan = sicop.plan_aplicacion(self.c, 2, HOY)
        self.assertEqual({c["destino"]: c["nuevo"] for c in plan["cambios"]}["10"], "2026-12-10")
        sicop.importar(self.c, minexus([(datetime(2026, 12, 20), "Domingo", "Alta temprana", "PEREZ", 12345678, None)]),
                       "m.xlsx", "test", 2)
        plan = sicop.plan_aplicacion(self.c, 2, HOY)
        self.assertTrue(plan["usa_estado"] and plan["usa_proximos"])
        self.assertEqual({c["destino"]: c["nuevo"] for c in plan["cambios"]}["10"], "2026-12-10")   # ya es antes

    def test_ignorar(self):
        sicop.vincular(self.c, {"recurso": "Vehiculo", "identificador": "B9D05042", "accion": "IGNORADO"}, "test")
        v = next(x for x in self.datos()["vehiculos"] if x["ident_clave"] == "B9D05042")
        self.assertEqual(v["conciliacion"], "IGNORADO")


if __name__ == "__main__":
    unittest.main()
