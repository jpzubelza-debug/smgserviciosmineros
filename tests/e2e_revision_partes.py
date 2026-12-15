"""Recorrido en Edge de la revisión de partes del supervisor de obra y de su validación en el escritorio.

    python -m tests.e2e_revision_partes carpeta_capturas
"""
import logging
import os
import shutil
import sys

from tests import test_supervisor_obra as t
from playwright.sync_api import sync_playwright

logging.disable(logging.INFO)
SALIDA = sys.argv[1]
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
    p.on("console", lambda m: errores.append(f"consola {p.url}: {m.text}") if m.type == "error" and "404" not in m.text else None)
    p.on("pageerror", lambda e: errores.append(f"js {p.url}: {e}"))
    return p


def main():
    ids, adm = t.preparar()
    with t.db() as conn:
        pid = t.parte(conn, "ZT-1", 20, 209, 8, control="", gasoil=100, hs_inicio="1000", hs_final="1008", viajes=6,
                      descripcion_trabajos="Transporte de material", nro_parte="4521", turno="Día")
        os.makedirs(t.main.DOC_PARTES_DIR, exist_ok=True)
        shutil.copy(os.path.join(os.path.dirname(t.BASE_DIR), "foto_parte.jpg") if os.path.exists(os.path.join(os.path.dirname(t.BASE_DIR), "foto_parte.jpg"))
                    else os.path.join(t.BASE_DIR, "Imagenes", "smg-icono-192.png"), os.path.join(t.main.DOC_PARTES_DIR, "prueba_revision.jpg"))
        conn.execute("INSERT INTO partes_fotos (parte_id, archivo, bytes, subida_en) VALUES (?, 'prueba_revision.jpg', 1, '2025-01-20T10:00:00')", (pid,))
        nombre = conn.execute("SELECT nombre FROM personal WHERE UPPER(COALESCE(activo, 'ACTIVO')) = 'ACTIVO' AND TRIM(nombre) <> '' ORDER BY nombre LIMIT 1").fetchone()[0]
    with sync_playwright() as pw:
        nav = pw.chromium.launch(channel="msedge")
        ctx = nav.new_context(viewport={"width": int(os.getenv("ANCHO", "1440")), "height": 900})
        p = entrar(ctx, t.CORREO, t.CLAVE)
        p.goto(BASE + "/operaciones#partes")
        p.wait_for_selector(".so-filtros")
        p.fill("#so-desde", "2025-01-20"); p.dispatch_event("#so-desde", "change"); p.wait_for_timeout(900)
        p.fill("#so-hasta", "2025-01-21"); p.dispatch_event("#so-hasta", "change")
        p.wait_for_selector(f'tr[data-parte="{pid}"]')
        p.screenshot(path=os.path.join(SALIDA, "1_lista.png"), full_page=True)
        p.click(f'tr[data-parte="{pid}"] td:nth-child(3)')
        p.wait_for_selector("#so-revision.open form")
        p.wait_for_timeout(400)
        paso("abre con foto", p.locator("#so-revision .so-rv-foto img").count() == 1)
        paso("botón sin cambios", p.inner_text('[data-rv="guardar"]').strip() == "Marcar como revisado")
        paso("hs efectivas calculadas", p.inner_text("#so-rv-hs") == "8")
        p.screenshot(path=os.path.join(SALIDA, "2_revisar.png"))
        p.fill('[name="gasoil"]', "120,5")
        p.fill('[name="hs_final"]', "1009")
        p.fill('[name="operador"]', nombre)
        p.dispatch_event('[name="operador"]', "input")
        paso("recalcula y cambia el botón", p.inner_text("#so-rv-hs") == "9" and p.inner_text('[data-rv="guardar"]').strip() == "Guardar corrección")
        p.screenshot(path=os.path.join(SALIDA, "3_corregido.png"))
        p.click('[data-rv="guardar"]')
        p.wait_for_selector("#so-revision:not(.open)", state="attached")
        p.wait_for_selector(f'tr[data-parte="{pid}"] .chip-accent')
        p.screenshot(path=os.path.join(SALIDA, "4_revisado.png"), full_page=True)
        with t.db() as conn:
            f = conn.execute("SELECT gasoil, total_hs, maquinista FROM horas_maquinas WHERE id = ?", (pid,)).fetchone()
        paso("guardado en el parte", (f[0], f[1], f[2]) == (120.5, 9, nombre))
        # Error del servidor a la vista, sin cerrar
        p.click(f'tr[data-parte="{pid}"] td:nth-child(3)')
        p.wait_for_selector("#so-revision.open form")
        paso("historial visible", "Gasoil (L): 100 → 120,5" in p.inner_text("#so-revision"))
        p.fill('[name="ci"]', "NO-EXISTE")
        p.click('[data-rv="guardar"]')
        p.wait_for_selector("#so-rv-error:not([hidden])")
        paso("muestra el error", "CI" in p.inner_text("#so-rv-error"))
        p.screenshot(path=os.path.join(SALIDA, "5_error.png"))
        p.keyboard.press("Escape")
        p.wait_for_selector("#so-revision:not(.open)", state="attached")

        # Escritorio: marca en la lista y deshacer desde el detalle
        a = entrar(ctx.browser.new_context(viewport={"width": 1440, "height": 900}), "contingencia_test", "clave-contingencia-test")
        a.goto(BASE + "/operaciones")
        a.wait_for_timeout(2500)
        res = a.evaluate(f"""async () => {{
            const r = await fetch('/operaciones/horas-maquinas?ci=ZT-1&fecha_desde=2025-01-20&fecha_hasta=2025-01-20'); return (await r.json()).data[0].revision; }}""")
        paso("listado del escritorio trae la revisión", bool(res) and res.startswith(t.CORREO))
        a.evaluate(f"verDetalleParte({pid})")
        a.wait_for_selector("#modal-detalle-content [data-deshacer]")
        a.screenshot(path=os.path.join(SALIDA, "6_detalle_escritorio.png"))
        a.click("#modal-detalle-content [data-deshacer]")
        a.click("text=Deshacer >> nth=-1")
        a.wait_for_timeout(1500)
        with t.db() as conn:
            f = conn.execute("SELECT gasoil, total_hs FROM horas_maquinas WHERE id = ?", (pid,)).fetchone()
        paso("deshecho desde el escritorio", (f[0], f[1]) == (100, 8))
        a.screenshot(path=os.path.join(SALIDA, "7_deshecho.png"))
        nav.close()
    print("\n".join(errores) or "sin errores")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
