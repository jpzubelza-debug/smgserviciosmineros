"""Lista las novedades pendientes (abiertas o en OT) cuyo texto trae 3 o más fallas juntas. NO modifica nada:
abre la base en solo lectura. Para dividirlas: Mantenimiento › Novedades › detalle › «Separar».

    .venv-1\\Scripts\\python.exe listar_novedades_multiples.py [ruta\\dashboard.db]

Sin argumento usa DATA_DIR\\dashboard.db (o la carpeta del proyecto).
"""
import os
import sqlite3
import sys

import mantenimiento


def main():
    base = os.getenv("DATA_DIR", "").strip() or os.path.dirname(os.path.abspath(__file__))
    ruta = sys.argv[1] if len(sys.argv) > 1 else os.path.join(base, "dashboard.db")
    conn = sqlite3.connect(f"file:{os.path.abspath(ruta)}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        filas = mantenimiento.listar_posibles_multiples(conn)
    finally:
        conn.close()
    for f in filas:
        print(f"#{f['id']} · {f['ci']} · {f['estado']} · {str(f['creada_en'])[:10]} · {len(f['items'])} ítems")
        for i, item in enumerate(f["items"], 1):
            print(f"    {i}. {item}")
    print(f"\n{len(filas)} novedad(es) para revisar.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
