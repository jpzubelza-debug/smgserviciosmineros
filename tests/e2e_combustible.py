"""Prueba de punta a punta de Operaciones › Combustible (Edge real vía Playwright, base copiada).

Uso: .venv-1\\Scripts\\python.exe tests/e2e_combustible.py <carpeta_capturas>
Reutiliza la preparación de tests/test_combustible.py y recorre: marca del centro de costos, apertura, entregas, cierre en los
dos modos, diferencia con observación, descuento editado, acta, certificado y tarjeta del Panel.
"""
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))
CAPTURAS = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(AQUI), "capturas"))
os.makedirs(CAPTURAS, exist_ok=True)

import test_combustible as t  # noqa: E402  (copia la base y levanta el servidor)
from playwright.sync_api import sync_playwright  # noqa: E402

URL = f"http://127.0.0.1:{t.PUERTO}"
RESULTADOS, ERRORES, RESPUESTAS, DIALOGOS = [], [], [], []
T = t.CombustibleTests("test_01_criterios_de_aceptacion")
t.CombustibleTests.setUpClass()
T.setUp()
with t.db() as c:
    c.execute("UPDATE centros_costos SET combustible_provisto_cliente = 0")


def ok(nombre, condicion, detalle=""):
    RESULTADOS.append(f"{'OK   ' if condicion else 'FALLA'} {nombre}{f' · {detalle}' if detalle else ''}")


with sync_playwright() as p:
    navegador = p.chromium.launch(channel="msedge", headless=True)
    ctx = navegador.new_context(viewport={"width": 1500, "height": 1000}, locale="es-AR")
    pag = ctx.new_page()
    pag.on("pageerror", lambda e: ERRORES.append(str(e)))
    pag.on("console", lambda m: ERRORES.append(f"console: {m.text}") if m.type == "error" else None)
    pag.on("response", lambda r: RESPUESTAS.append(f"{r.status} {r.request.method} {r.url.replace(URL, str())} {r.text()[:200]} {(r.request.post_data or str())[:400]}") if r.status >= 400 else None)
    pag.on("dialog", lambda d: (DIALOGOS.append(d.message), d.accept()))
    r = ctx.request.post(f"{URL}/login", form={"username": "contingencia_test", "password": "clave-contingencia-test"}, max_redirects=0)
    assert r.headers.get("location") == "/", "login fallido"

    def txt(sel):
        return pag.locator(sel).first.inner_text().replace("\xa0", " ").replace("\n", " ").strip()

    def foto(nombre, completa=True):
        pag.wait_for_timeout(250)
        pag.screenshot(path=os.path.join(CAPTURAS, f"cb_{nombre}.png"), full_page=completa)

    def confirmar():
        pag.wait_for_selector("#confirm:not([hidden])")
        mensaje = txt("#confirm-text")
        pag.click("#confirm-ok")
        return mensaje

    # ---- sin obras marcadas → se marca desde Centros de costos
    pag.goto(f"{URL}/operaciones#combustible")
    pag.wait_for_selector("#cb-root .empty-state")
    ok("sin obras marcadas: estado vacío", "Ninguna obra" in txt("#cb-root .empty-state"))
    enlaces = [a.strip() for a in pag.locator("#sidebar a.sb-item, #sidebar a").all_inner_texts()]
    orden = [x for x in enlaces if x in ("Partes diarios", "Combustible", "Tarja general")]
    ok("menú: Combustible entre Partes diarios y Tarja general", orden == ["Partes diarios", "Combustible", "Tarja general"], str(orden))
    pag.click("#cb-root .empty-state a")
    pag.fill("#cc-q", "209")
    pag.wait_for_selector("tr[data-cc='209']")
    pag.click("tr[data-cc='209'] td:nth-child(2)")
    pag.check("#inp-centro-costo-combustible")
    pag.click("#btn-guardar-centro-costo")
    pag.wait_for_selector("#cc-drawer", state="hidden")
    with t.db() as c:
        ok("checkbox del centro de costos guardado", c.execute("SELECT combustible_provisto_cliente FROM centros_costos WHERE id = 209").fetchone()[0] == 1)

    # ---- abrir el período
    pag.goto(f"{URL}/operaciones#combustible?cc=209&desde=2026-11-01&hasta=2026-11-30")
    pag.reload()
    pag.wait_for_selector("[data-cb=abrir]")
    foto("01_sin_periodo")
    pag.click("[data-cb=abrir]")
    pag.wait_for_selector("#cb-b3")
    ok("período abierto: cierre deshabilitado", pag.locator("#cb-b3 input:not([disabled]), #cb-b3 textarea:not([disabled]), #cb-b3 .seg button:not([disabled])").count() == 0)
    ok("sin valorizar dice pendiente, no 0", "pendiente de valorizar" in txt("#cb-b4") and txt("#cb-k-valorizado") == "—")
    ok("saldo negativo visible", "supera lo disponible" in txt("#cb-b4"))

    # ---- saldo inicial y entregas
    pag.click("[data-cb=editarSaldo]")
    pag.fill("#cb-e-saldo", "120")
    pag.keyboard.press("Enter")
    pag.wait_for_function("document.getElementById('cb-k-inicial').textContent.startsWith('120')")
    for fecha, remito in t.ENTREGAS:
        pag.click("[data-cb=agregar]")
        pag.fill("#cb-e-fecha", fecha)
        pag.fill("#cb-e-remito", remito)
        pag.fill("#cb-e-litros", "1000")
        pag.click("[data-cb=guardarFila]")
        pag.wait_for_selector(f"#cb-b1 td:has-text('{remito}')")
    ok("disponible", txt("#cb-t-disponible") == "5.120 l", txt("#cb-t-disponible"))
    ok("consumido", txt("#cb-t-consumido") == "4.820 l", txt("#cb-t-consumido"))
    ok("saldo final", txt("#cb-k-saldo").startswith("300"), txt("#cb-k-saldo"))
    ok("consumo general", txt("#cb-k-lh").startswith("16,61"), txt("#cb-k-lh"))
    ok("M-09", "17,68 l/h" in txt("tr[data-cb-eq='M-09']"))
    ok("V-31", "11,01 l/100 km" in txt("tr[data-cb-eq='V-31']"), txt("tr[data-cb-eq='V-31']"))
    primera = txt("#cb-b2 tbody tr")
    pag.click("[data-cb=orden]")
    ok("orden por fecha asc/desc", primera.startswith("03/11") and txt("#cb-b2 tbody tr").startswith("30/11"))
    pag.click("[data-cb=orden]")

    # ---- acta en borrador con el período abierto: neto provisorio
    acta = T.acta()
    pag.reload()
    pag.wait_for_selector("#cb-a-bruto")
    ok("neto provisorio", "provisorio" in txt("#cb-b5") and txt("#cb-a-neto") == "386.642,00")
    foto("02_abierto")

    # ---- cierre: diferencia sin observación
    pag.click("[data-cb=cargarLiquidacion]")
    pag.fill("#cb-c-litros", "5200")
    pag.fill("#cb-c-precio", "1.54")
    ok("control de litros en rojo", txt("#cb-c-control") == "+200 l" and "mal" in pag.get_attribute("#cb-c-control", "class"), txt("#cb-c-control"))
    ok("diferencia en litros y USD", "200 l" in txt("#cb-c-nota") and "308,00 USD" in txt("#cb-c-nota"), txt("#cb-c-nota"))
    ok("observación obligatoria", "obligatoria" in txt("#cb-c-obs-chip"))
    foto("03_diferencia", completa=False)
    pag.click("[data-cb=cerrar]")
    pag.wait_for_timeout(300)
    ok("no cierra sin observación", pag.locator("#confirm:not([hidden])").count() == 0)
    # ---- mismos litros; los dos modos
    pag.fill("#cb-c-litros", "5000")
    ok("control en verde", "bien" in pag.get_attribute("#cb-c-control", "class") and txt("#cb-c-total") == "7.700,00", txt("#cb-c-total"))
    pag.click("[data-cb-modo=total]")
    pag.fill("#cb-c-total", "7700")
    ok("modo total calcula el precio", txt("#cb-c-precio") == "1,5400", txt("#cb-c-precio"))
    ok("calculado en caja punteada", pag.evaluate("getComputedStyle(document.getElementById('cb-c-precio').closest('.cb-caja')).borderStyle") == "dashed")
    pag.click("[data-cb-modo=precio]")
    pag.fill("#cb-c-litros", "5200")
    pag.fill("#cb-c-obs", "Liquida 200 l de más. Reclamado el 02/12.")
    pag.click("[data-cb=cerrar]")
    m = confirmar()
    ok("la confirmación muestra la diferencia", "+200 l (308,00 USD)" in m, m)
    pag.wait_for_selector("[data-cb=reabrir]")
    ok("cerrado con observación", "Cerrado · valorizado" in txt("#cb-estado"))
    # ---- reabrir y cerrar con 5.000
    pag.click("[data-cb=reabrir]")
    confirmar()
    pag.wait_for_selector("[data-cb=cargarLiquidacion]")
    pag.click("[data-cb=cargarLiquidacion]")
    ok("al reabrir conserva la liquidación", pag.input_value("#cb-c-litros") == "5200")
    pag.fill("#cb-c-litros", "5000")
    pag.fill("#cb-c-precio", "1.54")
    pag.click("[data-cb=cerrar]")
    confirmar()
    pag.wait_for_selector("#cb-a-aplicado")
    ok("neto a facturar", txt("#cb-a-neto") == "378.942,00", txt("#cb-a-neto"))
    foto("04_cerrado")

    # ---- descuento editado y restaurado
    pag.click("[data-cb=editarDesc]")
    pag.fill("#cb-a-desc", "7000")
    pag.click("[data-cb=guardarDesc]")
    pag.wait_for_selector("#cb-a-auto")
    ok("editado conserva el automático a la vista", "editado" in txt("#cb-b5") and txt("#cb-a-auto") == "7.700,00" and txt("#cb-a-neto") == "379.642,00")
    foto("05_descuento_editado", completa=False)
    pag.click("[data-cb=restaurarDesc]")
    pag.wait_for_function("document.getElementById('cb-a-neto').textContent === '378.942,00'")
    ok("restaurado", "automático" in txt("#cb-b5"))

    # ---- acta: fila de descuento, neto y enlace de vuelta
    pag.click("#cb-b5 a.kpi-link")
    pag.wait_for_selector("#am-neto")
    ok("acta: neto a facturar", txt("#am-neto") == "378.942,00", txt("#am-neto"))
    ok("acta: fila del descuento", "7.700,00" in txt("#am-comb-fila"))
    pag.locator("#am-neto").scroll_into_view_if_needed()
    foto("06_acta", completa=False)
    pag.click("#am-comb-fila a")
    pag.wait_for_selector("#cb-a-neto")
    ok("enlace del acta al período", "2026-11-01" in pag.url)

    # ---- diciembre arranca con el arrastre; rango que no es un período
    pag.select_option("#cb-periodo", "2026-12-01|2026-12-31")
    pag.wait_for_function("document.getElementById('cb-estado').textContent.includes('Abierto')")
    ok("arrastre en diciembre", txt("#cb-k-inicial").startswith("300"), txt("#cb-k-inicial"))
    pag.click("[data-cb-preset='7d']")
    pag.wait_for_selector("[data-cb-ir]")
    ok("7 días: consulta sin cierre", pag.locator("#cb-b3").count() == 0 and pag.locator("#cb-b2").count() == 1)

    # ---- Panel
    T.pedir("POST", f"{t.API}/periodos/{T.ver()['periodo']['id']}/reabrir")
    pag.click("#sidebar a[href='/operaciones#panel']")
    pag.wait_for_selector("[data-accion=combustible]")
    pag.select_option("#opd-origen", "todos")
    pag.wait_for_selector("#opd-kpis a[href='#combustible']")
    ok("panel: períodos sin cerrar", "Períodos sin cerrar 1" in txt("[data-accion=combustible]"), txt("[data-accion=combustible]"))
    ok("panel: gasoil enlaza a Combustible", "l de gasoil" in txt("#opd-kpis a[href='#combustible']"))
    foto("07_panel", completa=False)
    pag.click("[data-accion=combustible]")
    pag.wait_for_selector("#cb-b3")
    ok("panel: lleva al período vencido", "2026-11-01" in pag.url, pag.url)

    # ---- acta cerrada antes que el combustible: advierte y no bloquea
    pag.click("#cb-b5 a.kpi-link")
    pag.wait_for_selector("#am-cerrar")
    ok("acta: aviso de neto provisorio", "provisorio" in txt("#am-comb-aviso"))
    pag.click("#am-cerrar")
    pag.wait_for_selector("#am-reabrir")
    ok("acta: advierte al cerrar, sin bloquear", any("neto es provisorio" in d for d in DIALOGOS))

    # ---- certificado: el descuento entra con la precarga
    T.cerrar(T.ver()["periodo"]["id"])
    pag.goto(f"{URL}/operaciones#seguimiento/1")
    pag.reload()
    pag.wait_for_selector("#btn-certificados-cliente:visible")
    pag.wait_for_timeout(800)
    pag.click("#btn-certificados-cliente")
    pag.wait_for_selector("#btn-cert-nuevo:visible")
    pag.wait_for_timeout(800)
    pag.click("#btn-cert-nuevo")
    pag.wait_for_selector("#cert-ed-desc")
    pag.evaluate("amPrecargarCertificado()")
    pag.wait_for_selector("[data-am-pc]")
    pag.click("[data-am-pc]")
    pag.wait_for_function("document.getElementById('cert-ed-desc-total').textContent.includes('7.700')", timeout=15000)
    ok("certificado: descuento de combustible precargado", "7.700" in txt("#cert-ed-desc-total"), txt("#cert-ed-desc-total"))
    foto("08_certificado", completa=False)

    # ---- pantalla angosta
    pag.set_viewport_size({"width": 420, "height": 900})
    pag.goto(f"{URL}/operaciones#combustible?cc=209&desde=2026-11-01&hasta=2026-11-30")
    pag.reload()
    pag.wait_for_selector("#cb-b6")
    foto("09_movil")
    ok("móvil: la página no se desborda", pag.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), str(pag.evaluate("document.documentElement.scrollWidth")))
    navegador.close()

print("\n".join(RESULTADOS))
# El 400 de /certificados/calcular es la validación esperable del editor vacío, antes de precargar.
RESPUESTAS = [x for x in RESPUESTAS if "/certificados/calcular" not in x]
ERRORES = [x for x in ERRORES if "status of 400" not in x]
print("Errores JS:", ERRORES or "ninguno")
print("Respuestas con error:", RESPUESTAS or "ninguna")
sys.stdout.flush()
os._exit(1 if ERRORES or RESPUESTAS or any(x.startswith("FALLA") for x in RESULTADOS) else 0)
