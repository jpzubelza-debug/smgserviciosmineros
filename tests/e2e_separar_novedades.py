"""Separar varias fallas cargadas en un solo texto (Edge real vía Playwright, base copiada, pantalla de celular).

Uso: .venv-1\\Scripts\\python.exe tests/e2e_separar_novedades.py <carpeta_capturas>
Reutiliza la preparación de tests/test_mantenimiento.py (copia de la base y servidor).
"""
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))
CAPTURAS = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(AQUI), "capturas"))
os.makedirs(CAPTURAS, exist_ok=True)

import test_mantenimiento as t  # noqa: E402  (copia la base y levanta el servidor)
from playwright.sync_api import sync_playwright  # noqa: E402

URL = f"http://127.0.0.1:{t.PUERTO}"
RESULTADOS, ERRORES = [], []
t.MantenimientoTests.setUpClass()
CI = t.CI
EJEMPLO = ("Cable de acelerador roto , vidrio trasero izq con acrílico , mangueras del brazo con bastantes desgaste , "
           "aire acondicionado no sirve , estabilizador derecho se baja solo , fallas electrónica")


def ok(nombre, condicion, detalle=""):
    RESULTADOS.append(f"{'OK   ' if condicion else 'FALLA'} {nombre}{f' · {detalle}' if detalle else ''}")


def vigilar(pagina, quien):
    pagina.on("pageerror", lambda e: ERRORES.append(f"{quien}: {e}"))
    pagina.on("console", lambda m: ERRORES.append(f"{quien} consola: {m.text}") if m.type == "error" and "40" not in m.text else None)


def captura(pagina, nombre):
    pagina.screenshot(path=os.path.join(CAPTURAS, f"sep_{nombre}.png"), full_page=False)


def novedades(texto_like):
    with t._db() as conn:
        return [dict(f) for f in conn.execute("SELECT * FROM mt_novedades WHERE descripcion LIKE ? ORDER BY id", (texto_like,))]


def elegir(p, campo, valor=None):
    p.click(f'[data-picker="{campo}"]')
    if valor:
        p.fill("#pk-q", valor)
        p.click(f'#pk-list .opt[data-v="{valor}"]')
    else:
        p.locator('#pk-list .opt:not([data-v=""])').first.click()


with sync_playwright() as pw:
    nav = pw.chromium.launch(channel="msedge", headless=True)
    ctx = nav.new_context(viewport={"width": 390, "height": 844}, locale="es-AR", is_mobile=True, has_touch=True)
    assert ctx.request.post(f"{URL}/operador/api/login", data={"legajo": t.OPER, "pin": t.PIN}).ok
    op = ctx.new_page()
    vigilar(op, "app")
    op.goto(f"{URL}/operador")
    op.wait_for_selector("#app:not([hidden])")
    IMAGEN = os.path.join(CAPTURAS, "sep_foto_prueba.png")
    op.screenshot(path=IMAGEN)

    # ---------------------------------------------------------------- B) sección Novedades: Separar
    op.click('.tabbar [data-tab="nuevo"]')
    elegir(op, "ci", CI)
    op.click("#mt-ir-nov") if op.is_visible("#mt-ir-nov") else op.click("#mt-desde-parte")
    op.wait_for_selector("#mt-nueva:not([hidden])")
    op.fill("#mt-items [data-desc]", EJEMPLO + " (sepA)")
    op.check("#mt-items [data-urg]")
    op.set_input_files("#mt-items [data-foto-in]", IMAGEN)
    op.fill("#mt-items [data-desc]", EJEMPLO + " (sepA)")  # el cambio de foto vuelve a pintar; enfoca otra vez
    op.locator("#mt-nueva h3").click()  # sale del campo (blur)
    op.wait_for_selector("#mt-items .mt-sep")
    aviso = op.text_content("#mt-items .mt-sep")
    ok("blur: aviso «Detectamos 6 fallas»", "Detectamos 6 fallas" in aviso, aviso[:60])
    ok("aviso sin modal (no hay hoja abierta)", op.locator("#sheet-root .sheet").count() == 0)
    alto = op.locator("#mt-items [data-sep-si]").bounding_box()["height"]
    ok("botones grandes para el dedo", alto >= 44, f"{alto:.0f}px")
    captura(op, "01_aviso")
    ok("nunca separa solo: sigue siendo 1 ítem", op.locator("#mt-items [data-desc]").count() == 1)
    op.click("#mt-items [data-sep-si]")
    ok("Separar: 6 ítems editables", op.locator("#mt-items [data-desc]").count() == 6)
    ok("urgencia queda en el primero", op.is_checked("#mt-items [data-i='0'] [data-urg]") and not op.is_checked("#mt-items [data-i='1'] [data-urg]"))
    ok("foto queda en el primero", "Foto lista" in op.text_content("#mt-items [data-i='0'] [data-foto]")
       and "Foto lista" not in op.text_content("#mt-items [data-i='1'] [data-foto]"))
    op.fill("#mt-items [data-i='5'] [data-desc]", "Fallas electrónica en tablero (sepA)")
    captura(op, "02_separados")
    ok("botón cuenta 6", op.text_content("#mt-enviar").strip() == "Enviar 6 novedades", op.text_content("#mt-enviar"))
    op.click("#mt-enviar")
    op.wait_for_timeout(1500)
    creadas = novedades("%") and [n for n in novedades("%") if n["ci"] == CI and n["reportada_por"] and n["creada_en"] >= "2000"]
    sepa = [n for n in novedades("%") if n["descripcion"] in ("Cable de acelerador roto", "Fallas electrónica en tablero (sepA)")]
    ok("se crearon como novedades separadas", len(sepa) == 2, str([n["descripcion"] for n in sepa]))
    with t._db() as conn:
        primera = conn.execute("SELECT id, prioridad FROM mt_novedades WHERE descripcion = 'Cable de acelerador roto' ORDER BY id DESC").fetchone()
        fotos = conn.execute("SELECT COUNT(*) FROM mt_fotos WHERE novedad_id = ?", (primera["id"],)).fetchone()[0]
    ok("la primera: urgente y con foto", primera["prioridad"] == "URGENTE" and fotos == 1, f"{primera['prioridad']} · {fotos} foto")

    # ---------------------------------------------------------------- B) Dejar como una sola (desde Enviar)
    op.fill("#mt-items [data-desc]", "Cubierta trasera pinchada, espejo derecho roto (sepB)")
    op.click("#mt-enviar")
    op.wait_for_selector("#mt-items .mt-sep")
    ok("Enviar: pregunta antes de mandar", not novedades("%(sepB)%"))
    op.click("#mt-items [data-sep-no]")
    op.wait_for_timeout(1500)
    b = novedades("%(sepB)%")
    ok("Dejar como una sola: envía tal cual", len(b) == 1 and b[0]["descripcion"].startswith("Cubierta trasera pinchada, espejo"), str(len(b)))
    ok("2 fallas no marca posible_multiple", b and b[0]["posible_multiple"] == 0)

    # ---------------------------------------------------------------- C) parte diario
    op.click('.tabbar [data-tab="nuevo"]')
    op.set_input_files("#f-foto-galeria", IMAGEN)
    op.wait_for_selector("#foto-lista:not([hidden])")
    op.fill("#f-nro", "998877")
    elegir(op, "ci", CI)
    elegir(op, "obra")
    elegir(op, "cliente")
    if op.is_visible("#wrap-total-hs"):
        op.fill("#f-total-hs", "8")
    op.fill("#f-desc", "Trabajo de prueba (sepC)")
    op.fill("#f-nov", "Cable de acelerador roto, bocina de retroceso no anda (sepC), luz de giro quemada (sepC)")
    op.click("#btn-revisar")
    op.wait_for_selector("#pn-box")
    op.wait_for_timeout(800)
    caja = op.text_content("#pn-box")
    ok("parte: ofrece cargar 3 fallas", "estas 3 fallas" in caja, caja[:80])
    op.check("#pn-cargar")
    captura(op, "03_parte")
    misma = op.locator("#pn-box [data-pn='0'] [data-pn-misma]")
    ok("parte: sugiere «sigue igual» para la que ya está abierta", misma.count() == 1 and misma.is_checked())
    with t._db() as conn:
        conf_antes = conn.execute("SELECT confirmaciones FROM mt_novedades WHERE id = ?", (primera["id"],)).fetchone()[0]
    op.click("#btn-enviar")
    op.wait_for_timeout(2500)
    with t._db() as conn:
        parte = conn.execute("SELECT novedades FROM horas_maquinas WHERE CAST(nro_parte AS TEXT) = '998877' ORDER BY rowid DESC").fetchone()
        conf = conn.execute("SELECT confirmaciones FROM mt_novedades WHERE id = ?", (primera["id"],)).fetchone()[0]
    ok("parte: texto guardado como hoy", parte and "bocina de retroceso" in parte["novedades"])
    c = novedades("%(sepC)%")
    ok("parte: 2 novedades nuevas", len(c) == 2 and all(n["legajo_reporta"] == t.OPER and n["ci"] == CI for n in c), str([n["descripcion"] for n in c]))
    ok("parte: la repetida se confirmó (sin duplicar)", conf == conf_antes + 1 and len(novedades("Cable de acelerador roto")) == 1, f"{conf_antes}→{conf}")

    # ---------------------------------------------------------------- D) web: Separar una ya cargada (en OT)
    vieja = t._ok(t.MantenimientoTests.c.post(f"{t.API}/novedades", json={"ci": CI, "descripcion": "Pérdida de aceite, luz de stop quemada, bocina no anda (sepD)"}))
    ok("API: novedad suelta con 3 fallas queda posible_multiple", vieja["posible_multiple"] is True)
    t._ok(t.MantenimientoTests.c.post(f"{t.API}/novedades/{vieja['id']}/resolver", json={"decision": "OT", "mecanicos": [t.MEC]}))
    web = nav.new_context(viewport={"width": 1366, "height": 900}, locale="es-AR")
    assert web.request.post(f"{URL}/login", form={"username": "contingencia_test", "password": "clave-contingencia-test"}).ok
    w = web.new_page()
    vigilar(w, "web")
    w.goto(f"{URL}/mantenimiento#novedades")
    w.wait_for_selector("#tabla")
    w.click('[data-f="nov"][data-v="EN_OT"]') if w.locator('[data-f="nov"][data-v="EN_OT"]').count() else None
    w.wait_for_timeout(800)
    fila = w.locator(f'tr[data-id="{vieja["id"]}"]')
    ok("web: lista marca «Varias fallas»", fila.count() == 1 and "Varias fallas" in fila.text_content())
    fila.click()
    w.wait_for_selector("#sep-items textarea")
    ok("web: vista previa con 3 ítems editables", w.locator("#sep-items textarea").count() == 3)
    w.locator("#sep-items textarea").nth(2).fill("Bocina no anda (sepD)")
    captura(w, "04_web_separar")
    w.click("#sep-ok")
    w.wait_for_timeout(1500)
    with t._db() as conn:
        o = conn.execute("SELECT * FROM mt_novedades WHERE id = ?", (vieja["id"],)).fetchone()
        hijas = conn.execute("SELECT * FROM mt_novedades WHERE dividida_de = ? ORDER BY id", (vieja["id"],)).fetchall()
        ot = conn.execute("SELECT novedad_id FROM mt_ordenes WHERE id = ?", (vieja["ot_id"] or o["ot_id"] or 0,)).fetchone()
    ok("web: original cerrada como dividida (no borrada)", o["estado"] == "CERRADA" and o["dividida_en"] and o["descripcion"].startswith("Pérdida"))
    ok("web: 3 nuevas, la primera sigue con la OT", len(hijas) == 3 and hijas[0]["estado"] == "EN_OT" and hijas[1]["estado"] == "ABIERTA",
       str([(h["descripcion"], h["estado"]) for h in hijas]))
    ok("web: detalle muestra «Dividida»", "Dividida" in w.text_content(".drawer, #drawer, body"))
    captura(w, "05_web_dividida")
    nav.close()

print("\n".join(RESULTADOS))
print(f"\n{sum(r.startswith('OK') for r in RESULTADOS)}/{len(RESULTADOS)} OK")
print("Errores de JS:" if ERRORES else "Sin errores de JS.")
for e in ERRORES:
    print("  ", e)
