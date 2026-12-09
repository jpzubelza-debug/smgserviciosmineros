"""Recorrido en Edge de la vista del Supervisor de obra, sobre la copia temporal que arma test_supervisor_obra.

    .venv-1\\Scripts\\python.exe -m tests.e2e_supervisor_obra [carpeta_capturas]
"""
import logging
import os
import sys

from tests import test_supervisor_obra as t
from playwright.sync_api import sync_playwright

logging.disable(logging.INFO)
SALIDA = sys.argv[1] if len(sys.argv) > 1 else os.path.join(t.TMP_DIR, "capturas")
os.makedirs(SALIDA, exist_ok=True)
BASE = f"http://127.0.0.1:{t.PUERTO}"
errores = []


def paso(nombre, cond):
    print(("OK    " if cond else "FALLA ") + nombre, flush=True)
    if not cond:
        errores.append(nombre)


def entrar(ctx, usuario, clave):
    r = ctx.request.post(f"{BASE}/login", form={"username": usuario, "password": clave}, max_redirects=0)
    assert r.status == 302
    p = ctx.new_page()
    p.on("console", lambda m: errores.append(f"consola {p.url}: {m.text}") if m.type == "error" else None)
    p.on("pageerror", lambda e: errores.append(f"js {p.url}: {e}"))
    return p


def main():
    ids, adm = t.preparar()
    t.ok(adm.put("/vehiculos/ZT-1", json={"capacidad_m3": "20", "capacidad_tn": "35"}))
    with sync_playwright() as pw:
        nav = pw.chromium.launch(channel="msedge")
        ctx = nav.new_context(viewport={"width": 1440, "height": 900})
        p = entrar(ctx, t.CORREO, t.CLAVE)

        def foto(nombre):
            p.screenshot(path=os.path.join(SALIDA, nombre + ".png"), full_page=True)

        p.goto(BASE + "/operaciones")
        p.wait_for_selector(".kpis")
        p.fill("#so-desde", "2025-01-01"); p.dispatch_event("#so-desde", "change")
        p.wait_for_timeout(1500)
        p.fill("#so-hasta", "2025-01-31"); p.dispatch_event("#so-hasta", "change")
        p.wait_for_selector('text=31 días · 01/01/2025 al 31/01/2025')
        menu = p.inner_text("#sidebar")
        paso("menú propio", all(x in menu for x in ("Panel", "Partes diarios", "Actas", "Combustible", "Rendimiento", "Indicadores")) and not any(x in menu for x in ("Facturación", "Compras", "Administración", "Seguimiento")))
        foto("1_panel")
        for i, v in enumerate(("partes", "actas", "combustible", "rendimiento", "indicadores"), 2):
            p.evaluate(f"location.hash='{v}'")
            p.wait_for_timeout(200); p.wait_for_load_state("networkidle"); p.wait_for_timeout(200)
            foto(f"{i}_{v}")
            if v == "combustible":   # 700 L de ZM-1 sobre 1.480 L
                fila = p.locator(".so-fila").first.inner_text()
                paso("proporción del gasoil por equipo", "ZM-1" in fila and "47,3 %" in fila)
            paso(f"{v} sin texto undefined/NaN", not any(x in p.inner_text("#so-raiz") for x in ("undefined", "NaN", "null")))

        p.evaluate("location.hash='rendimiento'"); p.wait_for_selector("[data-metrica]")
        pedidos = []
        p.on("request", lambda r: pedidos.append(r.url))
        p.click('[data-metrica="m3"]')
        paso("m³ sin nuevo pedido", not pedidos and "m³/día" in p.inner_text("#so-sub"))
        p.focus('[data-punto="0"]'); p.keyboard.press("Tab")
        paso("gráfico por teclado", "02/01/2025" in p.inner_text(".so-globo") and "240" in p.inner_text(".so-globo"))
        p.hover('[data-punto="2"]')
        paso("gráfico con mouse", "03/01/2025" in p.inner_text(".so-globo"))
        foto("7_rendimiento_m3")
        p.fill("#so-desde", "2024-11-01"); p.dispatch_event("#so-desde", "change")
        p.wait_for_function("document.querySelector('#so-sub').textContent.includes('por semana')")
        paso("más de 60 días agrupa por semana", p.locator("[data-punto]").count() == 14)
        p.fill("#so-desde", "2025-01-02"); p.dispatch_event("#so-desde", "change"); p.wait_for_timeout(1200)
        p.fill("#so-hasta", "2025-01-02"); p.dispatch_event("#so-hasta", "change")
        p.wait_for_selector("text=Viajes del día")
        paso("un día: total", "total del día" in p.inner_text("#so-sub"))

        p.evaluate(f"location.hash='actas/{ids['acta']}'"); p.wait_for_selector("#so-certificar")
        paso("acta: certifica 90", p.inner_text("#so-certificar") == "90")
        p.click('[data-det="ZM-1"] summary')
        foto("8_acta")
        p.evaluate("window.__misma = 1")
        with t.db() as conn:
            conn.execute("UPDATE horas_maquinas SET control = 'OK' WHERE id = ?", (ids["pendiente"],))
        p.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        p.wait_for_selector('[data-dato="VERIFICADO"]')
        paso("pasa a VERIFICADO sin recargar", p.evaluate("window.__misma") == 1 and p.inner_text("#so-certificar") == "97")
        with t.db() as conn:
            conn.execute("UPDATE horas_maquinas SET control = '' WHERE id = ?", (ids["pendiente"],))
        p.reload(); p.wait_for_selector('[data-dato="PRELIMINAR"]')
        p.emulate_media(media="print")
        paso("leyenda al imprimir", p.is_visible(".so-print .prelim"))
        foto("9_acta_impresa")
        p.emulate_media(media="screen")
        p.set_viewport_size({"width": 390, "height": 844})
        paso("celular sin desborde", p.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
        foto("10_acta_celular")

        # El mismo usuario con Logística y Compras habilitados
        with t.db() as conn:
            conn.execute("UPDATE usuarios SET modulos_json = ?, paneles_json = ?, acciones_json = ? WHERE id = ?", (
                '["logistica", "compras"]', '{"logistica": ["solicitud_viaje", "vehiculos"], "compras": ["solicitud_compra", "solicitudes_emitidas"]}',
                '{"compras": {"solicitud_compra": ["crear_solicitud"], "solicitudes_emitidas": ["consultar"]}}', ids["usuario"]))
        p.set_viewport_size({"width": 1440, "height": 900})
        p.goto(BASE + "/"); p.wait_for_selector(".menu-btn"); p.wait_for_timeout(300)
        foto("10c_menu_modulos")
        paso("menú principal con sus 3 módulos", p.locator("a.menu-btn").count() == 3)
        p.goto(BASE + "/operaciones"); p.wait_for_selector(".kpis"); p.click("#sb-modulo")
        paso("selector de módulos", p.locator("#menu-modulos [data-modulo]:visible").evaluate_all("x => x.map(b => b.dataset.modulo)") == ["logistica", "compras", "operaciones"])
        foto("10d_selector")
        p.click('#menu-modulos [data-modulo="logistica"]')
        paso("paneles de Logística", p.locator("#sb-nav-items a:visible").count() == 2)
        for ruta in ("/vehiculos_form", "/compras#solicitudes", "/compras#nueva-solicitud"):
            p.goto(BASE + ruta); p.wait_for_load_state("networkidle"); p.wait_for_timeout(500)
            paso(f"abre {ruta}", p.url == BASE + ruta)
        foto("10e_compras")
        p.click("#sb-modulo"); p.click('#menu-modulos [data-modulo="operaciones"]')
        paso("desde Compras, Operaciones con su menú", "Panel de obra" in p.inner_text("#sidebar") and "Centros de costos" not in p.inner_text("#sidebar"))

        ctx2 = nav.new_context(viewport={"width": 1440, "height": 900})
        p = entrar(ctx2, "contingencia_test", "clave-contingencia-test")
        for i, ruta in enumerate(("/administracion", "/vehiculos_form", "/operaciones#centros", "/operaciones#actas"), 11):
            r = p.goto(BASE + ruta); p.wait_for_load_state("networkidle"); p.wait_for_timeout(800)
            if ruta == "/administracion":
                p.evaluate("location.hash='usuarios'"); p.wait_for_timeout(500)
                p.evaluate("(id) => editUser(id)", ids["usuario"])
                p.wait_for_timeout(700)
                paso("administración: 209 y 210 tildadas", p.locator("[data-obra]:checked").count() == 2)
                foto("10b_usuario")
                print(p.evaluate("[document.querySelector('#f_tipo').value, document.querySelector('#obras-campo').hidden, document.querySelectorAll('[data-obra]').length]"))
            elif ruta == "/vehiculos_form":
                p.locator("input[type=search]:visible").first.fill("ZT-1"); p.wait_for_timeout(600); p.locator('tr[data-codigo="ZT-1"] [data-menu-fila]').click(); p.locator("#menu-fila button").first.click(); p.wait_for_timeout(700)
            elif ruta.endswith("#actas"):
                p.locator(f'[data-am-fila="{ids["acta"]}"] td').nth(1).click(); p.wait_for_timeout(1200)
            foto(f"{i}_adm")
            print("admin", ruta, r.status if r else "", p.title())
        paso("menú del administrador", p.locator('#sidebar a[href="/operaciones/obras#panel"]').is_visible())
        p.click('#sidebar a[href="/operaciones/obras#panel"]'); p.wait_for_selector("#so-raiz .kpis"); p.wait_for_timeout(500)
        p.evaluate("SMG.prefs.set('so.filtros', {desde: '2025-01-01', hasta: '2025-01-31', cc: ''})"); p.reload(); p.wait_for_selector("text=Obras con partes")
        foto("15_adm_vista_obra")
        paso("administrador ve otras obras", "219" in p.inner_text("#so-raiz table"))
        p.click('#sidebar a[href="/operaciones/obras#indicadores"]'); p.wait_for_selector("text=Cómo se calcula")
        p.click("text=Volver a Operaciones"); p.wait_for_selector("text=Panel de operaciones")
        paso("vuelve a Operaciones", p.url.endswith("/operaciones#panel"))
        nav.close()
    print("\nERRORES:" if errores else "\nSin errores", *errores, sep="\n  ")


if __name__ == "__main__":
    main()
