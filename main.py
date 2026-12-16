
from fastapi import FastAPI, UploadFile, File, Form, Query, Request, HTTPException, Body
from fastapi.responses import HTMLResponse, FileResponse, Response, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAI
from dotenv import load_dotenv
from cryptography.fernet import Fernet, InvalidToken
import hashlib
import io
import json
import logging
import math
import os
import re
import secrets
import shutil
import sqlite3
import smtplib
import tempfile
import time
import unicodedata
from email.policy import SMTPUTF8
from email.message import EmailMessage
from email.utils import getaddresses

from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

import supervisor_obra
import compras_moneda

BASE_DIR = os.path.dirname(__file__)
load_dotenv(os.path.join(BASE_DIR, ".env"))
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("smg")
api_key = os.getenv("OPENAI_API_KEY", "").strip()
client = OpenAI(api_key=api_key) if api_key else None

# Datos persistentes (SQLite y documentos subidos). En Render, DATA_DIR debe
# apuntar al mountPath del disco persistente para que sobrevivan a los deploys.
# En local (sin DATA_DIR configurada) se usa la misma carpeta del proyecto.
DATA_DIR = os.getenv("DATA_DIR", "").strip() or BASE_DIR
os.makedirs(DATA_DIR, exist_ok=True)

DASHBOARD_PATH = os.path.join(BASE_DIR, "dashboard.html")
MENU_PRINCIPAL_PATH = os.path.join(BASE_DIR, "menu_principal.html")
LOGIN_PATH = os.path.join(BASE_DIR, "login.html")
ADMINISTRACION_PATH = os.path.join(BASE_DIR, "administracion.html")
IMPORTAR_HORAS_MAQUINAS_PATH = os.path.join(BASE_DIR, "importar_horas_maquinas.html")
FORM_VIAJE_PATH = os.path.join(BASE_DIR, "form_viaje.html")
FORM_RECURSOS_PATH = os.path.join(BASE_DIR, "form_recursos.html")
PERSONAL_FORM_PATH = os.path.join(BASE_DIR, "personal.html")
COMPRAS_PATH = os.path.join(BASE_DIR, "compras.html")
SUPERVISOR_OBRA_PATH = os.path.join(BASE_DIR, "supervisor_obra.html")  # /operaciones para el tipo SUPERVISOR_OBRA
OPERACIONES_PATH = os.path.join(BASE_DIR, "operaciones.html")
PRINT_VIAJE_PATH = os.path.join(BASE_DIR, "print_viaje.html")
PRINT_ORDEN_SALIDA_PATH = os.path.join(BASE_DIR, "print_orden_salida.html")
ORDENES_VIEW_PATH = os.path.join(BASE_DIR, "ordenes_view.html")
GESTION_OPERATIVA_PATH = os.path.join(BASE_DIR, "gestion_operativa.html")
HS_RESOLUCIONES_PATH = os.path.join(BASE_DIR, "hs_resoluciones.html")  # Gestión operativa › Resoluciones de horas compensables
ALMACEN_V2_PATH = os.path.join(BASE_DIR, "almacen_v2.html")
FLEETCARE_PATH = os.path.join(BASE_DIR, "fleetcare.html")
MANTENIMIENTO_PATH = os.path.join(BASE_DIR, "mantenimiento.html")  # reemplaza a FleetCare
BASE_DATOS_PATH = os.path.join(BASE_DIR, "base_datos.html")
DOC_LOG_VIAJES_DIR = os.path.join(DATA_DIR, "Doc_Log_Viajes")
DOC_ALMACEN_DIR = os.path.join(DATA_DIR, "Doc_Almacen")
DOC_ALMACEN_ADJ_DIR = os.path.join(DOC_ALMACEN_DIR, "adjuntos")
SQLITE_DB_PATH = os.path.join(DATA_DIR, "dashboard.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")
MEMBRETE_LOGO_PATH = os.path.join(BASE_DIR, "Imagenes", "09-smg.png")

CENTROS_COSTOS_OFICIALES = [
    (1, "ADMINISTRACION"), (2, "CONSTRUCCION"), (3, "EXPLORACION"),
    (4, "FINCA YALA"), (5, "LABORATORIO"), (6, "ALTO LA TORRE"),
    (7, "SNOPEK"), (8, "SMG METALURGICA"), (9, "LOZANO"),
    (10, "OBRA CIVIL"), (11, "IMPORTACIONES"), (13, "OPERACIÓN COMERCIAL"),
    (21, "CANALES DE GUARDA"), (27, "TALLER ALTO LA TORRE"),
    (28, "PILETAS MILENNIAL PASTOS GRANDES"), (29, "TERRAPLEN POZUELOS"),
    (30, "UTE RUCA-VIAP"), (31, "UTE BSD - SMG PILETAS"),
    (66, "INV. PLANTA HIPOCLORITO SODIO"), (101, "INVERSION MODULOS"),
    (102, "MONTAJE COCINA-COMEDOR EXAR"), (103, "TERMOFUSION POZO ANALIA SDJ"),
    (104, "OBRA EXAR MOD. SANITARIO OFICINA"), (105, "OBRA EXAR TRASLADO PABELLON B"),
    (106, "OBRA EXAR - MANT. CAMINO Y REPOS. COMB."),
    (131, "COMERCIALIZACION ODORANTE"), (200, "ALQUILER EQUIPOS MOVIMIENTO DE SUELO"),
    (201, "ALQUILER EQUIPOS EVASA CATAMARCA"), (202, "ALQUILER ESQUIPOS EVASA JUNIN"),
    (203, "MONTAJE EXAR"), (204, "MONTAJE RUCA PANEL"),
    (205, "ALQUILER ESQUIPOS EVASA CORDOBA"), (206, "ALQUILER EQUIPOS EVASA BAHIA BLANCA"),
    (207, "ALQUILER EQUIPOS EVASA RIO NEGRO"), (208, "MONTAJE LINDERO"),
    (209, "MANTENIMIENTO DE CAMINO SSR"), (210, "MANT. DE CAMINO SSR. TRAMO 2"),
    (211, "ALQ. CAMIONES - OBRA GUAYATAYOC"), (212, "OBRA LÍTICA"),
    (213, "GERENCIA DE OBRAS"), (214, "OBRA SALES DE JUJUY"),
    (215, "OBRA ESPIRITU DE LOS ANDES"), (216, "MINA PIRQUITAS - CANCHA DE FUTBOL"),
    (217, "OBRA LÍTICA - POCITOS"), (218, "OBRA LÍTICA - POZUELO. ALQ DE EQUIPOS"),
    (219, "OBRA SALES DE JUJUY - COSECHA"),
    (220, "OBRA SALES DE JUJUY - GAVIONES Y COLCHONETAS"),
    (221, "OBRA LÍTICA - POZAZ 300/500 EFLUENTES"), (222, "OBRA LÍTICA - BERMAS"),
    (223, "MINA PIRQUITAS - REP Y PROT GASODUCTO"),
    (224, "OBRA LÍTICA - ALQUILER POR HS MAQUINA"), (228, "OBRA RINCON - RIO TINTO"),
    (400, "PROYECTO ARGENTINA LITIO Y ENERGIA"), (401, "PROYECTO POZUELOS"),
    (402, "PROYECTO ADY PIPING"), (500, "LITHIUM CHILE - CAMPAÑA SALAR ARIZARO"),
    (800, "ASANOA (ALEX STEWART NOA)"), (803, "GABRIEL BERNAL"), (900, "NORLAB"),
    (901, "MANTENIMIENTO EDILICIO SMG"), (902, "GERENCIA GENERAL NG"),
    (903, "DIRECTORIO DG"), (904, "CATEX"), (905, "TECTRAMIN ARGENTINA SRL"),
    (906, "VIAP SRL"), (907, "ABASTECIMIENTO EN OBRAS"), (908, "ARIZARO"),
    (909, "GERENCIA  CG"), (910, "LITIAR"),
]

EMPRESA_MEMBRETE = {
    "razon_social": "S.M.G. S.R.L.",
    "telefono": "0388-4052871",
    "codigo_postal": "4612",
    "direccion": "Santa Catalina N°551 B° (4612) Palpala Jujuy",
    "cuit": "30-71102383-2",
}

os.makedirs(DOC_LOG_VIAJES_DIR, exist_ok=True)
os.makedirs(DOC_ALMACEN_DIR, exist_ok=True)
os.makedirs(DOC_ALMACEN_ADJ_DIR, exist_ok=True)

app = FastAPI()
app.mount("/Imagenes", StaticFiles(directory=os.path.join(BASE_DIR, "Imagenes")), name="Imagenes")
# Versión de los assets propios (/ui/..., /operaciones/*.js): el commit que despliega Render. Las páginas los piden con
# ?v=<versión> (ver _versionar_assets), así cada deploy cambia la URL y el navegador no usa una copia vieja de app.css.
# Sin RENDER_GIT_COMMIT (local) queda "dev": sin caché larga, el navegador revalida en cada carga.
ASSETS_V = (os.getenv("RENDER_GIT_COMMIT") or "dev")[:8]
_ASSET_PROPIO = re.compile(r"""(\b(?:src|href)=["'])(/(?:ui/[^"'?#]+|operaciones/[A-Za-z0-9_-]+\.js))(?=["'])""")


def _versionar_assets(html: str) -> str:
    """Agrega ?v=ASSETS_V a los <link>/<script> propios (no toca CDN externos ni URLs que ya tienen query)."""
    return _ASSET_PROPIO.sub(lambda m: f"{m.group(1)}{m.group(2)}?v={ASSETS_V}", html)


class _EstaticosVersionados(StaticFiles):
    """/ui: con ?v= y una versión real (Render) se cachea un año (la URL cambia en cada deploy); si no, no-cache."""

    async def get_response(self, path, scope):
        respuesta = await super().get_response(path, scope)
        versionado = ASSETS_V != "dev" and b"v=" in (scope.get("query_string") or b"")
        respuesta.headers["Cache-Control"] = "public, max-age=31536000, immutable" if versionado else "no-cache"
        return respuesta


app.mount("/ui", _EstaticosVersionados(directory=os.path.join(BASE_DIR, "ui")), name="ui")  # design system y shell compartidos
app.mount("/Doc_Log_Viajes", StaticFiles(directory=DOC_LOG_VIAJES_DIR), name="Doc_Log_Viajes")
app.mount("/Doc_Almacen", StaticFiles(directory=DOC_ALMACEN_DIR), name="Doc_Almacen")
app.mount("/Doc_Almacen_Adjuntos", StaticFiles(directory=DOC_ALMACEN_ADJ_DIR), name="Doc_Almacen_Adjuntos")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

AUTH_USER = os.getenv("APP_LOGIN_USER", "admin")
AUTH_PASS = os.getenv("APP_LOGIN_PASSWORD", "Juanpa93")
# La cookie solo transporta un token aleatorio; la sesión (usuario, vencimiento,
# revocación) vive en la tabla `sesiones` y en la base se guarda solo el hash
# SHA-256 del token. La cookie anterior guardaba el usuario en texto plano y
# permitía suplantarlo: se ignora y se elimina del navegador.
AUTH_COOKIE_NAME = "dash_session"
LEGACY_AUTH_COOKIE_NAME = "dash_auth_user"
SESSION_MAX_SECONDS = 12 * 60 * 60
SESSION_TOUCH_SECONDS = 60

# Cifrado reversible de contraseñas para que un ADMINISTRADOR pueda consultar
# la contraseña original de un usuario desde el módulo Administración. Esto es
# ADEMÁS del hash SHA-256 (que sigue siendo lo único usado para validar el
# login); si PASSWORD_ENCRYPTION_KEY no está configurada, la función de "ver
# contraseña" queda deshabilitada pero el login sigue funcionando normalmente.
PASSWORD_ENCRYPTION_KEY = os.getenv("PASSWORD_ENCRYPTION_KEY", "").strip()
try:
    _password_cipher = Fernet(PASSWORD_ENCRYPTION_KEY.encode("utf-8")) if PASSWORD_ENCRYPTION_KEY else None
except ValueError:
    _password_cipher = None


def _cifrar_password(password: str) -> str:
    if _password_cipher is None:
        return ""
    return _password_cipher.encrypt(password.encode("utf-8")).decode("utf-8")


def _descifrar_password(password_cifrada: str):
    if _password_cipher is None or not password_cifrada:
        return None
    try:
        return _password_cipher.decrypt(password_cifrada.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return None


SESSION_IDLE_SECONDS = 60 * 60
ALL_MODULES = [
    "logistica", "almacen", "operaciones", "compras", "rrhh",
    "mantenimiento", "dashboard_ejecutivo", "administracion", "base_datos",
    "facturacion",
]
CONTINGENCY_PANELS = {
    "logistica": ["dashboard", "solicitud_viaje", "asignar_recursos", "vehiculos", "personal", "ordenes_salida", "gestion_operativa"],
    "almacen": ["dashboard", "catalogos", "productos", "ingresos_salidas", "documentos", "movimientos", "inventario"],
    "compras": ["dashboard", "solicitud_compra", "solicitudes_emitidas", "emision_orden_compra", "ordenes_compra_emitidas", "proveedores"],
    "operaciones": ["dashboard", "tarja_general", "carga_partes_diarios", "centros_costos", "seguimiento_cliente", "actas_medicion", "combustible"],
    "rrhh": ["dashboard"],
    "mantenimiento": ["novedades", "ordenes", "checklist", "equipos", "preventivo", "indicadores", "configuracion"],
    "dashboard_ejecutivo": ["dashboard"],
    "administracion": ["usuarios", "accesos", "plantillas_emails"],
    "base_datos": ["tablas"],
}

EMAIL_TEMPLATE_DEFINITIONS = {
    "solicitud_viaje": {
        "nombre": "Notificacion de nueva solicitud de viaje",
        "descripcion": "Aviso enviado a responsables de Logistica cuando se emite una solicitud de viaje.",
        "modulo": "logistica",
        "asunto": "Nueva solicitud de viaje #{{ viaje_id }}",
        "cuerpo": (
            "Se genero una nueva solicitud de viaje.\n\n"
            "Solicitud: #{{ viaje_id }}\n"
            "Solicitante: {{ solicitante }}\n"
            "Area: {{ area }}\n"
            "Origen: {{ origen }}\n"
            "Destino: {{ destino }}\n"
            "Salida: {{ fecha_salida }}\n"
            "Regreso: {{ fecha_regreso }}\n"
            "Motivo: {{ motivo }}"
        ),
        "formato": "texto",
        "variables": ["viaje_id", "solicitante", "area", "origen", "destino", "fecha_salida", "fecha_regreso", "motivo"],
    },
    "compra": {
        "nombre": "Notificacion de nueva solicitud de compra",
        "descripcion": "Aviso enviado a responsables de Compras con el PDF de la solicitud adjunto.",
        "modulo": "compras",
        "asunto": "Nueva solicitud de compra {{ numero_solicitud }}",
        "cuerpo": (
            "Se genero una nueva solicitud de compra.\n\n"
            "Solicitud: {{ numero_solicitud }}\n"
            "Solicitante: {{ solicitante }}\n"
            "Prioridad: {{ prioridad }}\n"
            "Destino: {{ destino }}\n"
            "Observaciones: {{ observaciones }}\n\n"
            "Se adjunta el PDF de la solicitud."
        ),
        "formato": "texto",
        "variables": ["numero_solicitud", "solicitante", "prioridad", "destino", "observaciones"],
    },
    "remito": {
        "nombre": "Notificacion de remito generado",
        "descripcion": "Aviso enviado a responsables de Almacen con el PDF del remito adjunto.",
        "modulo": "almacen",
        "asunto": "{{ tipo }} {{ numero }} generado",
        "cuerpo": (
            "Se genero un {{ tipo }}.\n\n"
            "Numero: {{ numero }}\n"
            "Fecha: {{ fecha }}\n"
            "Detalle: {{ detalle_principal }}\n"
            "Total de items: {{ total_items }}\n\n"
            "Se adjunta el PDF del remito."
        ),
        "formato": "texto",
        "variables": ["tipo", "numero", "fecha", "detalle_principal", "total_items"],
    },
    "mt_novedad": {
        "nombre": "Mantenimiento: nueva novedad",
        "descripcion": "Aviso a los aprobadores de novedades (y responsables de Mantenimiento) cuando se reporta una novedad.",
        "modulo": "mantenimiento",
        "asunto": "Novedad #{{ novedad_id }} ({{ prioridad }}): {{ objetivo }}",
        "cuerpo": (
            "Se reportó una novedad nueva.\n\n"
            "Novedad: #{{ novedad_id }}\n"
            "Equipo / obra: {{ objetivo }}\n"
            "Descripción: {{ descripcion }}\n"
            "Prioridad: {{ prioridad }}\n"
            "Reportó: {{ reportada_por }} ({{ origen }})\n"
            "Fecha: {{ fecha }}\n\n"
            "Resolvela en Mantenimiento › Novedades: pasarla a OT o cerrarla sin OT."
        ),
        "formato": "texto",
        "variables": ["novedad_id", "objetivo", "descripcion", "prioridad", "reportada_por", "origen", "fecha"],
    },
    "mt_reporte_novedades": {
        "nombre": "Mantenimiento: reporte con varias novedades",
        "descripcion": "Un solo aviso a los aprobadores cuando se cargan varias novedades juntas (reporte del supervisor).",
        "modulo": "mantenimiento",
        "asunto": "Reporte de novedades #{{ reporte_id }}: {{ cantidad }} ítems en {{ equipos }} equipo(s)",
        "cuerpo": (
            "Se cargó un reporte con varias novedades.\n\n"
            "Reporte: #{{ reporte_id }}\n"
            "Reportó: {{ reportada_por }} ({{ origen }})\n"
            "Fecha: {{ fecha }}\n"
            "Ítems: {{ cantidad }} (urgentes: {{ urgentes }})\n\n"
            "{{ detalle }}\n\n"
            "Resolvelas en Mantenimiento › Novedades: cada ítem pasa a OT o se cierra sin OT."
        ),
        "formato": "texto",
        "variables": ["reporte_id", "cantidad", "equipos", "urgentes", "detalle", "reportada_por", "origen", "fecha"],
    },
    "mt_preventivo": {
        "nombre": "Mantenimiento: preventivo próximo o vencido",
        "descripcion": "Aviso a quienes gestionan el preventivo cuando un equipo pasa a Próximo o Vencido (una vez por estado).",
        "modulo": "mantenimiento",
        "asunto": "Preventivo: {{ cantidad }} equipo(s) para atender ({{ vencidos }} vencido(s), {{ proximos }} próximo(s))",
        "cuerpo": (
            "Hay equipos que pasaron a Próximo o Vencido en el mantenimiento preventivo.\n\n"
            "{{ detalle }}\n\n"
            "Creá la OT preventiva desde Mantenimiento › Preventivo."
        ),
        "formato": "texto",
        "variables": ["cantidad", "vencidos", "proximos", "detalle"],
    },
    "mt_ot_revision": {
        "nombre": "Mantenimiento: OT lista para revisión",
        "descripcion": "Aviso al administrador de Mantenimiento cuando el mecánico carga la corrección final de una OT.",
        "modulo": "mantenimiento",
        "asunto": "{{ numero }} lista para revisión: {{ objetivo }}",
        "cuerpo": (
            "El mecánico cargó la corrección final de una orden de trabajo.\n\n"
            "OT: {{ numero }}\n"
            "Equipo / obra: {{ objetivo }}\n"
            "Trabajo: {{ titulo }}\n"
            "Mecánico: {{ mecanico }}\n"
            "Corrección final: {{ correccion }}\n"
            "Horas registradas: {{ horas }}\n\n"
            "Finalizala o devolvela con observación en Mantenimiento › Órdenes de trabajo."
        ),
        "formato": "texto",
        "variables": ["numero", "objetivo", "titulo", "mecanico", "correccion", "horas"],
    },
}

EMAIL_VARIABLE_RE = re.compile(r"{{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*}}")


_SESION_SIN_RESOLVER = object()


def _sesion_ahora():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _sesion_texto(momento):
    return momento.strftime("%Y-%m-%d %H:%M:%S")


def _sesion_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _sesion_es_https(request: Request) -> bool:
    reenviado = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or reenviado == "https"


def _sesion_set_cookie(response, request: Request, token: str):
    response.set_cookie(
        AUTH_COOKIE_NAME,
        token,
        max_age=SESSION_IDLE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_sesion_es_https(request),
        path="/",
    )
    response.delete_cookie(LEGACY_AUTH_COOKIE_NAME, path="/")


def _sesion_crear(conn, request: Request, origen: str, usuario: str, usuario_id=None) -> str:
    """Registra una sesión nueva y devuelve el token (solo se guarda su hash)."""
    token = secrets.token_urlsafe(32)
    ahora = _sesion_ahora()
    conn.execute(
        "DELETE FROM sesiones WHERE expira_en < ? OR expira_absoluta_en < ? OR revocada_en < ?",
        (_sesion_texto(ahora - timedelta(days=7)),) * 3,
    )
    conn.execute(
        """
        INSERT INTO sesiones (token_hash, origen, usuario_id, usuario, creada_en, ultima_actividad,
                              expira_en, expira_absoluta_en, ip, user_agent)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            _sesion_token_hash(token), origen, usuario_id, usuario,
            _sesion_texto(ahora), _sesion_texto(ahora),
            _sesion_texto(ahora + timedelta(seconds=SESSION_IDLE_SECONDS)),
            _sesion_texto(ahora + timedelta(seconds=SESSION_MAX_SECONDS)),
            request.client.host if request.client else "",
            request.headers.get("user-agent", "")[:300],
        ),
    )
    return token


def _sesion_revocar_token(conn, token: str, motivo: str):
    conn.execute(
        "UPDATE sesiones SET revocada_en = ?, motivo_revocacion = ? WHERE token_hash = ? AND revocada_en IS NULL",
        (_sesion_texto(_sesion_ahora()), motivo, _sesion_token_hash(token)),
    )


def _sesion_revocar_usuario(conn, usuario_id: int, motivo: str):
    conn.execute(
        "UPDATE sesiones SET revocada_en = ?, motivo_revocacion = ? WHERE usuario_id = ? AND revocada_en IS NULL",
        (_sesion_texto(_sesion_ahora()), motivo, usuario_id),
    )


def _sesion_vigente(conn, token: str):
    if not token:
        return None
    ahora = _sesion_texto(_sesion_ahora())
    return conn.execute(
        """
        SELECT * FROM sesiones
        WHERE token_hash = ? AND revocada_en IS NULL AND expira_en > ? AND expira_absoluta_en > ?
        """,
        (_sesion_token_hash(token), ahora, ahora),
    ).fetchone()


def _sesion_renovar(token: str) -> bool:
    """Extiende el vencimiento por inactividad (sin superar el máximo absoluto)."""
    try:
        with get_sqlite_connection() as conn:
            sesion = _sesion_vigente(conn, token)
            if sesion is None:
                return False
            ahora = _sesion_ahora()
            ultima = datetime.strptime(sesion["ultima_actividad"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            if (ahora - ultima).total_seconds() >= SESSION_TOUCH_SECONDS:
                expira = min(_sesion_texto(ahora + timedelta(seconds=SESSION_IDLE_SECONDS)), sesion["expira_absoluta_en"])
                conn.execute(
                    "UPDATE sesiones SET ultima_actividad = ?, expira_en = ? WHERE id = ?",
                    (_sesion_texto(ahora), expira, sesion["id"]),
                )
                conn.commit()
            return True
    except sqlite3.Error:
        return False


def _usuario_autenticado(request: Request):
    """Devuelve el perfil de la sesión vigente o None si no es válida."""
    # Se resuelve una sola vez por request (los endpoints lo consultan varias veces).
    estado = getattr(request, "state", None)
    perfil = getattr(estado, "perfil_sesion", _SESION_SIN_RESOLVER) if estado is not None else _SESION_SIN_RESOLVER
    if perfil is _SESION_SIN_RESOLVER:
        perfil = _perfil_desde_sesion(request)
        if estado is not None:
            estado.perfil_sesion = perfil
    return perfil


def _perfil_desde_sesion(request: Request):
    token = str(request.cookies.get(AUTH_COOKIE_NAME, "")).strip()
    if not token:
        return None
    try:
        with get_sqlite_connection() as conn:
            sesion = _sesion_vigente(conn, token)
            if sesion is None:
                return None

            # Cuenta de contingencia configurada por variables de entorno.
            if sesion["origen"] == "contingencia":
                if sesion["usuario"] != AUTH_USER:
                    return None
                return {
                    "usuario": AUTH_USER,
                    "nombre_apellido": "Administrador",
                    "tipo_usuario": "ADMINISTRADOR",
                    "modulos": ALL_MODULES,
                    "paneles": CONTINGENCY_PANELS,
                    "acciones": {},
                    "es_desarrollador": True,
                    "origen": "contingencia",
                }

            fila = conn.execute(
                """
                SELECT id, correo, nombre_apellido, tipo_usuario, modulos_json, paneles_json, acciones_json
                FROM usuarios
                WHERE id = ?
                  AND upper(COALESCE(estado, 'ACTIVO')) = 'ACTIVO'
                  AND COALESCE(bloqueado, 0) = 0
                """,
                (sesion["usuario_id"],),
            ).fetchone()
            es_obra = fila is not None and _es_supervisor_obra(dict(fila))
            centros = supervisor_obra.centros_de(conn, fila["id"]) if es_obra else []
    except sqlite3.Error:
        return None

    if not fila:
        return None
    if es_obra:
        # En Operaciones el rol fija el acceso; los demás módulos tildados se suman (ver supervisor_obra.MODULOS_EXTRA).
        return {
            "usuario": fila["correo"], "usuario_id": fila["id"], "nombre_apellido": fila["nombre_apellido"],
            "tipo_usuario": supervisor_obra.TIPO, "centros_costos": centros, "origen": "usuarios",
            **supervisor_obra.permisos(parse_json_list(fila["modulos_json"]), parse_json_dict(fila["paneles_json"], default={}),
                                       parse_json_dict(fila["acciones_json"], default={})),
        }
    return {
        "usuario": fila["correo"],
        "usuario_id": fila["id"],
        "nombre_apellido": fila["nombre_apellido"],
        "tipo_usuario": fila["tipo_usuario"],
        "modulos": parse_json_list(fila["modulos_json"]),
        "paneles": parse_json_dict(fila["paneles_json"], default={}),
        "acciones": parse_json_dict(fila["acciones_json"], default={}),
        "origen": "usuarios",
    }


def _requiere_login(request: Request):
    if _usuario_autenticado(request) is not None:
        return None
    return RedirectResponse("/login", status_code=302)


def _requiere_administrador(request: Request):
    perfil = _usuario_autenticado(request)
    if perfil is None or str(perfil.get("tipo_usuario", "")).upper() != "ADMINISTRADOR":
        raise HTTPException(status_code=403, detail="Se requiere perfil ADMINISTRADOR")
    return perfil


def _requiere_modulo_administracion(request: Request):
    """Administración solo con el módulo "administracion" habilitado (sin bypass por tipo ni desarrollador)."""
    perfil = _usuario_autenticado(request)
    if perfil is None:
        raise HTTPException(status_code=401, detail="Sesión no válida")
    if "administracion" not in (perfil.get("modulos", []) or []):
        raise HTTPException(status_code=403, detail="No tiene habilitado el módulo Administración")
    return perfil


def _leer_html(path: str):
    with open(path, "r", encoding="utf-8") as f:
        html = _versionar_assets(f.read())
    if path == LOGIN_PATH:
        return html
    session_guard = f"""
<script>
(() => {{
  const idleMs = {SESSION_IDLE_SECONDS * 1000};
  const refreshMs = 60 * 1000;
  let timeoutId;
  let lastServerTouch = 0;
  let closed = false;
  const cerrarSesion = () => {{
    if (closed) return;
    closed = true;
    window.location.replace('/logout');
  }};
  const registrarActividad = () => {{
    if (closed) return;
    clearTimeout(timeoutId);
    timeoutId = window.setTimeout(cerrarSesion, idleMs);
    if (Date.now() - lastServerTouch >= refreshMs) {{
      lastServerTouch = Date.now();
      fetch('/session/actividad', {{ credentials: 'same-origin' }})
        .then((response) => {{ if (!response.ok) cerrarSesion(); }})
        .catch(() => {{}});
    }}
  }};
  ['pointerdown', 'mousemove', 'keydown', 'scroll', 'touchstart'].forEach((eventName) =>
    window.addEventListener(eventName, registrarActividad, {{ passive: true }}));
  registrarActividad();
}})();
</script>
"""
    return html.replace("</body>", f"{session_guard}</body>")


@app.middleware("http")
async def html_sin_cache(request: Request, call_next):
    response = await call_next(request)
    if response.headers.get("content-type", "").startswith("text/html") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-cache"
    return response


# Toda ruta exige sesión, salvo estas: el ingreso con sus imágenes y estilos, la verificación pública de certificados (QR) y
# /operador, que tiene su propia sesión con PIN y la valida en cada endpoint. Los documentos subidos (/Doc_*) NO son públicos.
_RUTAS_PUBLICAS = re.compile(
    r"^(/login|/logout|/me|/favicon\.ico|/imagenes/editadas/listado|/Imagenes/.*|/ui/.*|/verificar(/.*)?|/operador(/.*)?)$"
)


def _es_supervisor_obra(perfil) -> bool:
    return str((perfil or {}).get("tipo_usuario") or "").strip().upper() == supervisor_obra.TIPO


@app.middleware("http")
async def exigir_sesion(request: Request, call_next):
    ruta = request.url.path
    # HEAD / es el chequeo de disponibilidad del hosting: redirige al ingreso, no muestra datos.
    if request.method == "OPTIONS" or ruta == "/" or _RUTAS_PUBLICAS.match(ruta):
        return await call_next(request)
    # Una página abierta en el navegador se redirige; una llamada de datos recibe el código de error.
    es_pagina = request.method == "GET" and "text/html" in request.headers.get("accept", "")
    perfil = await run_in_threadpool(_usuario_autenticado, request)
    if perfil is None:
        return RedirectResponse("/login", status_code=302) if es_pagina else JSONResponse({"detail": "Sesión no válida"}, status_code=401)
    if _es_supervisor_obra(perfil) and not supervisor_obra.permitida(perfil, request.method, ruta):
        if es_pagina and not ruta.startswith("/api/"):
            return RedirectResponse("/operaciones", status_code=302)
        return JSONResponse({"detail": "Su perfil no tiene acceso a esta información"}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def renovar_sesion_por_actividad(request: Request, call_next):
    response = await call_next(request)
    # No pisar la cookie si el endpoint ya la definió (login) o la eliminó (logout).
    cookie_definida = any(
        valor.startswith(f"{AUTH_COOKIE_NAME}=") for valor in response.headers.getlist("set-cookie")
    )
    token = str(request.cookies.get(AUTH_COOKIE_NAME, "")).strip()
    if token and not cookie_definida and request.url.path != "/logout" and _sesion_renovar(token):
        _sesion_set_cookie(response, request, token)
    elif request.cookies.get(LEGACY_AUTH_COOKIE_NAME):
        response.delete_cookie(LEGACY_AUTH_COOKIE_NAME, path="/")
    return response

def normalizar_texto(texto):
    if texto is None:
        return ""
    tabla = str.maketrans("áéíóúÁÉÍÓÚñÑ", "aeiouAEIOUnN")
    return str(texto).strip().translate(tabla).lower()


def obtener_campo_habilitacion(destino):
    destino_norm = normalizar_texto(destino)
    mapa = {
        "pirquitas": "habilitacion_pirquitas",
        "exar": "habilitacion_exar",
        "sdj": "habilitacion_sdj",
        "rincon": "habilitacion_rincon",
        "arli": "habilitacion_arli",
    }
    for clave, campo in mapa.items():
        if clave in destino_norm:
            return campo
    return None


def esta_habilitado(persona, campo_habilitacion):
    if campo_habilitacion is None:
        return True
    valor = str(persona.get(campo_habilitacion, "")).strip().upper()
    return valor in {"SI", "S", "OK", "X", "1", "TRUE", "HABILITADO"}


def parse_json_dict(texto, default=None):
    if default is None:
        default = {}
    if not texto:
        return default
    try:
        data = json.loads(texto)
        return data if isinstance(data, dict) else default
    except Exception:
        return default


def parse_json_list(texto):
    if not texto:
        return []
    try:
        data = json.loads(texto)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def get_sqlite_connection():
    conn = sqlite3.connect(SQLITE_DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 20000")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _payload_value(payload, key, default=""):
    if payload is None:
        return default
    if isinstance(payload, dict):
        return payload.get(key, default)
    return getattr(payload, key, default)


def admin_crear_usuario(payload):
    conn = get_sqlite_connection()
    try:
        nombre_apellido = str(_payload_value(payload, "nombre_apellido", "")).strip()
        dni = str(_payload_value(payload, "dni", "")).strip()
        legajo = str(_payload_value(payload, "legajo", "")).strip()
        correo = str(_payload_value(payload, "correo", "")).strip()
        password = str(_payload_value(payload, "password", "")).strip()
        estado = str(_payload_value(payload, "estado", "ACTIVO")).strip().upper() or "ACTIVO"
        tipo_usuario = str(_payload_value(payload, "tipo_usuario", "CONSULTOR")).strip().upper() or "CONSULTOR"
        modulos = _payload_value(payload, "modulos", [])
        paneles = _payload_value(payload, "paneles", {})
        acciones = _payload_value(payload, "acciones", {})
        roles = _payload_value(payload, "roles", [])

        if not nombre_apellido or not correo:
            return {"ok": False, "error": "nombre_apellido y correo son obligatorios"}

        modulos_json = json.dumps(modulos if isinstance(modulos, list) else [], ensure_ascii=False)
        paneles_json = json.dumps(paneles if isinstance(paneles, dict) else {}, ensure_ascii=False)
        acciones_json = json.dumps(acciones if isinstance(acciones, dict) else {}, ensure_ascii=False)
        password_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
        password_cifrada = _cifrar_password(password)

        cur = conn.execute(
            """
            INSERT INTO usuarios (
                nombre_apellido,
                dni,
                legajo,
                correo,
                password_hash,
                password_cifrada,
                estado,
                tipo_usuario,
                modulos_json,
                paneles_json,
                acciones_json,
                bloqueado,
                intentos_fallidos,
                password_temporal,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 1, datetime('now'), datetime('now'))
            """,
            (
                nombre_apellido,
                dni,
                legajo,
                correo,
                password_hash,
                password_cifrada,
                estado,
                tipo_usuario,
                modulos_json,
                paneles_json,
                acciones_json,
            ),
        )
        usuario_id = cur.lastrowid
        for rol_id in roles if isinstance(roles, list) else []:
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO usuario_roles_funcionales (usuario_id, rol_id) VALUES (?, ?)",
                    (usuario_id, int(rol_id)),
                )
            except (TypeError, ValueError):
                continue
        centros = _payload_value(payload, "centros_costos", None)
        if centros:
            supervisor_obra.asignar_centros(conn, usuario_id, centros)
        conn.commit()
        return {"ok": True, "id": usuario_id}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def migrar_tabla_viajes(conn):
    columnas_esperadas = [
        "id",
        "solicitante",
        "area",
        "origen",
        "destino",
        "motivo",
        "fecha_salida",
        "fecha_regreso",
        "chofer",
        "vehiculo",
        "acompanantes",
        "alojamiento",
        "estado",
        "fecha_creacion",
        "orden_salida_generada",
        "nro_orden_salida",
        "raw_json",
    ]
    cursor_columnas = conn.execute("PRAGMA table_info(viajes)")
    columnas_actuales = [row[1] for row in cursor_columnas.fetchall()]
    cursor_columnas.close()
    if columnas_actuales == columnas_esperadas:
        return

    cursor_filas = conn.execute("SELECT * FROM viajes")
    filas = cursor_filas.fetchall()
    cursor_filas.close()
    registros = []
    for fila in filas:
        registro = dict(fila)
        viaje_raw = parse_json_dict(registro.get("raw_json"), default={})

        acompanantes = registro.get("acompanantes")
        if acompanantes is None:
            acompanantes = viaje_raw.get("acompanantes")
        if isinstance(acompanantes, list):
            acompanantes = json.dumps(acompanantes, ensure_ascii=False)

        registros.append(
            (
                registro.get("id"),
                registro.get("solicitante"),
                registro.get("area"),
                registro.get("origen"),
                registro.get("destino"),
                registro.get("motivo"),
                registro.get("fecha_salida"),
                registro.get("fecha_regreso"),
                registro.get("chofer") if "chofer" in registro else viaje_raw.get("chofer"),
                registro.get("vehiculo") if "vehiculo" in registro else viaje_raw.get("vehiculo"),
                acompanantes,
                registro.get("alojamiento") if "alojamiento" in registro else viaje_raw.get("alojamiento"),
                registro.get("estado"),
                registro.get("fecha_creacion"),
                registro.get("orden_salida_generada", 0),
                registro.get("nro_orden_salida"),
                registro.get("raw_json"),
            )
        )

    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute(
        """
        CREATE TABLE viajes_new (
            id INTEGER PRIMARY KEY,
            solicitante TEXT,
            area TEXT,
            origen TEXT,
            destino TEXT,
            motivo TEXT,
            fecha_salida TEXT,
            fecha_regreso TEXT,
            chofer TEXT,
            vehiculo TEXT,
            acompanantes TEXT,
            alojamiento TEXT,
            estado TEXT,
            fecha_creacion TEXT,
            orden_salida_generada INTEGER DEFAULT 0,
            nro_orden_salida TEXT,
            raw_json TEXT
        )
        """
    )
    conn.executemany(
        """
        INSERT INTO viajes_new (
            id, solicitante, area, origen, destino, motivo,
            fecha_salida, fecha_regreso, chofer, vehiculo, acompanantes, alojamiento,
            estado, fecha_creacion, orden_salida_generada, nro_orden_salida, raw_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        registros,
    )
    conn.execute("DROP TABLE viajes")
    conn.execute("ALTER TABLE viajes_new RENAME TO viajes")
    conn.execute("PRAGMA foreign_keys = ON")


def _clave_catalogo(nombre) -> str:
    """Nombre de catálogo comparable: sin tildes, en minúsculas y con espacios simples."""
    texto = unicodedata.normalize("NFD", str(nombre or ""))
    texto = "".join(ch for ch in texto if unicodedata.category(ch) != "Mn")
    return " ".join(texto.lower().split())


def sembrar_configuracion_almacen(conn):
    categorias = [
        "Tecnologia",
        "Herramientas",
        "EPP",
        "Vehiculos",
        "Repuestos",
        "Seguridad",
        "Oficina",
        "Consumibles",
    ]
    tipos = [
        "Consumible",
        "Permanente",
        "Herramienta",
        "Electronico",
        "Activo Fijo",
        "Repuesto",
    ]
    unidades = ["Unidad", "Caja", "Bolsa", "Par", "Metro", "Litro", "Kg", "Juego"]
    roles = [
        ("Administrador", '{"all": true}'),
        ("Supervisor", '{"aprobar_ajustes": true, "inventarios": true, "reportes": true}'),
        ("Operador Almacen", '{"ri": true, "re": true, "stock": true, "movimientos": true}'),
        ("Consulta", '{"solo_lectura": true}'),
    ]
    familias = [
        "Monitoreo",
        "Video",
        "Conectividad",
        "Electrico",
        "Seguridad",
    ]
    marcas = ["Hikvision", "Samsung", "Dell", "Lenovo", "Genérica"]
    modelos = [
        ("Hikvision", "DS-7108"),
        ("Samsung", "SSD 1TB"),
        ("Dell", "Latitude 5420"),
        ("Lenovo", "Tab M10"),
    ]
    proyectos = [
        ("EXAR", "Exar", "Exar"),
        ("PIRQUITAS", "Pirquitas", "Pirquitas"),
        ("SDJ", "SDJ", "SDJ"),
        ("ARLI", "ARLI", "ARLI"),
        ("RINCON", "Rincon", "Rincon"),
    ]
    instalaciones = [
        ("EXAR", "PLANTA", "Planta"),
        ("EXAR", "TALLER", "Taller"),
        ("PIRQUITAS", "BASE", "Base Operativa"),
        ("SDJ", "CAMP", "Campamento"),
    ]

    for nombre in categorias:
        conn.execute("INSERT OR IGNORE INTO categorias (nombre) VALUES (?)", (nombre,))
    for nombre in tipos:
        conn.execute("INSERT OR IGNORE INTO tipos_producto (nombre, activo) VALUES (?, 1)", (nombre,))
    for nombre in unidades:
        conn.execute("INSERT OR IGNORE INTO unidades_medida (nombre, activo) VALUES (?, 1)", (nombre,))
    for nombre, permisos_json in roles:
        conn.execute(
            "INSERT OR IGNORE INTO roles_almacen (nombre, permisos_json, activo) VALUES (?, ?, 1)",
            (nombre, permisos_json),
        )

    for familia in familias:
        conn.execute("INSERT OR IGNORE INTO familias (nombre) VALUES (?)", (familia,))

    # Se compara sin tildes ni mayúsculas: si la marca ya existe con otra escritura no se vuelve a crear.
    # «Genrica» (error de tipeo de versiones anteriores) cuenta como «Genérica» hasta que se unifique.
    marcas_existentes = {_clave_catalogo(r[0]) for r in conn.execute("SELECT nombre FROM marcas").fetchall()}
    for nombre in marcas:
        clave = _clave_catalogo(nombre)
        if clave in marcas_existentes or (clave == "generica" and "genrica" in marcas_existentes):
            continue
        conn.execute("INSERT OR IGNORE INTO marcas (nombre, activo) VALUES (?, 1)", (nombre,))

    marca_map = {
        r["nombre"]: r["id"]
        for r in conn.execute("SELECT id, nombre FROM marcas").fetchall()
    }
    for marca, modelo in modelos:
        conn.execute(
            "INSERT OR IGNORE INTO modelos (id_marca, nombre, activo) VALUES (?, ?, 1)",
            (marca_map.get(marca), modelo),
        )

    for codigo, nombre, cliente in proyectos:
        conn.execute(
            "INSERT OR IGNORE INTO proyectos (codigo, nombre, cliente, activo) VALUES (?, ?, ?, 1)",
            (codigo, nombre, cliente),
        )

    proyecto_map = {
        r["codigo"]: r["id"]
        for r in conn.execute("SELECT id, codigo FROM proyectos").fetchall()
    }
    for codigo_proy, codigo_inst, nombre_inst in instalaciones:
        conn.execute(
            """
            INSERT OR IGNORE INTO instalaciones (id_proyecto, codigo, nombre, activo)
            VALUES (?, ?, ?, 1)
            """,
            (proyecto_map.get(codigo_proy), codigo_inst, nombre_inst),
        )


def migrar_almacen_v2(conn):
    columnas = {r[1] for r in conn.execute("PRAGMA table_info(productos)").fetchall()}
    columnas_nuevas = [
        ("id_familia", "INTEGER"),
        ("id_marca", "INTEGER"),
        ("id_modelo", "INTEGER"),
        ("id_unidad", "INTEGER"),
        ("tipo_control", "TEXT DEFAULT 'CONSUMIBLE'"),
    ]
    for nombre_col, tipo_col in columnas_nuevas:
        if nombre_col not in columnas:
            conn.execute(f"ALTER TABLE productos ADD COLUMN {nombre_col} {tipo_col}")

    # Compatibilidad hacia nuevo campo id_unidad
    if "unidad_medida_id" in columnas and "id_unidad" in {r[1] for r in conn.execute("PRAGMA table_info(productos)").fetchall()}:
        conn.execute(
            """
            UPDATE productos
               SET id_unidad = COALESCE(id_unidad, unidad_medida_id)
             WHERE id_unidad IS NULL
            """
        )

    conn.execute(
        """
        UPDATE productos
           SET tipo_control = COALESCE(tipo_control, 'CONSUMIBLE')
        """
    )

    columnas_actuales = [r[1] for r in conn.execute("PRAGMA table_info(productos)").fetchall()]
    columnas_a_eliminar = {"controla_serie", "activo", "compat_vehiculos", "compat_proyectos"}
    if any(c in columnas_a_eliminar for c in columnas_actuales):
        conn.commit()
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute(
            """
            CREATE TABLE productos_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                codigo TEXT NOT NULL UNIQUE,
                descripcion TEXT NOT NULL,
                marca TEXT,
                modelo TEXT,
                categoria_id INTEGER,
                tipo_producto_id INTEGER,
                unidad_medida_id INTEGER,
                stock_minimo REAL DEFAULT 0,
                stock_maximo REAL DEFAULT 0,
                punto_reposicion REAL DEFAULT 0,
                ubicacion_id INTEGER,
                observaciones TEXT,
                fecha_alta TEXT,
                usuario_alta TEXT,
                raw_json TEXT,
                id_familia INTEGER,
                id_marca INTEGER,
                id_modelo INTEGER,
                id_unidad INTEGER,
                tipo_control TEXT DEFAULT 'CONSUMIBLE',
                FOREIGN KEY (categoria_id) REFERENCES categorias (id) ON DELETE SET NULL,
                FOREIGN KEY (tipo_producto_id) REFERENCES tipos_producto (id) ON DELETE SET NULL,
                FOREIGN KEY (unidad_medida_id) REFERENCES unidades_medida (id) ON DELETE SET NULL,
                FOREIGN KEY (ubicacion_id) REFERENCES ubicaciones (id) ON DELETE SET NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO productos_new (
                id, codigo, descripcion, marca, modelo,
                categoria_id, tipo_producto_id, unidad_medida_id,
                stock_minimo, stock_maximo, punto_reposicion,
                ubicacion_id, observaciones, fecha_alta, usuario_alta, raw_json,
                id_familia, id_marca, id_modelo, id_unidad, tipo_control
            )
            SELECT
                id, codigo, descripcion, marca, modelo,
                categoria_id, tipo_producto_id, unidad_medida_id,
                COALESCE(stock_minimo, 0), COALESCE(stock_maximo, 0), COALESCE(punto_reposicion, 0),
                ubicacion_id, observaciones, fecha_alta, usuario_alta, raw_json,
                id_familia, id_marca, id_modelo, COALESCE(id_unidad, unidad_medida_id), COALESCE(tipo_control, 'CONSUMIBLE')
            FROM productos
            """
        )
        conn.execute("DROP TABLE productos")
        conn.execute("ALTER TABLE productos_new RENAME TO productos")
        conn.execute("PRAGMA foreign_keys = ON")


    def migrar_catalogos_v2(conn):
        conn.commit()
        conn.execute("PRAGMA foreign_keys = OFF")

        cols_cat = [r[1] for r in conn.execute("PRAGMA table_info(categorias)").fetchall()]
        if cols_cat != ["id", "nombre"]:
            rows = conn.execute("SELECT id, nombre FROM categorias ORDER BY id").fetchall()
            conn.execute("CREATE TABLE categorias_new (id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL UNIQUE)")
            conn.executemany(
                "INSERT OR IGNORE INTO categorias_new (id, nombre) VALUES (?, ?)",
                [(r["id"], r["nombre"]) for r in rows],
            )
            conn.execute("DROP TABLE categorias")
            conn.execute("ALTER TABLE categorias_new RENAME TO categorias")

        cols_fam = [r[1] for r in conn.execute("PRAGMA table_info(familias)").fetchall()]
        if cols_fam != ["id", "nombre"]:
            rows = conn.execute("SELECT id, nombre FROM familias ORDER BY id").fetchall()
            conn.execute("CREATE TABLE familias_new (id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL UNIQUE)")
            conn.executemany(
                "INSERT OR IGNORE INTO familias_new (id, nombre) VALUES (?, ?)",
                [(r["id"], r["nombre"]) for r in rows],
            )
            conn.execute("DROP TABLE familias")
            conn.execute("ALTER TABLE familias_new RENAME TO familias")

        conn.execute("DROP INDEX IF EXISTS idx_familias_categoria")
        conn.execute("PRAGMA foreign_keys = ON")


def migrar_eliminar_activos_v2(conn):
    tablas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "activos" not in tablas and "instalaciones_activos" not in tablas and "retiros_activos" not in tablas:
        return

    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")

    cols_doc = {r[1] for r in conn.execute("PRAGMA table_info(documentos_detalle)").fetchall()}
    if "id_activo" in cols_doc:
        conn.execute(
            """
            CREATE TABLE documentos_detalle_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                id_documento INTEGER NOT NULL,
                id_producto INTEGER,
                cantidad REAL DEFAULT 0,
                id_vehiculo TEXT,
                id_proyecto INTEGER,
                id_instalacion INTEGER,
                observaciones TEXT,
                FOREIGN KEY (id_documento) REFERENCES documentos (id) ON DELETE CASCADE,
                FOREIGN KEY (id_producto) REFERENCES productos (id) ON DELETE RESTRICT,
                FOREIGN KEY (id_vehiculo) REFERENCES vehiculos (codigo) ON DELETE SET NULL,
                FOREIGN KEY (id_proyecto) REFERENCES proyectos (id) ON DELETE SET NULL,
                FOREIGN KEY (id_instalacion) REFERENCES instalaciones (id) ON DELETE SET NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO documentos_detalle_new (
                id, id_documento, id_producto, cantidad,
                id_vehiculo, id_proyecto, id_instalacion, observaciones
            )
            SELECT
                id, id_documento, id_producto, cantidad,
                id_vehiculo, id_proyecto, id_instalacion, observaciones
            FROM documentos_detalle
            """
        )
        conn.execute("DROP TABLE documentos_detalle")
        conn.execute("ALTER TABLE documentos_detalle_new RENAME TO documentos_detalle")

    cols_mov = {r[1] for r in conn.execute("PRAGMA table_info(movimientos)").fetchall()}
    if "id_activo" in cols_mov:
        conn.execute(
            """
            CREATE TABLE movimientos_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                tipo TEXT NOT NULL,
                documento TEXT,
                id_documento INTEGER,
                id_producto INTEGER,
                cantidad REAL DEFAULT 0,
                stock_anterior REAL DEFAULT 0,
                stock_nuevo REAL DEFAULT 0,
                id_personal TEXT,
                id_vehiculo TEXT,
                id_proyecto INTEGER,
                id_instalacion INTEGER,
                observaciones TEXT,
                raw_json TEXT,
                FOREIGN KEY (id_documento) REFERENCES documentos (id) ON DELETE SET NULL,
                FOREIGN KEY (id_producto) REFERENCES productos (id) ON DELETE RESTRICT,
                FOREIGN KEY (id_personal) REFERENCES personal (legajo) ON DELETE SET NULL,
                FOREIGN KEY (id_vehiculo) REFERENCES vehiculos (codigo) ON DELETE SET NULL,
                FOREIGN KEY (id_proyecto) REFERENCES proyectos (id) ON DELETE SET NULL,
                FOREIGN KEY (id_instalacion) REFERENCES instalaciones (id) ON DELETE SET NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO movimientos_new (
                id, fecha, tipo, documento, id_documento, id_producto,
                cantidad, stock_anterior, stock_nuevo,
                id_personal, id_vehiculo, id_proyecto, id_instalacion,
                observaciones, raw_json
            )
            SELECT
                id, fecha, tipo, documento, id_documento, id_producto,
                cantidad, stock_anterior, stock_nuevo,
                id_personal, id_vehiculo, id_proyecto, id_instalacion,
                observaciones, raw_json
            FROM movimientos_stock
            """
        )
        conn.execute("DROP TABLE movimientos")
        conn.execute("ALTER TABLE movimientos_new RENAME TO movimientos")

    cols_adj = {r[1] for r in conn.execute("PRAGMA table_info(adjuntos)").fetchall()}
    if "id_activo" in cols_adj:
        conn.execute(
            """
            CREATE TABLE adjuntos_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                tipo TEXT NOT NULL,
                archivo TEXT NOT NULL,
                id_documento INTEGER,
                id_inventario INTEGER,
                id_ajuste INTEGER,
                FOREIGN KEY (id_documento) REFERENCES documentos (id) ON DELETE CASCADE,
                FOREIGN KEY (id_inventario) REFERENCES inventarios (id) ON DELETE CASCADE,
                FOREIGN KEY (id_ajuste) REFERENCES ajustes_stock (id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            INSERT INTO adjuntos_new (
                id, fecha, tipo, archivo, id_documento, id_inventario, id_ajuste
            )
            SELECT
                id, fecha, tipo, archivo, id_documento, id_inventario, id_ajuste
            FROM adjuntos
            """
        )
        conn.execute("DROP TABLE adjuntos")
        conn.execute("ALTER TABLE adjuntos_new RENAME TO adjuntos")

    conn.execute("DROP TABLE IF EXISTS retiros_activos")
    conn.execute("DROP TABLE IF EXISTS instalaciones_activos")
    conn.execute("DROP TABLE IF EXISTS activos")
    conn.execute("DROP TABLE IF EXISTS productos_series")

    conn.execute("DROP INDEX IF EXISTS idx_activos_producto")
    conn.execute("DROP INDEX IF EXISTS idx_activos_estado")
    conn.execute("DROP INDEX IF EXISTS idx_mov_v2_activo")
    conn.execute("DROP INDEX IF EXISTS idx_inst_activo")
    conn.execute("DROP INDEX IF EXISTS idx_retiros_inst")
    conn.execute("DROP INDEX IF EXISTS idx_series_producto")
    conn.execute("DROP INDEX IF EXISTS idx_series_estado")

    conn.execute("CREATE INDEX IF NOT EXISTS idx_doc_detalle_doc ON documentos_detalle (id_documento)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mov_v2_fecha ON movimientos (fecha)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mov_v2_producto ON movimientos (id_producto)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_adj_doc ON adjuntos (id_documento)")

    conn.execute("PRAGMA foreign_keys = ON")


def migrar_remitos_ingreso_refs(conn):
    columnas = {r[1] for r in conn.execute("PRAGMA table_info(remitos_ingreso)").fetchall()}
    if "nro_remito_referencia" not in columnas:
        conn.execute("ALTER TABLE remitos_ingreso ADD COLUMN nro_remito_referencia TEXT")


def migrar_remitos_entrega_autorizacion(conn):
    columnas = {r[1] for r in conn.execute("PRAGMA table_info(remitos_entrega)").fetchall()}
    nuevas = {
        "estado_autorizacion": "TEXT DEFAULT 'AUTORIZADO'",
        "fecha_autorizacion": "TEXT",
        "autorizado_por": "TEXT",
        "observaciones_autorizacion": "TEXT",
    }
    for nombre_col, tipo_col in nuevas.items():
        if nombre_col not in columnas:
            conn.execute(f"ALTER TABLE remitos_entrega ADD COLUMN {nombre_col} {tipo_col}")

    conn.execute(
        """
        UPDATE remitos_entrega
           SET estado_autorizacion = COALESCE(NULLIF(TRIM(estado_autorizacion), ''), 'AUTORIZADO')
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_re_estado_autorizacion ON remitos_entrega (estado_autorizacion)")


def migrar_gestion_operativa(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS gestion_operativa (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nro_orden TEXT,
            fecha_orden TEXT,
            estado_orden TEXT,
            id_viaje INTEGER,
            centro_costo TEXT,
            proyecto TEXT,
            origen TEXT,
            destino TEXT,
            fecha_salida TEXT,
            fecha_regreso TEXT,
            jornadas INTEGER,
            legajo TEXT,
            nombre TEXT,
            rol TEXT,
            vehiculo TEXT,
            chofer TEXT,
            viatico REAL DEFAULT 0,
            horas_totales REAL DEFAULT 0,
            horas_normales REAL DEFAULT 0,
            horas_compensables REAL DEFAULT 0,
            costo_total REAL DEFAULT 0,
            fecha_cierre TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_go_nro_orden ON gestion_operativa (nro_orden)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_go_fecha_orden ON gestion_operativa (fecha_orden)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_go_nombre ON gestion_operativa (nombre)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_go_proyecto ON gestion_operativa (proyecto)")


def migrar_usuarios_administracion(conn):
    """Añade la configuración granular usada por el módulo Administración."""
    columnas = {r[1] for r in conn.execute("PRAGMA table_info(usuarios)").fetchall()}
    for nombre, definicion in {
        "paneles_json": "TEXT",
        "acciones_json": "TEXT",
        "password_cifrada": "TEXT",
    }.items():
        if nombre not in columnas:
            conn.execute(f"ALTER TABLE usuarios ADD COLUMN {nombre} {definicion}")
    for nombre in ("ADMINISTRADOR", "SUPERVISOR", "ASISTENTE", "OPERADOR", "CONSULTOR", "JEFE DE AREA"):
        conn.execute(
            "INSERT OR IGNORE INTO roles_funcionales (nombre, activo) VALUES (?, 1)",
            (nombre,),
        )


def migrar_responsables_modulo(conn):
    """Crea la asignación de responsables para las notificaciones por módulo."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS responsables_modulo (
            modulo TEXT NOT NULL,
            usuario_id INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (modulo, usuario_id),
            FOREIGN KEY (usuario_id) REFERENCES usuarios (id) ON DELETE CASCADE
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_responsables_modulo_modulo ON responsables_modulo (modulo)")


def migrar_sesiones(conn):
    """Sesiones del lado del servidor; la cookie solo lleva un token aleatorio."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sesiones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_hash TEXT NOT NULL UNIQUE,
            origen TEXT NOT NULL CHECK (origen IN ('usuarios', 'contingencia')),
            usuario_id INTEGER,
            usuario TEXT NOT NULL,
            creada_en TEXT NOT NULL,
            ultima_actividad TEXT NOT NULL,
            expira_en TEXT NOT NULL,
            expira_absoluta_en TEXT NOT NULL,
            revocada_en TEXT,
            motivo_revocacion TEXT,
            ip TEXT,
            user_agent TEXT,
            CHECK ((origen = 'usuarios') = (usuario_id IS NOT NULL)),
            FOREIGN KEY (usuario_id) REFERENCES usuarios (id) ON DELETE CASCADE
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sesiones_usuario ON sesiones (usuario_id)")


def migrar_operadores_app(conn):
    """App móvil de operadores: PIN por legajo de `personal` y sesiones propias."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS operador_pines (
            legajo TEXT PRIMARY KEY,
            pin_hash TEXT,
            pin_cifrado TEXT,
            pin_creado_en TEXT,
            intentos_fallidos INTEGER NOT NULL DEFAULT 0,
            bloqueado_hasta TEXT,
            ultimo_acceso TEXT,
            actualizado_en TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS operador_sesiones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_hash TEXT NOT NULL UNIQUE,
            legajo TEXT NOT NULL,
            creada_en TEXT NOT NULL,
            expira_en TEXT NOT NULL,
            revocada_en TEXT,
            motivo_revocacion TEXT,
            ip TEXT,
            user_agent TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_operador_sesiones_legajo ON operador_sesiones (legajo)")
    # Foto del parte (una por parte). `archivo` queda en NULL cuando, tras controlar el parte,
    # se guardó en la PC y se quitó del servidor; se conserva quién, cuándo y con qué nombre.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS partes_fotos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            parte_id INTEGER NOT NULL UNIQUE,
            archivo TEXT,
            bytes INTEGER,
            subida_en TEXT NOT NULL,
            subida_por TEXT,
            archivada_en TEXT,
            archivada_por TEXT,
            nombre_archivo TEXT
        )
        """
    )


def migrar_email_templates(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS email_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT NOT NULL UNIQUE,
            nombre TEXT NOT NULL,
            descripcion TEXT,
            modulo TEXT,
            asunto_template TEXT NOT NULL,
            cuerpo_template TEXT NOT NULL,
            formato TEXT DEFAULT 'texto',
            asunto_original TEXT NOT NULL,
            cuerpo_original TEXT NOT NULL,
            variables_permitidas TEXT NOT NULL,
            activo INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_by TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_email_templates_codigo ON email_templates (codigo)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_email_templates_modulo ON email_templates (modulo)")
    for codigo, cfg in EMAIL_TEMPLATE_DEFINITIONS.items():
        variables_json = json.dumps(cfg["variables"], ensure_ascii=False)
        conn.execute(
            """
            INSERT INTO email_templates (
                codigo, nombre, descripcion, modulo, asunto_template, cuerpo_template,
                formato, asunto_original, cuerpo_original, variables_permitidas, activo
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
            ON CONFLICT(codigo) DO UPDATE SET
                nombre = COALESCE(NULLIF(email_templates.nombre, ''), excluded.nombre),
                descripcion = COALESCE(NULLIF(email_templates.descripcion, ''), excluded.descripcion),
                modulo = excluded.modulo,
                asunto_original = excluded.asunto_original,
                cuerpo_original = excluded.cuerpo_original,
                variables_permitidas = excluded.variables_permitidas
            """,
            (
                codigo,
                cfg["nombre"],
                cfg["descripcion"],
                cfg["modulo"],
                cfg["asunto"],
                cfg["cuerpo"],
                cfg["formato"],
                cfg["asunto"],
                cfg["cuerpo"],
                variables_json,
            ),
        )


def migrar_personal_dotacion(conn):
    """Incorpora los campos de dotación para instalaciones ya existentes."""
    columnas = {r[1] for r in conn.execute("PRAGMA table_info(personal)").fetchall()}
    columnas_nuevas = {
        "fecha_nacimiento": "TEXT",
        "activo": "TEXT DEFAULT 'ACTIVO'",
    }
    agregadas = []
    for nombre, definicion in columnas_nuevas.items():
        if nombre not in columnas:
            conn.execute(f"ALTER TABLE personal ADD COLUMN {nombre} {definicion}")
            agregadas.append(nombre)

    if not agregadas:
        return

    # Si estos campos ya se habian guardado antes (por ejemplo, via una version
    # anterior que solo los persistia dentro de raw_json), se recuperan de ahi
    # para no perder datos al agregar recien ahora las columnas dedicadas.
    filas = conn.execute("SELECT legajo, raw_json FROM personal").fetchall()
    for fila in filas:
        try:
            datos = json.loads(fila["raw_json"] or "{}")
        except Exception:
            continue
        if not isinstance(datos, dict):
            continue
        sets, valores = [], []
        for campo in agregadas:
            if datos.get(campo):
                sets.append(f"{campo} = ?")
                valores.append(datos[campo])
        if sets:
            valores.append(fila["legajo"])
            conn.execute(f"UPDATE personal SET {', '.join(sets)} WHERE legajo = ?", valores)


PROYECTOS_HABILITACION_DEFAULT = [
    ("Pirquitas", "pirquitas"),
    ("Exar", "exar"),
    ("SDJ", "sdj"),
    ("Rincón", "rincon"),
    ("ARLI", "arli"),
]


def migrar_habilitaciones_personal(conn):
    """Crea el catalogo de proyectos y migra las habilitaciones SI/NO existentes
    a personal_habilitaciones, con una fecha de vencimiento placeholder, la
    primera vez que se detecta que la tabla nueva esta vacia."""
    for nombre, clave in PROYECTOS_HABILITACION_DEFAULT:
        conn.execute(
            "INSERT OR IGNORE INTO proyectos_habilitacion (nombre, clave) VALUES (?, ?)",
            (nombre, clave),
        )

    ya_migrado = conn.execute("SELECT COUNT(*) FROM personal_habilitaciones").fetchone()[0]
    if ya_migrado:
        return

    proyectos = {
        clave: pid for pid, clave in conn.execute(
            "SELECT id, clave FROM proyectos_habilitacion"
        ).fetchall()
    }
    columnas_legacy = [
        ("habilitacion_pirquitas", "pirquitas"),
        ("habilitacion_exar", "exar"),
        ("habilitacion_sdj", "sdj"),
        ("habilitacion_rincon", "rincon"),
        ("habilitacion_arli", "arli"),
    ]
    filas = conn.execute(
        "SELECT legajo, habilitacion_pirquitas, habilitacion_exar, habilitacion_sdj, "
        "habilitacion_rincon, habilitacion_arli FROM personal"
    ).fetchall()
    for fila in filas:
        for indice, (_columna, clave) in enumerate(columnas_legacy, start=1):
            valor = str(fila[indice] or "").strip().upper()
            if valor == "SI" and clave in proyectos:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO personal_habilitaciones (legajo, proyecto_id, fecha_vencimiento)
                    VALUES (?, ?, ?)
                    """,
                    (fila["legajo"], proyectos[clave], "2026-08-30"),
                )


def sincronizar_centros_costos(conn):
    for id_centro, nombre in CENTROS_COSTOS_OFICIALES:
        conn.execute(
            """
            INSERT INTO centros_costos (id, nombre, activo)
            VALUES (?, ?, 1)
            ON CONFLICT(id) DO NOTHING
            """,
            (id_centro, nombre),
        )


def migrar_horas_maquinas(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS horas_maquinas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ci TEXT,
            fecha_parte TEXT NOT NULL,
            nro_parte TEXT,
            legajo_empleado TEXT,
            maquinista TEXT,
            obra TEXT,
            proyecto TEXT,
            descripcion_trabajos TEXT,
            turno TEXT,
            acoplado TEXT,
            cliente TEXT,
            orden_compra TEXT,
            hs_inicio TEXT,
            hs_final TEXT,
            total_hs REAL DEFAULT 0,
            km_inicio REAL DEFAULT 0,
            km_final REAL DEFAULT 0,
            km_total REAL DEFAULT 0,
            viajes REAL DEFAULT 0,
            gasoil REAL DEFAULT 0,
            aceite REAL DEFAULT 0,
            novedades TEXT,
            firma_parte TEXT,
            hs_desplazamiento REAL DEFAULT 0,
            hs_mantenimiento REAL DEFAULT 0,
            hs_reparaciones REAL DEFAULT 0,
            hs_disposicion REAL DEFAULT 0,
            total_hs_control REAL DEFAULT 0,
            no_programadas REAL DEFAULT 0,
            certificado TEXT,
            estado_sub_alquiler TEXT,
            control_supervisor TEXT,
            control TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(horas_maquinas)").fetchall()}
        if "aceite" not in cols:
            conn.execute("ALTER TABLE horas_maquinas ADD COLUMN aceite REAL DEFAULT 0")
        # Desde dónde se cargó el parte: NULL = escritorio/importación, 'APP_OPERADOR' = app móvil.
        if "origen_carga" not in cols:
            conn.execute("ALTER TABLE horas_maquinas ADD COLUMN origen_carga TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hm_legajo ON horas_maquinas (legajo_empleado)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hm_ci ON horas_maquinas (ci)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hm_fecha ON horas_maquinas (fecha_parte)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hm_ci_fecha ON horas_maquinas (ci, fecha_parte DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hm_nro_parte ON horas_maquinas (nro_parte)")
    except Exception as exc:
        print(f"Error migrando indices/columnas de horas_maquinas: {exc}")


def migrar_centros_costos(conn):
    columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(centros_costos)").fetchall()}
    nuevas = {
        "cliente_id": "INTEGER",
        "proyecto_id": "INTEGER",
        "ubicacion": "TEXT",
        "responsable_id": "TEXT",
        "contrato": "TEXT",
        "orden_compra": "TEXT",
        "fecha_inicio": "TEXT",
        "fecha_fin_prevista": "TEXT",
        "fecha_fin_real": "TEXT",
        "estado": "TEXT DEFAULT 'Planificación'",
        "moneda": "TEXT DEFAULT 'USD'",
        "importe_contratado": "REAL DEFAULT 0",
        "presupuesto": "REAL DEFAULT 0",
        "observaciones": "TEXT",
        "updated_at": "TEXT",
        "provincia": "TEXT",
    }
    for nombre, definicion in nuevas.items():
        if nombre not in columnas:
            conn.execute(f"ALTER TABLE centros_costos ADD COLUMN {nombre} {definicion}")


def migrar_dotacion_requerida(conn):
    import dotacion_requerida
    dotacion_requerida.migrar(conn)


def migrar_seguimiento_cc(conn):
    columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(seguimiento_cc)").fetchall()}
    if not columnas:
        return
    for nombre in ("cliente_codigo", "telefono", "solicitado_por", "direccion", "contacto", "disponibilidad"):
        if nombre not in columnas:
            conn.execute(f"ALTER TABLE seguimiento_cc ADD COLUMN {nombre} TEXT")


CERT_DDL = (
    """
    CREATE TABLE IF NOT EXISTS certificados_cliente (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        seguimiento_cc_id INTEGER NOT NULL,
        orden_compra_cliente_id INTEGER,
        alcance TEXT NOT NULL CHECK (alcance IN ('OC', 'SEG')),
        modalidad TEXT NOT NULL CHECK (modalidad IN ('ITEMS', 'GLOBAL')),
        tipo TEXT NOT NULL CHECK (tipo IN ('PARCIAL', 'FINAL')),
        estado TEXT NOT NULL DEFAULT 'BORRADOR' CHECK (estado IN ('BORRADOR', 'EMITIDO', 'ANULADO')),
        numero INTEGER,
        moneda TEXT NOT NULL CHECK (length(moneda) = 3 AND moneda = upper(moneda)),
        fecha_certificado TEXT NOT NULL,
        periodo_desde TEXT NOT NULL,
        periodo_hasta TEXT NOT NULL,
        base_contractual NUMERIC NOT NULL DEFAULT 0,
        acumulado_anterior NUMERIC NOT NULL DEFAULT 0,
        importe_periodo NUMERIC NOT NULL DEFAULT 0 CHECK (importe_periodo >= 0),
        acumulado NUMERIC NOT NULL DEFAULT 0,
        saldo_resultante NUMERIC NOT NULL DEFAULT 0,
        descuentos_netos NUMERIC NOT NULL DEFAULT 0 CHECK (descuentos_netos >= 0),
        total_a_facturar NUMERIC NOT NULL DEFAULT 0 CHECK (total_a_facturar >= 0),
        exceso_importe NUMERIC NOT NULL DEFAULT 0 CHECK (exceso_importe >= 0),
        exceso_justificacion TEXT,
        exceso_autorizado_por TEXT,
        exceso_autorizado_en TEXT,
        observaciones TEXT,
        reemplaza_a_id INTEGER,
        snapshot_json TEXT,
        pdf_ruta TEXT,
        pdf_sha256 TEXT,
        creado_por TEXT NOT NULL,
        creado_en TEXT NOT NULL,
        actualizado_por TEXT,
        actualizado_en TEXT,
        emitido_por TEXT,
        emitido_en TEXT,
        anulado_por TEXT,
        anulado_en TEXT,
        motivo_anulacion TEXT,
        CHECK ((alcance = 'OC') = (orden_compra_cliente_id IS NOT NULL)),
        CHECK ((estado = 'BORRADOR') = (numero IS NULL)),
        CHECK (periodo_desde <= periodo_hasta),
        CHECK (estado = 'BORRADOR' OR (emitido_por IS NOT NULL AND emitido_en IS NOT NULL
                                       AND pdf_ruta IS NOT NULL AND pdf_sha256 IS NOT NULL AND snapshot_json IS NOT NULL)),
        CHECK (estado <> 'ANULADO' OR (anulado_por IS NOT NULL AND anulado_en IS NOT NULL
                                       AND length(trim(COALESCE(motivo_anulacion, ''))) > 0)),
        CHECK (estado = 'BORRADOR' OR exceso_importe = 0 OR (
            length(trim(COALESCE(exceso_justificacion, ''))) >= 20
            AND exceso_autorizado_por IS NOT NULL AND exceso_autorizado_en IS NOT NULL)),
        FOREIGN KEY (seguimiento_cc_id) REFERENCES seguimiento_cc (id) ON DELETE RESTRICT,
        FOREIGN KEY (orden_compra_cliente_id) REFERENCES Orden_de_compra_cliente (id) ON DELETE RESTRICT,
        FOREIGN KEY (reemplaza_a_id) REFERENCES certificados_cliente (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_cert_cliente_numero
        ON certificados_cliente (seguimiento_cc_id, numero) WHERE numero IS NOT NULL
    """,
    "CREATE INDEX IF NOT EXISTS idx_cert_cliente_seguimiento ON certificados_cliente (seguimiento_cc_id, estado)",
    """
    CREATE TABLE IF NOT EXISTS certificados_cliente_lineas (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        certificado_id INTEGER NOT NULL,
        orden_compra_cliente_id INTEGER NOT NULL,
        item_oc_cliente_id INTEGER,
        orden_compra TEXT,
        item_numero INTEGER,
        descripcion TEXT,
        unidad TEXT,
        precio_unitario NUMERIC,
        cantidad_contratada NUMERIC,
        base_linea NUMERIC NOT NULL,
        cantidad_anterior NUMERIC,
        cantidad_periodo NUMERIC CHECK (cantidad_periodo IS NULL OR cantidad_periodo >= 0),
        cantidad_acumulada NUMERIC,
        importe_anterior NUMERIC NOT NULL,
        importe_periodo NUMERIC NOT NULL CHECK (importe_periodo >= 0),
        importe_acumulado NUMERIC NOT NULL,
        valor_final_ingresado NUMERIC,
        exceso_importe NUMERIC NOT NULL DEFAULT 0 CHECK (exceso_importe >= 0),
        observacion TEXT,
        FOREIGN KEY (certificado_id) REFERENCES certificados_cliente (id) ON DELETE CASCADE,
        FOREIGN KEY (orden_compra_cliente_id) REFERENCES Orden_de_compra_cliente (id) ON DELETE RESTRICT,
        FOREIGN KEY (item_oc_cliente_id) REFERENCES items_oc_cliente (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_cert_cliente_lineas
        ON certificados_cliente_lineas (certificado_id, orden_compra_cliente_id, COALESCE(item_oc_cliente_id, 0))
    """,
    "CREATE INDEX IF NOT EXISTS idx_cert_lineas_orden ON certificados_cliente_lineas (orden_compra_cliente_id)",
    "CREATE INDEX IF NOT EXISTS idx_cert_lineas_item ON certificados_cliente_lineas (item_oc_cliente_id)",
    """
    CREATE TABLE IF NOT EXISTS certificados_cliente_descuentos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        certificado_id INTEGER NOT NULL,
        concepto TEXT NOT NULL CHECK (concepto IN ('RECUPERO_ANTICIPO', 'FONDO_REPARO', 'MULTA', 'OTRO')),
        descripcion TEXT,
        importe NUMERIC NOT NULL CHECK (importe > 0),
        CHECK (concepto <> 'OTRO' OR length(trim(COALESCE(descripcion, ''))) > 0),
        FOREIGN KEY (certificado_id) REFERENCES certificados_cliente (id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_cert_descuentos_cert ON certificados_cliente_descuentos (certificado_id)",
    """
    CREATE TABLE IF NOT EXISTS certificados_cliente_eventos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        seguimiento_cc_id INTEGER NOT NULL,
        certificado_id INTEGER,
        evento TEXT NOT NULL,
        usuario TEXT NOT NULL,
        fecha TEXT NOT NULL,
        detalle_json TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_cert_eventos_cert ON certificados_cliente_eventos (certificado_id)",
    """
    CREATE TABLE IF NOT EXISTS certificados_cambios_modalidad (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        seguimiento_cc_id INTEGER NOT NULL,
        modalidad_anterior TEXT,
        modalidad_nueva TEXT NOT NULL CHECK (modalidad_nueva IN ('ITEMS', 'GLOBAL')),
        justificacion TEXT NOT NULL CHECK (length(trim(justificacion)) >= 20),
        usuario TEXT NOT NULL,
        fecha TEXT NOT NULL,
        FOREIGN KEY (seguimiento_cc_id) REFERENCES seguimiento_cc (id) ON DELETE RESTRICT
    )
    """,
    # --- Inmutabilidad de certificados emitidos y anulados ---
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_anulado_inmutable
    BEFORE UPDATE ON certificados_cliente WHEN OLD.estado = 'ANULADO'
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: un certificado anulado no puede modificarse'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_emitido_inmutable
    BEFORE UPDATE ON certificados_cliente WHEN OLD.estado = 'EMITIDO' AND (
        NEW.estado IS NOT 'ANULADO'
        OR NEW.seguimiento_cc_id IS NOT OLD.seguimiento_cc_id OR NEW.orden_compra_cliente_id IS NOT OLD.orden_compra_cliente_id
        OR NEW.alcance IS NOT OLD.alcance OR NEW.modalidad IS NOT OLD.modalidad OR NEW.tipo IS NOT OLD.tipo
        OR NEW.numero IS NOT OLD.numero OR NEW.moneda IS NOT OLD.moneda
        OR NEW.fecha_certificado IS NOT OLD.fecha_certificado OR NEW.periodo_desde IS NOT OLD.periodo_desde
        OR NEW.periodo_hasta IS NOT OLD.periodo_hasta OR NEW.base_contractual IS NOT OLD.base_contractual
        OR NEW.acumulado_anterior IS NOT OLD.acumulado_anterior OR NEW.importe_periodo IS NOT OLD.importe_periodo
        OR NEW.acumulado IS NOT OLD.acumulado OR NEW.saldo_resultante IS NOT OLD.saldo_resultante
        OR NEW.descuentos_netos IS NOT OLD.descuentos_netos OR NEW.total_a_facturar IS NOT OLD.total_a_facturar
        OR NEW.exceso_importe IS NOT OLD.exceso_importe OR NEW.exceso_justificacion IS NOT OLD.exceso_justificacion
        OR NEW.exceso_autorizado_por IS NOT OLD.exceso_autorizado_por OR NEW.exceso_autorizado_en IS NOT OLD.exceso_autorizado_en
        OR NEW.observaciones IS NOT OLD.observaciones OR NEW.reemplaza_a_id IS NOT OLD.reemplaza_a_id
        OR NEW.snapshot_json IS NOT OLD.snapshot_json OR NEW.pdf_ruta IS NOT OLD.pdf_ruta OR NEW.pdf_sha256 IS NOT OLD.pdf_sha256
        OR NEW.creado_por IS NOT OLD.creado_por OR NEW.creado_en IS NOT OLD.creado_en
        OR NEW.emitido_por IS NOT OLD.emitido_por OR NEW.emitido_en IS NOT OLD.emitido_en)
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: un certificado emitido solo puede anularse'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_borrador_no_anulable
    BEFORE UPDATE ON certificados_cliente WHEN OLD.estado = 'BORRADOR' AND NEW.estado = 'ANULADO'
    BEGIN SELECT RAISE(ABORT, 'CERT_ESTADO: un borrador se elimina, no se anula'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_solo_borra_borradores
    BEFORE DELETE ON certificados_cliente WHEN OLD.estado <> 'BORRADOR'
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: solo pueden eliminarse borradores'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_lineas_insert
    BEFORE INSERT ON certificados_cliente_lineas
    WHEN (SELECT estado FROM certificados_cliente WHERE id = NEW.certificado_id) IS NOT 'BORRADOR'
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: las líneas solo se modifican en borradores'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_lineas_update
    BEFORE UPDATE ON certificados_cliente_lineas
    WHEN (SELECT estado FROM certificados_cliente WHERE id = OLD.certificado_id) IS NOT 'BORRADOR'
      OR (SELECT estado FROM certificados_cliente WHERE id = NEW.certificado_id) IS NOT 'BORRADOR'
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: las líneas solo se modifican en borradores'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_lineas_delete
    BEFORE DELETE ON certificados_cliente_lineas
    WHEN (SELECT estado FROM certificados_cliente WHERE id = OLD.certificado_id) IN ('EMITIDO', 'ANULADO')
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: las líneas solo se modifican en borradores'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_lineas_coherencia
    BEFORE INSERT ON certificados_cliente_lineas
    WHEN NOT EXISTS (
        SELECT 1 FROM certificados_cliente c
        JOIN Orden_de_compra_cliente o ON o.id = NEW.orden_compra_cliente_id
        WHERE c.id = NEW.certificado_id
          AND o.seguimiento_cc_id = c.seguimiento_cc_id
          AND upper(trim(o.moneda)) = c.moneda
          AND (c.orden_compra_cliente_id IS NULL OR c.orden_compra_cliente_id = o.id)
          AND ((c.modalidad = 'ITEMS') = (NEW.item_oc_cliente_id IS NOT NULL)))
      OR (NEW.item_oc_cliente_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM items_oc_cliente i
        JOIN Orden_de_compra_cliente o ON o.id = i.orden_compra_cliente_id
        WHERE i.id = NEW.item_oc_cliente_id
          AND i.orden_compra_cliente_id = NEW.orden_compra_cliente_id
          AND upper(COALESCE(NULLIF(trim(i.moneda), ''), o.moneda))
              = (SELECT moneda FROM certificados_cliente WHERE id = NEW.certificado_id)))
    BEGIN SELECT RAISE(ABORT, 'CERT_COHERENCIA: la línea no corresponde al SEG, la OC, la moneda o la modalidad del certificado'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_lineas_coherencia_update
    BEFORE UPDATE OF certificado_id, orden_compra_cliente_id, item_oc_cliente_id ON certificados_cliente_lineas
    BEGIN SELECT RAISE(ABORT, 'CERT_COHERENCIA: no se puede reasignar una línea; elimínela y vuelva a cargarla'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_descuentos_insert
    BEFORE INSERT ON certificados_cliente_descuentos
    WHEN (SELECT estado FROM certificados_cliente WHERE id = NEW.certificado_id) IS NOT 'BORRADOR'
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: los descuentos solo se modifican en borradores'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_descuentos_update
    BEFORE UPDATE ON certificados_cliente_descuentos
    WHEN (SELECT estado FROM certificados_cliente WHERE id = OLD.certificado_id) IS NOT 'BORRADOR'
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: los descuentos solo se modifican en borradores'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_descuentos_delete
    BEFORE DELETE ON certificados_cliente_descuentos
    WHEN (SELECT estado FROM certificados_cliente WHERE id = OLD.certificado_id) IN ('EMITIDO', 'ANULADO')
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: los descuentos solo se modifican en borradores'); END
    """,
    # --- Historial y cambios de modalidad: solo se agregan filas ---
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_eventos_sin_update
    BEFORE UPDATE ON certificados_cliente_eventos
    BEGIN SELECT RAISE(ABORT, 'CERT_HISTORIAL: el historial no puede modificarse'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_eventos_sin_delete
    BEFORE DELETE ON certificados_cliente_eventos
    BEGIN SELECT RAISE(ABORT, 'CERT_HISTORIAL: el historial no puede eliminarse'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_modalidad_hist_sin_update
    BEFORE UPDATE ON certificados_cambios_modalidad
    BEGIN SELECT RAISE(ABORT, 'CERT_HISTORIAL: el historial no puede modificarse'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_modalidad_hist_sin_delete
    BEFORE DELETE ON certificados_cambios_modalidad
    BEGIN SELECT RAISE(ABORT, 'CERT_HISTORIAL: el historial no puede eliminarse'); END
    """,
    # --- Protección de SEG, OC e ítems ya certificados ---
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_seg_modalidad
    BEFORE UPDATE OF modalidad_certificacion ON seguimiento_cc
    WHEN NEW.modalidad_certificacion IS NOT OLD.modalidad_certificacion
      AND EXISTS (SELECT 1 FROM certificados_cliente c WHERE c.seguimiento_cc_id = OLD.id AND c.estado <> 'BORRADOR')
      AND NOT EXISTS (
        SELECT 1 FROM certificados_cambios_modalidad m
        WHERE m.id = (SELECT MAX(id) FROM certificados_cambios_modalidad WHERE seguimiento_cc_id = OLD.id)
          AND m.modalidad_anterior IS OLD.modalidad_certificacion
          AND m.modalidad_nueva IS NEW.modalidad_certificacion)
    BEGIN SELECT RAISE(ABORT, 'CERT_MODALIDAD: la modalidad solo cambia mediante el procedimiento autorizado'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_item_certificado
    BEFORE UPDATE OF orden_compra_cliente_id, precio, moneda ON items_oc_cliente
    WHEN (NEW.orden_compra_cliente_id IS NOT OLD.orden_compra_cliente_id
          OR NEW.precio IS NOT OLD.precio
          OR upper(COALESCE(NEW.moneda, '')) IS NOT upper(COALESCE(OLD.moneda, '')))
      AND EXISTS (
        SELECT 1 FROM certificados_cliente_lineas l
        JOIN certificados_cliente c ON c.id = l.certificado_id
        WHERE l.item_oc_cliente_id = OLD.id AND c.estado = 'EMITIDO'
          AND (l.importe_periodo > 0 OR COALESCE(l.cantidad_periodo, 0) > 0))
    BEGIN SELECT RAISE(ABORT, 'CERT_PROTEGIDO: el ítem tiene avance certificado'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_cert_orden_certificada
    BEFORE UPDATE OF moneda, seguimiento_cc_id ON Orden_de_compra_cliente
    WHEN (upper(COALESCE(NEW.moneda, '')) IS NOT upper(COALESCE(OLD.moneda, ''))
          OR NEW.seguimiento_cc_id IS NOT OLD.seguimiento_cc_id)
      AND EXISTS (
        SELECT 1 FROM certificados_cliente_lineas l
        JOIN certificados_cliente c ON c.id = l.certificado_id
        WHERE l.orden_compra_cliente_id = OLD.id AND c.estado = 'EMITIDO')
    BEGIN SELECT RAISE(ABORT, 'CERT_PROTEGIDO: la OC tiene certificados emitidos'); END
    """,
)


def migrar_certificados_cliente(conn):
    """Certificados de cliente (por ítems o global). Solo agrega estructuras; no modifica filas existentes."""
    columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(seguimiento_cc)").fetchall()}
    if not columnas:
        return
    if "modalidad_certificacion" not in columnas:
        conn.execute(
            "ALTER TABLE seguimiento_cc ADD COLUMN modalidad_certificacion TEXT "
            "CHECK (modalidad_certificacion IN ('ITEMS', 'GLOBAL'))"
        )
    # Los triggers se recrean siempre: con IF NOT EXISTS una base ya migrada conservaría
    # definiciones anteriores. Recrearlos no toca datos.
    definidos = set()
    for sentencia in CERT_DDL:
        trigger = re.search(r"CREATE TRIGGER IF NOT EXISTS (\w+)", sentencia)
        if trigger:
            definidos.add(trigger.group(1))
            conn.execute(f"DROP TRIGGER IF EXISTS {trigger.group(1)}")
        conn.execute(sentencia)
    for (obsoleto,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'trg\\_cert\\_%' ESCAPE '\\'"
    ).fetchall():
        if obsoleto not in definidos:
            conn.execute(f"DROP TRIGGER IF EXISTS {obsoleto}")


REAJ_DDL = (
    # --- Fórmula polinómica por SEG: versiones inmutables; solo se admite la validación contractual ---
    """
    CREATE TABLE IF NOT EXISTS reajuste_formulas (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        seguimiento_cc_id INTEGER NOT NULL,
        version INTEGER NOT NULL CHECK (version >= 1),
        vigente_desde TEXT NOT NULL CHECK (vigente_desde GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
        mes_base TEXT NOT NULL CHECK (mes_base GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
        factor_rebase TEXT NOT NULL CHECK (CAST(factor_rebase AS REAL) > 0),
        permite_negativo INTEGER NOT NULL DEFAULT 1 CHECK (permite_negativo IN (0, 1)),
        decimales_coeficiente INTEGER CHECK (decimales_coeficiente IS NULL OR decimales_coeficiente BETWEEN 2 AND 10),
        validacion_contractual TEXT NOT NULL DEFAULT 'PENDIENTE' CHECK (validacion_contractual IN ('PENDIENTE', 'VALIDADA')),
        validada_por TEXT,
        validada_en TEXT,
        referencia_contractual TEXT,
        observacion_validacion TEXT,
        motivo TEXT NOT NULL CHECK (length(trim(motivo)) >= 10),
        creado_por TEXT NOT NULL,
        creado_en TEXT NOT NULL,
        UNIQUE (seguimiento_cc_id, version),
        CHECK (validacion_contractual = 'PENDIENTE' OR (validada_por IS NOT NULL AND validada_en IS NOT NULL
                                                        AND length(trim(COALESCE(referencia_contractual, ''))) >= 5)),
        FOREIGN KEY (seguimiento_cc_id) REFERENCES seguimiento_cc (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reajuste_componentes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        formula_id INTEGER NOT NULL,
        codigo TEXT NOT NULL CHECK (length(trim(codigo)) > 0 AND codigo = upper(codigo)),
        nombre TEXT NOT NULL,
        ponderacion TEXT NOT NULL CHECK (CAST(ponderacion AS REAL) > 0 AND CAST(ponderacion AS REAL) <= 1),
        valor_base TEXT NOT NULL CHECK (CAST(valor_base AS REAL) > 0),
        fuente TEXT,
        UNIQUE (formula_id, codigo),
        FOREIGN KEY (formula_id) REFERENCES reajuste_formulas (id) ON DELETE RESTRICT
    )
    """,
    # --- Índices mensuales: cada corrección es una versión nueva con motivo ---
    """
    CREATE TABLE IF NOT EXISTS reajuste_indices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        seguimiento_cc_id INTEGER NOT NULL,
        codigo TEXT NOT NULL CHECK (codigo = upper(codigo)),
        periodo TEXT NOT NULL CHECK (periodo GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
        version INTEGER NOT NULL CHECK (version >= 1),
        valor TEXT NOT NULL CHECK (CAST(valor AS REAL) > 0),
        estado TEXT NOT NULL CHECK (estado IN ('PROVISORIO', 'DEFINITIVO')),
        fuente_ref TEXT,
        motivo TEXT,
        cargado_por TEXT NOT NULL,
        cargado_en TEXT NOT NULL,
        UNIQUE (seguimiento_cc_id, codigo, periodo, version),
        CHECK (version = 1 OR length(trim(COALESCE(motivo, ''))) >= 10),
        FOREIGN KEY (seguimiento_cc_id) REFERENCES seguimiento_cc (id) ON DELETE RESTRICT
    )
    """,
    # --- Líneas de reajuste de cada certificado (período y retroactivas) ---
    """
    CREATE TABLE IF NOT EXISTS certificados_cliente_reajustes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        certificado_id INTEGER NOT NULL,
        tipo TEXT NOT NULL CHECK (tipo IN ('PERIODO', 'RETROACTIVO')),
        componente TEXT NOT NULL CHECK (componente IN ('REBASE', 'POLINOMICA')),
        orden_compra_cliente_id INTEGER NOT NULL,
        origen_certificado_id INTEGER NOT NULL,
        periodo_origen TEXT NOT NULL,
        base NUMERIC NOT NULL,
        coeficiente TEXT,
        esperado NUMERIC NOT NULL,
        reconocido_previo NUMERIC NOT NULL DEFAULT 0,
        importe NUMERIC NOT NULL,
        detalle_json TEXT,
        CHECK (tipo = 'RETROACTIVO' OR origen_certificado_id = certificado_id),
        FOREIGN KEY (certificado_id) REFERENCES certificados_cliente (id) ON DELETE CASCADE,
        FOREIGN KEY (orden_compra_cliente_id) REFERENCES Orden_de_compra_cliente (id) ON DELETE RESTRICT,
        FOREIGN KEY (origen_certificado_id) REFERENCES certificados_cliente (id) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_cert_reajustes_cert ON certificados_cliente_reajustes (certificado_id)",
    "CREATE INDEX IF NOT EXISTS idx_cert_reajustes_origen ON certificados_cliente_reajustes (origen_certificado_id)",
    # --- Configuración económica del contrato (historiales) ---
    """
    CREATE TABLE IF NOT EXISTS reajuste_previsiones (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        seguimiento_cc_id INTEGER NOT NULL,
        moneda TEXT NOT NULL CHECK (length(moneda) = 3 AND moneda = upper(moneda)),
        monto NUMERIC NOT NULL CHECK (monto >= 0),
        motivo TEXT NOT NULL CHECK (length(trim(motivo)) >= 5),
        creado_por TEXT NOT NULL,
        creado_en TEXT NOT NULL,
        FOREIGN KEY (seguimiento_cc_id) REFERENCES seguimiento_cc (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS certificados_reglas_descuento (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        seguimiento_cc_id INTEGER NOT NULL,
        concepto TEXT NOT NULL CHECK (concepto IN ('RECUPERO_ANTICIPO', 'FONDO_REPARO', 'MULTA', 'OTRO')),
        base TEXT NOT NULL CHECK (base IN ('EJECUCION', 'EJECUCION_REAJUSTADA', 'TOTAL_CON_RETROACTIVOS', 'MANUAL')),
        porcentaje NUMERIC CHECK (porcentaje IS NULL OR (porcentaje > 0 AND porcentaje <= 100)),
        creado_por TEXT NOT NULL,
        creado_en TEXT NOT NULL,
        CHECK ((base = 'MANUAL') = (porcentaje IS NULL)),
        FOREIGN KEY (seguimiento_cc_id) REFERENCES seguimiento_cc (id) ON DELETE RESTRICT
    )
    """,
    # Acumulado inicial de certificados emitidos fuera del sistema: cada registro reemplaza al anterior (historial).
    """
    CREATE TABLE IF NOT EXISTS certificados_saldo_inicial (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        seguimiento_cc_id INTEGER NOT NULL,
        hasta_numero INTEGER NOT NULL CHECK (hasta_numero >= 1),
        justificacion TEXT NOT NULL CHECK (length(trim(justificacion)) >= 20),
        creado_por TEXT NOT NULL,
        creado_en TEXT NOT NULL,
        FOREIGN KEY (seguimiento_cc_id) REFERENCES seguimiento_cc (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS certificados_saldo_inicial_lineas (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        saldo_inicial_id INTEGER NOT NULL,
        orden_compra_cliente_id INTEGER NOT NULL,
        item_oc_cliente_id INTEGER,
        cantidad NUMERIC CHECK (cantidad IS NULL OR cantidad >= 0),
        base_acumulada NUMERIC NOT NULL CHECK (base_acumulada >= 0),
        reajustes_acumulados NUMERIC NOT NULL DEFAULT 0,
        FOREIGN KEY (saldo_inicial_id) REFERENCES certificados_saldo_inicial (id) ON DELETE RESTRICT,
        FOREIGN KEY (orden_compra_cliente_id) REFERENCES Orden_de_compra_cliente (id) ON DELETE RESTRICT,
        FOREIGN KEY (item_oc_cliente_id) REFERENCES items_oc_cliente (id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reajuste_auditoria (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        seguimiento_cc_id INTEGER NOT NULL,
        accion TEXT NOT NULL,
        entidad TEXT NOT NULL,
        entidad_id INTEGER,
        detalle_json TEXT,
        usuario TEXT NOT NULL,
        fecha TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_reajuste_auditoria_seg ON reajuste_auditoria (seguimiento_cc_id, id)",
    # --- Inmutabilidad ---
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_formula_solo_validacion
    BEFORE UPDATE ON reajuste_formulas
    WHEN NOT (OLD.validacion_contractual = 'PENDIENTE' AND NEW.validacion_contractual = 'VALIDADA'
        AND NEW.id IS OLD.id AND NEW.seguimiento_cc_id IS OLD.seguimiento_cc_id AND NEW.version IS OLD.version
        AND NEW.vigente_desde IS OLD.vigente_desde AND NEW.mes_base IS OLD.mes_base AND NEW.factor_rebase IS OLD.factor_rebase
        AND NEW.permite_negativo IS OLD.permite_negativo AND NEW.decimales_coeficiente IS OLD.decimales_coeficiente
        AND NEW.motivo IS OLD.motivo AND NEW.creado_por IS OLD.creado_por AND NEW.creado_en IS OLD.creado_en)
    BEGIN SELECT RAISE(ABORT, 'RJ_INMUTABLE: una versión de fórmula no se modifica; cree una versión nueva'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_formula_sin_delete
    BEFORE DELETE ON reajuste_formulas
    BEGIN SELECT RAISE(ABORT, 'RJ_INMUTABLE: las versiones de fórmula no se eliminan'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_componentes_insert
    BEFORE INSERT ON reajuste_componentes
    WHEN (SELECT validacion_contractual FROM reajuste_formulas WHERE id = NEW.formula_id) IS NOT 'PENDIENTE'
    BEGIN SELECT RAISE(ABORT, 'RJ_INMUTABLE: la fórmula ya fue validada; cree una versión nueva'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_componentes_sin_update
    BEFORE UPDATE ON reajuste_componentes
    BEGIN SELECT RAISE(ABORT, 'RJ_INMUTABLE: los componentes de una fórmula no se modifican'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_componentes_sin_delete
    BEFORE DELETE ON reajuste_componentes
    BEGIN SELECT RAISE(ABORT, 'RJ_INMUTABLE: los componentes de una fórmula no se eliminan'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_indices_sin_update
    BEFORE UPDATE ON reajuste_indices
    BEGIN SELECT RAISE(ABORT, 'RJ_INMUTABLE: un índice se corrige cargando una versión nueva'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_indices_sin_delete
    BEFORE DELETE ON reajuste_indices
    BEGIN SELECT RAISE(ABORT, 'RJ_INMUTABLE: los índices no se eliminan'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_lineas_insert
    BEFORE INSERT ON certificados_cliente_reajustes
    WHEN (SELECT estado FROM certificados_cliente WHERE id = NEW.certificado_id) IS NOT 'BORRADOR'
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: los reajustes solo se modifican en borradores'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_lineas_update
    BEFORE UPDATE ON certificados_cliente_reajustes
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: las líneas de reajuste no se modifican; se recalculan'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_lineas_delete
    BEFORE DELETE ON certificados_cliente_reajustes
    WHEN (SELECT estado FROM certificados_cliente WHERE id = OLD.certificado_id) IN ('EMITIDO', 'ANULADO')
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: los reajustes solo se modifican en borradores'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_lineas_coherencia
    BEFORE INSERT ON certificados_cliente_reajustes
    WHEN NOT EXISTS (
        SELECT 1 FROM certificados_cliente c
        JOIN Orden_de_compra_cliente o ON o.id = NEW.orden_compra_cliente_id
        JOIN certificados_cliente k ON k.id = NEW.origen_certificado_id
        WHERE c.id = NEW.certificado_id AND o.seguimiento_cc_id = c.seguimiento_cc_id
          AND upper(trim(o.moneda)) = c.moneda AND k.seguimiento_cc_id = c.seguimiento_cc_id
          AND (NEW.tipo = 'PERIODO' OR k.estado = 'EMITIDO'))
    BEGIN SELECT RAISE(ABORT, 'CERT_COHERENCIA: el reajuste no corresponde al SEG, la OC, la moneda o el certificado de origen'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_cert_emitido_inmutable
    BEFORE UPDATE ON certificados_cliente WHEN OLD.estado <> 'BORRADOR' AND (
        NEW.origen IS NOT OLD.origen OR NEW.periodo_ejecucion IS NOT OLD.periodo_ejecucion
        OR NEW.reajuste_periodo IS NOT OLD.reajuste_periodo OR NEW.reajuste_retroactivo IS NOT OLD.reajuste_retroactivo
        OR NEW.exceso_prevision IS NOT OLD.exceso_prevision)
    BEGIN SELECT RAISE(ABORT, 'CERT_INMUTABLE: un certificado emitido solo puede anularse'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_rj_anular_con_retroactivos
    BEFORE UPDATE OF estado ON certificados_cliente
    WHEN OLD.estado = 'EMITIDO' AND NEW.estado = 'ANULADO' AND EXISTS (
        SELECT 1 FROM certificados_cliente_reajustes r
        JOIN certificados_cliente c ON c.id = r.certificado_id
        WHERE r.origen_certificado_id = OLD.id AND r.certificado_id <> OLD.id AND c.estado = 'EMITIDO')
    BEGIN SELECT RAISE(ABORT, 'CERT_RETROACTIVO: otro certificado emitido reconoció retroactivos de este; anúlelo primero'); END
    """,
)
# Tablas de historial: solo se agregan filas.
REAJ_TABLAS_SOLO_INSERCION = (
    "reajuste_previsiones", "certificados_reglas_descuento", "certificados_saldo_inicial",
    "certificados_saldo_inicial_lineas", "reajuste_auditoria",
)


def migrar_reajustes(conn):
    """Reajustes por polinómica y configuración económica del contrato. Solo agrega estructuras; no modifica filas."""
    if not conn.execute("PRAGMA table_info(certificados_cliente)").fetchall():
        return
    nuevas = {
        "seguimiento_cc": {"numero_proximo_certificado": "INTEGER CHECK (numero_proximo_certificado IS NULL OR numero_proximo_certificado >= 1)"},
        "certificados_cliente": {
            "origen": "TEXT NOT NULL DEFAULT 'SISTEMA' CHECK (origen IN ('SISTEMA', 'HISTORICO'))",
            "periodo_ejecucion": "TEXT",
            "reajuste_periodo": "NUMERIC NOT NULL DEFAULT 0",
            "reajuste_retroactivo": "NUMERIC NOT NULL DEFAULT 0",
            "exceso_prevision": "NUMERIC NOT NULL DEFAULT 0 CHECK (exceso_prevision >= 0)",
        },
        "certificados_cliente_descuentos": {
            "base": "TEXT NOT NULL DEFAULT 'MANUAL' CHECK (base IN ('EJECUCION', 'EJECUCION_REAJUSTADA', 'TOTAL_CON_RETROACTIVOS', 'MANUAL'))",
            "porcentaje": "NUMERIC",
            "base_importe": "NUMERIC",
        },
    }
    for tabla, columnas in nuevas.items():
        existentes = {fila[1] for fila in conn.execute(f"PRAGMA table_info({tabla})").fetchall()}
        for nombre, definicion in columnas.items():
            if nombre not in existentes:
                conn.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {definicion}")
    sentencias = list(REAJ_DDL)
    for tabla in REAJ_TABLAS_SOLO_INSERCION:
        for operacion in ("UPDATE", "DELETE"):
            sentencias.append(
                f"CREATE TRIGGER IF NOT EXISTS trg_rj_{tabla}_sin_{operacion.lower()} BEFORE {operacion} ON {tabla} "
                f"BEGIN SELECT RAISE(ABORT, 'RJ_HISTORIAL: {tabla} solo admite agregar registros'); END"
            )
    # Igual que en certificados: los triggers se recrean siempre para que una base ya migrada tome la definición vigente.
    definidos = set()
    for sentencia in sentencias:
        trigger = re.search(r"CREATE TRIGGER IF NOT EXISTS (\w+)", sentencia)
        if trigger:
            definidos.add(trigger.group(1))
            conn.execute(f"DROP TRIGGER IF EXISTS {trigger.group(1)}")
        conn.execute(sentencia)
    for (obsoleto,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'trg\\_rj\\_%' ESCAPE '\\'"
    ).fetchall():
        if obsoleto not in definidos:
            conn.execute(f"DROP TRIGGER IF EXISTS {obsoleto}")


CLIENTES_EXCEL_PATH = os.path.join(BASE_DIR, "Clientes.xlsx")


def migrar_verificacion_certificados(conn):
    """Código de verificación consultable por índice. Es una columna GENERADA a partir de snapshot_json (que es inmutable):
    no se escribe ninguna fila, no se tocan los triggers de inmutabilidad y el valor siempre coincide con el snapshot."""
    if not conn.execute("PRAGMA table_info(certificados_cliente)").fetchall():
        return
    # table_xinfo (y no table_info) porque las columnas generadas no aparecen en table_info.
    columnas = {fila[1] for fila in conn.execute("PRAGMA table_xinfo(certificados_cliente)")}
    if "codigo_verificacion" not in columnas:
        conn.execute(
            "ALTER TABLE certificados_cliente ADD COLUMN codigo_verificacion TEXT "
            "GENERATED ALWAYS AS (json_extract(snapshot_json, '$.codigo_verificacion')) VIRTUAL"
        )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_cert_codigo_verificacion ON certificados_cliente (codigo_verificacion) "
        "WHERE codigo_verificacion IS NOT NULL"
    )


def migrar_clientes_excel(conn):
    """Importación deliberada de Clientes.xlsx: inserta o actualiza todos los clientes del Excel.

    Devuelve la cantidad importada, o None si falta el archivo o la lectura falla. No confirma la transacción.
    """
    ruta_excel = CLIENTES_EXCEL_PATH
    if not os.path.exists(ruta_excel):
        print(f"No se encontro el archivo de clientes para migrar: {ruta_excel}")
        return None

    try:
        from openpyxl import load_workbook

        libro = load_workbook(ruta_excel, read_only=True, data_only=True)
        hoja = libro["Clientes"] if "Clientes" in libro.sheetnames else libro.active
        filas = hoja.iter_rows(values_only=True)
        next(filas, None)
        migrados = 0

        for fila in filas:
            valores = list(fila) + [None] * 8
            codigo = str(valores[0] or "").strip()
            if not codigo:
                continue

            datos = {
                "codigo": codigo,
                "razon_social": str(valores[1] or "").strip(),
                "nombre_comercial": str(valores[2] or "").strip(),
                "cuit": str(valores[3] or "").strip(),
                "telefono_1": str(valores[4] or "").strip(),
                "movil": str(valores[5] or "").strip(),
                "correo_electronico": str(valores[6] or "").strip(),
                "pagina_web": str(valores[7] or "").strip(),
            }
            conn.execute(
                """
                INSERT INTO clientes (
                    codigo, razon_social, nombre_comercial, cuit, telefono_1,
                    movil, correo_electronico, pagina_web, raw_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(codigo) DO UPDATE SET
                    razon_social = excluded.razon_social,
                    nombre_comercial = excluded.nombre_comercial,
                    cuit = excluded.cuit,
                    telefono_1 = excluded.telefono_1,
                    movil = excluded.movil,
                    correo_electronico = excluded.correo_electronico,
                    pagina_web = excluded.pagina_web,
                    raw_json = excluded.raw_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    datos["codigo"],
                    datos["razon_social"],
                    datos["nombre_comercial"],
                    datos["cuit"],
                    datos["telefono_1"],
                    datos["movil"],
                    datos["correo_electronico"],
                    datos["pagina_web"],
                    json.dumps(datos, ensure_ascii=False),
                ),
            )
            migrados += 1

        libro.close()
        print(f"Clientes migrados desde Excel: {migrados}")
        return migrados
    except Exception as exc:
        print(f"Error migrando Clientes.xlsx: {exc}")
        return None


def importar_clientes_inicial(conn):
    """Carga inicial de Clientes.xlsx al arrancar: solo si la tabla clientes está vacía.

    Los reinicios (uvicorn --reload) no reimportan ni modifican updated_at; para actualizar desde el Excel
    se llama deliberadamente a migrar_clientes_excel. El recuento y la carga ocurren bajo BEGIN IMMEDIATE:
    dos arranques simultáneos no pueden importar a la vez, y el segundo ya encuentra la tabla cargada.
    """
    if conn.in_transaction:
        print("Clientes.xlsx: importacion automatica omitida: dashboard.db tiene una transaccion pendiente.")
        return
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        if "database is locked" not in str(exc).lower():
            raise
        print("Clientes.xlsx: importacion automatica omitida: dashboard.db esta bloqueada por otro proceso.")
        return
    try:
        existentes = conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
        if existentes:
            conn.rollback()
            print(f"Clientes.xlsx: importacion automatica omitida: la tabla clientes ya tiene {existentes} registros (no se modifican).")
            return
        if not os.path.exists(CLIENTES_EXCEL_PATH):
            conn.rollback()
            print(f"Clientes.xlsx: importacion inicial omitida: la tabla clientes esta vacia y no se encontro {CLIENTES_EXCEL_PATH}.")
            return
        migrados = migrar_clientes_excel(conn)
        if migrados is None:
            conn.rollback()
            print("Clientes.xlsx: importacion inicial fallida: se revirtio y la tabla clientes sigue vacia.")
            return
        conn.commit()
        print(f"Clientes.xlsx: importacion inicial ejecutada: {migrados} clientes (la tabla clientes estaba vacia).")
    except BaseException:
        conn.rollback()
        raise


def migrar_catalogos_v2(conn):
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    for tabla in ("categorias", "familias"):
        columnas = [r[1] for r in conn.execute(f"PRAGMA table_info({tabla})").fetchall()]
        if columnas == ["id", "nombre"]:
            continue
        filas = conn.execute(f"SELECT id, nombre FROM {tabla} ORDER BY id").fetchall()
        nueva = f"{tabla}_new"
        conn.execute(f"CREATE TABLE {nueva} (id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL UNIQUE)")
        conn.executemany(
            f"INSERT OR IGNORE INTO {nueva} (id, nombre) VALUES (?, ?)",
            [(fila["id"], fila["nombre"]) for fila in filas],
        )
        conn.execute(f"DROP TABLE {tabla}")
        conn.execute(f"ALTER TABLE {nueva} RENAME TO {tabla}")
    conn.execute("DROP INDEX IF EXISTS idx_familias_categoria")
    conn.execute("PRAGMA foreign_keys = ON")


def init_sqlite():
    if not os.path.exists(SCHEMA_PATH):
        return
    max_intentos = 6
    espera_segundos = 0.6
    for intento in range(1, max_intentos + 1):
        try:
            with get_sqlite_connection() as conn:
                with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
                    conn.executescript(f.read())
                sincronizar_centros_costos(conn)
                try:
                    migrar_tabla_viajes(conn)
                except sqlite3.OperationalError as exc:
                    if "database is locked" not in str(exc).lower():
                        raise
                    print("No se pudo migrar la tabla viajes porque dashboard.db esta bloqueada por otro proceso.")
                migrar_almacen_v2(conn)
                try:
                    migrar_catalogos_v2(conn)
                except sqlite3.OperationalError as exc:
                    if "database is locked" not in str(exc).lower():
                        raise
                    print("No se pudo migrar categorias porque dashboard.db esta bloqueada por otro proceso.")
                try:
                    migrar_eliminar_activos_v2(conn)
                except sqlite3.OperationalError as exc:
                    if "database is locked" not in str(exc).lower():
                        raise
                    print("No se pudo eliminar tablas de activos porque dashboard.db esta bloqueada por otro proceso.")
                try:
                    migrar_remitos_ingreso_refs(conn)
                except sqlite3.OperationalError as exc:
                    if "database is locked" not in str(exc).lower():
                        raise
                    print("No se pudo migrar remitos de ingreso porque dashboard.db esta bloqueada por otro proceso.")
                try:
                    migrar_remitos_entrega_autorizacion(conn)
                except sqlite3.OperationalError as exc:
                    if "database is locked" not in str(exc).lower():
                        raise
                    print("No se pudo migrar autorizacion de remitos de entrega porque dashboard.db esta bloqueada por otro proceso.")
                try:
                    migrar_gestion_operativa(conn)
                except sqlite3.OperationalError as exc:
                    if "database is locked" not in str(exc).lower():
                        raise
                    print("No se pudo migrar gestion_operativa porque dashboard.db esta bloqueada por otro proceso.")
                migrar_usuarios_administracion(conn)
                migrar_responsables_modulo(conn)
                migrar_sesiones(conn)
                migrar_operadores_app(conn)
                migrar_email_templates(conn)
                migrar_personal_dotacion(conn)
                migrar_habilitaciones_personal(conn)
                migrar_horas_maquinas(conn)
                migrar_centros_costos(conn)
                migrar_seguimiento_cc(conn)
                migrar_certificados_cliente(conn)
                migrar_reajustes(conn)
                migrar_verificacion_certificados(conn)
                migrar_facturacion(conn)
                migrar_actas_medicion(conn)
                migrar_combustible(conn)
                migrar_personal_funciones(conn)
                sicop.migrar(conn)
                migrar_hs_compensables(conn)
                migrar_tarja(conn)
                migrar_dotacion_requerida(conn)
                migrar_vehiculos_activo(conn)
                migrar_mantenimiento(conn)
                supervisor_obra.migrar(conn)  # después de vehículos, centros y tipos de equipo
                compras_moneda.migrar(conn)  # moneda ARS/USD de las OC (ver compras_moneda.py)
                sembrar_configuracion_almacen(conn)
                try:
                    conn.commit()
                except sqlite3.OperationalError as exc:
                    if "database is locked" not in str(exc).lower():
                        raise
                    print("Init SQLite: commit omitido temporalmente por bloqueo de dashboard.db; reintentara en el siguiente reload.")
                importar_clientes_inicial(conn)
            return
        except sqlite3.OperationalError as exc:
            if "database is locked" not in str(exc).lower():
                raise
            if intento == max_intentos:
                print("Init SQLite: dashboard.db sigue bloqueada tras varios reintentos; se continuara sin abortar el arranque.")
                return
            time.sleep(espera_segundos)


# Equipo activo: un vehículo inactivo (dado de baja) no cuenta en indicadores ni aparece en los demás módulos
# (partes, Tarja, Mantenimiento, viajes, compras). Solo se ve en Logística › Vehículos, con el filtro de inactivos.
VEHICULO_ACTIVO_SQL = "UPPER(TRIM(COALESCE(activo, 'SI'))) <> 'NO'"


def migrar_vehiculos_activo(conn):
    if "activo" not in {f[1] for f in conn.execute("PRAGMA table_info(vehiculos)")}:
        conn.execute("ALTER TABLE vehiculos ADD COLUMN activo TEXT NOT NULL DEFAULT 'SI'")


def _vehiculo_activo_valor(valor, actual="SI"):
    texto = str(actual if valor is None else valor).strip().upper()
    return "NO" if texto == "NO" else "SI"


def obtener_vehiculos_data(incluir_inactivos=False):
    filtro = "" if incluir_inactivos else f"WHERE {VEHICULO_ACTIVO_SQL}"
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT codigo, propiedad, marca, tipo, modelo, dominio, anio, motor, chasis,
                   sector, proyecto, operativo,
                   habilitacion_pirquitas, habilitacion_exar, habilitacion_sdj,
                   habilitacion_rincon, habilitacion_arli, COALESCE(activo, 'SI') AS activo,
                   {', '.join(supervisor_obra.CAPACIDADES)}
            FROM vehiculos
            {filtro}
            ORDER BY codigo
            """
        ).fetchall()
    return [dict(r) for r in rows]


def obtener_choferes_data():
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            "SELECT nombre, estado FROM choferes WHERE UPPER(COALESCE(estado, '')) = 'ACTIVO' ORDER BY nombre"
        ).fetchall()
    return [dict(r) for r in rows]


def _estado_habilitacion(fecha_vencimiento, dias_por_vencer=30):
    if not fecha_vencimiento:
        return None
    try:
        vencimiento = datetime.strptime(str(fecha_vencimiento)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    hoy = datetime.now().date()
    if vencimiento < hoy:
        return "VENCIDO"
    if (vencimiento - hoy).days <= dias_por_vencer:
        return "POR_VENCER"
    return "VIGENTE"


def obtener_proyectos_habilitacion(conn):
    return [
        dict(r) for r in conn.execute(
            "SELECT id, nombre, clave FROM proyectos_habilitacion WHERE COALESCE(activo, 1) = 1 ORDER BY nombre"
        ).fetchall()
    ]


def obtener_habilitaciones_por_legajo(conn, legajo=None):
    query = """
        SELECT ph.legajo, p.clave, ph.fecha_vencimiento
        FROM personal_habilitaciones ph
        JOIN proyectos_habilitacion p ON p.id = ph.proyecto_id
    """
    params = ()
    if legajo is not None:
        query += " WHERE ph.legajo = ?"
        params = (str(legajo),)
    resultado = {}
    for fila in conn.execute(query, params).fetchall():
        resultado.setdefault(fila["legajo"], {})[fila["clave"]] = {
            "vencimiento": fila["fecha_vencimiento"],
            "estado": _estado_habilitacion(fila["fecha_vencimiento"]),
        }
    return resultado


def obtener_personal_data():
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT legajo, nombre, cuil, fecha_nacimiento, activo
            FROM personal
            ORDER BY CAST(legajo AS INTEGER), legajo
            """
        ).fetchall()
        habilitaciones = obtener_habilitaciones_por_legajo(conn)
        funciones = personal_funciones.por_legajo(conn)
        try:
            hs_comp_personal = {str(r["legajo"]): dict(r) for r in conn.execute(
                "SELECT legajo, aplica_hs_comp_override, saldo_comp_inicial_hs FROM personal")}
        except sqlite3.OperationalError:   # columnas todavía no migradas
            hs_comp_personal = {}
    personal = [dict(r) for r in rows]
    for persona in personal:
        persona["habilitaciones"] = habilitaciones.get(str(persona["legajo"]), {})
        # Funciones / roles (puede tener varios): lista [{id, nombre}] y texto "Chofer, Pala Cargadora" (None = sin rol).
        persona["funciones"] = funciones.get(str(persona["legajo"]), [])
        persona["funcion"] = personal_funciones.texto(persona["funciones"])
        extra = hs_comp_personal.get(str(persona["legajo"]), {})
        persona["aplica_hs_comp_override"] = extra.get("aplica_hs_comp_override")
        persona["saldo_comp_inicial_hs"] = extra.get("saldo_comp_inicial_hs")
    return personal


def esta_habilitado_personal(persona, clave_proyecto):
    hab = (persona.get("habilitaciones") or {}).get(clave_proyecto)
    if not hab:
        return False
    return hab.get("estado") in {"VIGENTE", "POR_VENCER"}


def obtener_viajes_data():
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, solicitante, area, origen, destino, motivo,
                   fecha_salida, fecha_regreso, estado, fecha_creacion,
                   orden_salida_generada, nro_orden_salida, raw_json
            FROM viajes
            ORDER BY id
            """
        ).fetchall()
        viajes = []
        for row in rows:
            viaje = parse_json_dict(row["raw_json"], default={})
            if not viaje:
                viaje = {
                    "id": row["id"],
                    "solicitante": row["solicitante"],
                    "area": row["area"],
                    "origen": row["origen"],
                    "destino": row["destino"],
                    "motivo": row["motivo"],
                    "fecha_salida": row["fecha_salida"],
                    "fecha_regreso": row["fecha_regreso"],
                    "estado": row["estado"],
                    "fecha_creacion": row["fecha_creacion"],
                    "orden_salida_generada": bool(row["orden_salida_generada"]),
                    "nro_orden_salida": row["nro_orden_salida"],
                }
            viajes.append(viaje)
        return viajes


def obtener_ordenes_data():
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT nro_orden, fecha_orden, id_viaje, estado, cierre_logistica_json, raw_json
            FROM ordenes_salida
            ORDER BY fecha_orden, nro_orden
            """
        ).fetchall()
        ordenes = []
        for row in rows:
            orden = parse_json_dict(row["raw_json"], default={})
            if not orden:
                orden = {
                    "nro_orden": row["nro_orden"],
                    "fecha_orden": row["fecha_orden"],
                    "id_viaje": row["id_viaje"],
                    "estado": row["estado"],
                }
            if row["cierre_logistica_json"]:
                orden["cierre_logistica"] = parse_json_dict(row["cierre_logistica_json"], default={})
            ordenes.append(orden)
        return ordenes


def generar_numero_orden_sql(conn):
    rows = conn.execute("SELECT nro_orden FROM ordenes_salida").fetchall()
    max_num = 0
    for row in rows:
        nro = str(row["nro_orden"] or "")
        if nro.startswith("OS-"):
            try:
                valor = int(nro.split("-")[1])
                max_num = max(max_num, valor)
            except (ValueError, IndexError):
                continue
    return f"OS-{max_num + 1:06d}"


def guardar_viaje_sql(conn, viaje_data):
    acompanantes = viaje_data.get("acompanantes")
    if isinstance(acompanantes, list):
        acompanantes = json.dumps(acompanantes, ensure_ascii=False)
    conn.execute(
        """
        INSERT INTO viajes (
            id, solicitante, area, origen, destino, motivo,
            fecha_salida, fecha_regreso, chofer, vehiculo, acompanantes, alojamiento,
            estado, fecha_creacion,
            orden_salida_generada, nro_orden_salida, raw_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            solicitante = excluded.solicitante,
            area = excluded.area,
            origen = excluded.origen,
            destino = excluded.destino,
            motivo = excluded.motivo,
            fecha_salida = excluded.fecha_salida,
            fecha_regreso = excluded.fecha_regreso,
            chofer = excluded.chofer,
            vehiculo = excluded.vehiculo,
            acompanantes = excluded.acompanantes,
            alojamiento = excluded.alojamiento,
            estado = excluded.estado,
            fecha_creacion = excluded.fecha_creacion,
            orden_salida_generada = excluded.orden_salida_generada,
            nro_orden_salida = excluded.nro_orden_salida,
            raw_json = excluded.raw_json
        """,
        (
            viaje_data.get("id"),
            viaje_data.get("solicitante"),
            viaje_data.get("area"),
            viaje_data.get("origen"),
            viaje_data.get("destino"),
            viaje_data.get("motivo"),
            viaje_data.get("fecha_salida"),
            viaje_data.get("fecha_regreso"),
            viaje_data.get("chofer"),
            viaje_data.get("vehiculo"),
            acompanantes,
            viaje_data.get("alojamiento"),
            viaje_data.get("estado"),
            viaje_data.get("fecha_creacion"),
            1 if viaje_data.get("orden_salida_generada") else 0,
            viaje_data.get("nro_orden_salida"),
            json.dumps(viaje_data, ensure_ascii=False),
        ),
    )


def guardar_recursos_sql(conn, id_viaje, recursos_data):
    if not isinstance(recursos_data, dict):
        recursos_data = {}

    conn.execute(
        """
        INSERT INTO recursos_viaje (
            id_viaje, fecha, centro_costo, datos_solicitante, area_solicitante, partida,
            destino, motivo_viaje, fecha_salida_viaje, fecha_regreso_viaje,
            hora_ingreso_base, hora_salida, hora_regreso, duracion_jornadas,
            itinerario, rutas, paradas, chofer, chofer_viatico, vehiculo,
            vehiculo_fuera_flota, viaticos, medio_pago, alojamiento, otros_gastos,
            verificado_administracion, comprobacion_operaciones_logistica_json, raw_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id_viaje) DO UPDATE SET
            fecha = excluded.fecha,
            centro_costo = excluded.centro_costo,
            datos_solicitante = excluded.datos_solicitante,
            area_solicitante = excluded.area_solicitante,
            partida = excluded.partida,
            destino = excluded.destino,
            motivo_viaje = excluded.motivo_viaje,
            fecha_salida_viaje = excluded.fecha_salida_viaje,
            fecha_regreso_viaje = excluded.fecha_regreso_viaje,
            hora_ingreso_base = excluded.hora_ingreso_base,
            hora_salida = excluded.hora_salida,
            hora_regreso = excluded.hora_regreso,
            duracion_jornadas = excluded.duracion_jornadas,
            itinerario = excluded.itinerario,
            rutas = excluded.rutas,
            paradas = excluded.paradas,
            chofer = excluded.chofer,
            chofer_viatico = excluded.chofer_viatico,
            vehiculo = excluded.vehiculo,
            vehiculo_fuera_flota = excluded.vehiculo_fuera_flota,
            viaticos = excluded.viaticos,
            medio_pago = excluded.medio_pago,
            alojamiento = excluded.alojamiento,
            otros_gastos = excluded.otros_gastos,
            verificado_administracion = excluded.verificado_administracion,
            comprobacion_operaciones_logistica_json = excluded.comprobacion_operaciones_logistica_json,
            raw_json = excluded.raw_json
        """,
        (
            id_viaje,
            recursos_data.get("fecha"),
            recursos_data.get("centro_costo"),
            recursos_data.get("datos_solicitante"),
            recursos_data.get("area_solicitante"),
            recursos_data.get("partida"),
            recursos_data.get("destino"),
            recursos_data.get("motivo_viaje"),
            recursos_data.get("fecha_salida_viaje"),
            recursos_data.get("fecha_regreso_viaje"),
            recursos_data.get("hora_ingreso_base"),
            recursos_data.get("hora_salida"),
            recursos_data.get("hora_regreso"),
            recursos_data.get("duracion_jornadas"),
            recursos_data.get("itinerario"),
            recursos_data.get("rutas"),
            recursos_data.get("paradas"),
            recursos_data.get("chofer"),
            float(recursos_data.get("chofer_viatico", 0) or 0),
            recursos_data.get("vehiculo"),
            1 if recursos_data.get("vehiculo_fuera_flota") else 0,
            float(recursos_data.get("viaticos", 0) or 0),
            recursos_data.get("medio_pago"),
            recursos_data.get("alojamiento"),
            float(recursos_data.get("otros_gastos", 0) or 0),
            recursos_data.get("verificado_administracion"),
            json.dumps(recursos_data.get("comprobacion_operaciones_logistica", {}), ensure_ascii=False),
            json.dumps(recursos_data, ensure_ascii=False),
        ),
    )

    conn.execute("DELETE FROM recurso_acompanantes WHERE id_viaje = ?", (id_viaje,))
    nombres = recursos_data.get("acompanantes") or []
    viaticos = recursos_data.get("acompanantes_con_viatico") or []
    viaticos_map = {}
    for item in viaticos:
        if isinstance(item, dict):
            nombre = str(item.get("nombre", "")).strip()
            if nombre:
                viaticos_map[nombre] = float(item.get("viatico", 0) or 0)
    for nombre in nombres:
        nombre_txt = str(nombre or "").strip()
        if not nombre_txt:
            continue
        conn.execute(
            "INSERT INTO recurso_acompanantes (id_viaje, nombre, viatico) VALUES (?, ?, ?)",
            (id_viaje, nombre_txt, viaticos_map.get(nombre_txt, 0.0)),
        )


async def guardar_adjunto_logistico(upload: UploadFile | None, nro_orden: str, nombre_base: str):
    if upload is None or not upload.filename:
        return None

    ext = os.path.splitext(upload.filename)[1]
    nombre_archivo = f"{nro_orden}-{nombre_base}{ext}"
    ruta_archivo = os.path.join(DOC_LOG_VIAJES_DIR, nombre_archivo)

    contenido = await upload.read()
    with open(ruta_archivo, "wb") as f:
        f.write(contenido)

    return nombre_archivo


def _calcular_horas_control(control_data: dict, jornada_compensable_hs: float = 10.0):
    def _to_minutes(hhmm: str):
        texto = str(hhmm or "").strip()
        if ":" not in texto:
            return None
        partes = texto.split(":")
        if len(partes) < 2:
            return None
        try:
            horas = int(partes[0])
            minutos = int(partes[1])
        except Exception:
            return None
        if horas < 0 or horas > 23 or minutos < 0 or minutos > 59:
            return None
        return (horas * 60) + minutos

    detalle = control_data.get("detalle_dias", []) if isinstance(control_data, dict) else []
    if not isinstance(detalle, list):
        return 0.0, 0.0, 0.0

    jornada_normal_hs = 8.0
    jornada_compensable_hs = 10.0
    total_horas = 0.0
    total_normales = 0.0
    total_compensables = 0.0
    for fila in detalle:
        if not isinstance(fila, dict):
            continue
        ini = _to_minutes(fila.get("hs_inicio", ""))
        fin = _to_minutes(fila.get("hs_final", ""))
        if ini is None or fin is None:
            continue
        tramo = fin - ini
        if tramo < 0:
            tramo += 24 * 60
        horas_dia = tramo / 60.0
        normales_dia = min(horas_dia, jornada_normal_hs)
        # Las compensables se miden contra la jornada base (configurable, 10 h): puede dar positivo o negativo.
        compensables_dia = horas_dia - jornada_compensable_hs
        total_horas += horas_dia
        total_normales += normales_dia
        total_compensables += compensables_dia

    return round(total_horas, 2), round(total_normales, 2), round(total_compensables, 2)


def _legajos_por_nombre(conn):
    mapa = {}
    rows = conn.execute("SELECT legajo, nombre FROM personal").fetchall()
    for row in rows:
        nombre = str(row["nombre"] or "").strip()
        if not nombre:
            continue
        clave = normalizar_texto(nombre)
        if clave and clave not in mapa:
            mapa[clave] = str(row["legajo"] or "").strip()
    return mapa


def _participantes_operativos(recursos_data: dict, conn):
    recursos = recursos_data if isinstance(recursos_data, dict) else {}
    legajos = _legajos_por_nombre(conn)
    chofer = str(recursos.get("chofer") or "").strip()
    acompanantes = recursos.get("acompanantes") or []
    if not isinstance(acompanantes, list):
        acompanantes = []
    acomp_viaticos = recursos.get("acompanantes_con_viatico") or []
    if not isinstance(acomp_viaticos, list):
        acomp_viaticos = []

    map_viaticos = {}
    for item in acomp_viaticos:
        if not isinstance(item, dict):
            continue
        nombre = str(item.get("nombre") or "").strip()
        if not nombre:
            continue
        map_viaticos[normalizar_texto(nombre)] = float(item.get("viatico") or 0)

    out = []
    if chofer:
        out.append(
            {
                "nombre": chofer,
                "rol": "CHOFER",
                "legajo": legajos.get(normalizar_texto(chofer), ""),
                "viatico": float(recursos.get("chofer_viatico") or 0),
                "chofer": chofer,
            }
        )

    for nombre in acompanantes:
        nombre_txt = str(nombre or "").strip()
        if not nombre_txt:
            continue
        clave = normalizar_texto(nombre_txt)
        out.append(
            {
                "nombre": nombre_txt,
                "rol": "ACOMPANANTE",
                "legajo": legajos.get(clave, ""),
                "viatico": float(map_viaticos.get(clave, 0.0)),
                "chofer": chofer,
            }
        )

    return out


def _proyecto_desde_centro_costo(conn, codigo):
    match = re.search(r"\d+", str(codigo or ""))
    if not match:
        return ""
    fila = conn.execute(
        "SELECT nombre FROM centros_costos WHERE id = ?", (int(match.group()),)
    ).fetchone()
    return str(fila["nombre"] or "").strip() if fila else ""


def sincronizar_gestion_operativa_asignado(conn, orden: dict, recursos_data: dict):
    if not isinstance(orden, dict):
        return
    nro_orden = str(orden.get("nro_orden") or "").strip()
    if not nro_orden:
        return

    viaje = orden.get("viaje") if isinstance(orden.get("viaje"), dict) else {}
    recursos = recursos_data if isinstance(recursos_data, dict) else {}
    participantes = _participantes_operativos(recursos, conn)

    conn.execute("DELETE FROM gestion_operativa WHERE nro_orden = ?", (nro_orden,))

    # Costo operativo de la fila = viático + parte de "otros gastos" (igual que al cerrar la OS), así una OS
    # asignada todavía no cerrada no figura con costo 0 teniendo viáticos.
    otros_gastos = float(recursos.get("otros_gastos") or 0)
    prorrateo_otros = (otros_gastos / len(participantes)) if participantes else 0.0

    for persona in participantes:
        jornadas_raw = str(recursos.get("duracion_jornadas") or "").strip()
        jornadas = int(float(jornadas_raw)) if jornadas_raw else 0
        viatico = float(persona.get("viatico") or 0)
        conn.execute(
            """
            INSERT INTO gestion_operativa (
                nro_orden, fecha_orden, estado_orden, id_viaje,
                centro_costo, proyecto, origen, destino,
                fecha_salida, fecha_regreso, jornadas,
                legajo, nombre, rol,
                vehiculo, chofer,
                viatico, horas_totales, horas_normales, horas_compensables,
                costo_total, fecha_cierre
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, NULL)
            """,
            (
                nro_orden,
                str(orden.get("fecha_orden") or ""),
                "ASIGNADO",
                orden.get("id_viaje"),
                str(recursos.get("centro_costo") or ""),
                _proyecto_desde_centro_costo(conn, recursos.get("centro_costo"))
                or str(recursos.get("proyecto") or viaje.get("proyecto") or ""),
                str(recursos.get("partida") or viaje.get("origen") or ""),
                str(recursos.get("destino") or viaje.get("destino") or ""),
                str(recursos.get("fecha_salida_viaje") or viaje.get("fecha_salida") or ""),
                str(recursos.get("fecha_regreso_viaje") or viaje.get("fecha_regreso") or ""),
                jornadas,
                persona.get("legajo", ""),
                persona.get("nombre", ""),
                persona.get("rol", ""),
                str(recursos.get("vehiculo") or viaje.get("vehiculo") or ""),
                persona.get("chofer", ""),
                viatico,
                round(viatico + prorrateo_otros, 2),
            ),
        )


def sincronizar_gestion_operativa_cierre(conn, nro_orden: str, orden: dict, payload_data: dict, fecha_cierre: str = ""):
    nro = str(nro_orden or "").strip()
    if not nro:
        return

    orden_data = orden if isinstance(orden, dict) else {}
    recursos = orden_data.get("recursos") if isinstance(orden_data.get("recursos"), dict) else {}
    asignacion = payload_data.get("asignacion", {}) if isinstance(payload_data, dict) else {}
    solicitud = payload_data.get("solicitud", {}) if isinstance(payload_data, dict) else {}
    control = payload_data.get("control_y_seguimiento", {}) if isinstance(payload_data, dict) else {}

    # Reconstituye la nómina final para no arrastrar participantes tentativos del ASIGNADO.
    sincronizar_gestion_operativa_asignado(conn, orden_data, recursos)

    horas_totales, horas_normales, horas_compensables = _calcular_horas_control(control, hs_compensables.jornada_base(conn))

    acomp_viaticos = asignacion.get("acompanantes_con_viatico", recursos.get("acompanantes_con_viatico", []))
    if not isinstance(acomp_viaticos, list):
        acomp_viaticos = []
    map_viaticos = {}
    for item in acomp_viaticos:
        if not isinstance(item, dict):
            continue
        nombre = str(item.get("nombre") or "").strip()
        if not nombre:
            continue
        map_viaticos[normalizar_texto(nombre)] = float(item.get("viatico") or 0)

    chofer = str(asignacion.get("chofer") or recursos.get("chofer") or "").strip()
    vehiculo = str(asignacion.get("vehiculo") or recursos.get("vehiculo") or "").strip()
    viatico_chofer = float(asignacion.get("viatico_chofer", recursos.get("chofer_viatico", 0)) or 0)
    otros_gastos = float(asignacion.get("otros_gastos", recursos.get("otros_gastos", 0)) or 0)

    rows = conn.execute(
        "SELECT id, nombre, rol FROM gestion_operativa WHERE nro_orden = ?",
        (nro,),
    ).fetchall()
    personas = len(rows)
    prorrateo_otros = (otros_gastos / personas) if personas > 0 else 0.0
    # La fecha en que se guardó el cierre, no "ahora": esta función corre en cada consulta (reconciliar).
    fecha_cierre = str(fecha_cierre or "").strip() or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    jornadas_raw = str(solicitud.get("duracion_jornadas") or recursos.get("duracion_jornadas") or "").strip()
    jornadas = int(float(jornadas_raw)) if jornadas_raw else 0

    for row in rows:
        nombre = str(row["nombre"] or "").strip()
        rol = str(row["rol"] or "").strip().upper()
        if rol == "CHOFER" or (chofer and normalizar_texto(nombre) == normalizar_texto(chofer)):
            viatico = viatico_chofer
        else:
            viatico = float(map_viaticos.get(normalizar_texto(nombre), 0.0))

        costo_total = round(viatico + prorrateo_otros, 2)

        conn.execute(
            """
            UPDATE gestion_operativa
               SET estado_orden = 'CERRADO',
                   fecha_cierre = ?,
                   centro_costo = ?,
                   proyecto = ?,
                   origen = ?,
                   destino = ?,
                   fecha_salida = ?,
                   fecha_regreso = ?,
                   jornadas = ?,
                   vehiculo = ?,
                   chofer = ?,
                   viatico = ?,
                   horas_totales = ?,
                   horas_normales = ?,
                   horas_compensables = ?,
                   costo_total = ?
             WHERE id = ?
            """,
            (
                fecha_cierre,
                str(solicitud.get("centro_costos") or recursos.get("centro_costo") or ""),
                str(solicitud.get("proyecto") or recursos.get("proyecto") or ""),
                str(solicitud.get("partida") or recursos.get("partida") or ""),
                str(solicitud.get("destino") or recursos.get("destino") or ""),
                str(solicitud.get("fecha_salida") or recursos.get("fecha_salida_viaje") or ""),
                str(solicitud.get("fecha_llegada") or recursos.get("fecha_regreso_viaje") or ""),
                jornadas,
                vehiculo,
                chofer,
                round(viatico, 2),
                horas_totales,
                horas_normales,
                horas_compensables,
                costo_total,
                row["id"],
            ),
        )


def reconciliar_gestion_operativa_cerradas(conn):
    rows = conn.execute(
        """
        SELECT nro_orden, raw_json, cierre_logistica_json
        FROM ordenes_salida
        WHERE UPPER(COALESCE(estado, '')) = 'CERRADO'
           OR cierre_logistica_json IS NOT NULL
        """
    ).fetchall()

    for row in rows:
        orden = parse_json_dict(row["raw_json"], default={})
        if not isinstance(orden, dict) or not orden:
            continue
        cierre = parse_json_dict(row["cierre_logistica_json"], default={})
        if not isinstance(cierre, dict):
            continue
        payload_data = cierre.get("datos", {}) if isinstance(cierre.get("datos", {}), dict) else {}
        if not payload_data:
            continue
        sincronizar_gestion_operativa_cierre(conn, row["nro_orden"], orden, payload_data, cierre.get("fecha_guardado"))

    for fila in conn.execute(
        "SELECT DISTINCT centro_costo, proyecto FROM gestion_operativa WHERE TRIM(COALESCE(centro_costo, '')) != ''"
    ).fetchall():
        nombre = _proyecto_desde_centro_costo(conn, fila["centro_costo"])
        if nombre and nombre != fila["proyecto"]:
            conn.execute(
                "UPDATE gestion_operativa SET proyecto = ? WHERE centro_costo = ?",
                (nombre, fila["centro_costo"]),
            )


from facturacion import migrar_facturacion  # noqa: E402  (tablas fac_*; ver facturacion.py)
from actas_medicion import migrar as migrar_actas_medicion  # noqa: E402  (tablas am_mediciones*; ver actas_medicion.py)
from combustible import migrar as migrar_combustible  # noqa: E402  (tablas combustible_*; ver combustible.py)
from tarja import migrar as migrar_tarja  # noqa: E402  (tablas tarja_*; ver tarja.py)
import personal_funciones  # noqa: E402  (catálogo Función / Rol del personal)
from personal_funciones import migrar as migrar_personal_funciones  # noqa: E402
import sicop  # noqa: E402  (Logística › Control documental; ver sicop.py)
import hs_compensables  # noqa: E402  (líneas y resoluciones de horas compensables; ver hs_compensables.py)
from hs_compensables import migrar as migrar_hs_compensables  # noqa: E402
from mantenimiento import migrar as migrar_mantenimiento  # noqa: E402  (tablas mt_*; ver mantenimiento.py)

init_sqlite()


class Viaje(BaseModel):
    solicitante: str
    area: str
    origen: str
    destino: str
    motivo: str
    fecha_salida: str
    fecha_regreso: str
    chofer: str = ""
    vehiculo: str = ""
    acompanantes: list[str] = []
    alojamiento: str = "NO"
    # Opcionales (quedan en raw_json): legajo si el solicitante está en Personal, id si el destino es un centro de costo.
    solicitante_legajo: str = ""
    centro_costo_id: int | None = None

@app.post("/viajes")
def crear_viaje(request: Request, viaje: Viaje):
    perfil = _requiere_accion(request, "logistica", "solicitud_viaje", "crear_solicitud")
    nuevo = viaje.dict()
    with get_sqlite_connection() as conn:
        row = conn.execute("SELECT COALESCE(MAX(id), 0) AS max_id FROM viajes").fetchone()
        nuevo_id = int(row["max_id"] or 0) + 1

    nuevo["id"] = nuevo_id
    nuevo["estado"] = "PENDIENTE"
    nuevo["fecha_creacion"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_sqlite_connection() as conn:
        guardar_viaje_sql(conn, nuevo)
        responsables = _obtener_destinatarios_responsables(conn, "logistica")
        conn.commit()

    _enviar_notificacion_solicitud_viaje(
        responsables=responsables,
        correo_emisor=str(perfil.get("usuario") or ""),
        viaje_id=nuevo_id,
        solicitante=str(nuevo.get("solicitante") or ""),
        area=str(nuevo.get("area") or ""),
        origen=str(nuevo.get("origen") or ""),
        destino=str(nuevo.get("destino") or ""),
        fecha_salida=str(nuevo.get("fecha_salida") or ""),
        fecha_regreso=str(nuevo.get("fecha_regreso") or ""),
        motivo=str(nuevo.get("motivo") or ""),
    )

    return {"mensaje": "Viaje creado", "id": nuevo["id"]}

@app.get("/viajes")
def listar_viajes():
    return obtener_viajes_data()

class Recursos(BaseModel):
    id_viaje: int
    fecha: str = ""
    centro_costo: str = ""
    datos_solicitante: str = ""
    area_solicitante: str = ""
    partida: str = ""
    destino: str = ""
    motivo_viaje: str = ""
    fecha_salida_viaje: str = ""
    fecha_regreso_viaje: str = ""
    hora_ingreso_base: str = ""
    hora_salida: str = ""
    hora_regreso: str = ""
    duracion_jornadas: str = ""
    itinerario: str = ""
    rutas: str = ""
    paradas: str = ""
    chofer: str
    chofer_viatico: float = 0
    vehiculo: str
    vehiculo_fuera_flota: bool = False
    acompanantes: list[str] = []
    acompanantes_con_viatico: list[dict] = []
    viaticos: float = 0
    medio_pago: str = "Caja"
    alojamiento: str = "NO"
    otros_gastos: float = 0
    verificado_administracion: str = "NO"
    comprobacion_operaciones_logistica: dict = {}
    confirmar_advertencias: bool = False   # quien asigna leyó las advertencias de estado documental y sigue igual


@app.post("/analisis")
def analisis(data: dict):
    viajes = float(data.get("viajes", 0) or 0)
    aprobados = float(data.get("aprobados", 0) or 0)
    ordenes = float(data.get("ordenes", 0) or 0)
    ordenes_cerradas = float(data.get("ordenes_cerradas", 0) or 0)
    flota = float(data.get("flota", 0) or 0)

    def conclusion_local():
        texto = ""
        if flota < 60:
            texto += "Baja disponibilidad de flota. "
        if aprobados < viajes and ordenes_cerradas <= 0:
            texto += "Hay solicitudes pendientes de aprobación. "
        if ordenes_cerradas > 0:
            texto += "Se registran ordenes cerradas, lo que indica viajes ya ejecutados y cierre operativo completado. "
            if aprobados <= 0:
                texto += "Puede haber desfase de carga entre aprobaciones y cierres; conviene auditar la trazabilidad de estados. "
        if ordenes < aprobados:
            texto += "No todos los viajes aprobados tienen orden generada. "
        if flota >= 70:
            texto += "La flota se encuentra en buen estado operativo. "
        if texto == "":
            texto = "Operación estable sin alertas relevantes."
        return texto.strip()

    def _normalizar_conclusion(texto: str, fallback: str):
        limpio = str(texto or "").strip()
        if not limpio:
            return fallback
        # Evita markdown en la UI y mantiene lectura simple.
        limpio = limpio.replace("**", "").replace("__", "")
        if len(limpio) < 20:
            return fallback
        # Si no termina en puntuacion pero ya hay frases completas, corta en la ultima frase cerrada.
        if not limpio.endswith((".", "!", "?")):
            ult = max(limpio.rfind("."), limpio.rfind("!"), limpio.rfind("?"))
            if ult >= 0:
                limpio = limpio[: ult + 1].strip()
        if len(limpio) < 20:
            return fallback
        return limpio

    if client is None:
        print("USANDO FALLBACK LOCAL")
        return {
            "conclusion": conclusion_local()
        }

    prompt = f"""
    Analizar estos datos operativos de logistica:

    - Viajes totales: {viajes}
    - Viajes aprobados: {aprobados}
    - Ordenes generadas: {ordenes}
    - Ordenes cerradas: {ordenes_cerradas}
    - Flota operativa: {flota}%

    Regla clave: si hay ordenes cerradas, considerar que esos viajes ya completaron proceso operativo; no concluir ineficiencia solo por "aprobados = 0".

    Generar una conclusion breve, clara y profesional.
    Incluir posibles riesgos operativos si los hay.
    """

    try:
        print("USANDO IA REAL")
        respuesta = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": "Sos un analista logistico senior. Detecta problemas, riesgos y recomenda acciones concretas. Responde en texto plano, sin markdown.",
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=220,
        )

        choice = respuesta.choices[0]
        finish_reason = str(getattr(choice, "finish_reason", "") or "").lower()
        if finish_reason == "length":
            return {"conclusion": conclusion_local()}

        conclusion = _normalizar_conclusion(
            getattr(choice.message, "content", "") or "",
            conclusion_local(),
        )

        return {"conclusion": conclusion}
    except Exception:
        print("USANDO FALLBACK LOCAL")
        return {
            "conclusion": conclusion_local()
        }


@app.post("/analisis_vehiculos")
def analisis_vehiculos(data: dict):
    total = float(data.get("total", 0) or 0)
    operativos = float(data.get("operativos", 0) or 0)
    no_operativos = float(data.get("no_operativos", 0) or 0)  # Fuera de servicio según Mantenimiento
    funcionales = float(data.get("funcionales", 0) or 0)
    flota = float(data.get("flota", 0) or 0)  # % en servicio: operativos + funcionales
    proyecto_principal = str(data.get("proyecto_principal", "SIN DATO") or "SIN DATO")
    sector_principal = str(data.get("sector_principal", "SIN DATO") or "SIN DATO")
    pct_habilitaciones = float(data.get("pct_habilitaciones", 0) or 0)

    def conclusion_local_vehiculos():
        texto = ""
        if flota < 60:
            texto += "Baja disponibilidad de flota vehicular. "
        if no_operativos > operativos:
            texto += "Hay mas equipos fuera de servicio que operativos. "
        if pct_habilitaciones < 50:
            texto += "El nivel de habilitaciones es bajo para la demanda operativa. "
        if not texto:
            texto = "Flota vehicular estable, con indicadores operativos controlados."
        return texto.strip()

    def _normalizar_conclusion(texto: str, fallback: str):
        limpio = str(texto or "").strip().replace("**", "").replace("__", "")
        if len(limpio) < 20:
            return fallback
        if not limpio.endswith((".", "!", "?")):
            ult = max(limpio.rfind("."), limpio.rfind("!"), limpio.rfind("?"))
            if ult >= 0:
                limpio = limpio[: ult + 1].strip()
        return limpio if len(limpio) >= 20 else fallback

    if client is None:
        return {"conclusion": conclusion_local_vehiculos()}

    prompt = f"""
    Analizar SOLO estos datos de flota vehicular. No mezclar con viajes, ordenes u otras interfaces.

    - Total de equipos: {total}
    - Equipos operativos: {operativos}
    - Equipos funcionales (trabajan con una novedad abierta o una restriccion): {funcionales}
    - Equipos fuera de servicio: {no_operativos}
    - Flota en servicio (operativos + funcionales): {flota}%
    - Proyecto con mayor concentracion: {proyecto_principal}
    - Sector con mayor concentracion: {sector_principal}
    - Nivel global de habilitaciones: {pct_habilitaciones}%

    Generar una conclusion breve, profesional y accionable (2 a 4 oraciones),
    enfocada unicamente en estado de vehiculos y habilitaciones.
    """

    try:
        respuesta = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": "Sos un analista de flota vehicular y mantenimiento. Responde solo sobre vehiculos y en texto plano, sin markdown.",
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=220,
        )

        choice = respuesta.choices[0]
        finish_reason = str(getattr(choice, "finish_reason", "") or "").lower()
        if finish_reason == "length":
            return {"conclusion": conclusion_local_vehiculos()}

        conclusion = _normalizar_conclusion(
            getattr(choice.message, "content", "") or "",
            conclusion_local_vehiculos(),
        )
        return {"conclusion": conclusion}
    except Exception:
        return {"conclusion": conclusion_local_vehiculos()}


@app.post("/analisis_personal")
def analisis_personal(data: dict):
    total = float(data.get("total", 0) or 0)
    con_alguna = float(data.get("con_alguna", 0) or 0)
    sin_habilitaciones = float(data.get("sin_habilitaciones", 0) or 0)
    pct_cobertura = float(data.get("pct_cobertura", 0) or 0)
    proyecto_principal = str(data.get("proyecto_principal", "SIN DATO") or "SIN DATO")

    def conclusion_local_personal():
        texto = ""
        if pct_cobertura < 50:
            texto += "Cobertura de habilitaciones baja para la dotacion actual. "
        if sin_habilitaciones > con_alguna:
            texto += "Predomina personal sin habilitaciones registradas. "
        if not texto:
            texto = "La dotacion presenta un nivel de habilitacion aceptable para la operacion."
        return texto.strip()

    def _normalizar_conclusion(texto: str, fallback: str):
        limpio = str(texto or "").strip().replace("**", "").replace("__", "")
        if len(limpio) < 20:
            return fallback
        if not limpio.endswith((".", "!", "?")):
            ult = max(limpio.rfind("."), limpio.rfind("!"), limpio.rfind("?"))
            if ult >= 0:
                limpio = limpio[: ult + 1].strip()
        return limpio if len(limpio) >= 20 else fallback

    if client is None:
        return {"conclusion": conclusion_local_personal()}

    prompt = f"""
    Analizar SOLO estos datos de gestion de personal y habilitaciones. No mezclar con viajes, ordenes ni flota vehicular.

    - Total de personal: {total}
    - Personal con al menos una habilitacion: {con_alguna}
    - Personal sin habilitaciones: {sin_habilitaciones}
    - Cobertura global de habilitaciones: {pct_cobertura}%
    - Proyecto con mayor dotacion habilitada: {proyecto_principal}

    Generar una conclusion breve, profesional y accionable (2 a 4 oraciones),
    enfocada exclusivamente en habilitaciones del personal.
    """

    try:
        respuesta = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": "Sos un analista de RRHH operativo senior. Detecta riesgos de habilitaciones y recomienda acciones concretas. Responde en texto plano, sin markdown.",
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=220,
        )

        choice = respuesta.choices[0]
        finish_reason = str(getattr(choice, "finish_reason", "") or "").lower()
        if finish_reason == "length":
            return {"conclusion": conclusion_local_personal()}

        conclusion = _normalizar_conclusion(
            getattr(choice.message, "content", "") or "",
            conclusion_local_personal(),
        )
        return {"conclusion": conclusion}
    except Exception:
        return {"conclusion": conclusion_local_personal()}

def advertencias_documentales(data, vehiculo_encontrado, codigo_vehiculo):
    """Estado documental del vehículo y de las personas para el destino del viaje (habilitaciones por proyecto, que
    actualiza Logística › Control documental). No bloquea: son advertencias para corregir y verificar."""
    campo = obtener_campo_habilitacion(data.destino)
    if campo is None:
        return []
    fmt = lambda iso: "/".join(reversed(str(iso)[:10].split("-"))) if iso else "—"  # noqa: E731
    advertencias = []
    if vehiculo_encontrado is None:
        advertencias.append(f"Vehículo {codigo_vehiculo}: está fuera de la flota, no se puede verificar su estado documental.")
    elif not esta_habilitado(vehiculo_encontrado, campo):
        valor = str(vehiculo_encontrado.get(campo) or "").strip() or "sin dato"
        advertencias.append(f"Vehículo {codigo_vehiculo}: no está habilitado para {data.destino} (habilitación: {valor}).")
    clave_proyecto = campo.replace("habilitacion_", "")
    personal = obtener_personal_data()
    for nombre in [data.chofer] + (data.acompanantes or []):
        nombre_limpio = (nombre or "").strip()
        if not nombre_limpio:
            continue
        persona = next(
            (p for p in personal if normalizar_texto(p.get("nombre", "")) == normalizar_texto(nombre_limpio)),
            None,
        )
        if persona is None:
            advertencias.append(f"{nombre_limpio}: no está en Personal, no se puede verificar su estado documental.")
            continue
        hab = (persona.get("habilitaciones") or {}).get(clave_proyecto)
        if not hab or not hab.get("vencimiento"):
            advertencias.append(f"{nombre_limpio}: no tiene habilitación cargada para {data.destino}.")
        elif not esta_habilitado_personal(persona, clave_proyecto):
            advertencias.append(f"{nombre_limpio}: la habilitación para {data.destino} venció el {fmt(hab.get('vencimiento'))}.")
    return advertencias


_ESTADO_MT_TEXTO = {"FUNCIONAL": "Funcional (trabaja con una novedad abierta o una restricción)",
                    "FUERA_DE_SERVICIO": "Fuera de servicio"}


def advertencias_mantenimiento(vehiculo_encontrado, codigo_vehiculo):
    """Estado del vehículo en Mantenimiento (mt.estado_equipo, misma fuente que /mantenimiento#equipos).
    Funcional o Fuera de servicio no bloquean la Orden de Salida: se advierte y quien asigna confirma.
    Devuelve (advertencias, estado). Sin vehículo de la flota no hay estado que verificar."""
    if vehiculo_encontrado is None:
        return [], None
    with get_sqlite_connection() as conn:
        e = mt.estado_equipo(conn, vehiculo_encontrado["codigo"])
    estado = e["estado"]
    if estado not in _ESTADO_MT_TEXTO:
        return [], estado
    fmt = lambda iso: "/".join(reversed(str(iso)[:10].split("-"))) if iso else ""  # noqa: E731
    texto = f"Vehículo {codigo_vehiculo}: figura {_ESTADO_MT_TEXTO[estado]} en Mantenimiento"
    if e.get("estado_desde"):
        texto += f" desde el {fmt(e['estado_desde'])}"
    if e.get("estado_motivo"):
        texto += f" ({e['estado_motivo']})"
    pendientes = []
    if e.get("novedades_abiertas"):
        n = e["novedades_abiertas"]
        pendientes.append(f"{n} novedad{'es' if n > 1 else ''} abierta{'s' if n > 1 else ''}")
    if e.get("ot_activas"):
        n = e["ot_activas"]
        pendientes.append(f"{n} OT activa{'s' if n > 1 else ''}")
    texto += f". {', '.join(pendientes).capitalize()}." if pendientes else "."
    return [texto], estado


@app.post("/recursos")
def asignar_recursos(data: Recursos):
    with get_sqlite_connection() as conn:
        existe_orden = conn.execute(
            "SELECT 1 FROM ordenes_salida WHERE id_viaje = ?",
            (data.id_viaje,),
        ).fetchone()
        if existe_orden:
            return {"error": f"El viaje ID {data.id_viaje} ya tiene Orden de Salida generada"}

    vehiculo_ingresado = (data.vehiculo or "").strip()
    if not vehiculo_ingresado:
        return {"error": "Debe indicar un vehiculo"}

    vehiculos = obtener_vehiculos_data()
    codigo_vehiculo = vehiculo_ingresado.split(" - ")[0].strip()
    vehiculo_encontrado = next((v for v in vehiculos if str(v.get("codigo", "")).strip() == codigo_vehiculo), None)

    # Ni el estado de Mantenimiento ni el documental bloquean: se advierte y quien asigna confirma.
    advertencias = advertencias_documentales(data, vehiculo_encontrado, codigo_vehiculo)
    advertencias_mt, estado_mt = advertencias_mantenimiento(vehiculo_encontrado, codigo_vehiculo)
    if (advertencias or advertencias_mt) and not data.confirmar_advertencias:
        return {"advertencias": advertencias, "advertencias_mantenimiento": advertencias_mt, "requiere_confirmacion": True}

    with get_sqlite_connection() as conn:
        chofer_ocupado = conn.execute(
            """
            SELECT 1
            FROM recursos_viaje rv
            JOIN viajes v ON v.id = rv.id_viaje
            WHERE rv.chofer = ?
              AND UPPER(COALESCE(v.estado, '')) = 'ASIGNADO'
              AND v.id <> ?
            """,
            (data.chofer, data.id_viaje),
        ).fetchone()
        if chofer_ocupado:
            return {"error": f"El chofer {data.chofer} ya está asignado a otro viaje"}

        viaje_row = conn.execute(
            "SELECT raw_json FROM viajes WHERE id = ?",
            (data.id_viaje,),
        ).fetchone()
        if viaje_row is None:
            return {"error": "Viaje no encontrado"}

        viaje = parse_json_dict(viaje_row["raw_json"], default={})
        if not viaje:
            return {"error": "Viaje no encontrado"}

        recursos_data = data.dict()
        recursos_data.pop("confirmar_advertencias", None)
        recursos_data["vehiculo"] = vehiculo_ingresado
        recursos_data["vehiculo_fuera_flota"] = vehiculo_encontrado is None
        recursos_data["advertencias_documentales"] = advertencias
        recursos_data["advertencias_mantenimiento"] = advertencias_mt
        recursos_data["estado_mantenimiento"] = estado_mt

        viaje["recursos"] = recursos_data
        viaje["estado"] = "ASIGNADO"
        viaje["orden_salida_generada"] = True

        nro_orden = generar_numero_orden_sql(conn)
        viaje["nro_orden_salida"] = nro_orden
        fecha_orden = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        guardar_viaje_sql(conn, viaje)
        guardar_recursos_sql(conn, data.id_viaje, recursos_data)

        orden = {
            "nro_orden": nro_orden,
            "fecha_orden": fecha_orden,
            "id_viaje": viaje.get("id"),
            "viaje": dict(viaje),
            "recursos": dict(recursos_data),
            "estado": "ASIGNADO",
        }
        conn.execute(
            """
            INSERT INTO ordenes_salida (nro_orden, fecha_orden, id_viaje, estado, cierre_logistica_json, raw_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(nro_orden) DO UPDATE SET
                fecha_orden = excluded.fecha_orden,
                id_viaje = excluded.id_viaje,
                estado = excluded.estado,
                cierre_logistica_json = excluded.cierre_logistica_json,
                raw_json = excluded.raw_json
            """,
            (
                nro_orden,
                fecha_orden,
                viaje.get("id"),
                "ASIGNADO",
                None,
                json.dumps(orden, ensure_ascii=False),
            ),
        )
        sincronizar_gestion_operativa_asignado(conn, orden, recursos_data)
        conn.commit()

    return {"mensaje": "Recursos asignados", "nro_orden": nro_orden, "advertencias": advertencias,
            "advertencias_mantenimiento": advertencias_mt}

@app.get("/imagenes/editadas/listado")
def imagenes_editadas_listado():
    editadas_dir = os.path.join(BASE_DIR, "Imagenes", "Editadas")
    extensiones_validas = (".jpg", ".jpeg", ".png", ".webp", ".gif")
    imagenes = []
    if os.path.isdir(editadas_dir):
        for nombre in sorted(os.listdir(editadas_dir)):
            if nombre.lower().endswith(extensiones_validas):
                imagenes.append({"url": f"/Imagenes/Editadas/{nombre}"})
    return {"imagenes": imagenes}


@app.get("/login", response_class=HTMLResponse)
def login_view(request: Request):
    return HTMLResponse(
        _leer_html(LOGIN_PATH),
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


@app.post("/login")
def login_submit(request: Request, username: str = Form(""), password: str = Form("")):
    user = str(username or "").strip()
    pwd = str(password or "")

    token_anterior = str(request.cookies.get(AUTH_COOKIE_NAME, "")).strip()
    ip = request.client.host if request.client else ""
    user_agent = request.headers.get("user-agent", "")

    if secrets.compare_digest(user.encode("utf-8"), AUTH_USER.encode("utf-8")) and secrets.compare_digest(
        pwd.encode("utf-8"), AUTH_PASS.encode("utf-8")
    ):
        try:
            with get_sqlite_connection() as conn:
                if token_anterior:
                    _sesion_revocar_token(conn, token_anterior, "NUEVO_LOGIN")
                token = _sesion_crear(conn, request, "contingencia", AUTH_USER)
                conn.execute(
                    """
                    INSERT INTO historial_accesos (username_input, evento, detalle, ip, user_agent)
                    VALUES (?, 'LOGIN_CONTINGENCIA', '', ?, ?)
                    """,
                    (user, ip, user_agent),
                )
                conn.commit()
        except sqlite3.Error:
            logger.exception("No se pudo registrar la sesión de contingencia")
            return RedirectResponse("/login?error=1", status_code=302)
        response = RedirectResponse("/", status_code=302)
        _sesion_set_cookie(response, request, token)
        return response

    # Usuarios administrados desde el módulo Administración. El nombre de
    # usuario es el correo y la contraseña se guarda como SHA-256, formato que
    # ya utiliza la tabla usuarios existente.
    try:
        with get_sqlite_connection() as conn:
            fila = conn.execute(
                """
                SELECT id, correo, password_hash FROM usuarios
                WHERE lower(correo) = lower(?)
                  AND upper(COALESCE(estado, 'ACTIVO')) = 'ACTIVO'
                  AND COALESCE(bloqueado, 0) = 0
                """,
                (user,),
            ).fetchone()
            password_hash = hashlib.sha256(pwd.encode("utf-8")).hexdigest()
            if fila and fila["password_hash"] == password_hash:
                conn.execute(
                    """
                    UPDATE usuarios
                    SET intentos_fallidos = 0, ultimo_acceso = datetime('now'),
                        updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (fila["id"],),
                )
                conn.execute(
                    """
                    INSERT INTO historial_accesos
                    (usuario_id, username_input, evento, detalle, ip, user_agent)
                    VALUES (?, ?, 'LOGIN_EXITOSO', '', ?, ?)
                    """,
                    (fila["id"], user, ip, user_agent),
                )
                if token_anterior:
                    _sesion_revocar_token(conn, token_anterior, "NUEVO_LOGIN")
                token = _sesion_crear(conn, request, "usuarios", fila["correo"], fila["id"])
                conn.commit()
                response = RedirectResponse("/", status_code=302)
                _sesion_set_cookie(response, request, token)
                return response
            if fila:
                conn.execute(
                    "UPDATE usuarios SET intentos_fallidos = COALESCE(intentos_fallidos, 0) + 1, updated_at = datetime('now') WHERE id = ?",
                    (fila["id"],),
                )
                conn.commit()
    except sqlite3.Error:
        # La respuesta no revela si el usuario existe ni detalles internos.
        pass
    return RedirectResponse("/login?error=1", status_code=302)


@app.get("/me")
def get_me(request: Request):
    perfil = _usuario_autenticado(request)
    if perfil is None:
        return {"autenticado": False}
    return {"autenticado": True, **perfil}


@app.get("/session/actividad")
def session_actividad(request: Request):
    if _usuario_autenticado(request) is None:
        raise HTTPException(status_code=401, detail="Sesión no válida")
    return {"ok": True}


def _admin_usuario_a_dict(conn, fila):
    usuario = dict(fila)
    usuario["modulos"] = parse_json_list(usuario.pop("modulos_json", ""))
    usuario["paneles"] = parse_json_dict(usuario.pop("paneles_json", ""), default={})
    usuario["acciones"] = parse_json_dict(usuario.pop("acciones_json", ""), default={})
    roles = conn.execute(
        """
        SELECT r.id, r.nombre FROM roles_funcionales r
        JOIN usuario_roles_funcionales ur ON ur.rol_id = r.id
        WHERE ur.usuario_id = ? ORDER BY r.nombre
        """,
        (usuario["id"],),
    ).fetchall()
    usuario["roles"] = [dict(rol) for rol in roles]
    usuario["centros_costos"] = supervisor_obra.centros_de(conn, usuario["id"], solo_activos=False)
    # Las contraseñas nunca se devuelven ni se almacenan en texto plano.
    usuario["password_visible"] = ""
    return usuario


def _registrar_acceso_admin(conn, request: Request, evento: str, detalle: str = ""):
    perfil = _usuario_autenticado(request) or {}
    conn.execute(
        """
        INSERT INTO historial_accesos (username_input, evento, detalle, ip, user_agent)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            perfil.get("usuario", ""), evento, detalle,
            request.client.host if request.client else "",
            request.headers.get("user-agent", ""),
        ),
    )


@app.get("/administracion", response_class=HTMLResponse)
def administracion_view(request: Request):
    try:
        _requiere_modulo_administracion(request)
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(ADMINISTRACION_PATH)


# Carga masiva de horas_maquinas desde un .db exportado de la base local (ver importar_horas_maquinas.py).
import importar_horas_maquinas as ihm  # noqa: E402
import compras_departamentos  # noqa: E402  (ítems por departamento del dashboard de compras)

IMPORTAR_HORAS_MAX_BYTES = 200 * 1024 * 1024


@app.get("/admin/importar-horas-maquinas", response_class=HTMLResponse)
def importar_horas_maquinas_view(request: Request):
    try:
        _requiere_administrador(request)
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(IMPORTAR_HORAS_MAQUINAS_PATH)


def _importar_horas_maquinas(ruta, modo, simular):
    respaldo = None if simular else ihm.respaldar_base(SQLITE_DB_PATH, os.path.join(DATA_DIR, "backups"))
    conn = get_sqlite_connection()
    try:
        resultado = ihm.importar(conn, ruta, modo, simular=simular)
    finally:
        conn.close()
    resultado["respaldo"] = os.path.relpath(respaldo, DATA_DIR) if respaldo else None
    return resultado


@app.post("/api/admin/importar-horas-maquinas")
async def admin_importar_horas_maquinas(
    request: Request,
    archivo: UploadFile = File(...),
    modo: str = Form("agregar"),
    simular: bool = Form(True),
):
    perfil = _requiere_administrador(request)
    contenido = await archivo.read(IMPORTAR_HORAS_MAX_BYTES + 1)
    if len(contenido) > IMPORTAR_HORAS_MAX_BYTES:
        raise HTTPException(status_code=413, detail="El archivo supera los 200 MB")
    temporal = tempfile.NamedTemporaryFile(prefix="import_horas_", suffix=".db", dir=DATA_DIR, delete=False)
    try:
        with temporal:
            temporal.write(contenido)
        resultado = await run_in_threadpool(_importar_horas_maquinas, temporal.name, str(modo).strip().lower(), simular)
    except ihm.ErrorImportacion as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        os.remove(temporal.name)
    logger.info("Importación horas_maquinas por %s: %s", perfil.get("usuario", ""), resultado)
    return resultado


@app.get("/mantenimiento", response_class=HTMLResponse)
def mantenimiento_view(request: Request):
    redirect = _requiere_login(request)
    if redirect is not None:
        return redirect
    return _leer_html(MANTENIMIENTO_PATH)


@app.get("/mantenimiento/ot/{numero}", response_class=HTMLResponse)
def mantenimiento_ot_view(request: Request, numero: str):
    redirect = _requiere_login(request)
    if redirect is not None:
        return redirect
    return _leer_html(MANTENIMIENTO_PATH)


def _requiere_modulo(request: Request, modulo: str):
    perfil = _usuario_autenticado(request)
    if perfil is None:
        raise HTTPException(status_code=401, detail="Sesión no válida")
    if perfil.get("es_desarrollador") or modulo in (perfil.get("modulos", []) or []):
        return perfil
    raise HTTPException(status_code=403, detail="No tiene acceso a este módulo")


def _requiere_panel(request: Request, modulo: str, panel: str):
    perfil = _requiere_modulo(request, modulo)
    paneles = perfil.get("paneles", {}) or {}
    if perfil.get("es_desarrollador") or panel in (paneles.get(modulo, []) or []):
        return perfil
    raise HTTPException(status_code=403, detail="No tiene acceso a este panel")


def _requiere_panel_por_tipo(request: Request, modulo: str, panel: str, tipos):
    perfil = _requiere_panel(request, modulo, panel)
    if str(perfil.get("tipo_usuario", "")).upper() not in {str(tipo).upper() for tipo in tipos}:
        raise HTTPException(status_code=403, detail="Su perfil no tiene habilitada esta operación")
    return perfil


def _requiere_accion(request: Request, modulo: str, panel: str, accion: str):
    perfil = _requiere_panel(request, modulo, panel)
    acciones = perfil.get("acciones", {}) or {}
    permitidas = ((acciones.get(modulo, {}) or {}).get(panel, []) or [])
    if perfil.get("es_desarrollador") or accion in permitidas:
        return perfil
    raise HTTPException(status_code=403, detail="No tiene habilitada esta acción")


def _requiere_accion_por_tipo(request: Request, modulo: str, panel: str, accion: str, tipos):
    perfil = _requiere_accion(request, modulo, panel, accion)
    if str(perfil.get("tipo_usuario", "")).upper() not in {str(tipo).upper() for tipo in tipos}:
        raise HTTPException(status_code=403, detail="Su perfil no tiene habilitada esta operación")
    return perfil


def _requiere_panel_compras(request: Request, panel: str):
    perfil = _usuario_autenticado(request)
    if perfil is None:
        raise HTTPException(status_code=401, detail="Sesión no válida")
    if not perfil.get("es_desarrollador") and "compras" not in (perfil.get("modulos", []) or []):
        raise HTTPException(status_code=403, detail="No tiene acceso a este módulo")
    if perfil.get("es_desarrollador") or panel in ((perfil.get("paneles", {}) or {}).get("compras", []) or []):
        return perfil
    raise HTTPException(status_code=403, detail="No tiene acceso a este panel")


def _requiere_panel_compras_por_tipo(request: Request, panel: str, tipos):
    perfil = _requiere_panel_compras(request, panel)
    if str(perfil.get("tipo_usuario", "")).upper() not in {str(tipo).upper() for tipo in tipos}:
        raise HTTPException(status_code=403, detail="Su perfil no tiene habilitada esta operación")
    return perfil


def _requiere_accion_compras(request: Request, panel: str, accion: str):
    return _requiere_accion(request, "compras", panel, accion)


def _requiere_accion_compras_por_tipo(request: Request, panel: str, accion: str, tipos):
    return _requiere_accion_por_tipo(request, "compras", panel, accion, tipos)


def _puede_visualizar_todas_solicitudes(perfil):
    if str(perfil.get("tipo_usuario", "")).upper() == "ADMINISTRADOR" or perfil.get("es_desarrollador"):
        return True
    acciones = perfil.get("acciones", {}) or {}
    permitidas = ((acciones.get("compras", {}) or {}).get("solicitudes_emitidas", []) or [])
    return "consultar_todas" in permitidas


def normalizar_texto_email(valor, default: str = "") -> str:
    if valor is None:
        texto = default
    else:
        texto = str(valor)
    texto = texto.replace("\xa0", " ")
    texto = texto.replace("\u2007", " ")
    texto = texto.replace("\u202f", " ")
    return unicodedata.normalize("NFC", texto)


def _normalizar_direccion_email(valor: str) -> str:
    texto = normalizar_texto_email(valor).strip()
    if not texto:
        return ""
    direcciones = getaddresses([texto])
    if not direcciones:
        return ""
    nombre, correo = direcciones[0]
    correo = correo.strip()
    if "@" not in correo or "\n" in correo or "\r" in correo:
        return ""
    if nombre:
        return normalizar_texto_email(f"{nombre} <{correo}>")
    return normalizar_texto_email(correo)


def _deduplicar_emails(valores):
    vistos = set()
    salida = []
    for valor in valores or []:
        correo = _normalizar_direccion_email(valor)
        if not correo:
            continue
        clave = correo.casefold()
        if clave in vistos:
            continue
        vistos.add(clave)
        salida.append(correo)
    return salida


def _smtp_config():
    smtp_usuario = _normalizar_direccion_email(os.getenv("SMTP_USER", "").strip())
    smtp_password = os.getenv("SMTP_PASSWORD", "")
    smtp_host = normalizar_texto_email(os.getenv("SMTP_HOST", "smtp.gmail.com")).strip()
    try:
        smtp_port = int(os.getenv("SMTP_PORT", "465"))
    except ValueError:
        smtp_port = 465
    remitente = _normalizar_direccion_email(os.getenv("SMTP_FROM", smtp_usuario).strip())
    return smtp_usuario, smtp_password, smtp_host, smtp_port, remitente


def _variables_en_template(texto: str):
    return sorted(set(EMAIL_VARIABLE_RE.findall(texto or "")))


def _validar_variables_template(asunto: str, cuerpo: str, permitidas):
    usadas = set(_variables_en_template(asunto)) | set(_variables_en_template(cuerpo))
    permitidas_set = set(permitidas or [])
    desconocidas = sorted(usadas - permitidas_set)
    if desconocidas:
        raise ValueError("Variables no permitidas: " + ", ".join(f"{{{{ {v} }}}}" for v in desconocidas))


def _renderizar_texto_template(texto: str, variables: dict, permitidas):
    permitidas_set = set(permitidas or [])

    def reemplazar(match):
        clave = match.group(1)
        if clave not in permitidas_set:
            raise ValueError(f"Variable no permitida: {{{{ {clave} }}}}")
        valor = variables.get(clave, "-")
        return normalizar_texto_email(valor if valor not in (None, "") else "-")

    return normalizar_texto_email(EMAIL_VARIABLE_RE.sub(reemplazar, texto or ""))


def _email_template_fallback(codigo: str):
    cfg = EMAIL_TEMPLATE_DEFINITIONS[codigo]
    return {
        "codigo": codigo,
        "nombre": cfg["nombre"],
        "descripcion": cfg["descripcion"],
        "modulo": cfg["modulo"],
        "asunto_template": cfg["asunto"],
        "cuerpo_template": cfg["cuerpo"],
        "formato": cfg["formato"],
        "asunto_original": cfg["asunto"],
        "cuerpo_original": cfg["cuerpo"],
        "variables_permitidas": cfg["variables"],
        "activo": 1,
        "updated_at": "",
        "updated_by": "",
    }


def _email_template_row_to_dict(fila):
    data = dict(fila)
    data["variables_permitidas"] = parse_json_list(data.get("variables_permitidas"))
    data["activo"] = int(data.get("activo") or 0)
    return data


def _email_template_public(data):
    return {
        "id": data.get("id"),
        "codigo": data.get("codigo"),
        "nombre": data.get("nombre"),
        "descripcion": data.get("descripcion"),
        "modulo": data.get("modulo"),
        "asunto_template": data.get("asunto_template"),
        "cuerpo_template": data.get("cuerpo_template"),
        "formato": data.get("formato") or "texto",
        "asunto_original": data.get("asunto_original"),
        "cuerpo_original": data.get("cuerpo_original"),
        "variables_permitidas": data.get("variables_permitidas") or [],
        "activo": bool(data.get("activo")),
        "updated_at": data.get("updated_at") or "",
        "updated_by": data.get("updated_by") or "",
    }


def _obtener_email_template(codigo: str):
    if codigo not in EMAIL_TEMPLATE_DEFINITIONS:
        raise KeyError(codigo)
    try:
        with get_sqlite_connection() as conn:
            migrar_email_templates(conn)
            fila = conn.execute("SELECT * FROM email_templates WHERE codigo = ?", (codigo,)).fetchone()
            if fila:
                return _email_template_row_to_dict(fila)
            conn.commit()
    except sqlite3.Error:
        logger.exception("Error consultando plantilla de email. codigo=%s", codigo)
    return _email_template_fallback(codigo)


def _email_template_sample_variables(codigo: str):
    muestras = {
        "solicitud_viaje": {
            "viaje_id": 26,
            "solicitante": "Juan Perez",
            "area": "Operaciones",
            "origen": "Taller Palpala",
            "destino": "Susques",
            "fecha_salida": "18/09/2026",
            "fecha_regreso": "19/09/2026",
            "motivo": "Traslado de personal",
        },
        "compra": {
            "numero_solicitud": "SC-00026",
            "solicitante": "Juan Perez",
            "prioridad": "Alta",
            "destino": "Obra Susques",
            "observaciones": "Materiales para mantenimiento preventivo",
        },
        "remito": {
            "tipo": "Remito de Ingreso",
            "numero": "RI-00026",
            "fecha": "18/09/2026",
            "detalle_principal": "Ingreso de insumos varios",
            "total_items": 4,
        },
        "mt_novedad": {
            "novedad_id": 12,
            "objetivo": "M-33 - Zoomilion ZE245E",
            "descripcion": "Pérdida hidráulica en el brazo",
            "prioridad": "URGENTE",
            "reportada_por": "Juan Perez",
            "origen": "App",
            "fecha": "24/11/2026 08:15",
        },
        "mt_reporte_novedades": {
            "reporte_id": 15,
            "cantidad": 3,
            "equipos": 2,
            "urgentes": 1,
            "detalle": "C-28 - Regador\n  · Problemas de embrague\n  · Torre de dirección con juego (URGENTE)\nM-40 - Excavadora\n  · Cilindro del balde pierde aceite",
            "reportada_por": "Juan Perez",
            "origen": "Web",
            "fecha": "25/11/2026 10:45",
        },
        "mt_preventivo": {
            "cantidad": 2,
            "vencidos": 1,
            "proximos": 1,
            "detalle": "- C-28 - DONGFENG · Programado simple · VENCIDO (pasado 22 h)\n- M-26 - Caterpillar 140K · Programado simple · Próximo (faltan 18 h)",
        },
        "mt_ot_revision": {
            "numero": "OT-00012",
            "objetivo": "M-33 - Zoomilion ZE245E",
            "titulo": "Pérdida hidráulica en el brazo",
            "mecanico": "Pedro Gomez",
            "correccion": "Cambio de retenes del cilindro y prueba con carga",
            "horas": "3,5",
        },
    }
    return muestras.get(codigo, {})


def _renderizar_email_template(codigo: str, variables: dict):
    plantilla = _obtener_email_template(codigo)
    permitidas = plantilla["variables_permitidas"]
    asunto_tpl = plantilla["asunto_template"] if plantilla.get("activo") else plantilla["asunto_original"]
    cuerpo_tpl = plantilla["cuerpo_template"] if plantilla.get("activo") else plantilla["cuerpo_original"]
    try:
        _validar_variables_template(asunto_tpl, cuerpo_tpl, permitidas)
        asunto = _renderizar_texto_template(asunto_tpl, variables, permitidas)
        cuerpo = _renderizar_texto_template(cuerpo_tpl, variables, permitidas)
    except Exception:
        logger.exception("Error renderizando plantilla de email; se usa original. codigo=%s", codigo)
        fallback = _email_template_fallback(codigo)
        permitidas = fallback["variables_permitidas"]
        asunto = _renderizar_texto_template(fallback["asunto_template"], variables, permitidas)
        cuerpo = _renderizar_texto_template(fallback["cuerpo_template"], variables, permitidas)
    return {
        "asunto": asunto,
        "cuerpo": cuerpo,
        "formato": plantilla.get("formato") or "texto",
        "template": plantilla,
    }


def _crear_mensaje_email(asunto: str, remitente: str, destinatarios, copias=None, cuerpo: str = "", formato: str = "texto"):
    mensaje = EmailMessage(policy=SMTPUTF8)
    mensaje["Subject"] = normalizar_texto_email(asunto).strip()
    mensaje["From"] = normalizar_texto_email(remitente).strip()
    mensaje["To"] = ", ".join(_deduplicar_emails(destinatarios))
    copias_ok = _deduplicar_emails(copias or [])
    if copias_ok:
        mensaje["Cc"] = ", ".join(copias_ok)
    cuerpo = normalizar_texto_email(cuerpo)
    if str(formato or "").lower() == "html":
        mensaje.set_content(cuerpo, charset="utf-8")
        mensaje.add_alternative(cuerpo, subtype="html", charset="utf-8")
    else:
        mensaje.set_content(cuerpo, charset="utf-8")
    return mensaje


def _registrar_error_email(tipo: str, registro_id, asunto: str, destinatarios, smtp_host: str, smtp_port: int, funcion: str):
    logger.exception(
        "Error enviando email. tipo=%s registro_id=%s asunto=%s destinatarios=%s smtp_host=%s smtp_port=%s funcion=%s",
        tipo,
        registro_id,
        normalizar_texto_email(asunto),
        _deduplicar_emails(destinatarios),
        smtp_host,
        smtp_port,
        funcion,
    )


def _obtener_destinatarios_responsables(conn, modulo: str):
    filas = conn.execute(
        """
        SELECT u.correo, u.nombre_apellido
        FROM responsables_modulo rm
        JOIN usuarios u ON u.id = rm.usuario_id
        WHERE rm.modulo = ?
          AND upper(COALESCE(u.estado, 'ACTIVO')) = 'ACTIVO'
          AND COALESCE(u.bloqueado, 0) = 0
          AND trim(COALESCE(u.correo, '')) <> ''
        ORDER BY u.nombre_apellido, u.correo
        """,
        (modulo,),
    ).fetchall()
    return [dict(fila) for fila in filas]


def _enviar_notificacion_solicitud_compra(responsables, correo_emisor: str, numero_solicitud: str,
                                          solicitante: str, prioridad: str, destino: str,
                                          observaciones: str, pdf_path: str):
    smtp_usuario, smtp_password, smtp_host, smtp_port, remitente = _smtp_config()
    destinatarios = _deduplicar_emails(fila.get("correo", "") for fila in responsables)
    correo_emisor = _normalizar_direccion_email(correo_emisor)
    copias = []
    if correo_emisor and correo_emisor.casefold() not in {correo.casefold() for correo in destinatarios}:
        copias.append(correo_emisor)
    if not (smtp_usuario and smtp_password and remitente and destinatarios):
        return {"enviado": False, "motivo": "SMTP no configurado o sin destinatarios"}
    render = _renderizar_email_template("compra", {
        "numero_solicitud": numero_solicitud,
        "solicitante": solicitante,
        "prioridad": prioridad,
        "destino": destino,
        "observaciones": observaciones,
    })
    mensaje = _crear_mensaje_email(render["asunto"], remitente, destinatarios, copias, render["cuerpo"], render["formato"])
    try:
        with open(pdf_path, "rb") as archivo:
            mensaje.add_attachment(archivo.read(), maintype="application", subtype="pdf", filename=os.path.basename(pdf_path))
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=20) as servidor:
            servidor.login(smtp_usuario, smtp_password)
            servidor.send_message(mensaje)
        return {"enviado": True, "destinatarios": destinatarios, "copias": copias}
    except Exception:
        _registrar_error_email("solicitud_compra", numero_solicitud, render["asunto"], destinatarios + copias, smtp_host, smtp_port, "_enviar_notificacion_solicitud_compra")
        return {"enviado": False, "motivo": "Error al enviar la notificacion"}
def _enviar_notificacion_solicitud_viaje(responsables, correo_emisor: str, viaje_id: int,
                                         solicitante: str, area: str, origen: str, destino: str,
                                         fecha_salida: str, fecha_regreso: str, motivo: str):
    smtp_usuario, smtp_password, smtp_host, smtp_port, remitente = _smtp_config()
    destinatarios = _deduplicar_emails(fila.get("correo", "") for fila in responsables)
    correo_emisor = _normalizar_direccion_email(correo_emisor)
    copias = []
    if correo_emisor and correo_emisor.casefold() not in {correo.casefold() for correo in destinatarios}:
        copias.append(correo_emisor)
    if not (smtp_usuario and smtp_password and remitente and destinatarios):
        return {"enviado": False, "motivo": "SMTP no configurado o sin destinatarios"}
    render = _renderizar_email_template("solicitud_viaje", {
        "viaje_id": viaje_id,
        "solicitante": solicitante,
        "area": area,
        "origen": origen,
        "destino": destino,
        "fecha_salida": fecha_salida,
        "fecha_regreso": fecha_regreso,
        "motivo": motivo,
    })
    mensaje = _crear_mensaje_email(render["asunto"], remitente, destinatarios, copias, render["cuerpo"], render["formato"])
    try:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=20) as servidor:
            servidor.login(smtp_usuario, smtp_password)
            servidor.send_message(mensaje)
        return {"enviado": True, "destinatarios": destinatarios, "copias": copias}
    except Exception:
        _registrar_error_email("solicitud_viaje", viaje_id, render["asunto"], destinatarios + copias, smtp_host, smtp_port, "_enviar_notificacion_solicitud_viaje")
        return {"enviado": False, "motivo": "Error al enviar la notificacion"}
def _enviar_notificacion_remito(responsables, tipo: str, numero: str, fecha: str,
                                detalle_principal: str, total_items: int, pdf_path: str):
    smtp_usuario, smtp_password, smtp_host, smtp_port, remitente = _smtp_config()
    destinatarios = _deduplicar_emails(fila.get("correo", "") for fila in responsables)
    if not (smtp_usuario and smtp_password and remitente and destinatarios):
        return {"enviado": False, "motivo": "SMTP no configurado o sin destinatarios"}
    render = _renderizar_email_template("remito", {
        "tipo": tipo,
        "numero": numero,
        "fecha": fecha,
        "detalle_principal": detalle_principal,
        "total_items": total_items,
    })
    mensaje = _crear_mensaje_email(render["asunto"], remitente, destinatarios, [], render["cuerpo"], render["formato"])
    try:
        with open(pdf_path, "rb") as archivo:
            mensaje.add_attachment(archivo.read(), maintype="application", subtype="pdf", filename=os.path.basename(pdf_path))
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=20) as servidor:
            servidor.login(smtp_usuario, smtp_password)
            servidor.send_message(mensaje)
        return {"enviado": True, "destinatarios": destinatarios}
    except Exception:
        _registrar_error_email("remito", numero, render["asunto"], destinatarios, smtp_host, smtp_port, "_enviar_notificacion_remito")
        return {"enviado": False, "motivo": "Error al enviar la notificacion"}
@app.get("/base_datos", response_class=HTMLResponse)
def base_datos_view(request: Request):
    try:
        _requiere_modulo(request, "base_datos")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(BASE_DATOS_PATH)


def _tablas_base_datos(conn):
    return [
        fila["name"] for fila in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]


@app.get("/base_datos/tablas")
def base_datos_tablas(request: Request):
    _requiere_modulo(request, "base_datos")
    with get_sqlite_connection() as conn:
        tablas = _tablas_base_datos(conn)
        resultado = []
        for tabla in tablas:
            tabla_sql = tabla.replace('"', '""')
            cantidad = conn.execute(f'SELECT COUNT(*) FROM "{tabla_sql}"').fetchone()[0]
            resultado.append({"nombre": tabla, "registros": cantidad})
        return resultado


@app.get("/base_datos/tabla/{tabla}")
def base_datos_tabla(tabla: str, request: Request, pagina: int = 1, limite: int = 100):
    _requiere_modulo(request, "base_datos")
    pagina = max(1, pagina)
    limite = max(1, min(limite, 2000))  # tope de seguridad para no saturar la respuesta
    with get_sqlite_connection() as conn:
        if tabla not in _tablas_base_datos(conn):
            raise HTTPException(status_code=404, detail="Tabla no encontrada")
        tabla_sql = tabla.replace('"', '""')
        columnas = [fila["name"] for fila in conn.execute(f'PRAGMA table_info("{tabla_sql}")').fetchall()]
        total = conn.execute(f'SELECT COUNT(*) FROM "{tabla_sql}"').fetchone()[0]
        total_paginas = max(1, math.ceil(total / limite))
        pagina = min(pagina, total_paginas)
        offset = (pagina - 1) * limite
        filas = []
        cursor = conn.execute(f'SELECT * FROM "{tabla_sql}" LIMIT ? OFFSET ?', (limite, offset))
        for fila in cursor.fetchall():
            registro = dict(fila)
            # Las credenciales y material de autenticación nunca se exponen en una grilla.
            for campo in ("password_hash", "password_cifrada"):
                if campo in registro:
                    registro[campo] = "••••••••"
            filas.append(registro)
        return {
            "tabla": tabla,
            "columnas": columnas,
            "filas": filas,
            "total": total,
            "pagina": pagina,
            "limite": limite,
            "total_paginas": total_paginas,
        }


@app.get("/admin/centros-costos")
def admin_centros_costos(request: Request):
    """Obras para asignar a un supervisor (solo código y nombre)."""
    _requiere_modulo_administracion(request)
    with get_sqlite_connection() as conn:
        return [dict(f) for f in conn.execute("SELECT id, nombre FROM centros_costos WHERE COALESCE(activo, 1) = 1 ORDER BY id")]


@app.get("/admin/roles_funcionales")
def admin_listar_roles(request: Request):
    _requiere_modulo_administracion(request)
    with get_sqlite_connection() as conn:
        return [dict(fila) for fila in conn.execute(
            "SELECT id, nombre, activo FROM roles_funcionales WHERE COALESCE(activo, 1) = 1 ORDER BY nombre"
        ).fetchall()]


@app.get("/admin/usuarios")
def admin_listar_usuarios(request: Request):
    _requiere_modulo_administracion(request)
    with get_sqlite_connection() as conn:
        filas = conn.execute(
            """
            SELECT id, nombre_apellido, dni, legajo, correo, estado, tipo_usuario,
                   modulos_json, paneles_json, acciones_json, bloqueado,
                   intentos_fallidos, password_temporal, ultimo_acceso, created_at
            FROM usuarios ORDER BY nombre_apellido, correo
            """
        ).fetchall()
        return [_admin_usuario_a_dict(conn, fila) for fila in filas]


@app.get("/admin/responsables-modulo")
def admin_listar_responsables_modulo(request: Request):
    _requiere_modulo_administracion(request)
    with get_sqlite_connection() as conn:
        migrar_responsables_modulo(conn)
        filas = conn.execute(
            """
            SELECT rm.modulo, u.id AS usuario_id, u.nombre_apellido, u.correo
            FROM responsables_modulo rm
            JOIN usuarios u ON u.id = rm.usuario_id
            ORDER BY rm.modulo, u.nombre_apellido, u.correo
            """
        ).fetchall()
        return [dict(fila) for fila in filas]


OP_TABS_DEFAULT = {"inicio": True, "nuevo": True, "lista": True, "novedades": True, "mto": True}


def _op_tabs_migrar(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS operador_config (clave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
    conn.execute("INSERT OR IGNORE INTO operador_config (clave, valor) VALUES (?, ?)", ("pestanas_visibles", json.dumps(OP_TABS_DEFAULT)))


def _op_tabs_leer(conn):
    _op_tabs_migrar(conn)
    fila = conn.execute("SELECT valor FROM operador_config WHERE clave = ?", ("pestanas_visibles",)).fetchone()
    try:
        guardado = json.loads(fila[0]) if fila else {}
    except (TypeError, ValueError):
        guardado = {}
    return {k: bool(guardado.get(k, True)) for k in OP_TABS_DEFAULT}


@app.get("/admin/operador/pestanas")
def admin_operador_pestanas(request: Request):
    _requiere_modulo_administracion(request)
    with get_sqlite_connection() as conn:
        return _op_tabs_leer(conn)


@app.put("/admin/operador/pestanas")
def admin_guardar_operador_pestanas(request: Request, payload: dict):
    _requiere_modulo_administracion(request)
    visibles = payload.get("visibles") if isinstance(payload, dict) else None
    if not isinstance(visibles, dict) or any(k not in visibles or not isinstance(visibles[k], bool) for k in OP_TABS_DEFAULT):
        raise HTTPException(status_code=400, detail="Debe indicar el estado de todas las pestañas")
    normalizado = {k: visibles[k] for k in OP_TABS_DEFAULT}
    if not any(normalizado[k] for k in ("inicio", "nuevo", "lista", "novedades")):
        raise HTTPException(status_code=400, detail="Debe quedar visible al menos una pestaña general")
    with get_sqlite_connection() as conn:
        _op_tabs_migrar(conn)
        conn.execute("UPDATE operador_config SET valor = ? WHERE clave = ?", (json.dumps(normalizado), "pestanas_visibles"))
        _registrar_acceso_admin(conn, request, "PESTANAS_OPERADOR_ACTUALIZADAS", json.dumps(normalizado))
        conn.commit()
    return {"ok": True, "visibles": normalizado}


@app.put("/admin/responsables-modulo/{modulo}")
def admin_actualizar_responsables_modulo(modulo: str, request: Request, payload: dict):
    _requiere_modulo_administracion(request)
    modulo = str(modulo or "").strip().lower()
    if modulo not in ALL_MODULES:
        raise HTTPException(status_code=400, detail="Módulo inválido")
    ids = (payload or {}).get("usuario_ids", [])
    if not isinstance(ids, list):
        raise HTTPException(status_code=400, detail="usuario_ids debe ser una lista")
    try:
        ids = sorted({int(usuario_id) for usuario_id in ids})
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="La lista de responsables es inválida")
    with get_sqlite_connection() as conn:
        migrar_responsables_modulo(conn)
        if ids:
            placeholders = ", ".join("?" for _ in ids)
            activos = conn.execute(
                f"SELECT id FROM usuarios WHERE id IN ({placeholders}) AND upper(COALESCE(estado, 'ACTIVO')) = 'ACTIVO' AND COALESCE(bloqueado, 0) = 0",
                ids,
            ).fetchall()
            if len(activos) != len(ids):
                raise HTTPException(status_code=400, detail="Solo se pueden asignar usuarios activos y no bloqueados")
        conn.execute("DELETE FROM responsables_modulo WHERE modulo = ?", (modulo,))
        for usuario_id in ids:
            conn.execute("INSERT INTO responsables_modulo (modulo, usuario_id) VALUES (?, ?)", (modulo, usuario_id))
        _registrar_acceso_admin(conn, request, "RESPONSABLES_MODULO_ACTUALIZADOS", f"modulo={modulo}; total={len(ids)}")
        conn.commit()
    return {"ok": True, "modulo": modulo, "usuario_ids": ids}


@app.get("/admin/email-templates")
def admin_listar_email_templates(request: Request):
    _requiere_modulo_administracion(request)
    with get_sqlite_connection() as conn:
        migrar_email_templates(conn)
        filas = conn.execute("SELECT * FROM email_templates ORDER BY modulo, nombre").fetchall()
        conn.commit()
        return [_email_template_public(_email_template_row_to_dict(fila)) for fila in filas]


@app.get("/admin/email-templates/{codigo}")
def admin_obtener_email_template(codigo: str, request: Request):
    _requiere_modulo_administracion(request)
    codigo = str(codigo or "").strip()
    if codigo not in EMAIL_TEMPLATE_DEFINITIONS:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")
    return _email_template_public(_obtener_email_template(codigo))


@app.post("/admin/email-templates/{codigo}")
def admin_guardar_email_template(codigo: str, request: Request, payload: dict):
    perfil = _requiere_modulo_administracion(request)
    codigo = str(codigo or "").strip()
    if codigo not in EMAIL_TEMPLATE_DEFINITIONS:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")
    actual = _obtener_email_template(codigo)
    datos = dict(payload or {})
    nombre = normalizar_texto_email(datos.get("nombre", actual.get("nombre"))).strip()
    asunto = normalizar_texto_email(datos.get("asunto_template", "")).strip()
    cuerpo = normalizar_texto_email(datos.get("cuerpo_template", "")).strip()
    formato = normalizar_texto_email(datos.get("formato", "texto")).strip().lower() or "texto"
    descripcion = normalizar_texto_email(datos.get("descripcion", actual.get("descripcion", ""))).strip()
    activo = 1 if bool(datos.get("activo", True)) else 0
    if not nombre or not asunto or not cuerpo:
        raise HTTPException(status_code=400, detail="Nombre, asunto y cuerpo son obligatorios")
    if formato not in {"texto", "html"}:
        raise HTTPException(status_code=400, detail="Formato invalido")
    try:
        _validar_variables_template(asunto, cuerpo, actual["variables_permitidas"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    with get_sqlite_connection() as conn:
        migrar_email_templates(conn)
        conn.execute(
            """
            UPDATE email_templates
               SET nombre = ?, descripcion = ?, asunto_template = ?, cuerpo_template = ?,
                   formato = ?, activo = ?, updated_at = datetime('now'), updated_by = ?
             WHERE codigo = ?
            """,
            (nombre, descripcion, asunto, cuerpo, formato, activo, perfil.get("usuario", ""), codigo),
        )
        _registrar_acceso_admin(conn, request, "EMAIL_TEMPLATE_ACTUALIZADA", f"codigo={codigo}")
        conn.commit()
    return {"ok": True, "template": _email_template_public(_obtener_email_template(codigo))}


@app.post("/admin/email-templates/{codigo}/preview")
def admin_preview_email_template(codigo: str, request: Request, payload: dict = None):
    _requiere_modulo_administracion(request)
    codigo = str(codigo or "").strip()
    if codigo not in EMAIL_TEMPLATE_DEFINITIONS:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")
    plantilla = _obtener_email_template(codigo)
    variables = _email_template_sample_variables(codigo)
    if payload:
        asunto_tpl = normalizar_texto_email(payload.get("asunto_template", plantilla["asunto_template"]))
        cuerpo_tpl = normalizar_texto_email(payload.get("cuerpo_template", plantilla["cuerpo_template"]))
        formato = normalizar_texto_email(payload.get("formato", plantilla.get("formato") or "texto"))
        try:
            _validar_variables_template(asunto_tpl, cuerpo_tpl, plantilla["variables_permitidas"])
            asunto = _renderizar_texto_template(asunto_tpl, variables, plantilla["variables_permitidas"])
            cuerpo = _renderizar_texto_template(cuerpo_tpl, variables, plantilla["variables_permitidas"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    else:
        render = _renderizar_email_template(codigo, variables)
        asunto = render["asunto"]
        cuerpo = render["cuerpo"]
        formato = render["formato"]
    smtp_usuario, _smtp_password, _smtp_host, _smtp_port, remitente = _smtp_config()
    return {
        "asunto": asunto,
        "remitente": remitente or smtp_usuario or "notificaciones@ejemplo.com",
        "destinatarios": ["responsable@ejemplo.com"],
        "copias": ["solicitante@ejemplo.com"],
        "cuerpo": cuerpo,
        "formato": formato,
        "variables": variables,
    }


@app.post("/admin/email-templates/{codigo}/restore")
def admin_restaurar_email_template(codigo: str, request: Request):
    perfil = _requiere_modulo_administracion(request)
    codigo = str(codigo or "").strip()
    if codigo not in EMAIL_TEMPLATE_DEFINITIONS:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")
    with get_sqlite_connection() as conn:
        migrar_email_templates(conn)
        conn.execute(
            """
            UPDATE email_templates
               SET asunto_template = asunto_original,
                   cuerpo_template = cuerpo_original,
                   formato = 'texto',
                   activo = 1,
                   updated_at = datetime('now'),
                   updated_by = ?
             WHERE codigo = ?
            """,
            (perfil.get("usuario", ""), codigo),
        )
        _registrar_acceso_admin(conn, request, "EMAIL_TEMPLATE_RESTAURADA", f"codigo={codigo}")
        conn.commit()
    return {"ok": True, "template": _email_template_public(_obtener_email_template(codigo))}


@app.post("/admin/email-templates/{codigo}/toggle")
def admin_toggle_email_template(codigo: str, request: Request, payload: dict = None):
    perfil = _requiere_modulo_administracion(request)
    codigo = str(codigo or "").strip()
    if codigo not in EMAIL_TEMPLATE_DEFINITIONS:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")
    activo = 1 if bool((payload or {}).get("activo")) else 0
    with get_sqlite_connection() as conn:
        migrar_email_templates(conn)
        conn.execute(
            "UPDATE email_templates SET activo = ?, updated_at = datetime('now'), updated_by = ? WHERE codigo = ?",
            (activo, perfil.get("usuario", ""), codigo),
        )
        _registrar_acceso_admin(conn, request, "EMAIL_TEMPLATE_ESTADO", f"codigo={codigo}; activo={activo}")
        conn.commit()
    return {"ok": True, "template": _email_template_public(_obtener_email_template(codigo))}


@app.post("/admin/usuarios")
def admin_crear_usuario_endpoint(request: Request, payload: dict):
    _requiere_modulo_administracion(request)
    datos = dict(payload or {})
    password_temporal = ""
    if not str(datos.get("password", "")):
        password_temporal = secrets.token_urlsafe(9)
        datos["password"] = password_temporal
    resultado = admin_crear_usuario(datos)
    if not resultado.get("ok"):
        raise HTTPException(status_code=400, detail=resultado.get("error", "No se pudo crear el usuario"))
    with get_sqlite_connection() as conn:
        _registrar_acceso_admin(conn, request, "USUARIO_CREADO", f"usuario_id={resultado['id']}")
        conn.commit()
    return {**resultado, "password_temporal": password_temporal}


@app.put("/admin/usuarios/{usuario_id}")
def admin_actualizar_usuario(usuario_id: int, request: Request, payload: dict):
    _requiere_modulo_administracion(request)
    datos = dict(payload or {})
    nombre = str(datos.get("nombre_apellido", "")).strip()
    correo = str(datos.get("correo", "")).strip()
    if not nombre or not correo:
        raise HTTPException(status_code=400, detail="nombre_apellido y correo son obligatorios")
    modulos = datos.get("modulos", []) if isinstance(datos.get("modulos", []), list) else []
    paneles = datos.get("paneles", {}) if isinstance(datos.get("paneles", {}), dict) else {}
    acciones = datos.get("acciones", {}) if isinstance(datos.get("acciones", {}), dict) else {}
    roles = datos.get("roles", []) if isinstance(datos.get("roles", []), list) else []
    try:
        with get_sqlite_connection() as conn:
            existente = conn.execute("SELECT id FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
            if not existente:
                raise HTTPException(status_code=404, detail="Usuario no encontrado")
            campos = [
                "nombre_apellido = ?", "dni = ?", "legajo = ?", "correo = ?", "estado = ?",
                "tipo_usuario = ?", "modulos_json = ?", "paneles_json = ?", "acciones_json = ?",
                "updated_at = datetime('now')",
            ]
            valores = [
                nombre, str(datos.get("dni", "")).strip(), str(datos.get("legajo", "")).strip(), correo,
                str(datos.get("estado", "ACTIVO")).strip().upper() or "ACTIVO",
                str(datos.get("tipo_usuario", "CONSULTOR")).strip().upper() or "CONSULTOR",
                json.dumps(modulos, ensure_ascii=False), json.dumps(paneles, ensure_ascii=False), json.dumps(acciones, ensure_ascii=False),
            ]
            if str(datos.get("password", "")):
                nueva_password = str(datos["password"])
                campos.extend(["password_hash = ?", "password_cifrada = ?", "password_temporal = 0"])
                valores.append(hashlib.sha256(nueva_password.encode("utf-8")).hexdigest())
                valores.append(_cifrar_password(nueva_password))
            valores.append(usuario_id)
            conn.execute(f"UPDATE usuarios SET {', '.join(campos)} WHERE id = ?", valores)
            if str(datos.get("password", "")):
                _sesion_revocar_usuario(conn, usuario_id, "PASSWORD_CAMBIADA")
            if (str(datos.get("estado", "ACTIVO")).strip().upper() or "ACTIVO") != "ACTIVO":
                _sesion_revocar_usuario(conn, usuario_id, "USUARIO_INACTIVO")
            conn.execute("DELETE FROM usuario_roles_funcionales WHERE usuario_id = ?", (usuario_id,))
            for rol_id in roles:
                try:
                    conn.execute("INSERT OR IGNORE INTO usuario_roles_funcionales (usuario_id, rol_id) VALUES (?, ?)", (usuario_id, int(rol_id)))
                except (TypeError, ValueError):
                    continue
            if isinstance(datos.get("centros_costos"), list):
                supervisor_obra.asignar_centros(conn, usuario_id, datos["centros_costos"])
            _registrar_acceso_admin(conn, request, "USUARIO_ACTUALIZADO", f"usuario_id={usuario_id}")
            conn.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="El correo ya está asignado a otro usuario")
    return {"ok": True, "id": usuario_id}


@app.post("/admin/usuarios/{usuario_id}/estado")
def admin_cambiar_estado_usuario(usuario_id: int, request: Request, payload: dict):
    _requiere_modulo_administracion(request)
    estado = str((payload or {}).get("estado", "")).strip().upper()
    if estado not in {"ACTIVO", "INACTIVO"}:
        raise HTTPException(status_code=400, detail="Estado inválido")
    with get_sqlite_connection() as conn:
        cur = conn.execute("UPDATE usuarios SET estado = ?, updated_at = datetime('now') WHERE id = ?", (estado, usuario_id))
        if not cur.rowcount:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        if estado != "ACTIVO":
            _sesion_revocar_usuario(conn, usuario_id, "USUARIO_INACTIVO")
        _registrar_acceso_admin(conn, request, "USUARIO_ESTADO", f"usuario_id={usuario_id}; estado={estado}")
        conn.commit()
    return {"ok": True}


@app.post("/admin/usuarios/{usuario_id}/bloqueo")
def admin_cambiar_bloqueo_usuario(usuario_id: int, request: Request, payload: dict):
    _requiere_modulo_administracion(request)
    bloqueado = 1 if bool((payload or {}).get("bloqueado")) else 0
    with get_sqlite_connection() as conn:
        cur = conn.execute("UPDATE usuarios SET bloqueado = ?, updated_at = datetime('now') WHERE id = ?", (bloqueado, usuario_id))
        if not cur.rowcount:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        if bloqueado:
            _sesion_revocar_usuario(conn, usuario_id, "USUARIO_BLOQUEADO")
        _registrar_acceso_admin(conn, request, "USUARIO_BLOQUEO", f"usuario_id={usuario_id}; bloqueado={bloqueado}")
        conn.commit()
    return {"ok": True}


@app.post("/admin/usuarios/{usuario_id}/reset_password")
def admin_resetear_password(usuario_id: int, request: Request, payload: dict):
    _requiere_modulo_administracion(request)
    password = str((payload or {}).get("password", "")) or secrets.token_urlsafe(9)
    with get_sqlite_connection() as conn:
        cur = conn.execute(
            """UPDATE usuarios SET password_hash = ?, password_cifrada = ?, password_temporal = 1,
               intentos_fallidos = 0, updated_at = datetime('now') WHERE id = ?""",
            (hashlib.sha256(password.encode("utf-8")).hexdigest(), _cifrar_password(password), usuario_id),
        )
        if not cur.rowcount:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        _sesion_revocar_usuario(conn, usuario_id, "PASSWORD_RESTABLECIDA")
        _registrar_acceso_admin(conn, request, "PASSWORD_RESTABLECIDA", f"usuario_id={usuario_id}")
        conn.commit()
    return {"ok": True, "password": password}


@app.get("/admin/usuarios/{usuario_id}/password")
def admin_ver_password(usuario_id: int, request: Request):
    _requiere_modulo_administracion(request)
    with get_sqlite_connection() as conn:
        fila = conn.execute("SELECT password_cifrada FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
        if not fila:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        password = _descifrar_password(fila["password_cifrada"] or "")
        _registrar_acceso_admin(conn, request, "PASSWORD_VISUALIZADA", f"usuario_id={usuario_id}")
        conn.commit()
    if password is None:
        return {
            "password": None,
            "mensaje": "No disponible: la contraseña se fijó antes de habilitar esta función, "
                       "o falta configurar PASSWORD_ENCRYPTION_KEY. Usá 'Restablecer clave' para fijar una nueva.",
        }
    return {"password": password}


@app.get("/admin/accesos")
def admin_listar_accesos(request: Request, limit: int = Query(100, ge=1, le=500)):
    _requiere_modulo_administracion(request)
    with get_sqlite_connection() as conn:
        filas = conn.execute(
            """
            SELECT h.created_at, h.evento, h.username_input, h.detalle, h.ip, u.nombre_apellido
            FROM historial_accesos h LEFT JOIN usuarios u ON u.id = h.usuario_id
            ORDER BY h.id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(fila) for fila in filas]


@app.get("/logout")
def logout(request: Request):
    token = str(request.cookies.get(AUTH_COOKIE_NAME, "")).strip()
    if token:
        try:
            with get_sqlite_connection() as conn:
                _sesion_revocar_token(conn, token, "LOGOUT")
                conn.commit()
        except sqlite3.Error:
            logger.exception("No se pudo revocar la sesión al cerrar sesión")
    response = RedirectResponse("/login", status_code=302)
    response.delete_cookie(AUTH_COOKIE_NAME, path="/")
    response.delete_cookie(LEGACY_AUTH_COOKIE_NAME, path="/")
    return response


@app.get("/", response_class=HTMLResponse)
def menu_principal(request: Request):
    redirect = _requiere_login(request)
    if redirect is not None:
        return redirect
    perfil = _usuario_autenticado(request)
    if _es_supervisor_obra(perfil) and perfil["modulos"] == ["operaciones"]:  # tiene una sola página: entra directo
        return RedirectResponse("/operaciones", status_code=302)
    return _leer_html(MENU_PRINCIPAL_PATH)


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    try:
        perfil = _requiere_modulo(request, "logistica")
        paneles = perfil.get("paneles", {}).get("logistica", []) or []
        if not perfil.get("es_desarrollador") and "dashboard" not in paneles:
            primer_panel = next((panel for panel in CONTINGENCY_PANELS["logistica"] if panel in paneles), None)
            destinos = {
                "solicitud_viaje": "/form",
                "asignar_recursos": "/recursos_form",
                "vehiculos": "/vehiculos_form",
                "personal": "/personal_form",
                "ordenes_salida": "/ordenes_view",
                "gestion_operativa": "/gestion_operativa",
            }
            if primer_panel in destinos:
                return RedirectResponse(destinos[primer_panel], status_code=302)
            raise HTTPException(status_code=403, detail="No tiene paneles de Logística asignados")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(DASHBOARD_PATH)


@app.get("/operaciones", response_class=HTMLResponse)
def operaciones_view(request: Request):
    try:
        perfil = _requiere_modulo(request, "operaciones")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(SUPERVISOR_OBRA_PATH if _es_supervisor_obra(perfil) else OPERACIONES_PATH)


def _parse_op_num(val, default=0.0):
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(" ", "")
    if not s:
        return default
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except (ValueError, TypeError):
        return default


def _parse_op_entero(val, nombre):
    numero = _parse_op_num(val, 0.0)
    if not float(numero).is_integer():
        raise HTTPException(status_code=400, detail=f"{nombre} debe ser un número entero.")
    return int(numero)


@app.get("/operaciones/metadata")
def operaciones_metadata(request: Request):
    _requiere_modulo(request, "operaciones")
    with get_sqlite_connection() as conn:
        return _operaciones_metadata_datos(conn)


def _operaciones_metadata_datos(conn):
    """Catálogos del formulario de partes diarios (escritorio y app de operadores)."""
    # Catalogo completo de equipos; un equipo nuevo puede no tener partes aun.
    v_filas = conn.execute(
        """
        SELECT codigo, marca, modelo, tipo, propiedad, sector
        FROM vehiculos
        WHERE UPPER(TRIM(COALESCE(activo, 'SI'))) <> 'NO'
        ORDER BY codigo ASC
        """
    ).fetchall()
    equipos = []
    for f in v_filas:
        cod = (f["codigo"] or "").strip()
        if not cod:
            continue
        desc_parts = [p for p in [(f["marca"] or "").strip(), (f["modelo"] or "").strip()] if p]
        desc = " ".join(desc_parts) if desc_parts else (f["tipo"] or "").strip()
        display = f"{cod} - {desc}" if desc else cod
        equipos.append({
            "ci": cod,
            "codigo": cod,
            "marca": f["marca"] or "",
            "modelo": f["modelo"] or "",
            "tipo": f["tipo"] or "",
            "propiedad": f["propiedad"] or "",
            "sector": f["sector"] or "",
            "display": display
        })

    equipos.sort(key=lambda x: x["ci"])

    # Maquinistas / Personal activo
    p_filas = conn.execute(
        """
        SELECT legajo, nombre, cuil
        FROM personal
        WHERE UPPER(COALESCE(activo, 'ACTIVO')) = 'ACTIVO'
        ORDER BY nombre ASC
        """
    ).fetchall()
    maquinistas = [{"legajo": f["legajo"] or "", "nombre": f["nombre"] or "", "cuil": f["cuil"] or ""} for f in p_filas]

    # Obras
    obras_set = set()
    for f in conn.execute("SELECT DISTINCT obra FROM horas_maquinas WHERE obra IS NOT NULL AND TRIM(obra) != ''").fetchall():
        obras_set.add(f["obra"].strip())
    for f in conn.execute("SELECT id, nombre FROM centros_costos WHERE COALESCE(activo, 1) = 1 ORDER BY id").fetchall():
        nombre = (f["nombre"] or "").strip()
        if not nombre:
            continue
        obras_set.add(f"{f['id']} - {nombre}" if f["id"] is not None else nombre)
    obras = sorted([o for o in obras_set if o])

    # Proyectos
    proy_set = set()
    for f in conn.execute("SELECT DISTINCT proyecto FROM horas_maquinas WHERE proyecto IS NOT NULL AND TRIM(proyecto) != ''").fetchall():
        proy_set.add(f["proyecto"].strip())
    for f in conn.execute("SELECT id, nombre FROM centros_costos WHERE COALESCE(activo, 1) = 1 ORDER BY id").fetchall():
        nombre = (f["nombre"] or "").strip()
        if not nombre:
            continue
        proy_set.add(f"{f['id']} - {nombre}" if f["id"] is not None else nombre)
    for f in conn.execute("SELECT nombre FROM proyectos WHERE activo = 1").fetchall():
        proy_set.add(f["nombre"].strip())
    proyectos = sorted([p for p in proy_set if p])

    # Clientes importados desde Clientes.xlsx
    clientes = []
    clientes_catalogo = []
    for f in conn.execute(
        "SELECT codigo, razon_social, cuit FROM clientes WHERE TRIM(COALESCE(codigo, '')) != '' ORDER BY codigo"
    ).fetchall():
        codigo = str(f["codigo"] or "").strip()
        razon_social = str(f["razon_social"] or "").strip()
        cuit = str(f["cuit"] or "").strip()
        if codigo and razon_social:
            clientes.append(f"{codigo} - {razon_social}")
            clientes_catalogo.append({
                "codigo": codigo,
                "nombre": razon_social,
                "cuit": cuit,
                "display": f"{codigo} - {razon_social}",
            })

    firmas_supervisores = sorted({
        str(f["firma_parte"] or "").strip()
        for f in conn.execute(
            "SELECT DISTINCT firma_parte FROM horas_maquinas WHERE TRIM(COALESCE(firma_parte, '')) != ''"
        ).fetchall()
        if str(f["firma_parte"] or "").strip()
    }, key=str.lower)

    # Acoplados
    acop_set = set()
    for f in conn.execute("SELECT DISTINCT acoplado FROM horas_maquinas WHERE acoplado IS NOT NULL AND TRIM(acoplado) != ''").fetchall():
        acop_set.add(f["acoplado"].strip())
    for f in conn.execute(f"SELECT codigo FROM vehiculos WHERE (LOWER(tipo) LIKE '%acoplado%' OR LOWER(tipo) LIKE '%semi%' OR LOWER(tipo) LIKE '%trailer%' OR LOWER(tipo) LIKE '%carreton%') AND {VEHICULO_ACTIVO_SQL}").fetchall():
        acop_set.add(f["codigo"].strip())
    inactivos = {f[0] for f in conn.execute(f"SELECT UPPER(TRIM(codigo)) FROM vehiculos WHERE NOT ({VEHICULO_ACTIVO_SQL})")}
    acoplados = sorted([a for a in acop_set if a and a.upper() not in inactivos])

    turnos = ["Día", "Noche"]
    no_programadas = [
        "RM",
        "RED",
        "LOG",
        "MO"
    ]

    return {
        "equipos": equipos,
        "maquinistas": maquinistas,
        "centros_costos": [
            f"{f['id']} - {(f['nombre'] or '').strip()}"
            for f in conn.execute(
                "SELECT id, nombre FROM centros_costos WHERE COALESCE(activo, 1) = 1 ORDER BY id"
            ).fetchall()
            if (f['nombre'] or '').strip()
        ],
        "clientes": clientes,
        "clientes_catalogo": clientes_catalogo,
        "firmas_supervisores": firmas_supervisores,
        "acoplados": acoplados,
        "turnos": turnos,
        "no_programadas_opciones": no_programadas
    }


def _operaciones_centro_costo_id(valor):
    texto = str(valor or "").strip()
    if not texto:
        return None
    try:
        return int(texto.split(" - ", 1)[0].strip())
    except (TypeError, ValueError):
        return None


def _numero_seguimiento_cliente(seguimiento_id):
    return f"SEG-{int(seguimiento_id):04d}"


# --- Seguimiento de Cliente --------------------------------------------------
# Modelo: seguimiento_cc (1) -> Orden_de_compra_cliente (N) -> items_oc_cliente (N).
# El Centro de Costos es la referencia de la obra; no existe una entidad Obra aparte.
# La cabecera, cada OC y cada ítem se guardan por separado para conservar sus IDs.

SEG_ESTADOS = ("En preparación", "En curso", "Finalizado")
SEG_CAMPOS_TEXTO = {
    "cotizacion": ("cotizacion", "Cotización", 500),
    "condiciones_comerciales": ("condiciones_comerciales", "Condiciones comerciales", 500),
    "telefono": ("telefono", "Teléfono", 80),
    "solicitado_por": ("solicitado_por", "Solicitado por", 200),
    "direccion": ("direccion", "Dirección", 300),
    "contacto": ("contacto", "Contacto", 300),
    "disponibilidad": ("disponibilidad", "Disponibilidad", 300),
    "observaciones": ("observaciones", "Observaciones", 2000),
}
SEG_CAMPOS_FECHA = {
    "fecha_alta_servicio": "Fecha alta servicio",
    "fecha_inicio": "Fecha de inicio",
    "fecha_final": "Fecha final",
}
SEG_CENTAVOS = Decimal("0.01")


def _seg_error(detalle, status_code=400):
    return HTTPException(status_code=status_code, detail=detalle)


def _seg_texto(valor, campo, maximo):
    texto = str(valor if valor is not None else "").strip()
    if len(texto) > maximo:
        raise _seg_error(f"{campo}: supera el máximo de {maximo} caracteres.")
    return texto or None


def _seg_fecha(valor, campo):
    texto = str(valor or "").strip()
    if not texto:
        return None
    try:
        datetime.strptime(texto, "%Y-%m-%d")
    except ValueError:
        raise _seg_error(f"{campo}: fecha inválida, use el formato AAAA-MM-DD.")
    return texto


def _seg_decimal(valor, campo, requerido=False, positivo=False):
    if valor is None or str(valor).strip() == "":
        if requerido:
            raise _seg_error(f"{campo}: es obligatorio.")
        return None
    numero = _parse_op_num(valor, None)
    if numero is None or not math.isfinite(numero):
        raise _seg_error(f"{campo}: debe ser un número válido.")
    decimal = Decimal(str(numero))
    if decimal < 0 or (positivo and decimal == 0):
        raise _seg_error(f"{campo}: debe ser {'mayor que cero' if positivo else 'mayor o igual a cero'}.")
    return decimal


def _seg_moneda(valor, requerido=True):
    texto = str(valor or "").strip().upper()
    if not texto:
        if requerido:
            raise _seg_error("Moneda: es obligatoria.")
        return None
    if not re.fullmatch(r"[A-Z]{3}", texto):
        raise _seg_error("Moneda: use un código de 3 letras (por ejemplo ARS, USD, EUR).")
    return texto


def _seg_redondear(valor):
    return float(Decimal(str(valor or 0)).quantize(SEG_CENTAVOS, rounding=ROUND_HALF_UP))


def _seg_total_item(cantidad, precio):
    return (Decimal(str(cantidad)) * Decimal(str(precio))).quantize(SEG_CENTAVOS, rounding=ROUND_HALF_UP)


async def _seg_leer_json(request: Request):
    try:
        payload = await request.json()
    except Exception:
        raise _seg_error("El cuerpo de la solicitud no es un JSON válido.")
    if not isinstance(payload, dict):
        raise _seg_error("El cuerpo de la solicitud debe ser un objeto JSON.")
    return payload


def _seg_ejecutar(operacion):
    """Ejecuta una operación de escritura en una única transacción."""
    conn = get_sqlite_connection()
    try:
        resultado = operacion(conn)
        conn.commit()
        return resultado
    except HTTPException:
        conn.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise _seg_error(f"La operación viola la integridad de los datos: {exc}", 409)
    except sqlite3.Error as exc:
        conn.rollback()
        raise _seg_error(f"Error de base de datos: {exc}", 500)
    finally:
        conn.close()


def _seg_obtener(conn, seguimiento_id):
    fila = conn.execute("SELECT * FROM seguimiento_cc WHERE id = ?", (seguimiento_id,)).fetchone()
    if fila is None:
        raise _seg_error("Seguimiento de cliente no encontrado.", 404)
    return fila


def _seg_obtener_orden(conn, seguimiento_id, orden_id):
    fila = conn.execute(
        "SELECT * FROM Orden_de_compra_cliente WHERE id = ? AND seguimiento_cc_id = ?",
        (orden_id, seguimiento_id),
    ).fetchone()
    if fila is None:
        raise _seg_error("La orden de compra no existe o no pertenece a este seguimiento.", 404)
    return fila


def _seg_obtener_item(conn, orden_id, item_id):
    fila = conn.execute(
        "SELECT * FROM items_oc_cliente WHERE id = ? AND orden_compra_cliente_id = ?",
        (item_id, orden_id),
    ).fetchone()
    if fila is None:
        raise _seg_error("El ítem no existe o no pertenece a esta orden de compra.", 404)
    return fila


def _seg_tocar(conn, seguimiento_id):
    conn.execute(
        "UPDATE seguimiento_cc SET fecha_ultima_actualizacion = CURRENT_TIMESTAMP WHERE id = ?",
        (seguimiento_id,),
    )


def _seg_items_orden(conn, orden_id):
    return [
        dict(fila)
        for fila in conn.execute(
            """
            SELECT id, orden_compra_cliente_id, numero, descripcion, unidad, cantidad,
                   moneda, precio, total, observacion
            FROM items_oc_cliente
            WHERE orden_compra_cliente_id = ?
            ORDER BY numero, id
            """,
            (orden_id,),
        ).fetchall()
    ]


def _seg_orden_payload(conn, orden):
    items = _seg_items_orden(conn, orden["id"])
    moneda_oc = (orden["moneda"] or "").upper()
    total_misma_moneda = sum(
        (Decimal(str(item["total"] or 0)) for item in items if (item["moneda"] or moneda_oc).upper() == moneda_oc),
        Decimal("0"),
    )
    otras_monedas = sorted({(item["moneda"] or "").upper() for item in items} - {moneda_oc, ""})
    return {
        **dict(orden),
        "items": items,
        "cantidad_items": len(items),
        "total_items": _seg_redondear(total_misma_moneda),
        "items_otras_monedas": otras_monedas,
    }


def _seg_ordenes_payload(conn, seguimiento_id):
    ordenes = conn.execute(
        "SELECT * FROM Orden_de_compra_cliente WHERE seguimiento_cc_id = ? ORDER BY numero, id",
        (seguimiento_id,),
    ).fetchall()
    return [_seg_orden_payload(conn, orden) for orden in ordenes]


def _seg_resumen(ordenes):
    """Totales calculados a partir de lo guardado, agrupados por moneda (nunca se mezclan)."""
    por_moneda = {}
    cantidad_items = 0
    for orden in ordenes:
        moneda = (orden["moneda"] or "SIN MONEDA").upper()
        grupo = por_moneda.setdefault(moneda, {"monto_oc": Decimal("0"), "total_items": Decimal("0"), "cantidad_ordenes": 0, "cantidad_items": 0})
        grupo["monto_oc"] += Decimal(str(orden["monto_oc"] or 0))
        grupo["cantidad_ordenes"] += 1
        for item in orden["items"]:
            cantidad_items += 1
            moneda_item = (item["moneda"] or moneda).upper()
            grupo_item = por_moneda.setdefault(moneda_item, {"monto_oc": Decimal("0"), "total_items": Decimal("0"), "cantidad_ordenes": 0, "cantidad_items": 0})
            grupo_item["total_items"] += Decimal(str(item["total"] or 0))
            grupo_item["cantidad_items"] += 1
    return {
        "cantidad_ordenes": len(ordenes),
        "cantidad_items": cantidad_items,
        "por_moneda": [
            {
                "moneda": moneda,
                "monto_oc": _seg_redondear(grupo["monto_oc"]),
                "total_items": _seg_redondear(grupo["total_items"]),
                "diferencia": _seg_redondear(grupo["monto_oc"] - grupo["total_items"]),
                "cantidad_ordenes": grupo["cantidad_ordenes"],
                "cantidad_items": grupo["cantidad_items"],
            }
            for moneda, grupo in sorted(por_moneda.items())
        ],
    }


def _seg_centro_costo_info(conn, centro_costo_id):
    if centro_costo_id is None:
        return None
    fila = conn.execute(
        """
        SELECT id, nombre, activo, cliente_id, proyecto_id, ubicacion, provincia, responsable_id, contrato,
               orden_compra, fecha_inicio, fecha_fin_prevista, estado, moneda, importe_contratado
        FROM centros_costos WHERE id = ?
        """,
        (centro_costo_id,),
    ).fetchone()
    return dict(fila) if fila else None


def _seg_detalle(conn, seguimiento_id):
    seguimiento = _seg_obtener(conn, seguimiento_id)
    ordenes = _seg_ordenes_payload(conn, seguimiento_id)
    centro = _seg_centro_costo_info(conn, seguimiento["centro_costo_id"])
    centro_costo_texto = f"{centro['id']} - {(centro['nombre'] or '').strip()}" if centro else ""
    empresa_texto = ""
    cuit = ""
    codigo_cliente = (seguimiento["cliente_codigo"] or "").strip()
    if codigo_cliente:
        cli = conn.execute(
            "SELECT codigo, razon_social, cuit FROM clientes WHERE codigo = ?", (codigo_cliente,)
        ).fetchone()
        if cli:
            empresa_texto = f"{cli['codigo']} - {cli['razon_social']}"
            cuit = cli["cuit"] or ""
        else:
            empresa_texto = codigo_cliente
    return {
        "seguimiento": {
            **dict(seguimiento),
            "numero_seg": _numero_seguimiento_cliente(seguimiento["id"]),
            "centro_costo_texto": centro_costo_texto,
            "empresa_texto": empresa_texto,
            "cuit": cuit,
        },
        "centro_costo": centro,
        "ordenes": ordenes,
        "resumen": _seg_resumen(ordenes),
    }


def _seg_cabecera_desde_payload(conn, payload):
    """Convierte solo las claves presentes en el payload; las ausentes no se tocan."""
    datos = {}
    if "centro_costo" in payload or "centro_costo_id" in payload:
        valor = payload.get("centro_costo_id", payload.get("centro_costo"))
        texto = str(valor if valor is not None else "").strip()
        if not texto:
            datos["centro_costo_id"] = None
        else:
            centro_id = _operaciones_centro_costo_id(texto)
            if centro_id is None:
                raise _seg_error("Centro de Costos: seleccione un valor de la lista.")
            if conn.execute("SELECT 1 FROM centros_costos WHERE id = ?", (centro_id,)).fetchone() is None:
                raise _seg_error(f"Centro de Costos: no existe el centro {centro_id}.")
            datos["centro_costo_id"] = centro_id
    if "empresa" in payload or "cliente_codigo" in payload:
        valor = payload.get("cliente_codigo", payload.get("empresa"))
        codigo = str(valor or "").split(" - ", 1)[0].strip()
        if codigo and conn.execute("SELECT 1 FROM clientes WHERE codigo = ?", (codigo,)).fetchone() is None:
            raise _seg_error("Empresa: seleccione un cliente existente de la lista.")
        datos["cliente_codigo"] = codigo or None
    for clave, (columna, campo, maximo) in SEG_CAMPOS_TEXTO.items():
        if clave in payload:
            datos[columna] = _seg_texto(payload.get(clave), campo, maximo)
    for clave, campo in SEG_CAMPOS_FECHA.items():
        if clave in payload:
            datos[clave] = _seg_fecha(payload.get(clave), campo)
    if "cantidad_certificados" in payload:
        valor = payload.get("cantidad_certificados")
        try:
            cantidad = int(str(valor).strip() or 0) if valor is not None else 0
        except ValueError:
            raise _seg_error("Cantidad de certificados: debe ser un número entero.")
        if cantidad < 0:
            raise _seg_error("Cantidad de certificados: no puede ser negativa.")
        datos["cantidad_certificados"] = cantidad
    if "estado_seguimiento" in payload:
        estado = str(payload.get("estado_seguimiento") or "").strip() or SEG_ESTADOS[0]
        if estado not in SEG_ESTADOS:
            raise _seg_error(f"Estado: valor no permitido. Opciones: {', '.join(SEG_ESTADOS)}.")
        datos["estado_seguimiento"] = estado
    return datos


def _seg_validar_cabecera(registro):
    # Un Centro de Costos puede tener varios SEG (contratos, ampliaciones o expedientes independientes).
    if registro.get("centro_costo_id") is None:
        raise _seg_error("Centro de Costos: es obligatorio. El seguimiento se vincula a la obra por su Centro de Costos.")
    inicio, final = registro.get("fecha_inicio"), registro.get("fecha_final")
    if inicio and final and final < inicio:
        raise _seg_error(f"La fecha final ({final}) no puede ser anterior a la fecha de inicio ({inicio}).")


def _seg_guardar_cabecera(conn, payload, seguimiento_id=None):
    if "ordenes" in payload:
        raise _seg_error(
            "Las órdenes de compra y sus ítems se guardan individualmente; "
            "recargue la página para usar la versión actual del formulario."
        )
    datos = _seg_cabecera_desde_payload(conn, payload)
    if seguimiento_id is not None:
        actual = dict(_seg_obtener(conn, seguimiento_id))
        _seg_validar_cabecera({**actual, **datos})
        if datos:
            asignaciones = ", ".join(f"{columna} = ?" for columna in datos)
            conn.execute(
                f"UPDATE seguimiento_cc SET {asignaciones}, fecha_ultima_actualizacion = CURRENT_TIMESTAMP WHERE id = ?",
                (*datos.values(), seguimiento_id),
            )
        return seguimiento_id, False
    datos.setdefault("estado_seguimiento", SEG_ESTADOS[0])
    datos.setdefault("cantidad_certificados", 0)
    _seg_validar_cabecera(datos)
    columnas = ", ".join(datos)
    marcadores = ", ".join("?" for _ in datos)
    cursor = conn.execute(
        f"INSERT INTO seguimiento_cc ({columnas}, fecha_ultima_actualizacion) VALUES ({marcadores}, CURRENT_TIMESTAMP)",
        tuple(datos.values()),
    )
    return cursor.lastrowid, True


def _seg_resumen_seguimiento(conn, seguimiento_id):
    return _seg_resumen(_seg_ordenes_payload(conn, seguimiento_id))


def _seg_consolidar_por_moneda(resumenes):
    """Suma los resúmenes de varios SEG agrupando por moneda; nunca mezcla monedas."""
    por_moneda = {}
    for resumen in resumenes:
        for grupo in resumen["por_moneda"]:
            total = por_moneda.setdefault(grupo["moneda"], {"monto_oc": Decimal("0"), "total_items": Decimal("0"), "cantidad_ordenes": 0, "cantidad_items": 0})
            total["monto_oc"] += Decimal(str(grupo["monto_oc"]))
            total["total_items"] += Decimal(str(grupo["total_items"]))
            total["cantidad_ordenes"] += grupo["cantidad_ordenes"]
            total["cantidad_items"] += grupo["cantidad_items"]
    return [
        {
            "moneda": moneda,
            "monto_oc": _seg_redondear(total["monto_oc"]),
            "total_items": _seg_redondear(total["total_items"]),
            "diferencia": _seg_redondear(total["monto_oc"] - total["total_items"]),
            "cantidad_ordenes": total["cantidad_ordenes"],
            "cantidad_items": total["cantidad_items"],
        }
        for moneda, total in sorted(por_moneda.items())
    ]


def _seg_listar(conn, centro_costo_id=None):
    filtro, parametros = ("WHERE s.centro_costo_id = ?", (centro_costo_id,)) if centro_costo_id is not None else ("", ())
    filas = conn.execute(
        f"""
        SELECT s.id, s.fecha_alta_servicio, s.cotizacion, s.estado_seguimiento,
               s.fecha_ultima_actualizacion, s.centro_costo_id, s.cliente_codigo,
               cc.nombre AS centro_costo_nombre, cli.razon_social AS cliente_nombre
        FROM seguimiento_cc s
        LEFT JOIN centros_costos cc ON cc.id = s.centro_costo_id
        LEFT JOIN clientes cli ON cli.codigo = s.cliente_codigo
        {filtro}
        ORDER BY s.id DESC
        """,
        parametros,
    ).fetchall()
    resultado = []
    for fila in filas:
        resumen = _seg_resumen_seguimiento(conn, fila["id"])
        resultado.append({
            **dict(fila),
            "numero_seg": _numero_seguimiento_cliente(fila["id"]),
            "cantidad_ordenes": resumen["cantidad_ordenes"],
            "cantidad_items": resumen["cantidad_items"],
            "importes_por_moneda": resumen["por_moneda"],
        })
    return resultado


@app.get("/operaciones/seguimientos-cliente")
def listar_seguimientos_cliente(request: Request, centro_costo_id: int | None = Query(None)):
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "consultar_seguimientos")
    conn = get_sqlite_connection()
    try:
        return _seg_listar(conn, centro_costo_id)
    finally:
        conn.close()


@app.get("/operaciones/seguimiento-cliente/{seguimiento_id}")
def obtener_seguimiento_cliente(request: Request, seguimiento_id: int):
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "consultar_seguimientos")
    conn = get_sqlite_connection()
    try:
        return _seg_detalle(conn, seguimiento_id)
    finally:
        conn.close()


@app.post("/operaciones/seguimiento-cliente")
async def guardar_seguimiento_cliente(request: Request):
    """Crea un seguimiento o, si se envía seguimiento_id, actualiza solo su cabecera."""
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "editar_seguimiento")
    payload = await _seg_leer_json(request)
    seguimiento_id = payload.get("seguimiento_id")
    if seguimiento_id not in (None, ""):
        try:
            seguimiento_id = int(seguimiento_id)
        except (TypeError, ValueError):
            raise _seg_error("El identificador del seguimiento no es válido.")
    else:
        seguimiento_id = None

    def operacion(conn):
        sid, creado = _seg_guardar_cabecera(conn, payload, seguimiento_id)
        return sid, creado, _seg_detalle(conn, sid)

    sid, creado, detalle = _seg_ejecutar(operacion)
    return {
        "ok": True,
        "creado": creado,
        "seguimiento_id": sid,
        "numero_seg": _numero_seguimiento_cliente(sid),
        "mensaje": f"Seguimiento {_numero_seguimiento_cliente(sid)} {'creado' if creado else 'actualizado'} correctamente.",
        **detalle,
    }


@app.put("/operaciones/seguimiento-cliente/{seguimiento_id}")
async def actualizar_seguimiento_cliente(request: Request, seguimiento_id: int):
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "editar_seguimiento")
    payload = await _seg_leer_json(request)
    payload.pop("seguimiento_id", None)

    def operacion(conn):
        _seg_guardar_cabecera(conn, payload, seguimiento_id)
        return _seg_detalle(conn, seguimiento_id)

    detalle = _seg_ejecutar(operacion)
    return {
        "ok": True,
        "creado": False,
        "seguimiento_id": seguimiento_id,
        "numero_seg": _numero_seguimiento_cliente(seguimiento_id),
        "mensaje": f"Seguimiento {_numero_seguimiento_cliente(seguimiento_id)} actualizado correctamente.",
        **detalle,
    }


def _seg_orden_desde_payload(payload, actual=None):
    datos = {}
    if actual is None or "orden_compra" in payload:
        numero_oc = _seg_texto(payload.get("orden_compra"), "Orden de compra", 100)
        if not numero_oc:
            raise _seg_error("Orden de compra: el número de OC es obligatorio.")
        datos["orden_compra"] = numero_oc
    if actual is None or "revision" in payload:
        datos["revision"] = _seg_texto(payload.get("revision"), "Revisión", 50)
    for clave, campo in (("otorgada", "Fecha de otorgamiento"), ("vencimiento", "Fecha de vencimiento")):
        if actual is None or clave in payload:
            datos[clave] = _seg_fecha(payload.get(clave), campo)
    if actual is None or "moneda" in payload:
        datos["moneda"] = _seg_moneda(payload.get("moneda"))
    if actual is None or "monto_oc" in payload:
        monto = _seg_decimal(payload.get("monto_oc"), "Monto de OC")
        datos["monto_oc"] = float((monto or Decimal("0")).quantize(SEG_CENTAVOS, rounding=ROUND_HALF_UP))
    if actual is None or "observaciones" in payload:
        datos["observaciones"] = _seg_texto(payload.get("observaciones"), "Observaciones", 2000)
    registro = {**(dict(actual) if actual else {}), **datos}
    if registro.get("otorgada") and registro.get("vencimiento") and registro["vencimiento"] < registro["otorgada"]:
        raise _seg_error(
            f"La fecha de vencimiento ({registro['vencimiento']}) no puede ser anterior "
            f"a la de otorgamiento ({registro['otorgada']})."
        )
    return datos, registro


def _seg_validar_oc_unica(conn, seguimiento_id, registro, orden_id=None):
    duplicada = conn.execute(
        """
        SELECT id FROM Orden_de_compra_cliente
        WHERE seguimiento_cc_id = ? AND id != ?
          AND UPPER(TRIM(orden_compra)) = UPPER(TRIM(?))
          AND UPPER(TRIM(COALESCE(revision, ''))) = UPPER(TRIM(COALESCE(?, '')))
        """,
        (seguimiento_id, orden_id or 0, registro["orden_compra"], registro.get("revision")),
    ).fetchone()
    if duplicada is not None:
        raise _seg_error("Ya existe una OC con ese número y revisión en este seguimiento.", 409)


@app.get("/operaciones/seguimiento-cliente/{seguimiento_id}/ordenes")
def listar_ordenes_seguimiento_cliente(request: Request, seguimiento_id: int):
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "consultar_seguimientos")
    conn = get_sqlite_connection()
    try:
        _seg_obtener(conn, seguimiento_id)
        ordenes = _seg_ordenes_payload(conn, seguimiento_id)
        return {"ordenes": ordenes, "resumen": _seg_resumen(ordenes)}
    finally:
        conn.close()


@app.post("/operaciones/seguimiento-cliente/{seguimiento_id}/ordenes")
async def crear_orden_seguimiento_cliente(request: Request, seguimiento_id: int):
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "gestionar_ordenes")
    payload = await _seg_leer_json(request)

    def operacion(conn):
        _seg_obtener(conn, seguimiento_id)
        datos, registro = _seg_orden_desde_payload(payload)
        _seg_validar_oc_unica(conn, seguimiento_id, registro)
        numero = conn.execute(
            "SELECT COALESCE(MAX(numero), 0) + 1 FROM Orden_de_compra_cliente WHERE seguimiento_cc_id = ?",
            (seguimiento_id,),
        ).fetchone()[0]
        columnas = ["seguimiento_cc_id", "numero", *datos]
        cursor = conn.execute(
            f"INSERT INTO Orden_de_compra_cliente ({', '.join(columnas)}) VALUES ({', '.join('?' for _ in columnas)})",
            (seguimiento_id, numero, *datos.values()),
        )
        _seg_tocar(conn, seguimiento_id)
        return cursor.lastrowid, _seg_detalle(conn, seguimiento_id)

    orden_id, detalle = _seg_ejecutar(operacion)
    return {"ok": True, "orden_id": orden_id, "mensaje": "Orden de compra agregada.", **detalle}


@app.put("/operaciones/seguimiento-cliente/{seguimiento_id}/ordenes/{orden_id}")
async def actualizar_orden_seguimiento_cliente(request: Request, seguimiento_id: int, orden_id: int):
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "gestionar_ordenes")
    payload = await _seg_leer_json(request)

    def operacion(conn):
        actual = _seg_obtener_orden(conn, seguimiento_id, orden_id)
        datos, registro = _seg_orden_desde_payload(payload, actual)
        _seg_validar_oc_unica(conn, seguimiento_id, registro, orden_id)
        _cert_validar_cambio_orden(conn, actual, datos)
        if datos:
            conn.execute(
                f"UPDATE Orden_de_compra_cliente SET {', '.join(f'{c} = ?' for c in datos)} WHERE id = ? AND seguimiento_cc_id = ?",
                (*datos.values(), orden_id, seguimiento_id),
            )
            _seg_tocar(conn, seguimiento_id)
        return _seg_detalle(conn, seguimiento_id)

    detalle = _seg_ejecutar(operacion)
    return {"ok": True, "orden_id": orden_id, "mensaje": "Orden de compra actualizada.", **detalle}


@app.delete("/operaciones/seguimiento-cliente/{seguimiento_id}/ordenes/{orden_id}")
def eliminar_orden_seguimiento_cliente(request: Request, seguimiento_id: int, orden_id: int):
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "gestionar_ordenes")

    def operacion(conn):
        orden = _seg_obtener_orden(conn, seguimiento_id, orden_id)
        cantidad_items = conn.execute(
            "SELECT COUNT(*) FROM items_oc_cliente WHERE orden_compra_cliente_id = ?", (orden_id,)
        ).fetchone()[0]
        if cantidad_items:
            raise _seg_error(
                f"La OC {orden['orden_compra'] or orden['numero']} tiene {cantidad_items} ítem(s). "
                "Elimínelos o muévalos a otra OC antes de eliminarla.",
                409,
            )
        _cert_liberar_borradores(conn, "orden_compra_cliente_id", orden_id, f"La OC {orden['orden_compra'] or orden['numero']}")
        conn.execute(
            "DELETE FROM Orden_de_compra_cliente WHERE id = ? AND seguimiento_cc_id = ?",
            (orden_id, seguimiento_id),
        )
        _seg_tocar(conn, seguimiento_id)
        return _seg_detalle(conn, seguimiento_id)

    detalle = _seg_ejecutar(operacion)
    return {"ok": True, "mensaje": "Orden de compra eliminada.", **detalle}


def _seg_item_desde_payload(payload, orden, actual=None):
    datos = {}
    if actual is None or "descripcion" in payload:
        descripcion = _seg_texto(payload.get("descripcion"), "Descripción", 500)
        if not descripcion:
            raise _seg_error("Descripción: es obligatoria.")
        datos["descripcion"] = descripcion
    if actual is None or "unidad" in payload:
        datos["unidad"] = _seg_texto(payload.get("unidad"), "Unidad", 30)
    if actual is None or "moneda" in payload:
        datos["moneda"] = _seg_moneda(payload.get("moneda"), requerido=False) or _seg_moneda(orden["moneda"], requerido=False)
    if actual is None or "observacion" in payload:
        datos["observacion"] = _seg_texto(payload.get("observacion"), "Observación", 1000)
    cantidad = _seg_decimal(payload.get("cantidad"), "Cantidad", requerido=True, positivo=True) \
        if actual is None or "cantidad" in payload else Decimal(str(actual["cantidad"] or 0))
    precio = _seg_decimal(payload.get("precio"), "Precio unitario", requerido=True) \
        if actual is None or "precio" in payload else Decimal(str(actual["precio"] or 0))
    datos["cantidad"] = float(cantidad)
    datos["precio"] = float(precio)
    # El total siempre lo calcula el servidor; se ignora cualquier total enviado por el cliente.
    datos["total"] = float(_seg_total_item(cantidad, precio))
    return datos


@app.get("/operaciones/seguimiento-cliente/{seguimiento_id}/ordenes/{orden_id}/items")
def listar_items_orden_seguimiento_cliente(request: Request, seguimiento_id: int, orden_id: int):
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "consultar_seguimientos")
    conn = get_sqlite_connection()
    try:
        orden = _seg_obtener_orden(conn, seguimiento_id, orden_id)
        return _seg_orden_payload(conn, orden)
    finally:
        conn.close()


@app.post("/operaciones/seguimiento-cliente/{seguimiento_id}/ordenes/{orden_id}/items")
async def crear_item_orden_seguimiento_cliente(request: Request, seguimiento_id: int, orden_id: int):
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "gestionar_items")
    payload = await _seg_leer_json(request)

    def operacion(conn):
        orden = _seg_obtener_orden(conn, seguimiento_id, orden_id)
        datos = _seg_item_desde_payload(payload, orden)
        numero = conn.execute(
            "SELECT COALESCE(MAX(numero), 0) + 1 FROM items_oc_cliente WHERE orden_compra_cliente_id = ?",
            (orden_id,),
        ).fetchone()[0]
        columnas = ["orden_compra_cliente_id", "numero", *datos]
        cursor = conn.execute(
            f"INSERT INTO items_oc_cliente ({', '.join(columnas)}) VALUES ({', '.join('?' for _ in columnas)})",
            (orden_id, numero, *datos.values()),
        )
        _seg_tocar(conn, seguimiento_id)
        return cursor.lastrowid, _seg_detalle(conn, seguimiento_id)

    item_id, detalle = _seg_ejecutar(operacion)
    return {"ok": True, "item_id": item_id, "orden_id": orden_id, "mensaje": "Ítem agregado.", **detalle}


@app.put("/operaciones/seguimiento-cliente/{seguimiento_id}/ordenes/{orden_id}/items/{item_id}")
async def actualizar_item_orden_seguimiento_cliente(request: Request, seguimiento_id: int, orden_id: int, item_id: int):
    """Actualiza un ítem. Con orden_compra_cliente_id lo mueve a otra OC del mismo seguimiento."""
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "gestionar_items")
    payload = await _seg_leer_json(request)

    def operacion(conn):
        orden = _seg_obtener_orden(conn, seguimiento_id, orden_id)
        actual = _seg_obtener_item(conn, orden_id, item_id)
        destino_id = orden_id
        if payload.get("orden_compra_cliente_id") not in (None, ""):
            try:
                destino_id = int(payload["orden_compra_cliente_id"])
            except (TypeError, ValueError):
                raise _seg_error("La OC de destino no es válida.")
        destino = orden if destino_id == orden_id else _seg_obtener_orden(conn, seguimiento_id, destino_id)
        datos = _seg_item_desde_payload(payload, destino, actual)
        if destino_id != orden_id:
            datos["orden_compra_cliente_id"] = destino_id
        _cert_validar_cambio_item(conn, actual, datos)
        if destino_id != orden_id:
            datos["numero"] = conn.execute(
                "SELECT COALESCE(MAX(numero), 0) + 1 FROM items_oc_cliente WHERE orden_compra_cliente_id = ?",
                (destino_id,),
            ).fetchone()[0]
        conn.execute(
            f"UPDATE items_oc_cliente SET {', '.join(f'{c} = ?' for c in datos)} WHERE id = ? AND orden_compra_cliente_id = ?",
            (*datos.values(), item_id, orden_id),
        )
        _seg_tocar(conn, seguimiento_id)
        return destino_id, _seg_detalle(conn, seguimiento_id)

    destino_id, detalle = _seg_ejecutar(operacion)
    mensaje = "Ítem actualizado." if destino_id == orden_id else "Ítem actualizado y movido a la OC seleccionada."
    return {"ok": True, "item_id": item_id, "orden_id": destino_id, "mensaje": mensaje, **detalle}


@app.delete("/operaciones/seguimiento-cliente/{seguimiento_id}/ordenes/{orden_id}/items/{item_id}")
def eliminar_item_orden_seguimiento_cliente(request: Request, seguimiento_id: int, orden_id: int, item_id: int):
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "gestionar_items")

    def operacion(conn):
        _seg_obtener_orden(conn, seguimiento_id, orden_id)
        item = _seg_obtener_item(conn, orden_id, item_id)
        _cert_liberar_borradores(conn, "item_oc_cliente_id", item_id, f"El ítem {item['numero']}")
        conn.execute(
            "DELETE FROM items_oc_cliente WHERE id = ? AND orden_compra_cliente_id = ?",
            (item_id, orden_id),
        )
        _seg_tocar(conn, seguimiento_id)
        return _seg_detalle(conn, seguimiento_id)

    detalle = _seg_ejecutar(operacion)
    return {"ok": True, "orden_id": orden_id, "mensaje": "Ítem eliminado.", **detalle}


@app.get("/operaciones/centros-costos/{id_centro}/seguimientos")
@app.get("/api/operaciones/centros-costos/{id_centro}/seguimientos")
def consolidado_seguimientos_centro_costo(request: Request, id_centro: int):
    """Vista consolidada (solo lectura) de los SEG de un Centro de Costos, con totales por moneda."""
    _requiere_accion(request, "operaciones", "seguimiento_cliente", "consultar_seguimientos")
    conn = get_sqlite_connection()
    try:
        centro = _seg_centro_costo_info(conn, id_centro)
        if centro is None:
            raise _seg_error("Centro de Costos no encontrado.", 404)
        seguimientos = _seg_listar(conn, id_centro)
    finally:
        conn.close()
    resumenes = [{"por_moneda": seg["importes_por_moneda"]} for seg in seguimientos]
    return {
        "centro_costo": centro,
        "seguimientos": seguimientos,
        "consolidado": {
            "cantidad_seguimientos": len(seguimientos),
            "cantidad_ordenes": sum(seg["cantidad_ordenes"] for seg in seguimientos),
            "cantidad_items": sum(seg["cantidad_items"] for seg in seguimientos),
            "por_moneda": _seg_consolidar_por_moneda(resumenes),
        },
    }


# ============================================================================
# Certificados de cliente
# ----------------------------------------------------------------------------
# Un certificado pertenece a un SEG y, si su alcance es "OC", a una OC concreta.
# Cada importe se registra en líneas contra su OC (y su ítem en modalidad ITEMS),
# de modo que certificados por OC y por SEG consumen el mismo saldo y nunca se
# cuenta dos veces el mismo avance. Solo los certificados EMITIDOS computan.
# Todos los importes se calculan aquí con Decimal; el cliente solo envía datos de carga.
# ============================================================================

CERT_MODULO = "operaciones"
CERT_PANEL = "seguimiento_cliente"
# Acciones que exigen un usuario nominal con el permiso asignado explícitamente
# (no alcanza con la cuenta de contingencia ni con el perfil de desarrollador).
CERT_ACCIONES_NOMINALES = {
    "emitir_certificado", "anular_certificado", "autorizar_exceso", "cambiar_modalidad",
    "configurar_reajuste", "cargar_indices", "incorporar_historico",
}
CERT_MODALIDADES = ("ITEMS", "GLOBAL")
CERT_TIPOS = ("PARCIAL", "FINAL")
CERT_ALCANCES = ("OC", "SEG")
CERT_CONCEPTOS_DESCUENTO = ("RECUPERO_ANTICIPO", "FONDO_REPARO", "MULTA", "OTRO")
CERT_CANTIDAD = Decimal("0.0001")
CERT_MIN_JUSTIFICACION = 20
CERT_MIN_MOTIVO_ANULACION = 10
CERT_DOC_DIR = os.path.join(DATA_DIR, "Doc_Certificados")
# Verificación pública: sin URL configurada los PDF se emiten sin QR (el código impreso sigue sirviendo para consultar).
CERT_URL_VERIFICACION = os.getenv("CERT_URL_VERIFICACION", "").strip().rstrip("/")
# Con un proxy de confianza delante (Render) la IP del cliente se toma de X-Forwarded-For; si no, de la conexión.
CERT_VERIFICACION_PROXY = os.getenv("CERT_VERIFICACION_PROXY", "").strip().lower() in ("1", "true", "si", "sí")
CERT_MESES = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
              "Septiembre", "Octubre", "Noviembre", "Diciembre")
CERT_CERO = Decimal("0")


def _cert_tiene_accion_nominal(perfil, accion):
    if (perfil or {}).get("origen") != "usuarios":
        return False
    if CERT_MODULO not in (perfil.get("modulos") or []):
        return False
    if CERT_PANEL not in ((perfil.get("paneles") or {}).get(CERT_MODULO) or []):
        return False
    return accion in (((perfil.get("acciones") or {}).get(CERT_MODULO) or {}).get(CERT_PANEL) or [])


def _cert_requiere(request: Request, accion: str):
    perfil = _usuario_autenticado(request)
    if perfil is None:
        raise HTTPException(status_code=401, detail="Sesión no válida")
    if accion not in CERT_ACCIONES_NOMINALES:
        return _requiere_accion(request, CERT_MODULO, CERT_PANEL, accion)
    if not _cert_tiene_accion_nominal(perfil, accion):
        raise HTTPException(
            status_code=403,
            detail=f"Esta operación requiere un usuario nominal con el permiso '{accion}' en Seguimiento de Cliente.",
        )
    return perfil


def _cert_dec(valor):
    return Decimal(str(valor if valor is not None else 0))


def _cert_cent(valor):
    return Decimal(valor).quantize(SEG_CENTAVOS, rounding=ROUND_HALF_UP)


def _cert_cant(valor):
    return Decimal(valor).quantize(CERT_CANTIDAD, rounding=ROUND_HALF_UP)


def _cert_hay(datos, clave):
    return isinstance(datos, dict) and datos.get(clave) not in (None, "")


def _cert_json(valor):
    """Convierte Decimal a float (recursivo) para respuestas y JSON persistidos."""
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, dict):
        return {k: _cert_json(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_cert_json(v) for v in valor]
    return valor


def _cert_opcion(valor, opciones, campo):
    texto = str(valor or "").strip().upper()
    if texto not in opciones:
        raise _seg_error(f"{campo}: valor no permitido. Opciones: {', '.join(opciones)}.")
    return texto


def _cert_id(valor, campo):
    if valor in (None, ""):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        raise _seg_error(f"{campo}: identificador inválido.")


def _cert_numero_texto(seguimiento_id, numero):
    if numero is None:
        return None
    return f"{_numero_seguimiento_cliente(seguimiento_id)}-CERT-{int(numero):03d}"


def _cert_evento(conn, seguimiento_id, certificado_id, evento, usuario, detalle=None):
    conn.execute(
        """
        INSERT INTO certificados_cliente_eventos (seguimiento_cc_id, certificado_id, evento, usuario, fecha, detalle_json)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            seguimiento_id, certificado_id, evento, usuario or "desconocido", fecha_actual_iso(),
            json.dumps(_cert_json(detalle), ensure_ascii=False, default=str) if detalle else None,
        ),
    )


def _cert_ejecutar(operacion):
    """Escritura en una transacción BEGIN IMMEDIATE: serializa cálculo de saldos y numeración."""
    conn = get_sqlite_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        resultado = operacion(conn)
        conn.commit()
        return resultado
    except HTTPException:
        conn.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise _seg_error(f"La operación viola la integridad de los certificados: {exc}", 409)
    except sqlite3.Error as exc:
        conn.rollback()
        raise _seg_error(f"Error de base de datos: {exc}", 500)
    finally:
        conn.close()


async def _cert_leer_json_opcional(request: Request):
    cuerpo = await request.body()
    if not cuerpo.strip():
        return {}
    return await _seg_leer_json(request)


# ---------------------------------------------------------------------------
# Lectura de OC, ítems y acumulados
# ---------------------------------------------------------------------------

def _cert_ordenes(conn, seguimiento_id):
    ordenes = {}
    for orden in conn.execute(
        "SELECT * FROM Orden_de_compra_cliente WHERE seguimiento_cc_id = ? ORDER BY numero, id", (seguimiento_id,)
    ).fetchall():
        items = conn.execute(
            "SELECT * FROM items_oc_cliente WHERE orden_compra_cliente_id = ? ORDER BY numero, id", (orden["id"],)
        ).fetchall()
        ordenes[orden["id"]] = {"orden": orden, "moneda": (orden["moneda"] or "").strip().upper(), "items": items}
    return ordenes


def _cert_moneda_item(item, moneda_orden):
    return (item["moneda"] or "").strip().upper() or moneda_orden


def _cert_etiqueta_oc(orden):
    texto = f"OC {orden['orden_compra'] or orden['numero']}"
    return f"{texto} {orden['revision']}" if orden["revision"] else texto


def _cert_acumulados(conn, seguimiento_id):
    """Acumulados válidos (solo EMITIDO) por OC y por ítem. Las sumas se hacen con Decimal, no con SUM de SQL."""
    filas = conn.execute(
        """
        SELECT l.orden_compra_cliente_id, l.item_oc_cliente_id, l.cantidad_periodo, l.importe_periodo, c.tipo, c.numero
        FROM certificados_cliente_lineas l
        JOIN certificados_cliente c ON c.id = l.certificado_id
        WHERE c.seguimiento_cc_id = ? AND c.estado = 'EMITIDO'
        """,
        (seguimiento_id,),
    ).fetchall()
    por_oc, por_item, cerradas = {}, {}, {}
    for fila in filas:
        orden_id = fila["orden_compra_cliente_id"]
        por_oc[orden_id] = por_oc.get(orden_id, CERT_CERO) + _cert_dec(fila["importe_periodo"])
        if fila["item_oc_cliente_id"] is not None:
            cantidad, importe = por_item.get(fila["item_oc_cliente_id"], (CERT_CERO, CERT_CERO))
            por_item[fila["item_oc_cliente_id"]] = (
                cantidad + _cert_dec(fila["cantidad_periodo"]),
                importe + _cert_dec(fila["importe_periodo"]),
            )
        if fila["tipo"] == "FINAL":
            cerradas[orden_id] = fila["numero"]
    inicial = _rj_saldo_inicial(conn, seguimiento_id)
    for orden_id, base in inicial["oc"].items():
        por_oc[orden_id] = por_oc.get(orden_id, CERT_CERO) + base
    for item_id, (cantidad_inicial, importe_inicial) in inicial["item"].items():
        cantidad, importe = por_item.get(item_id, (CERT_CERO, CERT_CERO))
        por_item[item_id] = (cantidad + cantidad_inicial, importe + importe_inicial)
    return {"oc": por_oc, "item": por_item, "cerradas": cerradas}


# ---------------------------------------------------------------------------
# Cálculo de líneas
# ---------------------------------------------------------------------------

def _cert_lineas_items(ordenes, alcance_ocs, acumulados, tipo, entradas):
    items = {}
    for orden_id in alcance_ocs:
        datos = ordenes[orden_id]
        etiqueta_oc = _cert_etiqueta_oc(datos["orden"])
        if not datos["items"]:
            raise _seg_error(f"La {etiqueta_oc} no tiene ítems; no puede certificarse por ítems.")
        total_items = CERT_CERO
        for item in datos["items"]:
            if _cert_moneda_item(item, datos["moneda"]) != datos["moneda"]:
                raise _seg_error(f"La {etiqueta_oc} tiene ítems en otra moneda; corríjala antes de certificar por ítems.")
            total_items += _cert_dec(item["total"])
            items[item["id"]] = (orden_id, item)
        monto_oc = _cert_cent(_cert_dec(datos["orden"]["monto_oc"]))
        if _cert_cent(total_items) != monto_oc:
            raise _seg_error(
                f"La suma de los ítems de la {etiqueta_oc} ({_cert_cent(total_items)}) no coincide con el monto de la OC "
                f"({monto_oc}). Concílielos antes de certificar por ítems."
            )

    pedidos = {}
    for entrada in entradas:
        if not isinstance(entrada, dict):
            raise _seg_error("Cada línea debe ser un objeto.")
        item_id = _cert_id(entrada.get("item_oc_cliente_id"), "Ítem")
        if item_id not in items:
            raise _seg_error(f"El ítem {item_id} no pertenece al alcance del certificado o su OC está cerrada.")
        if item_id in pedidos:
            raise _seg_error(f"El ítem {item_id} está repetido en el certificado.")
        pedidos[item_id] = entrada

    lineas = []
    for item_id, (orden_id, item) in items.items():
        entrada = pedidos.get(item_id, {})
        etiqueta = f"Ítem {item['numero']} ({item['descripcion'] or ''})"
        contratada = _cert_dec(item["cantidad"])
        precio = _cert_dec(item["precio"])
        base = _cert_cent(_cert_dec(item["total"]))
        cantidad_anterior, importe_anterior = acumulados["item"].get(item_id, (CERT_CERO, CERT_CERO))
        final_ingresado = None
        if tipo == "PARCIAL":
            if _cert_hay(entrada, "cantidad_periodo"):
                periodo = _seg_decimal(entrada["cantidad_periodo"], f"{etiqueta}: cantidad del período")
            elif _cert_hay(entrada, "porcentaje_periodo"):
                periodo = contratada * _seg_decimal(entrada["porcentaje_periodo"], f"{etiqueta}: porcentaje del período") / 100
            else:
                periodo = CERT_CERO
            periodo = _cert_cant(periodo)
        else:
            if _cert_hay(entrada, "cantidad_final"):
                final = _seg_decimal(entrada["cantidad_final"], f"{etiqueta}: cantidad final")
            elif _cert_hay(entrada, "porcentaje_final"):
                final = contratada * _seg_decimal(entrada["porcentaje_final"], f"{etiqueta}: porcentaje final") / 100
            elif _cert_hay(entrada, "cantidad_periodo"):
                final = cantidad_anterior + _seg_decimal(entrada["cantidad_periodo"], f"{etiqueta}: cantidad del período")
            else:
                final = None
            if final is not None:
                final = _cert_cant(final)
                final_ingresado = final
            else:
                final = cantidad_anterior
            if final < cantidad_anterior:
                raise _seg_error(
                    f"{etiqueta}: la cantidad final ({final}) es menor que la ya certificada ({cantidad_anterior})."
                )
            periodo = final - cantidad_anterior
        acumulada = cantidad_anterior + periodo
        # El importe acumulado se recalcula desde la cantidad acumulada; al completar el ítem se usa su total exacto.
        importe_acumulado = base if acumulada == contratada else _cert_cent(acumulada * precio)
        importe_periodo = importe_acumulado - importe_anterior
        if importe_periodo < 0:
            raise _seg_error(f"{etiqueta}: el importe del período resulta negativo; revise los certificados anteriores.")
        lineas.append({
            "orden_compra_cliente_id": orden_id,
            "item_oc_cliente_id": item_id,
            "orden_compra": ordenes[orden_id]["orden"]["orden_compra"],
            "item_numero": item["numero"],
            "descripcion": item["descripcion"],
            "unidad": item["unidad"],
            "precio_unitario": precio,
            "cantidad_contratada": contratada,
            "base_linea": base,
            "cantidad_anterior": cantidad_anterior,
            "cantidad_periodo": periodo,
            "cantidad_acumulada": acumulada,
            "importe_anterior": importe_anterior,
            "importe_periodo": importe_periodo,
            "importe_acumulado": importe_acumulado,
            "valor_final_ingresado": final_ingresado,
            "exceso_importe": max(CERT_CERO, importe_acumulado - max(base, importe_anterior)),
            "observacion": _seg_texto(entrada.get("observacion"), f"{etiqueta}: observación", 500),
        })
    return lineas


def _cert_distribuir(ordenes, alcance_ocs, acumulados, tipo, entrada):
    """Reparte un importe total entre las OC del alcance en proporción a su saldo (método del mayor resto)."""
    clave = "importe_total_periodo" if tipo == "PARCIAL" else "importe_final_total"
    if not _cert_hay(entrada, clave):
        return {}
    total = _cert_cent(_seg_decimal(entrada.get(clave), "Importe total"))
    anteriores = {oid: acumulados["oc"].get(oid, CERT_CERO) for oid in alcance_ocs}
    if tipo == "FINAL":
        anterior_total = sum(anteriores.values(), CERT_CERO)
        if total < anterior_total:
            raise _seg_error(f"El importe final ({total}) es menor que lo ya certificado ({anterior_total}).")
        total -= anterior_total
    saldos = {
        oid: max(CERT_CERO, _cert_cent(_cert_dec(ordenes[oid]["orden"]["monto_oc"])) - anteriores[oid])
        for oid in alcance_ocs
    }
    saldo_total = sum(saldos.values(), CERT_CERO)
    if total > saldo_total:
        raise _seg_error(
            f"El importe ({total}) supera el saldo disponible ({saldo_total}). "
            "Para registrar un exceso, distribúyalo manualmente por OC."
        )
    centavos = int(total * 100)
    pesos = {oid: int(saldos[oid] * 100) for oid in alcance_ocs}
    peso_total = sum(pesos.values())
    asignado = {oid: (centavos * pesos[oid] // peso_total) if peso_total else 0 for oid in alcance_ocs}
    resto = centavos - sum(asignado.values())
    orden_resto = sorted(
        alcance_ocs,
        key=lambda oid: (-((centavos * pesos[oid]) % peso_total) if peso_total else 0, alcance_ocs.index(oid)),
    )
    for oid in orden_resto[:resto]:
        asignado[oid] += 1
    if tipo == "PARCIAL":
        return {oid: {"importe_periodo": Decimal(asignado[oid]) / 100} for oid in alcance_ocs}
    return {oid: {"importe_final": anteriores[oid] + Decimal(asignado[oid]) / 100} for oid in alcance_ocs}


def _cert_lineas_global(ordenes, alcance_ocs, acumulados, tipo, entradas, entrada_general):
    pedidos = {}
    for entrada in entradas:
        if not isinstance(entrada, dict):
            raise _seg_error("Cada línea debe ser un objeto.")
        orden_id = _cert_id(entrada.get("orden_compra_cliente_id"), "OC")
        if orden_id is None and len(alcance_ocs) == 1:
            orden_id = alcance_ocs[0]
        if orden_id not in alcance_ocs:
            raise _seg_error(f"La OC {orden_id} no pertenece al alcance del certificado o está cerrada.")
        if orden_id in pedidos:
            raise _seg_error(f"La OC {orden_id} está repetida en el certificado.")
        pedidos[orden_id] = entrada
    if not pedidos:
        pedidos = _cert_distribuir(ordenes, alcance_ocs, acumulados, tipo, entrada_general)

    lineas = []
    for orden_id in alcance_ocs:
        orden = ordenes[orden_id]["orden"]
        entrada = pedidos.get(orden_id, {})
        etiqueta = _cert_etiqueta_oc(orden)
        base = _cert_cent(_cert_dec(orden["monto_oc"]))
        anterior = acumulados["oc"].get(orden_id, CERT_CERO)
        final_ingresado = None
        if tipo == "PARCIAL":
            if _cert_hay(entrada, "importe_periodo"):
                periodo = _seg_decimal(entrada["importe_periodo"], f"{etiqueta}: importe del período")
            elif _cert_hay(entrada, "porcentaje_periodo"):
                periodo = base * _seg_decimal(entrada["porcentaje_periodo"], f"{etiqueta}: porcentaje del período") / 100
            else:
                periodo = CERT_CERO
            periodo = _cert_cent(periodo)
        else:
            if _cert_hay(entrada, "importe_final"):
                final = _seg_decimal(entrada["importe_final"], f"{etiqueta}: importe final")
            elif _cert_hay(entrada, "porcentaje_final"):
                final = base * _seg_decimal(entrada["porcentaje_final"], f"{etiqueta}: porcentaje final") / 100
            elif _cert_hay(entrada, "importe_periodo"):
                final = anterior + _seg_decimal(entrada["importe_periodo"], f"{etiqueta}: importe del período")
            else:
                final = None
            if final is not None:
                final = _cert_cent(final)
                final_ingresado = final
            else:
                final = anterior
            if final < anterior:
                raise _seg_error(f"{etiqueta}: el importe final ({final}) es menor que lo ya certificado ({anterior}).")
            periodo = final - anterior
        acumulado = anterior + periodo
        lineas.append({
            "orden_compra_cliente_id": orden_id,
            "item_oc_cliente_id": None,
            "orden_compra": orden["orden_compra"],
            "item_numero": orden["numero"],
            "descripcion": f"Monto global {etiqueta}",
            "unidad": "Gl",
            "precio_unitario": None,
            "cantidad_contratada": None,
            "base_linea": base,
            "cantidad_anterior": None,
            "cantidad_periodo": None,
            "cantidad_acumulada": None,
            "importe_anterior": anterior,
            "importe_periodo": periodo,
            "importe_acumulado": acumulado,
            "valor_final_ingresado": final_ingresado,
            "exceso_importe": max(CERT_CERO, acumulado - max(base, anterior)),
            "observacion": _seg_texto(entrada.get("observacion"), f"{etiqueta}: observación", 500),
        })
    return lineas


def _cert_descuentos(valor, bases=None):
    if valor in (None, ""):
        return []
    if not isinstance(valor, list):
        raise _seg_error("Descuentos: debe enviarse una lista.")
    descuentos = []
    for descuento in valor:
        if not isinstance(descuento, dict):
            raise _seg_error("Cada descuento debe ser un objeto.")
        concepto = _cert_opcion(descuento.get("concepto"), CERT_CONCEPTOS_DESCUENTO, "Concepto de descuento")
        descripcion = _seg_texto(descuento.get("descripcion"), "Descripción del descuento", 300)
        if concepto == "OTRO" and not descripcion:
            raise _seg_error("Descuento OTRO: la descripción es obligatoria.")
        base = str(descuento.get("base") or "MANUAL").strip().upper()
        if base not in REAJ_BASES_DESCUENTO:
            raise _seg_error(f"Base del descuento: valor no permitido. Opciones: {', '.join(REAJ_BASES_DESCUENTO)}.")
        porcentaje = base_importe = None
        if base == "MANUAL":
            importe = _cert_cent(_seg_decimal(descuento.get("importe"), "Importe del descuento", requerido=True, positivo=True))
        else:
            porcentaje = _rj_decimal(descuento.get("porcentaje"), "Porcentaje del descuento", positivo=True)
            if porcentaje > 100:
                raise _seg_error("Porcentaje del descuento: no puede superar 100.")
            base_importe = (bases or {}).get(base, CERT_CERO)
            importe = _cert_cent(base_importe * porcentaje / 100)
        if importe <= 0:
            raise _seg_error("Importe del descuento: debe ser mayor que cero.")
        descuentos.append({"concepto": concepto, "descripcion": descripcion, "importe": importe,
                           "base": base, "porcentaje": porcentaje, "base_importe": base_importe})
    return descuentos


# ---------------------------------------------------------------------------
# Reajustes por polinómica y diferencias retroactivas
#
#   C(p)       = Σ wᵢ · Iᵢ(p) / Iᵢ(base)        versión de fórmula e índices vigentes para p
#   REBASE     = cent( B × (f − 1) )
#   POLINOMICA = cent( B × f × (C − 1) )         0 si la versión no permite negativos y resulta < 0
#   Pendiente(k) = Esperado(k) − Reconocido(k)  → línea RETROACTIVO en el próximo certificado
#
# Esperado(k) se calcula con la fórmula y los índices vigentes HOY; Reconocido(k) suma las líneas
# (de período y retroactivas) con origen k en certificados EMITIDOS. Así una diferencia ya reconocida
# no se vuelve a cobrar y los certificados emitidos nunca se modifican.
# ---------------------------------------------------------------------------

REAJ_COMPONENTES = ("REBASE", "POLINOMICA")
REAJ_BASES_DESCUENTO = ("EJECUCION", "EJECUCION_REAJUSTADA", "TOTAL_CON_RETROACTIVOS", "MANUAL")
REAJ_ESTADOS_INDICE = ("PROVISORIO", "DEFINITIVO")
REAJ_MIN_MOTIVO = 10
REAJ_MIN_REFERENCIA = 5
REAJ_MIN_MOTIVO_PREVISION = 5
REAJ_UNO = Decimal("1")


def _rj_periodo(valor, campo):
    texto = str(valor or "").strip()
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", texto):
        raise _seg_error(f"{campo}: use el formato AAAA-MM.")
    return texto


def _rj_periodo_texto(periodo):
    if not periodo:
        return ""
    anio, mes = periodo.split("-")
    return f"{CERT_MESES[int(mes) - 1]} {anio}"


def _rj_decimal(valor, campo, requerido=True, positivo=False, admite_negativo=False):
    """Decimal exacto desde texto o número (acepta coma decimal). Los índices y ponderaciones no pasan por float."""
    if valor is None or str(valor).strip() == "":
        if requerido:
            raise _seg_error(f"{campo}: es obligatorio.")
        return None
    texto = str(valor).strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        numero = Decimal(texto)
    except Exception:
        raise _seg_error(f"{campo}: debe ser un número válido.")
    if not numero.is_finite():
        raise _seg_error(f"{campo}: debe ser un número válido.")
    if positivo and numero <= 0:
        raise _seg_error(f"{campo}: debe ser mayor que cero.")
    if not admite_negativo and numero < 0:
        raise _seg_error(f"{campo}: no puede ser negativo.")
    return numero


def _rj_auditar(conn, seguimiento_id, accion, entidad, entidad_id, usuario, detalle=None):
    conn.execute(
        """
        INSERT INTO reajuste_auditoria (seguimiento_cc_id, accion, entidad, entidad_id, detalle_json, usuario, fecha)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            seguimiento_id, accion, entidad, entidad_id,
            json.dumps(_cert_json(detalle), ensure_ascii=False, default=str) if detalle else None,
            usuario or "desconocido", fecha_actual_iso(),
        ),
    )


def _rj_formulas(conn, seguimiento_id):
    formulas = []
    for fila in conn.execute(
        "SELECT * FROM reajuste_formulas WHERE seguimiento_cc_id = ? ORDER BY version", (seguimiento_id,)
    ).fetchall():
        formula = dict(fila)
        formula["factor"] = Decimal(fila["factor_rebase"])
        formula["componentes"] = [
            {**dict(c), "w": Decimal(c["ponderacion"]), "base": Decimal(c["valor_base"])}
            for c in conn.execute("SELECT * FROM reajuste_componentes WHERE formula_id = ? ORDER BY id", (fila["id"],)).fetchall()
        ]
        formulas.append(formula)
    return formulas


def _rj_formula_para(formulas, periodo):
    """Versión de número más alto con vigente_desde ≤ período."""
    candidatas = [f for f in formulas if f["vigente_desde"] <= periodo]
    return max(candidatas, key=lambda f: f["version"]) if candidatas else None


def _rj_formula_texto(formula):
    partes = [f"{c['w']}·{c['codigo']}/{c['base']}" for c in formula["componentes"]]
    texto = "C = " + " + ".join(partes)
    if formula["factor"] != REAJ_UNO:
        texto += f" · factor de rebase {formula['factor']}"
    return f"v{formula['version']}: {texto}"


def _rj_indices(conn, seguimiento_id):
    """{(codigo, periodo): [versiones ascendentes]}; la vigente es la última."""
    indices = {}
    for fila in conn.execute(
        "SELECT * FROM reajuste_indices WHERE seguimiento_cc_id = ? ORDER BY codigo, periodo, version", (seguimiento_id,)
    ).fetchall():
        indices.setdefault((fila["codigo"], fila["periodo"]), []).append(dict(fila))
    return indices


def _rj_coeficiente(formula, periodo, indices):
    """Devuelve (C, detalle, faltantes). C es None si falta algún índice del período."""
    detalle, faltantes, coeficiente = [], [], Decimal(0)
    for comp in formula["componentes"]:
        versiones = indices.get((comp["codigo"], periodo))
        if not versiones:
            faltantes.append(comp["codigo"])
            continue
        vigente = versiones[-1]
        relacion = Decimal(vigente["valor"]) / comp["base"]
        coeficiente += comp["w"] * relacion
        detalle.append({
            "codigo": comp["codigo"], "nombre": comp["nombre"], "ponderacion": comp["ponderacion"],
            "valor_base": comp["valor_base"], "indice_id": vigente["id"], "indice_version": vigente["version"],
            "valor": vigente["valor"], "estado": vigente["estado"], "motivo": vigente["motivo"],
            "relacion": str(relacion.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)),
        })
    if faltantes:
        return None, detalle, faltantes
    if formula["decimales_coeficiente"] is not None:
        coeficiente = coeficiente.quantize(Decimal(1).scaleb(-int(formula["decimales_coeficiente"])), rounding=ROUND_HALF_UP)
    return coeficiente, detalle, []


def _rj_esperado(base, formula, coeficiente):
    poli = _cert_cent(base * formula["factor"] * (coeficiente - REAJ_UNO))
    if poli < 0 and not formula["permite_negativo"]:
        poli = CERT_CERO
    return {"REBASE": _cert_cent(base * (formula["factor"] - REAJ_UNO)), "POLINOMICA": poli}


def _rj_detalle(formula, periodo, coeficiente, componentes):
    return {
        "formula_id": formula["id"], "formula_version": formula["version"], "factor_rebase": formula["factor_rebase"],
        "permite_negativo": bool(formula["permite_negativo"]), "decimales_coeficiente": formula["decimales_coeficiente"],
        "validacion_contractual": formula["validacion_contractual"], "mes_base": formula["mes_base"],
        "periodo": periodo, "coeficiente": str(coeficiente), "componentes": componentes,
    }


def _rj_emitidos(conn, seguimiento_id, excluir_id=None):
    """Certificados EMITIDOS con su base por OC y lo ya reconocido por (origen, OC, componente)."""
    certificados = {
        f["id"]: dict(f) for f in conn.execute(
            """
            SELECT id, numero, moneda, periodo_hasta, periodo_ejecucion, origen FROM certificados_cliente
            WHERE seguimiento_cc_id = ? AND estado = 'EMITIDO' AND id != ? ORDER BY numero
            """,
            (seguimiento_id, excluir_id or 0),
        ).fetchall()
    }
    bases = {}
    for fila in conn.execute(
        """
        SELECT l.certificado_id, l.orden_compra_cliente_id, l.importe_periodo FROM certificados_cliente_lineas l
        JOIN certificados_cliente c ON c.id = l.certificado_id WHERE c.seguimiento_cc_id = ? AND c.estado = 'EMITIDO'
        """,
        (seguimiento_id,),
    ).fetchall():
        por_oc = bases.setdefault(fila["certificado_id"], {})
        por_oc[fila["orden_compra_cliente_id"]] = por_oc.get(fila["orden_compra_cliente_id"], CERT_CERO) + _cert_dec(fila["importe_periodo"])
    reconocido, coef_aplicado, acumulado_moneda = {}, {}, {}
    for fila in conn.execute(
        """
        SELECT r.*, c.moneda FROM certificados_cliente_reajustes r JOIN certificados_cliente c ON c.id = r.certificado_id
        WHERE c.seguimiento_cc_id = ? AND c.estado = 'EMITIDO' ORDER BY c.numero, r.id
        """,
        (seguimiento_id,),
    ).fetchall():
        clave = (fila["origen_certificado_id"], fila["orden_compra_cliente_id"], fila["componente"])
        reconocido[clave] = reconocido.get(clave, CERT_CERO) + _cert_dec(fila["importe"])
        if fila["componente"] == "POLINOMICA" and fila["coeficiente"]:
            coef_aplicado[clave[:2]] = fila["coeficiente"]
        acumulado_moneda[fila["moneda"]] = acumulado_moneda.get(fila["moneda"], CERT_CERO) + _cert_dec(fila["importe"])
    return {"certificados": certificados, "bases": bases, "reconocido": reconocido,
            "coef_aplicado": coef_aplicado, "acumulado_moneda": acumulado_moneda}


def _rj_pendientes(conn, seguimiento_id, ordenes_alcance, formulas, indices, emitidos):
    """Líneas RETROACTIVO pendientes para las OC indicadas, y avisos de lo que no puede calcularse."""
    lineas, avisos = [], []
    for k in emitidos["certificados"].values():
        periodo = k["periodo_ejecucion"] or (k["periodo_hasta"] or "")[:7]
        formula = _rj_formula_para(formulas, periodo) if periodo else None
        for orden_id, base in sorted(emitidos["bases"].get(k["id"], {}).items()):
            if orden_id not in ordenes_alcance:
                continue
            reconocidos = {c: emitidos["reconocido"].get((k["id"], orden_id, c), CERT_CERO) for c in REAJ_COMPONENTES}
            if formula is None:
                # Sin fórmula para ese período no hay reajuste esperado; un reajuste histórico pagado se respeta.
                continue
            coeficiente, componentes, faltantes = _rj_coeficiente(formula, periodo, indices)
            numero = _cert_numero_texto(seguimiento_id, k["numero"])
            if coeficiente is None:
                avisos.append(f"No se puede calcular el retroactivo de {numero} ({_rj_periodo_texto(periodo)}): faltan índices de {', '.join(faltantes)}.")
                continue
            esperado = _rj_esperado(base, formula, coeficiente)
            for componente in REAJ_COMPONENTES:
                diferencia = esperado[componente] - reconocidos[componente]
                if diferencia == 0:
                    continue
                lineas.append({
                    "tipo": "RETROACTIVO", "componente": componente, "orden_compra_cliente_id": orden_id,
                    "origen_certificado_id": k["id"], "origen_numero_texto": numero, "periodo_origen": periodo,
                    "base": base, "coeficiente": str(coeficiente) if componente == "POLINOMICA" else formula["factor_rebase"],
                    "coeficiente_anterior": emitidos["coef_aplicado"].get((k["id"], orden_id)) if componente == "POLINOMICA" else None,
                    "esperado": esperado[componente], "reconocido_previo": reconocidos[componente], "importe": diferencia,
                    "detalle": _rj_detalle(formula, periodo, coeficiente, componentes),
                })
    return lineas, avisos


def _rj_previsiones(conn, seguimiento_id):
    vigentes = {}
    for fila in conn.execute(
        "SELECT * FROM reajuste_previsiones WHERE seguimiento_cc_id = ? ORDER BY id", (seguimiento_id,)
    ).fetchall():
        vigentes[fila["moneda"]] = dict(fila)
    return vigentes


def _rj_reglas_descuento(conn, seguimiento_id):
    reglas = {}
    for fila in conn.execute(
        "SELECT * FROM certificados_reglas_descuento WHERE seguimiento_cc_id = ? ORDER BY id", (seguimiento_id,)
    ).fetchall():
        reglas[fila["concepto"]] = dict(fila)
    return reglas


def _rj_saldo_inicial(conn, seguimiento_id):
    """Acumulado inicial vigente (último registro): por OC, por ítem y reajustes por OC."""
    registro = conn.execute(
        "SELECT * FROM certificados_saldo_inicial WHERE seguimiento_cc_id = ? ORDER BY id DESC LIMIT 1", (seguimiento_id,)
    ).fetchone()
    resultado = {"registro": dict(registro) if registro else None, "oc": {}, "item": {}, "reajustes": {}, "lineas": []}
    if registro is None:
        return resultado
    for fila in conn.execute(
        "SELECT * FROM certificados_saldo_inicial_lineas WHERE saldo_inicial_id = ? ORDER BY id", (registro["id"],)
    ).fetchall():
        orden_id, base = fila["orden_compra_cliente_id"], _cert_dec(fila["base_acumulada"])
        resultado["lineas"].append(dict(fila))
        resultado["oc"][orden_id] = resultado["oc"].get(orden_id, CERT_CERO) + base
        resultado["reajustes"][orden_id] = resultado["reajustes"].get(orden_id, CERT_CERO) + _cert_dec(fila["reajustes_acumulados"])
        if fila["item_oc_cliente_id"] is not None:
            cantidad, importe = resultado["item"].get(fila["item_oc_cliente_id"], (CERT_CERO, CERT_CERO))
            resultado["item"][fila["item_oc_cliente_id"]] = (cantidad + _cert_dec(fila["cantidad"]), importe + base)
    return resultado


def _rj_reajustes_acumulados(conn, seguimiento_id, moneda, emitidos=None, inicial=None):
    emitidos = emitidos or _rj_emitidos(conn, seguimiento_id)
    inicial = inicial or _rj_saldo_inicial(conn, seguimiento_id)
    monedas_oc = {
        f["id"]: (f["moneda"] or "").strip().upper()
        for f in conn.execute("SELECT id, moneda FROM Orden_de_compra_cliente WHERE seguimiento_cc_id = ?", (seguimiento_id,)).fetchall()
    }
    desde_inicial = sum((v for oid, v in inicial["reajustes"].items() if monedas_oc.get(oid) == moneda), CERT_CERO)
    return desde_inicial + emitidos["acumulado_moneda"].get(moneda, CERT_CERO)


def _rj_huella(lineas):
    clave = [
        (l["tipo"], l["componente"], l["orden_compra_cliente_id"], l["origen_certificado_id"], str(l["importe"]), str(l["coeficiente"]))
        for l in lineas
    ]
    return hashlib.sha256(json.dumps(clave).encode("utf-8")).hexdigest()[:16]


def _rj_calcular(conn, seguimiento_id, moneda, alcance_ocs, lineas_cert, periodo, certificado_id=None, pagados=None):
    """Reajuste del período y retroactivos de un certificado. `pagados` (certificados históricos) reemplaza el cálculo
    del período por los importes efectivamente pagados y no genera retroactivos."""
    formulas = _rj_formulas(conn, seguimiento_id)
    indices = _rj_indices(conn, seguimiento_id)
    bases = {}
    for linea in lineas_cert:
        bases[linea["orden_compra_cliente_id"]] = bases.get(linea["orden_compra_cliente_id"], CERT_CERO) + linea["importe_periodo"]
    formula = _rj_formula_para(formulas, periodo)
    resultado = {
        "aplica": formula is not None or bool(pagados), "periodo": periodo, "periodo_texto": _rj_periodo_texto(periodo),
        "formula": None, "formula_texto": None, "coeficiente": None, "lineas": [], "indices": [],
        "provisorios": [], "faltantes": [], "avisos": [], "sin_validar": [],
    }
    if pagados is not None:
        for pago in pagados:
            resultado["lineas"].append({
                "tipo": "PERIODO", "componente": pago["componente"], "orden_compra_cliente_id": pago["orden_compra_cliente_id"],
                "origen_certificado_id": None, "origen_numero_texto": None, "periodo_origen": periodo,
                "base": bases.get(pago["orden_compra_cliente_id"], CERT_CERO), "coeficiente": pago.get("coeficiente"),
                "coeficiente_anterior": None, "esperado": pago["importe"], "reconocido_previo": CERT_CERO,
                "importe": pago["importe"], "detalle": {"historico": True, "periodo": periodo, "coeficiente": pago.get("coeficiente")},
            })
    elif formula is not None:
        coeficiente, componentes, faltantes = _rj_coeficiente(formula, periodo, indices)
        resultado.update({
            "formula": {k: formula[k] for k in ("id", "version", "vigente_desde", "mes_base", "factor_rebase", "permite_negativo",
                                                "decimales_coeficiente", "validacion_contractual", "validada_por", "validada_en",
                                                "referencia_contractual")},
            "formula_texto": _rj_formula_texto(formula), "indices": componentes,
        })
        if coeficiente is None:
            resultado["faltantes"] = [f"{c} {_rj_periodo_texto(periodo)}" for c in faltantes]
        else:
            resultado["coeficiente"] = str(coeficiente)
            for orden_id, base in sorted(bases.items()):
                if base == 0:
                    continue
                esperado = _rj_esperado(base, formula, coeficiente)
                for componente in REAJ_COMPONENTES:
                    if componente == "REBASE" and formula["factor"] == REAJ_UNO:
                        continue
                    resultado["lineas"].append({
                        "tipo": "PERIODO", "componente": componente, "orden_compra_cliente_id": orden_id,
                        "origen_certificado_id": None, "origen_numero_texto": None, "periodo_origen": periodo, "base": base,
                        "coeficiente": str(coeficiente) if componente == "POLINOMICA" else formula["factor_rebase"],
                        "coeficiente_anterior": None, "esperado": esperado[componente], "reconocido_previo": CERT_CERO,
                        "importe": esperado[componente], "detalle": _rj_detalle(formula, periodo, coeficiente, componentes),
                    })
        if formula["validacion_contractual"] != "VALIDADA":
            resultado["sin_validar"].append(f"v{formula['version']}")
        resultado["provisorios"] = [f"{c['codigo']} {_rj_periodo_texto(periodo)}" for c in componentes if c["estado"] == "PROVISORIO"]

    emitidos = _rj_emitidos(conn, seguimiento_id, certificado_id)
    if pagados is None and formulas:
        retro, avisos = _rj_pendientes(conn, seguimiento_id, set(alcance_ocs), formulas, indices, emitidos)
        resultado["lineas"].extend(retro)
        resultado["avisos"].extend(avisos)
        resultado["aplica"] = resultado["aplica"] or bool(retro)
        for linea in retro:
            for comp in linea["detalle"]["componentes"]:
                texto = f"{comp['codigo']} {_rj_periodo_texto(linea['periodo_origen'])}"
                if comp["estado"] == "PROVISORIO" and texto not in resultado["provisorios"]:
                    resultado["provisorios"].append(texto)

    # Una fórmula pendiente de validación contractual sirve para configurar, calcular y guardar borradores, no para emitir.
    for linea in resultado["lineas"]:
        detalle = linea["detalle"]
        if detalle.get("validacion_contractual", "VALIDADA") != "VALIDADA" and f"v{detalle['formula_version']}" not in resultado["sin_validar"]:
            resultado["sin_validar"].append(f"v{detalle['formula_version']}")
    resultado["reajuste_periodo"] = sum((l["importe"] for l in resultado["lineas"] if l["tipo"] == "PERIODO"), CERT_CERO)
    resultado["retroactivo"] = sum((l["importe"] for l in resultado["lineas"] if l["tipo"] == "RETROACTIVO"), CERT_CERO)
    total = resultado["reajuste_periodo"] + resultado["retroactivo"]
    previsiones = _rj_previsiones(conn, seguimiento_id)
    acumulado = _rj_reajustes_acumulados(conn, seguimiento_id, moneda, emitidos)
    prevision = previsiones.get(moneda)
    monto = _cert_dec(prevision["monto"]) if prevision else None
    excede = CERT_CERO
    if monto is not None and total > 0:
        excede = max(CERT_CERO, min(total, acumulado + total - monto))
    resultado["prevision"] = {
        "monto": monto, "acumulado": acumulado, "nuevo": acumulado + total, "exceso": excede,
        "saldo": (monto - acumulado - total) if monto is not None else None,
    }
    if resultado["aplica"] and monto is None and total != 0:
        resultado["avisos"].append(f"No hay previsión de reajustes configurada en {moneda}.")
    resultado["huella"] = _rj_huella(resultado["lineas"])
    return resultado


def _rj_texto_descuento_base(base):
    return {"EJECUCION": "ejecución", "EJECUCION_REAJUSTADA": "ejecución + reajuste",
            "TOTAL_CON_RETROACTIVOS": "ejecución + reajuste + retroactivos", "MANUAL": "importe manual"}[base]


def _cert_proximo_numero(conn, seguimiento_id):
    """max(próximo número configurado, último número + 1). Se llama dentro de BEGIN IMMEDIATE."""
    ultimo = conn.execute("SELECT COALESCE(MAX(numero), 0) FROM certificados_cliente WHERE seguimiento_cc_id = ?", (seguimiento_id,)).fetchone()[0]
    configurado = conn.execute("SELECT numero_proximo_certificado FROM seguimiento_cc WHERE id = ?", (seguimiento_id,)).fetchone()[0]
    return max(int(configurado or 1), int(ultimo) + 1)


def _cert_calcular(conn, seguimiento_id, entrada, certificado_id=None, pagados=None):
    """Valida la carga y calcula líneas, totales, descuentos y exceso. No escribe en la base."""
    seguimiento = _seg_obtener(conn, seguimiento_id)
    if seguimiento["centro_costo_id"] is None:
        raise _seg_error("El seguimiento no tiene Centro de Costos asignado; no puede certificarse.")

    otros = conn.execute(
        "SELECT id, estado, modalidad FROM certificados_cliente WHERE seguimiento_cc_id = ? AND id != ?",
        (seguimiento_id, certificado_id or 0),
    ).fetchall()
    modalidad_fija = any(fila["estado"] != "BORRADOR" for fila in otros)
    modalidad_seg = seguimiento["modalidad_certificacion"]
    pedida = str(entrada.get("modalidad") or "").strip().upper() or None
    if modalidad_fija or (modalidad_seg and any(fila["estado"] == "BORRADOR" for fila in otros)):
        if pedida and pedida != modalidad_seg:
            raise _seg_error(
                f"La modalidad del seguimiento es {modalidad_seg}"
                + ("" if modalidad_fija else " (hay otros borradores con esa modalidad)")
                + "; para cambiarla use el procedimiento de cambio de modalidad.",
                409,
            )
        modalidad = modalidad_seg
    else:
        modalidad = _cert_opcion(pedida or modalidad_seg, CERT_MODALIDADES, "Modalidad")

    tipo = _cert_opcion(entrada.get("tipo"), CERT_TIPOS, "Tipo")
    alcance = _cert_opcion(entrada.get("alcance"), CERT_ALCANCES, "Alcance")
    moneda = _seg_moneda(entrada.get("moneda"))
    fecha = _seg_fecha(entrada.get("fecha_certificado"), "Fecha del certificado")
    desde = _seg_fecha(entrada.get("periodo_desde"), "Período desde")
    hasta = _seg_fecha(entrada.get("periodo_hasta"), "Período hasta")
    if not (fecha and desde and hasta):
        raise _seg_error("La fecha del certificado y el período (desde y hasta) son obligatorios.")
    if hasta < desde:
        raise _seg_error(f"El período hasta ({hasta}) no puede ser anterior al período desde ({desde}).")
    observaciones = _seg_texto(entrada.get("observaciones"), "Observaciones", 2000)

    ordenes = _cert_ordenes(conn, seguimiento_id)
    acumulados = _cert_acumulados(conn, seguimiento_id)
    orden_id = _cert_id(entrada.get("orden_compra_cliente_id"), "OC")
    if alcance == "OC":
        if orden_id is None or orden_id not in ordenes:
            raise _seg_error("Seleccione una OC de este seguimiento.")
        if ordenes[orden_id]["moneda"] != moneda:
            raise _seg_error(f"La OC está en {ordenes[orden_id]['moneda'] or 'otra moneda'}; no se mezclan monedas.")
        if orden_id in acumulados["cerradas"]:
            raise _seg_error(
                f"La {_cert_etiqueta_oc(ordenes[orden_id]['orden'])} está cerrada por el certificado final "
                f"{_cert_numero_texto(seguimiento_id, acumulados['cerradas'][orden_id])}.",
                409,
            )
        alcance_ocs = [orden_id]
    else:
        orden_id = None
        alcance_ocs = [oid for oid, datos in ordenes.items() if datos["moneda"] == moneda and oid not in acumulados["cerradas"]]
        if not alcance_ocs:
            raise _seg_error(f"No hay OC abiertas en {moneda} en este seguimiento.")

    reemplaza_a_id = _cert_id(entrada.get("reemplaza_a_id"), "Certificado reemplazado")
    if reemplaza_a_id is not None:
        original = conn.execute(
            "SELECT estado, seguimiento_cc_id FROM certificados_cliente WHERE id = ?", (reemplaza_a_id,)
        ).fetchone()
        if original is None or original["seguimiento_cc_id"] != seguimiento_id:
            raise _seg_error("El certificado a reemplazar no pertenece a este seguimiento.")
        if original["estado"] != "ANULADO":
            raise _seg_error("Solo puede reemplazarse un certificado anulado. Anúlelo primero.", 409)
        ya_reemplazado = conn.execute(
            "SELECT numero FROM certificados_cliente WHERE reemplaza_a_id = ? AND estado = 'EMITIDO' AND id != ?",
            (reemplaza_a_id, certificado_id or 0),
        ).fetchone()
        if ya_reemplazado:
            raise _seg_error(
                f"Ese certificado ya fue reemplazado por {_cert_numero_texto(seguimiento_id, ya_reemplazado['numero'])}.", 409
            )

    entradas = entrada.get("lineas") or []
    if not isinstance(entradas, list):
        raise _seg_error("Líneas: debe enviarse una lista.")
    if modalidad == "ITEMS":
        lineas = _cert_lineas_items(ordenes, alcance_ocs, acumulados, tipo, entradas)
    else:
        lineas = _cert_lineas_global(ordenes, alcance_ocs, acumulados, tipo, entradas, entrada)

    base = sum((l["base_linea"] for l in lineas), CERT_CERO)
    anterior = sum((l["importe_anterior"] for l in lineas), CERT_CERO)
    periodo = sum((l["importe_periodo"] for l in lineas), CERT_CERO)
    acumulado = anterior + periodo
    exceso = sum((l["exceso_importe"] for l in lineas), CERT_CERO)
    periodo_ejecucion = hasta[:7]
    reajuste = _rj_calcular(conn, seguimiento_id, moneda, alcance_ocs, lineas, periodo_ejecucion, certificado_id, pagados)
    reajuste_periodo, retroactivo = reajuste["reajuste_periodo"], reajuste["retroactivo"]
    if tipo == "PARCIAL" and periodo <= 0 and not any(l["importe"] for l in reajuste["lineas"]):
        raise _seg_error("El certificado parcial no tiene avance en el período.")
    bruto = periodo + reajuste_periodo + retroactivo
    if bruto < 0:
        raise _seg_error(
            f"El certificado resulta negativo ({bruto}): los reajustes negativos superan la ejecución del período. "
            "Incluya más avance o difiera el certificado.", 409,
        )
    descuentos = _cert_descuentos(entrada.get("descuentos"), {
        "EJECUCION": periodo, "EJECUCION_REAJUSTADA": periodo + reajuste_periodo, "TOTAL_CON_RETROACTIVOS": bruto,
    })
    descuentos_netos = sum((d["importe"] for d in descuentos), CERT_CERO)
    if descuentos_netos > bruto:
        raise _seg_error(
            f"Los descuentos ({descuentos_netos}) superan el certificado neto actual ({periodo})."
            if not reajuste["lineas"] else
            f"Los descuentos ({descuentos_netos}) superan el importe del certificado antes de descuentos ({bruto})."
        )

    advertencias = []
    borradores = [fila for fila in otros if fila["estado"] == "BORRADOR"]
    if borradores:
        advertencias.append(
            f"Hay {len(borradores)} borrador(es) más en este seguimiento. Los borradores no reservan saldo: "
            "los saldos se vuelven a validar al emitir."
        )
    if not modalidad_fija:
        advertencias.append(f"La modalidad {modalidad} quedará fija al emitir el primer certificado del seguimiento.")
    if tipo == "FINAL" and acumulado < base:
        advertencias.append(f"El certificado final deja un saldo no ejecutado de {base - acumulado} {moneda}.")
    if exceso > 0:
        advertencias.append(
            f"El certificado excede el saldo en {exceso} {moneda}: para emitirlo se requiere el permiso "
            "'Autorizar exceso de saldo en certificados' y una justificación."
        )
    advertencias.extend(reajuste["avisos"])
    if reajuste["faltantes"]:
        advertencias.append(f"Faltan índices para calcular el reajuste: {', '.join(reajuste['faltantes'])}. No puede emitirse hasta cargarlos.")
    if reajuste["sin_validar"]:
        advertencias.append(
            f"Fórmula {', '.join(reajuste['sin_validar'])} pendiente de validación contractual: el cálculo y el borrador son "
            "válidos, pero no puede emitirse hasta validarla."
        )
    if reajuste["provisorios"]:
        advertencias.append(
            f"Se usan índices provisorios ({', '.join(reajuste['provisorios'])}): la diferencia con el definitivo "
            "se reconocerá como retroactivo."
        )
    if reajuste["prevision"]["exceso"] > 0:
        advertencias.append(
            f"Los reajustes superan la previsión en {reajuste['prevision']['exceso']} {moneda}: para emitirlo se requiere "
            "el permiso 'Autorizar exceso de saldo en certificados' y una justificación."
        )

    return {
        "cabecera": {
            "alcance": alcance,
            "orden_compra_cliente_id": orden_id,
            "modalidad": modalidad,
            "tipo": tipo,
            "moneda": moneda,
            "fecha_certificado": fecha,
            "periodo_desde": desde,
            "periodo_hasta": hasta,
            "base_contractual": base,
            "acumulado_anterior": anterior,
            "importe_periodo": periodo,
            "acumulado": acumulado,
            "saldo_resultante": base - acumulado,
            "descuentos_netos": descuentos_netos,
            "total_a_facturar": bruto - descuentos_netos,
            "exceso_importe": exceso,
            "observaciones": observaciones,
            "reemplaza_a_id": reemplaza_a_id,
            "origen": "HISTORICO" if pagados is not None else "SISTEMA",
            "periodo_ejecucion": periodo_ejecucion,
            "reajuste_periodo": reajuste_periodo,
            "reajuste_retroactivo": retroactivo,
            "exceso_prevision": reajuste["prevision"]["exceso"],
        },
        "lineas": lineas,
        "descuentos": descuentos,
        "reajuste": reajuste,
        "advertencias": advertencias,
        "modalidad_fija": modalidad_fija,
    }


# ---------------------------------------------------------------------------
# Persistencia
# ---------------------------------------------------------------------------

CERT_COLUMNAS_CALCULADAS = (
    "alcance", "orden_compra_cliente_id", "modalidad", "tipo", "moneda", "fecha_certificado", "periodo_desde",
    "periodo_hasta", "base_contractual", "acumulado_anterior", "importe_periodo", "acumulado", "saldo_resultante",
    "descuentos_netos", "total_a_facturar", "exceso_importe", "observaciones", "reemplaza_a_id",
    "origen", "periodo_ejecucion", "reajuste_periodo", "reajuste_retroactivo", "exceso_prevision",
)
CERT_COLUMNAS_REAJUSTE = (
    "tipo", "componente", "orden_compra_cliente_id", "origen_certificado_id", "periodo_origen", "base", "coeficiente",
    "esperado", "reconocido_previo", "importe",
)
CERT_COLUMNAS_LINEA = (
    "orden_compra_cliente_id", "item_oc_cliente_id", "orden_compra", "item_numero", "descripcion", "unidad",
    "precio_unitario", "cantidad_contratada", "base_linea", "cantidad_anterior", "cantidad_periodo",
    "cantidad_acumulada", "importe_anterior", "importe_periodo", "importe_acumulado", "valor_final_ingresado",
    "exceso_importe", "observacion",
)


def _cert_obtener(conn, seguimiento_id, certificado_id):
    fila = conn.execute(
        "SELECT * FROM certificados_cliente WHERE id = ? AND seguimiento_cc_id = ?", (certificado_id, seguimiento_id)
    ).fetchone()
    if fila is None:
        raise _seg_error("Certificado no encontrado.", 404)
    return fila


def _cert_guardar(conn, seguimiento_id, calculo, usuario, certificado_id=None):
    """Inserta o reescribe un BORRADOR con sus líneas y descuentos calculados."""
    cabecera = _cert_json(calculo["cabecera"])
    ahora = fecha_actual_iso()
    if certificado_id is None:
        columnas = [*CERT_COLUMNAS_CALCULADAS, "estado", "creado_por", "creado_en"]
        valores = [*(cabecera[c] for c in CERT_COLUMNAS_CALCULADAS), "BORRADOR", usuario, ahora]
        cursor = conn.execute(
            f"INSERT INTO certificados_cliente (seguimiento_cc_id, {', '.join(columnas)}) "
            f"VALUES (?, {', '.join('?' for _ in columnas)})",
            (seguimiento_id, *valores),
        )
        certificado_id = cursor.lastrowid
    else:
        conn.execute(
            f"UPDATE certificados_cliente SET {', '.join(f'{c} = ?' for c in CERT_COLUMNAS_CALCULADAS)}, "
            "actualizado_por = ?, actualizado_en = ? WHERE id = ? AND estado = 'BORRADOR'",
            (*(cabecera[c] for c in CERT_COLUMNAS_CALCULADAS), usuario, ahora, certificado_id),
        )
        conn.execute("DELETE FROM certificados_cliente_lineas WHERE certificado_id = ?", (certificado_id,))
        conn.execute("DELETE FROM certificados_cliente_descuentos WHERE certificado_id = ?", (certificado_id,))
        conn.execute("DELETE FROM certificados_cliente_reajustes WHERE certificado_id = ?", (certificado_id,))
    for linea in _cert_json(calculo["lineas"]):
        conn.execute(
            f"INSERT INTO certificados_cliente_lineas (certificado_id, {', '.join(CERT_COLUMNAS_LINEA)}) "
            f"VALUES (?, {', '.join('?' for _ in CERT_COLUMNAS_LINEA)})",
            (certificado_id, *(linea[c] for c in CERT_COLUMNAS_LINEA)),
        )
    for descuento in _cert_json(calculo["descuentos"]):
        conn.execute(
            "INSERT INTO certificados_cliente_descuentos (certificado_id, concepto, descripcion, importe, base, porcentaje, base_importe) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (certificado_id, descuento["concepto"], descuento["descripcion"], descuento["importe"],
             descuento["base"], descuento["porcentaje"], descuento["base_importe"]),
        )
    for linea in calculo["reajuste"]["lineas"]:
        fila = _cert_json({**linea, "origen_certificado_id": linea["origen_certificado_id"] or certificado_id})
        conn.execute(
            f"INSERT INTO certificados_cliente_reajustes (certificado_id, {', '.join(CERT_COLUMNAS_REAJUSTE)}, detalle_json) "
            f"VALUES (?, {', '.join('?' for _ in CERT_COLUMNAS_REAJUSTE)}, ?)",
            (certificado_id, *(fila[c] for c in CERT_COLUMNAS_REAJUSTE),
             json.dumps(fila["detalle"], ensure_ascii=False, default=str)),
        )
    conn.execute(
        "UPDATE seguimiento_cc SET modalidad_certificacion = ? WHERE id = ? AND modalidad_certificacion IS NOT ?",
        (cabecera["modalidad"], seguimiento_id, cabecera["modalidad"]),
    )
    return certificado_id


def _cert_entrada_desde_borrador(conn, certificado):
    """Reconstruye la carga original de un borrador para recalcularla con los acumulados vigentes."""
    entradas = []
    for linea in conn.execute(
        "SELECT * FROM certificados_cliente_lineas WHERE certificado_id = ? ORDER BY id", (certificado["id"],)
    ).fetchall():
        if certificado["modalidad"] == "ITEMS":
            entrada = {"item_oc_cliente_id": linea["item_oc_cliente_id"]}
            clave_final, clave_periodo, periodo = "cantidad_final", "cantidad_periodo", linea["cantidad_periodo"]
        else:
            entrada = {"orden_compra_cliente_id": linea["orden_compra_cliente_id"]}
            clave_final, clave_periodo, periodo = "importe_final", "importe_periodo", linea["importe_periodo"]
        if certificado["tipo"] == "FINAL":
            if linea["valor_final_ingresado"] is not None:
                entrada[clave_final] = linea["valor_final_ingresado"]
        else:
            entrada[clave_periodo] = periodo
        entrada["observacion"] = linea["observacion"]
        entradas.append(entrada)
    descuentos = [
        dict(fila) for fila in conn.execute(
            "SELECT concepto, descripcion, importe, base, porcentaje FROM certificados_cliente_descuentos WHERE certificado_id = ? ORDER BY id",
            (certificado["id"],),
        ).fetchall()
    ]
    return {
        "alcance": certificado["alcance"],
        "orden_compra_cliente_id": certificado["orden_compra_cliente_id"],
        "modalidad": certificado["modalidad"],
        "tipo": certificado["tipo"],
        "moneda": certificado["moneda"],
        "fecha_certificado": certificado["fecha_certificado"],
        "periodo_desde": certificado["periodo_desde"],
        "periodo_hasta": certificado["periodo_hasta"],
        "observaciones": certificado["observaciones"],
        "reemplaza_a_id": certificado["reemplaza_a_id"],
        "lineas": entradas,
        "descuentos": descuentos,
    }


def _cert_detalle(conn, seguimiento_id, certificado_id):
    certificado = dict(_cert_obtener(conn, seguimiento_id, certificado_id))
    certificado.pop("snapshot_json", None)
    certificado["numero_texto"] = _cert_numero_texto(seguimiento_id, certificado["numero"])
    certificado["lineas"] = [
        dict(fila) for fila in conn.execute(
            "SELECT * FROM certificados_cliente_lineas WHERE certificado_id = ? ORDER BY orden_compra_cliente_id, item_numero, id",
            (certificado_id,),
        ).fetchall()
    ]
    certificado["descuentos"] = [
        dict(fila) for fila in conn.execute(
            "SELECT * FROM certificados_cliente_descuentos WHERE certificado_id = ? ORDER BY id", (certificado_id,)
        ).fetchall()
    ]
    certificado["reajustes"] = []
    for fila in conn.execute(
        "SELECT r.*, k.numero AS origen_numero FROM certificados_cliente_reajustes r "
        "JOIN certificados_cliente k ON k.id = r.origen_certificado_id WHERE r.certificado_id = ? ORDER BY r.tipo, r.id",
        (certificado_id,),
    ).fetchall():
        linea = dict(fila)
        linea["detalle"] = json.loads(linea.pop("detalle_json") or "null")
        linea["origen_numero_texto"] = _cert_numero_texto(seguimiento_id, fila["origen_numero"])
        certificado["reajustes"].append(linea)
    certificado["bloqueos_anulacion"] = (
        _cert_posteriores(conn, seguimiento_id, certificado) + _cert_reconocido_por(conn, seguimiento_id, certificado["id"])
        if certificado["estado"] == "EMITIDO" else []
    )
    return certificado


def _cert_reconocido_por(conn, seguimiento_id, certificado_id):
    """Certificados emitidos que reconocieron retroactivos de este (impiden anularlo)."""
    filas = conn.execute(
        """
        SELECT DISTINCT c.numero FROM certificados_cliente_reajustes r JOIN certificados_cliente c ON c.id = r.certificado_id
        WHERE r.origen_certificado_id = ? AND r.certificado_id <> ? AND c.estado = 'EMITIDO' ORDER BY c.numero
        """,
        (certificado_id, certificado_id),
    ).fetchall()
    return [_cert_numero_texto(seguimiento_id, f["numero"]) for f in filas]


def _cert_posteriores(conn, seguimiento_id, certificado):
    """Certificados emitidos con número mayor que afectan alguna OC del certificado (impiden anularlo)."""
    filas = conn.execute(
        """
        SELECT DISTINCT c.numero FROM certificados_cliente c
        JOIN certificados_cliente_lineas l ON l.certificado_id = c.id
        WHERE c.seguimiento_cc_id = ? AND c.estado = 'EMITIDO' AND c.numero > ?
          AND l.orden_compra_cliente_id IN (
              SELECT orden_compra_cliente_id FROM certificados_cliente_lineas WHERE certificado_id = ?)
        ORDER BY c.numero
        """,
        (seguimiento_id, certificado["numero"], certificado["id"]),
    ).fetchall()
    return [_cert_numero_texto(seguimiento_id, fila["numero"]) for fila in filas]


def _cert_resumen(conn, seguimiento_id):
    """Saldos por OC, por ítem y por moneda (solo certificados emitidos)."""
    seguimiento = _seg_obtener(conn, seguimiento_id)
    modalidad = seguimiento["modalidad_certificacion"]
    ordenes = _cert_ordenes(conn, seguimiento_id)
    acumulados = _cert_acumulados(conn, seguimiento_id)
    por_oc, por_moneda = [], {}
    for orden_id, datos in ordenes.items():
        orden = datos["orden"]
        total_items = _cert_cent(sum((_cert_dec(i["total"]) for i in datos["items"]), CERT_CERO))
        monto_oc = _cert_cent(_cert_dec(orden["monto_oc"]))
        base = total_items if modalidad == "ITEMS" else monto_oc
        certificado = acumulados["oc"].get(orden_id, CERT_CERO)
        items = []
        for item in datos["items"]:
            cantidad, importe = acumulados["item"].get(item["id"], (CERT_CERO, CERT_CERO))
            items.append({
                "item_oc_cliente_id": item["id"],
                "numero": item["numero"],
                "descripcion": item["descripcion"],
                "unidad": item["unidad"],
                "cantidad": _cert_dec(item["cantidad"]),
                "precio": _cert_dec(item["precio"]),
                "total": _cert_dec(item["total"]),
                "cantidad_certificada": cantidad,
                "importe_certificado": importe,
                "saldo_cantidad": _cert_dec(item["cantidad"]) - cantidad,
                "saldo_importe": _cert_cent(_cert_dec(item["total"])) - importe,
            })
        cerrada = acumulados["cerradas"].get(orden_id)
        por_oc.append({
            "orden_compra_cliente_id": orden_id,
            "orden_compra": orden["orden_compra"],
            "revision": orden["revision"],
            "moneda": datos["moneda"],
            "monto_oc": monto_oc,
            "total_items": total_items,
            "base": base,
            "certificado": certificado,
            "saldo": base - certificado,
            "avance_pct": (certificado / base * 100).quantize(SEG_CENTAVOS) if base else CERT_CERO,
            "cerrada": cerrada is not None,
            "cerrada_por": _cert_numero_texto(seguimiento_id, cerrada),
            "items": items,
        })
        grupo = por_moneda.setdefault(datos["moneda"], {"moneda": datos["moneda"], "base": CERT_CERO, "certificado": CERT_CERO})
        grupo["base"] += base
        grupo["certificado"] += certificado
    for grupo in por_moneda.values():
        grupo["saldo"] = grupo["base"] - grupo["certificado"]
        grupo["avance_pct"] = (grupo["certificado"] / grupo["base"] * 100).quantize(SEG_CENTAVOS) if grupo["base"] else CERT_CERO
    return {
        "modalidad": modalidad,
        "modalidad_fija": conn.execute(
            "SELECT 1 FROM certificados_cliente WHERE seguimiento_cc_id = ? AND estado <> 'BORRADOR' LIMIT 1", (seguimiento_id,)
        ).fetchone() is not None,
        "por_moneda": sorted(por_moneda.values(), key=lambda g: g["moneda"]),
        "ordenes": por_oc,
    }


# ---------------------------------------------------------------------------
# Snapshot y PDF
# ---------------------------------------------------------------------------

def _cert_snapshot(conn, seguimiento_id, calculo, numero, emision):
    """Datos congelados del certificado: alcanzan para regenerar el PDF sin consultar otras tablas."""
    seguimiento = _seg_obtener(conn, seguimiento_id)
    cabecera = calculo["cabecera"]
    centro = conn.execute(
        "SELECT id, nombre, ubicacion, provincia, responsable_id FROM centros_costos WHERE id = ?",
        (seguimiento["centro_costo_id"],),
    ).fetchone()
    project_manager = None
    if centro and centro["responsable_id"]:
        persona = conn.execute("SELECT nombre FROM personal WHERE legajo = ?", (centro["responsable_id"],)).fetchone()
        project_manager = persona["nombre"] if persona else None
    cliente = None
    if seguimiento["cliente_codigo"]:
        cliente = conn.execute(
            "SELECT codigo, razon_social, cuit FROM clientes WHERE codigo = ?", (seguimiento["cliente_codigo"],)
        ).fetchone()
    ordenes = {}
    for linea in calculo["lineas"]:
        if linea["orden_compra_cliente_id"] not in ordenes:
            orden = conn.execute(
                "SELECT id, numero, orden_compra, revision, monto_oc FROM Orden_de_compra_cliente WHERE id = ?",
                (linea["orden_compra_cliente_id"],),
            ).fetchone()
            ordenes[orden["id"]] = {
                "id": orden["id"], "orden_compra": orden["orden_compra"], "revision": orden["revision"],
                "monto_oc": _cert_cent(_cert_dec(orden["monto_oc"])),
            }
    hasta = datetime.strptime(cabecera["periodo_hasta"], "%Y-%m-%d")
    reemplaza = None
    if cabecera["reemplaza_a_id"]:
        fila = conn.execute("SELECT numero FROM certificados_cliente WHERE id = ?", (cabecera["reemplaza_a_id"],)).fetchone()
        reemplaza = _cert_numero_texto(seguimiento_id, fila["numero"]) if fila else None
    etiquetas_oc = {o["id"]: f"{o['orden_compra'] or ''} {o['revision'] or ''}".strip() for o in ordenes.values()}
    snapshot = _cert_json({
        "version": 2,
        "seguimiento": {
            "id": seguimiento_id,
            "numero_seg": _numero_seguimiento_cliente(seguimiento_id),
            "cotizacion": seguimiento["cotizacion"],
        },
        "obra": {
            "centro_costo_id": centro["id"] if centro else None,
            "nombre": centro["nombre"] if centro else None,
            "localizacion": centro["ubicacion"] if centro else None,
            "provincia": centro["provincia"] if centro else None,
            "project_manager": project_manager,
        },
        "cliente": {
            "codigo": cliente["codigo"] if cliente else seguimiento["cliente_codigo"],
            "razon_social": cliente["razon_social"] if cliente else None,
            "cuit": cliente["cuit"] if cliente else None,
        },
        "ordenes": list(ordenes.values()),
        "monto_oc_total": sum((o["monto_oc"] for o in ordenes.values()), CERT_CERO),
        "certificado": {
            **cabecera,
            "numero": numero,
            "numero_texto": _cert_numero_texto(seguimiento_id, numero),
            "periodo_texto": f"{CERT_MESES[hasta.month - 1]} {hasta.year}",
            "reemplaza_a": reemplaza,
            "exceso_justificacion": emision.get("exceso_justificacion"),
            "exceso_autorizado_por": emision.get("exceso_autorizado_por"),
            "exceso_autorizado_en": emision.get("exceso_autorizado_en"),
        },
        "lineas": calculo["lineas"],
        "descuentos": calculo["descuentos"],
        "reajuste": _cert_snapshot_reajuste(calculo["reajuste"], etiquetas_oc),
        "emision": {"usuario": emision.get("usuario"), "nombre": emision.get("nombre"), "fecha": emision.get("fecha")},
    })
    snapshot["codigo_verificacion"] = hashlib.sha256(
        json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12].upper()
    if CERT_URL_VERIFICACION:
        # Se congela con el certificado (fuera del código): las copias posteriores llevan el mismo QR.
        snapshot["url_verificacion"] = f"{CERT_URL_VERIFICACION}/{snapshot['codigo_verificacion']}"
    return snapshot


def _cert_snapshot_reajuste(reajuste, etiquetas_oc):
    """Bloque de reajustes del snapshot: fórmula, líneas e índices (con su versión y motivo) tal como se aplicaron."""
    if not reajuste or not reajuste["lineas"]:
        return None
    import certificado_pdf

    num = certificado_pdf.num
    mes = lambda p: f"{p[5:7]}/{p[:4]}" if p else ""
    formula = reajuste["formula"] or next((l["detalle"] for l in reajuste["lineas"] if l["detalle"].get("formula_version")), None)
    componentes = reajuste["indices"] or next((l["detalle"].get("componentes") for l in reajuste["lineas"] if l["detalle"].get("componentes")), [])
    if formula and componentes:
        version = formula.get("version") or formula.get("formula_version")
        factor = formula.get("factor_rebase")
        pendiente = formula.get("validacion_contractual") != "VALIDADA"
        texto = (f"Fórmula v{version} (vigente desde {mes(formula.get('vigente_desde'))}, mes base {mes(formula.get('mes_base'))})"
                 + (" – pendiente de validación contractual" if pendiente else "") + ": C = "
                 + " + ".join(f"{num(c['ponderacion'])}·{c['nombre']}/{num(c['valor_base'])}" for c in componentes)
                 + f" · factor de rebase {num(factor, 6)}")
    else:
        texto = "Reajustes efectivamente pagados (registro histórico)"
    lineas, indices, periodos = [], [], []
    for linea in reajuste["lineas"]:
        lineas.append({
            "tipo": "Período" if linea["tipo"] == "PERIODO" else "Retroactivo",
            "origen": "Este certificado" if linea["tipo"] == "PERIODO" else linea["origen_numero_texto"],
            "oc": etiquetas_oc.get(linea["orden_compra_cliente_id"], str(linea["orden_compra_cliente_id"])),
            "periodo": _rj_periodo_texto(linea["periodo_origen"]),
            "componente": "Polinómica" if linea["componente"] == "POLINOMICA" else "Rebase",
            "base": linea["base"], "coef": linea["coeficiente"], "coef_anterior": linea["coeficiente_anterior"],
            "reconocido_previo": linea["reconocido_previo"], "esperado": linea["esperado"], "importe": linea["importe"],
            "tipo_codigo": linea["tipo"], "componente_codigo": linea["componente"], "orden_compra_cliente_id": linea["orden_compra_cliente_id"],
            "origen_certificado_id": linea["origen_certificado_id"], "periodo_origen": linea["periodo_origen"],
            "detalle": linea["detalle"],
        })
        if linea["periodo_origen"] not in periodos and linea["detalle"].get("componentes"):
            periodos.append(linea["periodo_origen"])
            for c in linea["detalle"]["componentes"]:
                indices.append({**c, "periodo": _rj_periodo_texto(linea["periodo_origen"]), "version": c["indice_version"]})
    return {
        "formula_texto": texto, "coeficiente": reajuste["coeficiente"], "periodo": reajuste["periodo"],
        "reajuste_periodo": reajuste["reajuste_periodo"], "retroactivo": reajuste["retroactivo"],
        "provisorios": reajuste["provisorios"], "lineas": lineas, "indices": indices,
    }


def _cert_formato_importe(valor, moneda=""):
    if valor is None:
        return ""
    texto = f"{Decimal(str(valor)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{moneda} {texto}".strip()


def _cert_pdf_bytes(snapshot, marca=None):
    """Certificado de Servicio SMG con el diseño aprobado (ver certificado_pdf.py)."""
    import certificado_pdf

    return certificado_pdf.generar_pdf(snapshot, marca)


# ---------------------------------------------------------------------------
# Protección de OC e ítems referenciados por certificados
# ---------------------------------------------------------------------------

def _cert_referencias(conn, columna, valor):
    return conn.execute(
        f"""
        SELECT l.id AS linea_id, l.cantidad_periodo, l.importe_periodo, c.id, c.estado, c.numero, c.seguimiento_cc_id
        FROM certificados_cliente_lineas l
        JOIN certificados_cliente c ON c.id = l.certificado_id
        WHERE l.{columna} = ?
        """,
        (valor,),
    ).fetchall()


def _cert_liberar_borradores(conn, columna, valor, descripcion):
    """Antes de eliminar una OC o un ítem: bloquea si está certificado o con avance en borradores; quita líneas vacías."""
    filas = _cert_referencias(conn, columna, valor)
    certificados = sorted({_cert_numero_texto(f["seguimiento_cc_id"], f["numero"]) for f in filas if f["estado"] != "BORRADOR"})
    if certificados:
        raise _seg_error(f"{descripcion} figura en certificados emitidos o anulados ({', '.join(certificados)}); no puede eliminarse.", 409)
    if any(_cert_dec(f["cantidad_periodo"]) > 0 or _cert_dec(f["importe_periodo"]) > 0 for f in filas):
        raise _seg_error(f"{descripcion} tiene avance cargado en un borrador de certificado; quítelo del borrador antes de eliminarlo.", 409)
    for fila in filas:
        conn.execute("DELETE FROM certificados_cliente_lineas WHERE id = ?", (fila["linea_id"],))


def _cert_validar_cambio_item(conn, actual, datos):
    # Solo protege ítems con avance certificado; las líneas en cero no fijan precio ni OC.
    emitidas = [
        f for f in _cert_referencias(conn, "item_oc_cliente_id", actual["id"])
        if f["estado"] == "EMITIDO" and (_cert_dec(f["importe_periodo"]) > 0 or _cert_dec(f["cantidad_periodo"]) > 0)
    ]
    if not emitidas:
        return
    numeros = ", ".join(sorted({_cert_numero_texto(f["seguimiento_cc_id"], f["numero"]) for f in emitidas}))
    if "orden_compra_cliente_id" in datos and datos["orden_compra_cliente_id"] != actual["orden_compra_cliente_id"]:
        raise _seg_error(f"El ítem tiene certificados emitidos ({numeros}); no puede moverse a otra OC.", 409)
    if "precio" in datos and _cert_dec(datos["precio"]) != _cert_dec(actual["precio"]):
        raise _seg_error(f"El ítem tiene certificados emitidos ({numeros}); su precio unitario no puede modificarse.", 409)
    if "moneda" in datos and (datos["moneda"] or "").upper() != (actual["moneda"] or "").upper():
        raise _seg_error(f"El ítem tiene certificados emitidos ({numeros}); su moneda no puede modificarse.", 409)
    certificada = sum((_cert_dec(f["cantidad_periodo"]) for f in emitidas), CERT_CERO)
    if "cantidad" in datos and _cert_dec(datos["cantidad"]) < certificada:
        raise _seg_error(f"La cantidad no puede ser menor que la ya certificada ({certificada}).", 409)


def _cert_validar_cambio_orden(conn, actual, datos):
    emitidas = [f for f in _cert_referencias(conn, "orden_compra_cliente_id", actual["id"]) if f["estado"] == "EMITIDO"]
    if not emitidas:
        return
    numeros = ", ".join(sorted({_cert_numero_texto(f["seguimiento_cc_id"], f["numero"]) for f in emitidas}))
    if "moneda" in datos and (datos["moneda"] or "").upper() != (actual["moneda"] or "").upper():
        raise _seg_error(f"La OC tiene certificados emitidos ({numeros}); su moneda no puede modificarse.", 409)
    certificado = _cert_cent(sum((_cert_dec(f["importe_periodo"]) for f in emitidas), CERT_CERO))
    if "monto_oc" in datos and _cert_dec(datos["monto_oc"]) < certificado:
        raise _seg_error(f"El monto de la OC no puede ser menor que lo ya certificado ({certificado}).", 409)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

CERT_RUTA = "/operaciones/seguimiento-cliente/{seguimiento_id}/certificados"


def _cert_respuesta_calculo(calculo, perfil):
    exceso = calculo["cabecera"]["exceso_importe"] + calculo["cabecera"]["exceso_prevision"]
    return _cert_json({
        **calculo,
        "requiere_autorizacion_exceso": exceso > 0,
        "puede_autorizar_exceso": _cert_tiene_accion_nominal(perfil, "autorizar_exceso"),
    })


@app.get(CERT_RUTA)
def listar_certificados_cliente(request: Request, seguimiento_id: int):
    _cert_requiere(request, "consultar")
    conn = get_sqlite_connection()
    try:
        _seg_obtener(conn, seguimiento_id)
        filas = conn.execute(
            """
            SELECT id, numero, estado, tipo, alcance, modalidad, moneda, orden_compra_cliente_id, fecha_certificado,
                   periodo_desde, periodo_hasta, importe_periodo, acumulado, saldo_resultante, descuentos_netos,
                   total_a_facturar, exceso_importe, reemplaza_a_id, creado_por, emitido_por, emitido_en,
                   anulado_por, anulado_en, motivo_anulacion, origen, periodo_ejecucion, reajuste_periodo,
                   reajuste_retroactivo, exceso_prevision
            FROM certificados_cliente WHERE seguimiento_cc_id = ?
            ORDER BY CASE WHEN numero IS NULL THEN 1 ELSE 0 END, numero DESC, id DESC
            """,
            (seguimiento_id,),
        ).fetchall()
        certificados = []
        for fila in filas:
            dato = dict(fila)
            dato["numero_texto"] = _cert_numero_texto(seguimiento_id, fila["numero"])
            dato["bloqueos_anulacion"] = (
                _cert_posteriores(conn, seguimiento_id, fila) + _cert_reconocido_por(conn, seguimiento_id, fila["id"])
                if fila["estado"] == "EMITIDO" else []
            )
            certificados.append(dato)
        return _cert_json({"certificados": certificados, "resumen": _cert_resumen(conn, seguimiento_id)})
    finally:
        conn.close()


@app.post(CERT_RUTA + "/calcular")
async def calcular_certificado_cliente(request: Request, seguimiento_id: int):
    perfil = _cert_requiere(request, "certificar")
    payload = await _seg_leer_json(request)
    conn = get_sqlite_connection()
    try:
        calculo = _cert_calcular(conn, seguimiento_id, payload, _cert_id(payload.get("certificado_id"), "Certificado"))
        return _cert_respuesta_calculo(calculo, perfil)
    finally:
        conn.close()


@app.post(CERT_RUTA)
async def crear_certificado_cliente(request: Request, seguimiento_id: int):
    perfil = _cert_requiere(request, "certificar")
    payload = await _seg_leer_json(request)

    def operacion(conn):
        calculo = _cert_calcular(conn, seguimiento_id, payload)
        certificado_id = _cert_guardar(conn, seguimiento_id, calculo, perfil["usuario"])
        _cert_evento(conn, seguimiento_id, certificado_id, "BORRADOR_CREADO", perfil["usuario"], {
            "importe_periodo": calculo["cabecera"]["importe_periodo"], "exceso_importe": calculo["cabecera"]["exceso_importe"],
        })
        return certificado_id, calculo, _cert_detalle(conn, seguimiento_id, certificado_id)

    certificado_id, calculo, detalle = _cert_ejecutar(operacion)
    return _cert_json({
        "ok": True, "certificado_id": certificado_id, "mensaje": "Borrador de certificado guardado.",
        "certificado": detalle, "calculo": _cert_respuesta_calculo(calculo, perfil),
    })


@app.get(CERT_RUTA + "/{certificado_id}")
def obtener_certificado_cliente(request: Request, seguimiento_id: int, certificado_id: int):
    _cert_requiere(request, "consultar")
    conn = get_sqlite_connection()
    try:
        return _cert_json(_cert_detalle(conn, seguimiento_id, certificado_id))
    finally:
        conn.close()


@app.put(CERT_RUTA + "/{certificado_id}")
async def actualizar_certificado_cliente(request: Request, seguimiento_id: int, certificado_id: int):
    perfil = _cert_requiere(request, "certificar")
    payload = await _seg_leer_json(request)

    def operacion(conn):
        actual = _cert_obtener(conn, seguimiento_id, certificado_id)
        if actual["estado"] != "BORRADOR":
            raise _seg_error("Solo pueden modificarse borradores. Un certificado emitido solo puede anularse.", 409)
        calculo = _cert_calcular(conn, seguimiento_id, payload, certificado_id)
        _cert_guardar(conn, seguimiento_id, calculo, perfil["usuario"], certificado_id)
        _cert_evento(conn, seguimiento_id, certificado_id, "BORRADOR_EDITADO", perfil["usuario"], {
            "importe_periodo": calculo["cabecera"]["importe_periodo"], "exceso_importe": calculo["cabecera"]["exceso_importe"],
        })
        return calculo, _cert_detalle(conn, seguimiento_id, certificado_id)

    calculo, detalle = _cert_ejecutar(operacion)
    return _cert_json({
        "ok": True, "certificado_id": certificado_id, "mensaje": "Borrador actualizado.",
        "certificado": detalle, "calculo": _cert_respuesta_calculo(calculo, perfil),
    })


@app.delete(CERT_RUTA + "/{certificado_id}")
def eliminar_certificado_cliente(request: Request, seguimiento_id: int, certificado_id: int):
    perfil = _cert_requiere(request, "certificar")

    def operacion(conn):
        actual = _cert_obtener(conn, seguimiento_id, certificado_id)
        if actual["estado"] != "BORRADOR":
            raise _seg_error("Solo pueden eliminarse borradores. Un certificado emitido solo puede anularse.", 409)
        conn.execute("DELETE FROM certificados_cliente WHERE id = ?", (certificado_id,))
        _cert_evento(conn, seguimiento_id, certificado_id, "BORRADOR_ELIMINADO", perfil["usuario"], {
            "importe_periodo": actual["importe_periodo"], "tipo": actual["tipo"], "alcance": actual["alcance"],
        })
        # Antes de la primera emisión la modalidad no está fija: si no quedan certificados, vuelve a quedar libre.
        if conn.execute("SELECT 1 FROM certificados_cliente WHERE seguimiento_cc_id = ? LIMIT 1", (seguimiento_id,)).fetchone() is None:
            conn.execute("UPDATE seguimiento_cc SET modalidad_certificacion = NULL WHERE id = ?", (seguimiento_id,))

    _cert_ejecutar(operacion)
    return {"ok": True, "mensaje": "Borrador eliminado."}


@app.post(CERT_RUTA + "/{certificado_id}/emitir")
async def emitir_certificado_cliente(request: Request, seguimiento_id: int, certificado_id: int):
    perfil = _cert_requiere(request, "emitir_certificado")
    payload = await _cert_leer_json_opcional(request)
    justificacion = str(payload.get("justificacion_exceso") or "").strip()
    huella_cliente = str(payload.get("huella_reajustes") or "").strip()
    archivos_creados = []

    def operacion(conn):
        certificado = _cert_obtener(conn, seguimiento_id, certificado_id)
        if certificado["estado"] != "BORRADOR":
            raise _seg_error("El certificado ya fue emitido o anulado.", 409)
        calculo = _cert_calcular(conn, seguimiento_id, _cert_entrada_desde_borrador(conn, certificado), certificado_id)
        reajuste = calculo["reajuste"]
        if reajuste["faltantes"]:
            raise _seg_error(f"Faltan índices para calcular el reajuste: {', '.join(reajuste['faltantes'])}.", 409)
        if reajuste["sin_validar"]:
            raise _seg_error(
                f"La fórmula {', '.join(reajuste['sin_validar'])} está pendiente de validación contractual; "
                "valídela antes de emitir.", 409,
            )
        if reajuste["lineas"] and huella_cliente != reajuste["huella"]:
            raise _seg_error(
                "Los reajustes cambiaron desde el último cálculo (índices corregidos u otro certificado emitido). "
                "Recalcule el certificado y revise los importes antes de emitir.", 409,
            )
        exceso = calculo["cabecera"]["exceso_importe"] + calculo["cabecera"]["exceso_prevision"]
        ahora = fecha_actual_iso()
        emision = {"usuario": perfil["usuario"], "nombre": perfil.get("nombre_apellido"), "fecha": ahora}
        if exceso > 0:
            if not _cert_tiene_accion_nominal(perfil, "autorizar_exceso"):
                raise _seg_error(
                    f"El certificado excede el saldo o la previsión de reajustes en {exceso} {calculo['cabecera']['moneda']}. "
                    "Para emitirlo se requiere el permiso 'Autorizar exceso de saldo en certificados'.",
                    403,
                )
            if len(justificacion) < CERT_MIN_JUSTIFICACION:
                raise _seg_error(
                    f"El certificado excede el saldo en {exceso} {calculo['cabecera']['moneda']}: ingrese una "
                    f"justificación de al menos {CERT_MIN_JUSTIFICACION} caracteres."
                )
            emision.update({"exceso_justificacion": justificacion, "exceso_autorizado_por": perfil["usuario"], "exceso_autorizado_en": ahora})
        numero = _cert_proximo_numero(conn, seguimiento_id)
        _cert_guardar(conn, seguimiento_id, calculo, perfil["usuario"], certificado_id)
        snapshot = _cert_snapshot(conn, seguimiento_id, calculo, numero, emision)
        contenido = _cert_pdf_bytes(snapshot)
        numero_seg = _numero_seguimiento_cliente(seguimiento_id)
        ruta_relativa = os.path.join("Doc_Certificados", numero_seg, f"{_cert_numero_texto(seguimiento_id, numero)}.pdf")
        ruta = os.path.join(DATA_DIR, ruta_relativa)
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        try:
            # Nunca se sobrescribe un PDF existente.
            with open(ruta, "xb") as archivo:
                archivo.write(contenido)
        except FileExistsError:
            raise _seg_error(f"Ya existe el archivo {ruta_relativa}; no se sobrescribe. Revise el directorio de certificados.", 409)
        archivos_creados.append(ruta)
        conn.execute(
            """
            UPDATE certificados_cliente
            SET estado = 'EMITIDO', numero = ?, emitido_por = ?, emitido_en = ?, snapshot_json = ?, pdf_ruta = ?,
                pdf_sha256 = ?, exceso_justificacion = ?, exceso_autorizado_por = ?, exceso_autorizado_en = ?
            WHERE id = ? AND estado = 'BORRADOR'
            """,
            (
                numero, perfil["usuario"], ahora, json.dumps(snapshot, ensure_ascii=False, sort_keys=True),
                ruta_relativa.replace(os.sep, "/"), hashlib.sha256(contenido).hexdigest(),
                emision.get("exceso_justificacion"), emision.get("exceso_autorizado_por"), emision.get("exceso_autorizado_en"),
                certificado_id,
            ),
        )
        _cert_evento(conn, seguimiento_id, certificado_id, "EMITIDO", perfil["usuario"], {
            "numero": _cert_numero_texto(seguimiento_id, numero), "importe_periodo": calculo["cabecera"]["importe_periodo"],
            "reajuste_periodo": calculo["cabecera"]["reajuste_periodo"], "reajuste_retroactivo": calculo["cabecera"]["reajuste_retroactivo"],
            "indices_provisorios": reajuste["provisorios"], "codigo_verificacion": snapshot["codigo_verificacion"],
        })
        if exceso > 0:
            _cert_evento(conn, seguimiento_id, certificado_id, "EXCESO_AUTORIZADO", perfil["usuario"], {
                "importe_excedido": calculo["cabecera"]["exceso_importe"], "exceso_prevision": calculo["cabecera"]["exceso_prevision"],
                "moneda": calculo["cabecera"]["moneda"], "justificacion": justificacion, "fecha": ahora,
            })
        return numero, _cert_detalle(conn, seguimiento_id, certificado_id)

    try:
        numero, detalle = _cert_ejecutar(operacion)
    except Exception:
        for ruta in archivos_creados:
            try:
                os.remove(ruta)
            except OSError:
                logger.exception("No se pudo eliminar el PDF de una emisión revertida: %s", ruta)
        raise
    return _cert_json({
        "ok": True, "certificado_id": certificado_id, "numero_texto": _cert_numero_texto(seguimiento_id, numero),
        "mensaje": f"Certificado {_cert_numero_texto(seguimiento_id, numero)} emitido.", "certificado": detalle,
    })


@app.post(CERT_RUTA + "/{certificado_id}/anular")
async def anular_certificado_cliente(request: Request, seguimiento_id: int, certificado_id: int):
    perfil = _cert_requiere(request, "anular_certificado")
    payload = await _cert_leer_json_opcional(request)
    motivo = str(payload.get("motivo") or "").strip()
    if len(motivo) < CERT_MIN_MOTIVO_ANULACION:
        raise _seg_error(f"El motivo de anulación es obligatorio (al menos {CERT_MIN_MOTIVO_ANULACION} caracteres).")
    if len(motivo) > 2000:
        raise _seg_error("El motivo de anulación supera los 2000 caracteres.")

    def operacion(conn):
        certificado = _cert_obtener(conn, seguimiento_id, certificado_id)
        if certificado["estado"] != "EMITIDO":
            raise _seg_error("Solo pueden anularse certificados emitidos.", 409)
        posteriores = _cert_posteriores(conn, seguimiento_id, certificado)
        if posteriores:
            raise _seg_error(
                "Solo puede anularse el último certificado emitido de cada OC afectada. "
                f"Primero anule: {', '.join(posteriores)}.",
                409,
            )
        reconocido_por = _cert_reconocido_por(conn, seguimiento_id, certificado_id)
        if reconocido_por:
            raise _seg_error(
                f"{', '.join(reconocido_por)} reconoció diferencias retroactivas de este certificado. Anule primero ese certificado.",
                409,
            )
        ahora = fecha_actual_iso()
        conn.execute(
            """
            UPDATE certificados_cliente
            SET estado = 'ANULADO', anulado_por = ?, anulado_en = ?, motivo_anulacion = ?, actualizado_por = ?, actualizado_en = ?
            WHERE id = ? AND estado = 'EMITIDO'
            """,
            (perfil["usuario"], ahora, motivo, perfil["usuario"], ahora, certificado_id),
        )
        _cert_evento(conn, seguimiento_id, certificado_id, "ANULADO", perfil["usuario"], {
            "numero": _cert_numero_texto(seguimiento_id, certificado["numero"]), "motivo": motivo,
        })
        return _cert_detalle(conn, seguimiento_id, certificado_id)

    detalle = _cert_ejecutar(operacion)
    return _cert_json({"ok": True, "mensaje": f"Certificado {detalle['numero_texto']} anulado.", "certificado": detalle})


@app.get(CERT_RUTA + "/{certificado_id}/pdf")
def pdf_certificado_cliente(request: Request, seguimiento_id: int, certificado_id: int, copia: str = Query("original")):
    perfil = _cert_requiere(request, "consultar")
    conn = get_sqlite_connection()
    try:
        certificado = _cert_obtener(conn, seguimiento_id, certificado_id)
        if certificado["estado"] == "BORRADOR":
            calculo = _cert_calcular(conn, seguimiento_id, _cert_entrada_desde_borrador(conn, certificado), certificado_id)
            snapshot = _cert_snapshot(conn, seguimiento_id, calculo, None, {
                "usuario": perfil["usuario"], "nombre": perfil.get("nombre_apellido"), "fecha": fecha_actual_iso(),
            })
            contenido, nombre = _cert_pdf_bytes(snapshot, "BORRADOR – SIN VALIDEZ"), f"borrador-{certificado_id}.pdf"
        elif copia == "sellada":
            if certificado["estado"] != "ANULADO":
                raise _seg_error("La copia con sello solo existe para certificados anulados.")
            snapshot = json.loads(certificado["snapshot_json"])
            snapshot["anulacion"] = {"fecha": certificado["anulado_en"], "usuario": certificado["anulado_por"],
                                     "motivo": certificado["motivo_anulacion"]}
            contenido = _cert_pdf_bytes(snapshot, "ANULADO")
            nombre = f"{_cert_numero_texto(seguimiento_id, certificado['numero'])}-ANULADO.pdf"
        else:
            ruta = os.path.join(DATA_DIR, certificado["pdf_ruta"])
            try:
                with open(ruta, "rb") as archivo:
                    contenido = archivo.read()
            except OSError:
                raise _seg_error("No se encontró el PDF original del certificado.", 500)
            if hashlib.sha256(contenido).hexdigest() != certificado["pdf_sha256"]:
                raise _seg_error("El PDF original no coincide con su código de integridad; no se entrega.", 500)
            nombre = os.path.basename(ruta)
    finally:
        conn.close()
    return Response(content=contenido, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{nombre}"'})


import verificacion_certificados as verificacion  # noqa: E402

_LIMITADOR_VERIFICACION = verificacion.LimitadorConsultas()


def _verificacion_respuesta(estado=None, datos=None, codigo_http=200):
    return HTMLResponse(verificacion.pagina(estado, datos), status_code=codigo_http, headers=verificacion.CABECERAS)


def _verificacion_buscar(codigo):
    """Estado público del certificado con ese código, o None si no existe (borradores incluidos: no tienen código)."""
    conn = get_sqlite_connection()
    try:
        fila = conn.execute(
            "SELECT id, estado, snapshot_json FROM certificados_cliente WHERE codigo_verificacion = ? AND estado IN ('EMITIDO', 'ANULADO')",
            (codigo,),
        ).fetchone()
        if fila is None:
            return None
        snapshot = json.loads(fila["snapshot_json"])
        if not verificacion.codigo_integro(snapshot):
            logging.warning("Verificación pública: el certificado %s no supera el control de integridad del snapshot.", fila["id"])
            return "NO_VERIFICABLE", None
        reemplazo = None
        if fila["estado"] == "ANULADO":
            nuevo = conn.execute(
                "SELECT snapshot_json FROM certificados_cliente WHERE reemplaza_a_id = ? AND estado = 'EMITIDO'", (fila["id"],)
            ).fetchone()
            if nuevo:
                reemplazo = json.loads(nuevo["snapshot_json"])["certificado"]["numero_texto"]
        datos = verificacion.datos_publicos(snapshot, fila, reemplazo)
        return datos["estado"], datos
    finally:
        conn.close()


@app.get("/verificar", response_class=HTMLResponse)
def verificar_certificado_formulario(request: Request, codigo: str = Query(default="")):
    """Formulario público; con ?codigo= (envío del formulario) redirige a la URL canónica que también lleva el QR."""
    if not codigo:
        return _verificacion_respuesta()
    normalizado = verificacion.normalizar_codigo(codigo)
    destino = f"/verificar/{normalizado}" if normalizado else "/verificar/invalido"
    return RedirectResponse(destino, status_code=303, headers=verificacion.CABECERAS)


@app.get("/verificar/{codigo}", response_class=HTMLResponse)
def verificar_certificado(request: Request, codigo: str):
    ip = verificacion.ip_cliente(request, CERT_VERIFICACION_PROXY)
    if not _LIMITADOR_VERIFICACION.permitir(ip):
        return _verificacion_respuesta("LIMITE", codigo_http=429)
    normalizado = verificacion.normalizar_codigo(codigo)
    resultado = _verificacion_buscar(normalizado) if normalizado else None
    if resultado is None:
        # Código mal escrito o inexistente: misma respuesta, y cuenta para el límite de intentos fallidos.
        _LIMITADOR_VERIFICACION.registrar_fallida(ip)
        return _verificacion_respuesta("NO_ENCONTRADO", codigo_http=404)
    estado, datos = resultado
    return _verificacion_respuesta(estado, datos)


@app.get(CERT_RUTA + "/{certificado_id}/historial")
def historial_certificado_cliente(request: Request, seguimiento_id: int, certificado_id: int):
    _cert_requiere(request, "consultar")
    conn = get_sqlite_connection()
    try:
        _cert_obtener(conn, seguimiento_id, certificado_id)
        filas = conn.execute(
            "SELECT * FROM certificados_cliente_eventos WHERE seguimiento_cc_id = ? AND certificado_id = ? ORDER BY id",
            (seguimiento_id, certificado_id),
        ).fetchall()
        return {"eventos": [{**dict(f), "detalle": json.loads(f["detalle_json"]) if f["detalle_json"] else None} for f in filas]}
    finally:
        conn.close()


@app.post("/operaciones/seguimiento-cliente/{seguimiento_id}/modalidad")
async def cambiar_modalidad_certificacion(request: Request, seguimiento_id: int):
    perfil = _cert_requiere(request, "cambiar_modalidad")
    payload = await _seg_leer_json(request)
    nueva = _cert_opcion(payload.get("modalidad"), CERT_MODALIDADES, "Modalidad")
    justificacion = str(payload.get("justificacion") or "").strip()
    if len(justificacion) < CERT_MIN_JUSTIFICACION:
        raise _seg_error(f"La justificación es obligatoria (al menos {CERT_MIN_JUSTIFICACION} caracteres).")

    def operacion(conn):
        seguimiento = _seg_obtener(conn, seguimiento_id)
        actual = seguimiento["modalidad_certificacion"]
        if actual == nueva:
            raise _seg_error(f"La modalidad ya es {nueva}.")
        borradores = conn.execute(
            "SELECT COUNT(*) FROM certificados_cliente WHERE seguimiento_cc_id = ? AND estado = 'BORRADOR'", (seguimiento_id,)
        ).fetchone()[0]
        if borradores:
            raise _seg_error("Hay borradores de certificado abiertos: emítalos o elimínelos antes de cambiar la modalidad.", 409)
        emitidos = conn.execute(
            "SELECT COUNT(*) FROM certificados_cliente WHERE seguimiento_cc_id = ? AND estado = 'EMITIDO'", (seguimiento_id,)
        ).fetchone()[0]
        if actual == "GLOBAL" and nueva == "ITEMS" and emitidos:
            raise _seg_error(
                "No puede pasarse de GLOBAL a ITEMS con certificados válidos: los importes globales no están asignados a ítems.",
                409,
            )
        conn.execute(
            """
            INSERT INTO certificados_cambios_modalidad (seguimiento_cc_id, modalidad_anterior, modalidad_nueva, justificacion, usuario, fecha)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (seguimiento_id, actual, nueva, justificacion, perfil["usuario"], fecha_actual_iso()),
        )
        conn.execute("UPDATE seguimiento_cc SET modalidad_certificacion = ? WHERE id = ?", (nueva, seguimiento_id))
        _cert_evento(conn, seguimiento_id, None, "MODALIDAD_CAMBIADA", perfil["usuario"], {
            "anterior": actual, "nueva": nueva, "justificacion": justificacion,
        })
        return actual

    anterior = _cert_ejecutar(operacion)
    return {"ok": True, "modalidad_anterior": anterior, "modalidad": nueva, "mensaje": f"Modalidad cambiada a {nueva}."}


# ---------------------------------------------------------------------------
# Reajustes: configuración del contrato, fórmula, índices e histórico
# ---------------------------------------------------------------------------

REAJ_RUTA = "/operaciones/seguimiento-cliente/{seguimiento_id}/reajustes"


def _rj_estado(conn, seguimiento_id):
    """Todo lo que la pantalla de Certificados necesita para reajustes, previsión, descuentos, numeración e histórico."""
    seguimiento = _seg_obtener(conn, seguimiento_id)
    formulas = _rj_formulas(conn, seguimiento_id)
    indices = _rj_indices(conn, seguimiento_id)
    emitidos = _rj_emitidos(conn, seguimiento_id)
    inicial = _rj_saldo_inicial(conn, seguimiento_id)
    ordenes = _cert_ordenes(conn, seguimiento_id)
    previsiones = _rj_previsiones(conn, seguimiento_id)
    monedas = sorted({d["moneda"] for d in ordenes.values() if d["moneda"]})

    pendientes, avisos = ([], [])
    if formulas:
        pendientes, avisos = _rj_pendientes(conn, seguimiento_id, set(ordenes), formulas, indices, emitidos)
    por_moneda = []
    for moneda in monedas:
        acumulado = _rj_reajustes_acumulados(conn, seguimiento_id, moneda, emitidos, inicial)
        prevision = previsiones.get(moneda)
        monto = _cert_dec(prevision["monto"]) if prevision else None
        pendiente = sum((l["importe"] for l in pendientes if ordenes[l["orden_compra_cliente_id"]]["moneda"] == moneda), CERT_CERO)
        por_moneda.append({
            "moneda": moneda, "reajustes_acumulados": acumulado, "prevision": monto,
            "saldo_prevision": (monto - acumulado) if monto is not None else None, "retroactivo_pendiente": pendiente,
        })

    # Último período con todos los índices de la fórmula que le corresponde.
    ultimo = None
    for periodo in sorted({p for (_, p) in indices}, reverse=True):
        formula = _rj_formula_para(formulas, periodo)
        if formula is None:
            continue
        coeficiente, componentes, faltantes = _rj_coeficiente(formula, periodo, indices)
        if coeficiente is not None:
            ultimo = {"periodo": periodo, "periodo_texto": _rj_periodo_texto(periodo), "coeficiente": str(coeficiente),
                      "formula_version": formula["version"], "provisorio": any(c["estado"] == "PROVISORIO" for c in componentes)}
            break

    ultimo_numero = conn.execute(
        "SELECT COALESCE(MAX(numero), 0) FROM certificados_cliente WHERE seguimiento_cc_id = ?", (seguimiento_id,)
    ).fetchone()[0]
    return {
        "formulas": [
            {**{k: v for k, v in f.items() if k not in ("factor", "componentes")}, "texto": _rj_formula_texto(f),
             "componentes": [{k: v for k, v in c.items() if k not in ("w", "base")} for c in f["componentes"]]}
            for f in formulas
        ],
        "indices": [v for versiones in indices.values() for v in versiones],
        "previsiones": [dict(f) for f in conn.execute(
            "SELECT * FROM reajuste_previsiones WHERE seguimiento_cc_id = ? ORDER BY id", (seguimiento_id,)).fetchall()],
        "reglas_descuento": _rj_reglas_descuento(conn, seguimiento_id),
        "reglas_descuento_historial": [dict(f) for f in conn.execute(
            "SELECT * FROM certificados_reglas_descuento WHERE seguimiento_cc_id = ? ORDER BY id", (seguimiento_id,)).fetchall()],
        "saldo_inicial": {"registro": inicial["registro"], "lineas": inicial["lineas"]},
        "saldo_inicial_historial": [dict(f) for f in conn.execute(
            "SELECT * FROM certificados_saldo_inicial WHERE seguimiento_cc_id = ? ORDER BY id", (seguimiento_id,)).fetchall()],
        "historicos": [dict(f) for f in conn.execute(
            """SELECT id, numero, periodo_ejecucion, importe_periodo, reajuste_periodo, estado, moneda, emitido_por, emitido_en
               FROM certificados_cliente WHERE seguimiento_cc_id = ? AND origen = 'HISTORICO' ORDER BY numero""",
            (seguimiento_id,)).fetchall()],
        "numeracion": {
            "configurado": seguimiento["numero_proximo_certificado"], "ultimo": ultimo_numero,
            "proximo": _cert_proximo_numero(conn, seguimiento_id),
        },
        "monedas": por_moneda,
        "ultimo_coeficiente": ultimo,
        "pendientes": pendientes,
        "avisos": avisos,
        "auditoria": [
            {**dict(f), "detalle": json.loads(f["detalle_json"]) if f["detalle_json"] else None}
            for f in conn.execute(
                "SELECT * FROM reajuste_auditoria WHERE seguimiento_cc_id = ? ORDER BY id DESC", (seguimiento_id,)).fetchall()
        ],
    }


@app.get(REAJ_RUTA)
def obtener_reajustes(request: Request, seguimiento_id: int):
    _cert_requiere(request, "consultar")
    conn = get_sqlite_connection()
    try:
        return _cert_json(_rj_estado(conn, seguimiento_id))
    finally:
        conn.close()


@app.post(REAJ_RUTA + "/formulas")
async def crear_formula_reajuste(request: Request, seguimiento_id: int):
    perfil = _cert_requiere(request, "configurar_reajuste")
    payload = await _seg_leer_json(request)
    vigente_desde = _rj_periodo(payload.get("vigente_desde"), "Vigente desde")
    mes_base = _rj_periodo(payload.get("mes_base"), "Mes base")
    if mes_base > vigente_desde:
        raise _seg_error("El mes base no puede ser posterior al período desde el que rige la fórmula.")
    factor = _rj_decimal(payload.get("factor_rebase", "1"), "Factor de rebase", positivo=True)
    decimales = payload.get("decimales_coeficiente")
    decimales = None if decimales in (None, "") else _cert_id(decimales, "Decimales del coeficiente")
    if decimales is not None and not 2 <= decimales <= 10:
        raise _seg_error("Decimales del coeficiente: entre 2 y 10, o sin redondeo.")
    motivo = str(payload.get("motivo") or "").strip()
    if len(motivo) < REAJ_MIN_MOTIVO:
        raise _seg_error(f"El motivo de la versión es obligatorio (al menos {REAJ_MIN_MOTIVO} caracteres).")
    componentes = payload.get("componentes")
    if not isinstance(componentes, list) or not componentes:
        raise _seg_error("Cargue al menos un componente de la fórmula.")
    vistos, suma, filas = set(), Decimal(0), []
    for posicion, comp in enumerate(componentes, start=1):
        if not isinstance(comp, dict):
            raise _seg_error("Cada componente debe ser un objeto.")
        codigo = str(comp.get("codigo") or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9_]{1,20}", codigo):
            raise _seg_error(f"Componente {posicion}: código inválido (letras, números o _, hasta 20).")
        if codigo in vistos:
            raise _seg_error(f"El componente {codigo} está repetido.")
        vistos.add(codigo)
        nombre = _seg_texto(comp.get("nombre"), f"{codigo}: nombre", 100) or codigo
        ponderacion = _rj_decimal(comp.get("ponderacion"), f"{codigo}: ponderación", positivo=True)
        if ponderacion > 1:
            raise _seg_error(f"{codigo}: la ponderación no puede superar 1.")
        valor_base = _rj_decimal(comp.get("valor_base"), f"{codigo}: valor base", positivo=True)
        suma += ponderacion
        filas.append((codigo, nombre, str(ponderacion), str(valor_base), _seg_texto(comp.get("fuente"), f"{codigo}: fuente", 300)))
    if suma != 1:
        raise _seg_error(f"Las ponderaciones deben sumar exactamente 1 (suman {suma}).")

    def operacion(conn):
        _seg_obtener(conn, seguimiento_id)
        version = conn.execute(
            "SELECT COALESCE(MAX(version), 0) + 1 FROM reajuste_formulas WHERE seguimiento_cc_id = ?", (seguimiento_id,)
        ).fetchone()[0]
        ahora = fecha_actual_iso()
        cursor = conn.execute(
            """
            INSERT INTO reajuste_formulas (seguimiento_cc_id, version, vigente_desde, mes_base, factor_rebase, permite_negativo,
                                           decimales_coeficiente, motivo, creado_por, creado_en)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (seguimiento_id, version, vigente_desde, mes_base, str(factor), 0 if payload.get("permite_negativo") is False else 1,
             decimales, motivo, perfil["usuario"], ahora),
        )
        formula_id = cursor.lastrowid
        conn.executemany(
            "INSERT INTO reajuste_componentes (formula_id, codigo, nombre, ponderacion, valor_base, fuente) VALUES (?, ?, ?, ?, ?, ?)",
            [(formula_id, *fila) for fila in filas],
        )
        certificado = conn.execute(
            "SELECT MIN(periodo_ejecucion) FROM certificados_cliente WHERE seguimiento_cc_id = ? AND estado = 'EMITIDO'",
            (seguimiento_id,),
        ).fetchone()[0]
        _rj_auditar(conn, seguimiento_id, f"Fórmula v{version} creada", "reajuste_formulas", formula_id, perfil["usuario"], {
            "vigente_desde": vigente_desde, "mes_base": mes_base, "factor_rebase": str(factor), "motivo": motivo,
            "componentes": [{"codigo": f[0], "ponderacion": f[2], "valor_base": f[3]} for f in filas],
            "retroactiva": bool(certificado and vigente_desde <= certificado),
        })
        return version

    version = _cert_ejecutar(operacion)
    return {"ok": True, "version": version, "mensaje": f"Fórmula v{version} guardada; queda pendiente de validación contractual."}


@app.post(REAJ_RUTA + "/formulas/{formula_id}/validar")
async def validar_formula_reajuste(request: Request, seguimiento_id: int, formula_id: int):
    perfil = _cert_requiere(request, "configurar_reajuste")
    payload = await _seg_leer_json(request)
    if payload.get("confirmo") is not True:
        raise _seg_error("Confirme que los datos de la versión coinciden con el contrato.")
    referencia = str(payload.get("referencia_contractual") or "").strip()
    if len(referencia) < REAJ_MIN_REFERENCIA:
        raise _seg_error(f"La referencia contractual es obligatoria (al menos {REAJ_MIN_REFERENCIA} caracteres).")
    referencia = _seg_texto(referencia, "Referencia contractual", 300)
    observacion = _seg_texto(payload.get("observacion"), "Observación", 1000)

    def operacion(conn):
        formula = conn.execute(
            "SELECT * FROM reajuste_formulas WHERE id = ? AND seguimiento_cc_id = ?", (formula_id, seguimiento_id)
        ).fetchone()
        if formula is None:
            raise _seg_error("Versión de fórmula no encontrada.", 404)
        if formula["validacion_contractual"] == "VALIDADA":
            raise _seg_error("La versión ya fue validada; si estaba mal, cree una versión nueva.", 409)
        ahora = fecha_actual_iso()
        conn.execute(
            """
            UPDATE reajuste_formulas SET validacion_contractual = 'VALIDADA', validada_por = ?, validada_en = ?,
                   referencia_contractual = ?, observacion_validacion = ? WHERE id = ?
            """,
            (perfil["usuario"], ahora, referencia, observacion, formula_id),
        )
        _rj_auditar(conn, seguimiento_id, f"Fórmula v{formula['version']} validada contractualmente", "reajuste_formulas",
                    formula_id, perfil["usuario"], {"referencia_contractual": referencia, "observacion": observacion})
        return formula["version"]

    version = _cert_ejecutar(operacion)
    return {"ok": True, "mensaje": f"Fórmula v{version} validada."}


@app.post(REAJ_RUTA + "/indices")
async def cargar_indice_reajuste(request: Request, seguimiento_id: int):
    perfil = _cert_requiere(request, "cargar_indices")
    payload = await _seg_leer_json(request)
    codigo = str(payload.get("codigo") or "").strip().upper()
    periodo = _rj_periodo(payload.get("periodo"), "Período")
    valor = _rj_decimal(payload.get("valor"), "Valor del índice", positivo=True)
    estado = _cert_opcion(payload.get("estado") or "DEFINITIVO", REAJ_ESTADOS_INDICE, "Estado del índice")
    fuente = _seg_texto(payload.get("fuente_ref"), "Fuente", 300)
    motivo = _seg_texto(payload.get("motivo"), "Motivo", 1000)

    def operacion(conn):
        _seg_obtener(conn, seguimiento_id)
        codigos = {f["codigo"] for f in conn.execute(
            "SELECT DISTINCT c.codigo FROM reajuste_componentes c JOIN reajuste_formulas f ON f.id = c.formula_id "
            "WHERE f.seguimiento_cc_id = ?", (seguimiento_id,)).fetchall()}
        if codigo not in codigos:
            raise _seg_error(f"El índice {codigo or '(sin código)'} no es componente de ninguna versión de la fórmula.")
        anterior = conn.execute(
            "SELECT * FROM reajuste_indices WHERE seguimiento_cc_id = ? AND codigo = ? AND periodo = ? ORDER BY version DESC LIMIT 1",
            (seguimiento_id, codigo, periodo),
        ).fetchone()
        version = (anterior["version"] + 1) if anterior else 1
        if anterior and len(motivo or "") < REAJ_MIN_MOTIVO:
            raise _seg_error(f"Es una corrección del índice: el motivo es obligatorio (al menos {REAJ_MIN_MOTIVO} caracteres).")
        if anterior and Decimal(anterior["valor"]) == valor and anterior["estado"] == estado:
            raise _seg_error("El valor y el estado no cambian respecto de la versión vigente.")
        ahora = fecha_actual_iso()
        cursor = conn.execute(
            """
            INSERT INTO reajuste_indices (seguimiento_cc_id, codigo, periodo, version, valor, estado, fuente_ref, motivo, cargado_por, cargado_en)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (seguimiento_id, codigo, periodo, version, str(valor), estado, fuente, motivo, perfil["usuario"], ahora),
        )
        usado = conn.execute(
            "SELECT COUNT(*) FROM certificados_cliente WHERE seguimiento_cc_id = ? AND estado = 'EMITIDO' AND periodo_ejecucion = ?",
            (seguimiento_id, periodo),
        ).fetchone()[0]
        _rj_auditar(conn, seguimiento_id, "Índice corregido" if anterior else "Índice cargado", "reajuste_indices", cursor.lastrowid,
                    perfil["usuario"], {
                        "codigo": codigo, "periodo": periodo, "version": version, "valor": str(valor), "estado": estado,
                        "valor_anterior": anterior["valor"] if anterior else None, "motivo": motivo, "certificados_emitidos_del_periodo": usado,
                    })
        return version, usado

    version, usado = _cert_ejecutar(operacion)
    mensaje = f"Índice {codigo} {_rj_periodo_texto(periodo)} registrado (versión {version})."
    if usado and version > 1:
        mensaje += " El período ya fue certificado: la diferencia quedará como retroactivo pendiente."
    return {"ok": True, "version": version, "mensaje": mensaje}


@app.post(REAJ_RUTA + "/previsiones")
async def registrar_prevision_reajuste(request: Request, seguimiento_id: int):
    perfil = _cert_requiere(request, "configurar_reajuste")
    payload = await _seg_leer_json(request)
    moneda = _seg_moneda(payload.get("moneda"))
    monto = _cert_cent(_seg_decimal(payload.get("monto"), "Monto de la previsión", requerido=True))
    motivo = str(payload.get("motivo") or "").strip()
    if len(motivo) < REAJ_MIN_MOTIVO_PREVISION:
        raise _seg_error(f"El motivo es obligatorio (al menos {REAJ_MIN_MOTIVO_PREVISION} caracteres).")

    def operacion(conn):
        _seg_obtener(conn, seguimiento_id)
        if not conn.execute(
            "SELECT 1 FROM Orden_de_compra_cliente WHERE seguimiento_cc_id = ? AND upper(trim(moneda)) = ? LIMIT 1", (seguimiento_id, moneda)
        ).fetchone():
            raise _seg_error(f"El seguimiento no tiene órdenes de compra en {moneda}.")
        cursor = conn.execute(
            "INSERT INTO reajuste_previsiones (seguimiento_cc_id, moneda, monto, motivo, creado_por, creado_en) VALUES (?, ?, ?, ?, ?, ?)",
            (seguimiento_id, moneda, float(monto), _seg_texto(motivo, "Motivo", 500), perfil["usuario"], fecha_actual_iso()),
        )
        _rj_auditar(conn, seguimiento_id, "Previsión registrada", "reajuste_previsiones", cursor.lastrowid, perfil["usuario"],
                    {"moneda": moneda, "monto": monto, "motivo": motivo})

    _cert_ejecutar(operacion)
    return {"ok": True, "mensaje": "Previsión de reajustes registrada."}


@app.post(REAJ_RUTA + "/reglas-descuento")
async def registrar_regla_descuento(request: Request, seguimiento_id: int):
    perfil = _cert_requiere(request, "configurar_reajuste")
    payload = await _seg_leer_json(request)
    concepto = _cert_opcion(payload.get("concepto"), CERT_CONCEPTOS_DESCUENTO, "Concepto")
    base = _cert_opcion(payload.get("base"), REAJ_BASES_DESCUENTO, "Base")
    porcentaje = None
    if base != "MANUAL":
        porcentaje = _rj_decimal(payload.get("porcentaje"), "Porcentaje", positivo=True)
        if porcentaje > 100:
            raise _seg_error("Porcentaje: no puede superar 100.")

    def operacion(conn):
        _seg_obtener(conn, seguimiento_id)
        actual = _rj_reglas_descuento(conn, seguimiento_id).get(concepto)
        if actual and actual["base"] == base and (actual["porcentaje"] is None if porcentaje is None else _cert_dec(actual["porcentaje"]) == porcentaje):
            raise _seg_error("La regla no cambia respecto de la vigente.")
        cursor = conn.execute(
            "INSERT INTO certificados_reglas_descuento (seguimiento_cc_id, concepto, base, porcentaje, creado_por, creado_en) VALUES (?, ?, ?, ?, ?, ?)",
            (seguimiento_id, concepto, base, float(porcentaje) if porcentaje is not None else None, perfil["usuario"], fecha_actual_iso()),
        )
        _rj_auditar(conn, seguimiento_id, "Base de descuento modificada", "certificados_reglas_descuento", cursor.lastrowid,
                    perfil["usuario"], {"concepto": concepto, "base": base, "porcentaje": porcentaje,
                                        "anterior": {"base": actual["base"], "porcentaje": actual["porcentaje"]} if actual else None})

    _cert_ejecutar(operacion)
    return {"ok": True, "mensaje": "Base de cálculo del descuento registrada."}


@app.post(REAJ_RUTA + "/numeracion")
async def registrar_numeracion_certificados(request: Request, seguimiento_id: int):
    perfil = _cert_requiere(request, "incorporar_historico")
    payload = await _seg_leer_json(request)
    proximo = _cert_id(payload.get("numero_proximo"), "Próximo número")
    if proximo is None or proximo < 1:
        raise _seg_error("Próximo número: debe ser un entero mayor o igual a 1.")
    motivo = str(payload.get("motivo") or "").strip()
    if len(motivo) < REAJ_MIN_MOTIVO:
        raise _seg_error(f"El motivo es obligatorio (al menos {REAJ_MIN_MOTIVO} caracteres).")

    def operacion(conn):
        seguimiento = _seg_obtener(conn, seguimiento_id)
        ultimo = conn.execute("SELECT COALESCE(MAX(numero), 0) FROM certificados_cliente WHERE seguimiento_cc_id = ?",
                              (seguimiento_id,)).fetchone()[0]
        if proximo <= ultimo:
            raise _seg_error(f"El próximo número debe ser mayor que {ultimo} (último número usado).", 409)
        inicial = _rj_saldo_inicial(conn, seguimiento_id)["registro"]
        if inicial and proximo <= inicial["hasta_numero"]:
            raise _seg_error(f"El acumulado inicial cubre hasta el N° {inicial['hasta_numero']}; el próximo debe ser mayor.", 409)
        conn.execute("UPDATE seguimiento_cc SET numero_proximo_certificado = ? WHERE id = ?", (proximo, seguimiento_id))
        _rj_auditar(conn, seguimiento_id, "Próximo número de certificado", "seguimiento_cc", seguimiento_id, perfil["usuario"],
                    {"anterior": seguimiento["numero_proximo_certificado"], "nuevo": proximo, "motivo": motivo})

    _cert_ejecutar(operacion)
    return {"ok": True, "mensaje": f"El próximo certificado será el N° {proximo}."}


@app.post(REAJ_RUTA + "/saldo-inicial")
async def registrar_saldo_inicial(request: Request, seguimiento_id: int):
    perfil = _cert_requiere(request, "incorporar_historico")
    payload = await _seg_leer_json(request)
    hasta = _cert_id(payload.get("hasta_numero"), "Hasta el certificado N°")
    if hasta is None or hasta < 1:
        raise _seg_error("Indique hasta qué número de certificado cubre el acumulado inicial.")
    justificacion = str(payload.get("justificacion") or "").strip()
    if len(justificacion) < CERT_MIN_JUSTIFICACION:
        raise _seg_error(f"La justificación es obligatoria (al menos {CERT_MIN_JUSTIFICACION} caracteres).")
    lineas = payload.get("lineas")
    if not isinstance(lineas, list) or not lineas:
        raise _seg_error("Cargue el acumulado de al menos una OC.")

    def operacion(conn):
        seguimiento = _seg_obtener(conn, seguimiento_id)
        modalidad = seguimiento["modalidad_certificacion"]
        if modalidad is None:
            modalidad = _cert_opcion(payload.get("modalidad"), CERT_MODALIDADES, "Modalidad")
            conn.execute("UPDATE seguimiento_cc SET modalidad_certificacion = ? WHERE id = ?", (modalidad, seguimiento_id))
        primero = conn.execute(
            "SELECT MIN(numero) FROM certificados_cliente WHERE seguimiento_cc_id = ? AND numero IS NOT NULL", (seguimiento_id,)
        ).fetchone()[0]
        if primero is not None and hasta >= primero:
            raise _seg_error(f"Ya existe el certificado N° {primero}: el acumulado inicial debe cubrir números anteriores.", 409)
        ordenes = _cert_ordenes(conn, seguimiento_id)
        filas, vistos = [], set()
        for linea in lineas:
            if not isinstance(linea, dict):
                raise _seg_error("Cada línea del acumulado inicial debe ser un objeto.")
            orden_id = _cert_id(linea.get("orden_compra_cliente_id"), "OC")
            if orden_id not in ordenes:
                raise _seg_error("La OC del acumulado inicial no pertenece a este seguimiento.")
            datos = ordenes[orden_id]
            item_id = _cert_id(linea.get("item_oc_cliente_id"), "Ítem")
            reajustes = _cert_cent(_rj_decimal(linea.get("reajustes_acumulados") or 0, "Reajustes acumulados", admite_negativo=True))
            cantidad = None
            if item_id is not None:
                item = next((i for i in datos["items"] if i["id"] == item_id), None)
                if item is None:
                    raise _seg_error(f"El ítem {item_id} no pertenece a la OC indicada.")
                if modalidad != "ITEMS":
                    raise _seg_error("En modalidad GLOBAL el acumulado inicial se carga por OC, no por ítem.")
                cantidad = _cert_cant(_seg_decimal(linea.get("cantidad"), f"Ítem {item['numero']}: cantidad", requerido=True))
                if cantidad > _cert_dec(item["cantidad"]):
                    raise _seg_error(f"Ítem {item['numero']}: la cantidad supera la contratada.")
                base = _cert_cent(_cert_dec(item["total"])) if cantidad == _cert_dec(item["cantidad"]) else _cert_cent(cantidad * _cert_dec(item["precio"]))
            else:
                base = _cert_cent(_seg_decimal(linea.get("base_acumulada") or 0, f"{_cert_etiqueta_oc(datos['orden'])}: base acumulada"))
                if modalidad == "ITEMS" and base != 0:
                    raise _seg_error("En modalidad por ítems la base acumulada se carga por ítem (cantidades); por OC solo los reajustes.")
            clave = (orden_id, item_id)
            if clave in vistos:
                raise _seg_error("Hay líneas repetidas en el acumulado inicial.")
            vistos.add(clave)
            filas.append((orden_id, item_id, float(cantidad) if cantidad is not None else None, float(base), float(reajustes)))
        ahora = fecha_actual_iso()
        anterior = _rj_saldo_inicial(conn, seguimiento_id)["registro"]
        cursor = conn.execute(
            "INSERT INTO certificados_saldo_inicial (seguimiento_cc_id, hasta_numero, justificacion, creado_por, creado_en) VALUES (?, ?, ?, ?, ?)",
            (seguimiento_id, hasta, _seg_texto(justificacion, "Justificación", 2000), perfil["usuario"], ahora),
        )
        conn.executemany(
            "INSERT INTO certificados_saldo_inicial_lineas (saldo_inicial_id, orden_compra_cliente_id, item_oc_cliente_id, cantidad, "
            "base_acumulada, reajustes_acumulados) VALUES (?, ?, ?, ?, ?, ?)",
            [(cursor.lastrowid, *fila) for fila in filas],
        )
        if (seguimiento["numero_proximo_certificado"] or 1) <= hasta:
            conn.execute("UPDATE seguimiento_cc SET numero_proximo_certificado = ? WHERE id = ?", (hasta + 1, seguimiento_id))
        _rj_auditar(conn, seguimiento_id, "Acumulado inicial corregido" if anterior else "Acumulado inicial registrado",
                    "certificados_saldo_inicial", cursor.lastrowid, perfil["usuario"], {
                        "hasta_numero": hasta, "justificacion": justificacion, "reemplaza_registro": anterior["id"] if anterior else None,
                        "lineas": [{"orden_compra_cliente_id": f[0], "item_oc_cliente_id": f[1], "cantidad": f[2],
                                    "base_acumulada": f[3], "reajustes_acumulados": f[4]} for f in filas],
                    })

    _cert_ejecutar(operacion)
    return {"ok": True, "mensaje": "Acumulado inicial registrado."}


@app.post(CERT_RUTA + "/historico")
async def incorporar_certificado_historico(request: Request, seguimiento_id: int):
    """Certificado emitido fuera del sistema: se registra como EMITIDO (origen HISTORICO) con los reajustes efectivamente pagados."""
    perfil = _cert_requiere(request, "incorporar_historico")
    payload = await _seg_leer_json(request)
    numero = _cert_id(payload.get("numero"), "Número")
    if numero is None or numero < 1:
        raise _seg_error("Indique el número del certificado anterior.")
    justificacion = str(payload.get("justificacion") or "").strip()
    if len(justificacion) < CERT_MIN_JUSTIFICACION:
        raise _seg_error(f"La justificación es obligatoria (al menos {CERT_MIN_JUSTIFICACION} caracteres).")
    pagados = []
    for pago in payload.get("reajustes_pagados") or []:
        if not isinstance(pago, dict):
            raise _seg_error("Cada reajuste pagado debe ser un objeto.")
        importe = _cert_cent(_rj_decimal(pago.get("importe"), "Reajuste pagado", admite_negativo=True))
        if importe == 0:
            continue
        coeficiente = _rj_decimal(pago.get("coeficiente"), "Coeficiente aplicado", requerido=False, positivo=True)
        pagados.append({
            "orden_compra_cliente_id": _cert_id(pago.get("orden_compra_cliente_id"), "OC"),
            "componente": _cert_opcion(pago.get("componente") or "POLINOMICA", REAJ_COMPONENTES, "Componente"),
            "importe": importe, "coeficiente": str(coeficiente) if coeficiente is not None else None,
        })
    archivos_creados = []

    def operacion(conn):
        if conn.execute("SELECT 1 FROM certificados_cliente WHERE seguimiento_cc_id = ? AND numero = ?", (seguimiento_id, numero)).fetchone():
            raise _seg_error(f"Ya existe el certificado N° {numero}.", 409)
        inicial = _rj_saldo_inicial(conn, seguimiento_id)["registro"]
        if inicial and numero <= inicial["hasta_numero"]:
            raise _seg_error(f"El N° {numero} ya está cubierto por el acumulado inicial (hasta el N° {inicial['hasta_numero']}).", 409)
        primero_sistema = conn.execute(
            "SELECT MIN(numero) FROM certificados_cliente WHERE seguimiento_cc_id = ? AND origen = 'SISTEMA' AND numero IS NOT NULL",
            (seguimiento_id,),
        ).fetchone()[0]
        if primero_sistema is not None and numero > primero_sistema:
            raise _seg_error(f"Los certificados anteriores deben numerarse antes del primero emitido en el sistema (N° {primero_sistema}).", 409)
        calculo = _cert_calcular(conn, seguimiento_id, payload, None, pagados)
        ordenes_cert = {l["orden_compra_cliente_id"] for l in calculo["lineas"]}
        if any(p["orden_compra_cliente_id"] not in ordenes_cert for p in pagados):
            raise _seg_error("Un reajuste pagado corresponde a una OC fuera del alcance del certificado.")
        ahora = fecha_actual_iso()
        emision = {"usuario": perfil["usuario"], "nombre": perfil.get("nombre_apellido"), "fecha": ahora}
        if calculo["cabecera"]["exceso_importe"] > 0:
            emision.update({"exceso_justificacion": justificacion, "exceso_autorizado_por": perfil["usuario"], "exceso_autorizado_en": ahora})
        certificado_id = _cert_guardar(conn, seguimiento_id, calculo, perfil["usuario"])
        snapshot = _cert_snapshot(conn, seguimiento_id, calculo, numero, emision)
        snapshot["historico"] = {"justificacion": justificacion, "incorporado_por": perfil["usuario"], "incorporado_en": ahora}
        contenido = _cert_pdf_bytes(snapshot, "REGISTRO HISTÓRICO")
        numero_texto = _cert_numero_texto(seguimiento_id, numero)
        ruta_relativa = os.path.join("Doc_Certificados", _numero_seguimiento_cliente(seguimiento_id), f"{numero_texto}-HISTORICO.pdf")
        ruta = os.path.join(DATA_DIR, ruta_relativa)
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        try:
            with open(ruta, "xb") as archivo:
                archivo.write(contenido)
        except FileExistsError:
            raise _seg_error(f"Ya existe el archivo {ruta_relativa}; no se sobrescribe.", 409)
        archivos_creados.append(ruta)
        conn.execute(
            """
            UPDATE certificados_cliente
            SET estado = 'EMITIDO', numero = ?, emitido_por = ?, emitido_en = ?, snapshot_json = ?, pdf_ruta = ?, pdf_sha256 = ?,
                exceso_justificacion = ?, exceso_autorizado_por = ?, exceso_autorizado_en = ?
            WHERE id = ? AND estado = 'BORRADOR'
            """,
            (numero, perfil["usuario"], ahora, json.dumps(snapshot, ensure_ascii=False, sort_keys=True), ruta_relativa.replace(os.sep, "/"),
             hashlib.sha256(contenido).hexdigest(), emision.get("exceso_justificacion"), emision.get("exceso_autorizado_por"),
             emision.get("exceso_autorizado_en"), certificado_id),
        )
        _cert_evento(conn, seguimiento_id, certificado_id, "HISTORICO_INCORPORADO", perfil["usuario"], {
            "numero": numero_texto, "importe_periodo": calculo["cabecera"]["importe_periodo"],
            "reajustes_pagados": calculo["cabecera"]["reajuste_periodo"], "justificacion": justificacion,
        })
        _rj_auditar(conn, seguimiento_id, "Certificado anterior incorporado", "certificados_cliente", certificado_id, perfil["usuario"], {
            "numero": numero_texto, "periodo": calculo["cabecera"]["periodo_ejecucion"], "base": calculo["cabecera"]["importe_periodo"],
            "reajustes_pagados": calculo["cabecera"]["reajuste_periodo"], "justificacion": justificacion,
        })
        return certificado_id, numero_texto

    try:
        certificado_id, numero_texto = _cert_ejecutar(operacion)
    except Exception:
        for ruta in archivos_creados:
            try:
                os.remove(ruta)
            except OSError:
                logger.exception("No se pudo eliminar el PDF de una incorporación revertida: %s", ruta)
        raise
    return {"ok": True, "certificado_id": certificado_id, "mensaje": f"Certificado {numero_texto} incorporado como histórico."}

def _guardar_ciclos_excavadora(conn, id_centro, payload):
    """Ciclos por hora de excavadora: parámetro de la obra para estimar el volumen excavado (Indicadores del supervisor)."""
    if "ciclos_hora_excavadora" not in payload:
        return
    try:
        valor = supervisor_obra.numero_positivo(payload["ciclos_hora_excavadora"], "Ciclos por hora de excavadora")
    except am.AmError as exc:
        raise HTTPException(status_code=400, detail=exc.mensaje)
    conn.execute("UPDATE centros_costos SET ciclos_hora_excavadora = ? WHERE id = ?", (valor, id_centro))


@app.get("/operaciones/centros-costos")
@app.get("/api/operaciones/centros-costos")
def listar_centros_costos(request: Request, todos: int = 0):
    # Lista de referencia que también usan Carga de Partes y Seguimiento: solo exige el módulo y devuelve solo los activos.
    # todos=1: también los inactivos (pantalla Centros de costos, para poder reactivarlos).
    _requiere_modulo(request, "operaciones")
    with get_sqlite_connection() as conn:
        filtro = "" if todos else "WHERE COALESCE(activo, 1) = 1 "
        filas = conn.execute(f"SELECT * FROM centros_costos {filtro}ORDER BY id").fetchall()
        return {"ok": True, "data": [dict(fila) for fila in filas]}


@app.put("/operaciones/centros-costos/{id_centro}/activo")
@app.put("/api/operaciones/centros-costos/{id_centro}/activo")
async def activar_centro_costo(request: Request, id_centro: int, payload: dict = Body(...)):
    """Activo / inactivo. Un centro inactivo no aparece en ningún listado para elegir; lo ya cargado con él se conserva."""
    activo = 1 if payload.get("activo") else 0
    try:
        _requiere_accion(request, "operaciones", "centros_costos", "editar")
    except HTTPException:
        if activo:
            raise
        _requiere_accion(request, "operaciones", "centros_costos", "eliminar")  # «Eliminar» siempre fue marcar inactivo
    with get_sqlite_connection() as conn:
        cursor = conn.execute("UPDATE centros_costos SET activo = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (activo, id_centro))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Centro de Costos no encontrado.")
        conn.commit()
    return {"ok": True, "id": id_centro, "activo": activo,
            "mensaje": f"Centro de Costos {id_centro} {'activado' if activo else 'marcado como inactivo: ya no aparece en los listados'}."}


@app.post("/operaciones/centros-costos")
@app.post("/api/operaciones/centros-costos")
async def crear_centro_costo(request: Request, payload: dict = Body(...)):
    _requiere_accion(request, "operaciones", "centros_costos", "crear")
    try:
        id_centro = int(payload.get("id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="El ID del Centro de Costos debe ser un número entero.")
    if id_centro <= 0:
        raise HTTPException(status_code=400, detail="El ID del Centro de Costos debe ser mayor que cero.")

    nombre = str(payload.get("nombre") or "").strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre del Centro de Costos es obligatorio.")

    datos = {
        "cliente_id": payload.get("cliente_id") or None,
        "proyecto_id": payload.get("proyecto_id") or None,
        "ubicacion": str(payload.get("ubicacion") or "").strip() or None,
        "responsable_id": str(payload.get("responsable_id") or "").strip() or None,
        "contrato": str(payload.get("contrato") or "").strip() or None,
        "orden_compra": str(payload.get("orden_compra") or "").strip() or None,
        "fecha_inicio": str(payload.get("fecha_inicio") or "").strip() or None,
        "fecha_fin_prevista": str(payload.get("fecha_fin_prevista") or "").strip() or None,
        "fecha_fin_real": str(payload.get("fecha_fin_real") or "").strip() or None,
        "estado": str(payload.get("estado") or "Planificación").strip() or "Planificación",
        "moneda": str(payload.get("moneda") or "USD").strip() or "USD",
        "importe_contratado": payload.get("importe_contratado") or 0,
        "presupuesto": payload.get("presupuesto") or 0,
        "observaciones": str(payload.get("observaciones") or "").strip() or None,
        "provincia": str(payload.get("provincia") or "").strip()[:100] or None,
    }

    with get_sqlite_connection() as conn:
        try:
            existente = conn.execute("SELECT COALESCE(activo, 1) FROM centros_costos WHERE id = ?", (id_centro,)).fetchone()
            if existente:
                raise HTTPException(status_code=400, detail="Ya existe un Centro de Costos con ese ID" + (
                    " (está inactivo: reactívelo desde el listado)." if not existente[0] else "."))
            if conn.execute(
                "SELECT 1 FROM centros_costos WHERE UPPER(TRIM(nombre)) = UPPER(TRIM(?))",
                (nombre,),
            ).fetchone():
                raise HTTPException(status_code=400, detail="Ya existe un Centro de Costos con ese nombre.")
            conn.execute(
                """
                INSERT INTO centros_costos (
                    id, nombre, activo, cliente_id, proyecto_id, ubicacion, responsable_id,
                    contrato, orden_compra, fecha_inicio, fecha_fin_prevista, fecha_fin_real,
                    estado, moneda, importe_contratado, presupuesto, observaciones, provincia, updated_at
                ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (id_centro, nombre, datos["cliente_id"], datos["proyecto_id"], datos["ubicacion"], datos["responsable_id"],
                 datos["contrato"], datos["orden_compra"], datos["fecha_inicio"], datos["fecha_fin_prevista"],
                 datos["fecha_fin_real"], datos["estado"], datos["moneda"], datos["importe_contratado"],
                 datos["presupuesto"], datos["observaciones"], datos["provincia"]),
            )
            if payload.get("combustible_provisto_cliente"):
                conn.execute("UPDATE centros_costos SET combustible_provisto_cliente = 1 WHERE id = ?", (id_centro,))
            _guardar_ciclos_excavadora(conn, id_centro, payload)
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="El ID o el nombre del Centro de Costos ya existe.")

        return {"ok": True, "id": id_centro, "mensaje": "Centro de Costos creado correctamente."}


@app.put("/operaciones/centros-costos/{id_centro}")
@app.put("/api/operaciones/centros-costos/{id_centro}")
async def editar_centro_costo(request: Request, id_centro: int, payload: dict = Body(...)):
    _requiere_accion(request, "operaciones", "centros_costos", "editar")
    nombre = str(payload.get("nombre") or "").strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre del Centro de Costos es obligatorio.")

    datos = {
        "cliente_id": payload.get("cliente_id") or None,
        "proyecto_id": payload.get("proyecto_id") or None,
        "ubicacion": str(payload.get("ubicacion") or "").strip() or None,
        "responsable_id": str(payload.get("responsable_id") or "").strip() or None,
        "contrato": str(payload.get("contrato") or "").strip() or None,
        "orden_compra": str(payload.get("orden_compra") or "").strip() or None,
        "fecha_inicio": str(payload.get("fecha_inicio") or "").strip() or None,
        "fecha_fin_prevista": str(payload.get("fecha_fin_prevista") or "").strip() or None,
        "fecha_fin_real": str(payload.get("fecha_fin_real") or "").strip() or None,
        "estado": str(payload.get("estado") or "Planificación").strip() or "Planificación",
        "moneda": str(payload.get("moneda") or "USD").strip() or "USD",
        "importe_contratado": payload.get("importe_contratado") or 0,
        "presupuesto": payload.get("presupuesto") or 0,
        "observaciones": str(payload.get("observaciones") or "").strip() or None,
        "provincia": str(payload.get("provincia") or "").strip()[:100] or None,
    }

    with get_sqlite_connection() as conn:
        try:
            if conn.execute(
                "SELECT 1 FROM centros_costos WHERE UPPER(TRIM(nombre)) = UPPER(TRIM(?)) AND id != ?",
                (nombre, id_centro),
            ).fetchone():
                raise HTTPException(status_code=400, detail="Ya existe un Centro de Costos con ese nombre.")
            cursor = conn.execute(
                """
                UPDATE centros_costos SET
                    nombre = ?, cliente_id = ?, proyecto_id = ?, ubicacion = ?, responsable_id = ?,
                    contrato = ?, orden_compra = ?, fecha_inicio = ?, fecha_fin_prevista = ?,
                    fecha_fin_real = ?, estado = ?, moneda = ?, importe_contratado = ?, presupuesto = ?,
                    observaciones = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (nombre, datos["cliente_id"], datos["proyecto_id"], datos["ubicacion"], datos["responsable_id"],
                 datos["contrato"], datos["orden_compra"], datos["fecha_inicio"], datos["fecha_fin_prevista"],
                 datos["fecha_fin_real"], datos["estado"], datos["moneda"], datos["importe_contratado"],
                 datos["presupuesto"], datos["observaciones"], id_centro),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Centro de Costos no encontrado.")
            # La provincia solo se modifica si el formulario la envía (los formularios previos no la conocen).
            if "provincia" in payload:
                conn.execute("UPDATE centros_costos SET provincia = ? WHERE id = ?", (datos["provincia"], id_centro))
            if "combustible_provisto_cliente" in payload:
                conn.execute("UPDATE centros_costos SET combustible_provisto_cliente = ? WHERE id = ?",
                             (1 if payload["combustible_provisto_cliente"] else 0, id_centro))
            _guardar_ciclos_excavadora(conn, id_centro, payload)
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="Ya existe un Centro de Costos con ese nombre.")

        return {"ok": True, "id": id_centro, "mensaje": "Centro de Costos actualizado correctamente."}


@app.delete("/operaciones/centros-costos/{id_centro}")
@app.delete("/api/operaciones/centros-costos/{id_centro}")
def eliminar_centro_costo(request: Request, id_centro: int):
    _requiere_accion(request, "operaciones", "centros_costos", "eliminar")
    with get_sqlite_connection() as conn:
        cursor = conn.execute(
            "UPDATE centros_costos SET activo = 0 WHERE id = ? AND COALESCE(activo, 1) = 1",
            (id_centro,),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Centro de Costos no encontrado.")
        conn.commit()

        return {"ok": True, "mensaje": "Centro de Costos eliminado correctamente."}


def _validar_centro_costo_operaciones(conn, valor: str, actual: str = "") -> str:
    """Solo centros activos. actual: al modificar un parte, su obra de antes se acepta aunque el centro ya esté inactivo."""
    ingresado = (valor or "").strip().lower()
    if not ingresado:
        raise HTTPException(status_code=400, detail="El Centro de Costos es obligatorio.")
    if actual and ingresado == actual.strip().lower():
        return actual.strip()

    centros = conn.execute(
        "SELECT id, nombre FROM centros_costos WHERE COALESCE(activo, 1) = 1 ORDER BY id"
    ).fetchall()
    for centro in centros:
        nombre = (centro["nombre"] or "").strip()
        oficial = f"{centro['id']} - {nombre}" if centro["id"] is not None else nombre
        if oficial.lower() == ingresado:
            return oficial

    raise HTTPException(status_code=400, detail="El Centro de Costos seleccionado no es válido.")


def _validar_ci_operaciones(conn, valor: str, ci_actual: str = "") -> str:
    """ci_actual: al modificar un parte, su CI de antes se acepta aunque el equipo ya esté inactivo."""
    ingresado = (valor or "").strip()
    if not ingresado:
        raise HTTPException(status_code=400, detail="El Código Interno del Equipo (CI) es obligatorio.")

    fila = conn.execute(
        "SELECT codigo, COALESCE(activo, 'SI') AS activo FROM vehiculos WHERE UPPER(TRIM(codigo)) = UPPER(TRIM(?)) LIMIT 1",
        (ingresado,),
    ).fetchone()
    if fila:
        if _vehiculo_activo_valor(fila["activo"]) == "NO" and ingresado.upper() != str(ci_actual or "").strip().upper():
            raise HTTPException(status_code=400, detail=f"El equipo {fila['codigo']} está inactivo (dado de baja en Vehículos).")
        return str(fila["codigo"] or ingresado).strip()

    historico = conn.execute(
        "SELECT ci FROM horas_maquinas WHERE UPPER(TRIM(ci)) = UPPER(TRIM(?)) LIMIT 1",
        (ingresado,),
    ).fetchone()
    if historico:
        return str(historico["ci"] or ingresado).strip()

    raise HTTPException(status_code=400, detail="El CI seleccionado no existe en la flota ni en el historial de partes.")


def _validar_cliente_operaciones(conn, valor: str, actual: str | None = None) -> str:
    """actual: al modificar un parte, su cliente de antes se acepta aunque no esté en el maestro (partes viejos o importados)."""
    ingresado = (valor or "").strip().lower()
    if actual is not None and ingresado == actual.strip().lower():
        return actual.strip()
    if not ingresado:
        raise HTTPException(status_code=400, detail="El Cliente es obligatorio.")

    clientes = conn.execute(
        "SELECT codigo, razon_social FROM clientes WHERE TRIM(COALESCE(codigo, '')) != '' ORDER BY codigo"
    ).fetchall()
    for cliente in clientes:
        codigo = str(cliente["codigo"] or "").strip()
        razon_social = str(cliente["razon_social"] or "").strip()
        oficial = f"{codigo} - {razon_social}"
        if oficial.lower() == ingresado:
            return oficial

    raise HTTPException(status_code=400, detail="El Cliente seleccionado no es válido.")


def _validar_control_supervisor_operaciones(conn, valor: str, actual: str | None = None) -> str:
    ingresado = (valor or "").strip()
    if not ingresado:
        return ""
    if actual is not None and ingresado == actual.strip():
        return ingresado

    existe = conn.execute(
        """
        SELECT 1 FROM personal
        WHERE UPPER(COALESCE(activo, 'ACTIVO')) = 'ACTIVO'
          AND TRIM(nombre) = ?
        LIMIT 1
        """,
        (ingresado,),
    ).fetchone()
    if not existe:
        raise HTTPException(status_code=400, detail="El Control Supervisor debe ser un empleado activo.")
    return ingresado


def _normalizar_maquinista_operaciones(conn, legajo, nombre):
    legajo_ingresado = str(legajo or "").strip()
    nombre_ingresado = str(nombre or "").strip()
    fila = None

    if legajo_ingresado:
        fila = conn.execute(
            """
            SELECT legajo, nombre
            FROM personal
            WHERE TRIM(CAST(legajo AS TEXT)) = TRIM(?)
            LIMIT 1
            """,
            (legajo_ingresado,),
        ).fetchone()
    if not fila and nombre_ingresado:
        fila = conn.execute(
            """
            SELECT legajo, nombre
            FROM personal
            WHERE UPPER(TRIM(nombre)) = UPPER(TRIM(?))
            LIMIT 1
            """,
            (nombre_ingresado,),
        ).fetchone()

    if not fila:
        return legajo_ingresado, nombre_ingresado
    return str(fila["legajo"] or "").strip(), str(fila["nombre"] or "").strip()


# Control de continuidad del horómetro / odómetro: solo se evalúan partes con fecha desde este día inclusive.
# El primer parte de cada equipo desde la fecha de corte es el punto de partida (no se compara con los anteriores).
FECHA_INICIO_CONTROL_HOROMETRO = os.getenv("FECHA_INICIO_CONTROL_HOROMETRO", "").strip() or "2026-01-01"
# Orden cronológico del control: fecha, turno Día antes que Noche, N.º de parte.
HM_ORDEN_CRONOLOGICO = (
    "fecha_parte, CASE WHEN LOWER(COALESCE(turno, '')) LIKE '%noche%' THEN 1 ELSE 0 END, "
    "CAST(TRIM(nro_parte) AS INTEGER), id"
)


def _hm_valor_sql(col: str) -> str:
    """Valor numérico de hs/km guardado como texto o número; 0, vacío o texto = no informado (NULL)."""
    v = f"CAST(REPLACE(TRIM(CAST({col} AS TEXT)), ',', '.') AS REAL)"
    return f"CASE WHEN {v} > 0 THEN {v} END"


def _hm_inconsistencias_cte(ci: str | None = None):
    """CTE `inc` con una fila por parte inconsistente (columnas inc_*), y sus parámetros.
    Compara cada parte con el anterior del mismo equipo (aunque haya días sin partes en el medio):
    Hs inicio ≠ Hs final anterior, Km inicio ≠ Km final anterior, y Hs final < Hs inicio del mismo parte.
    Los valores no informados (vacío o 0) no se comparan."""
    # Las fechas futuras (errores de tipeo, p. ej. "5023-07-10") quedan fuera: romperían el orden cronológico.
    condiciones = [OP_FECHA_VALIDA, "fecha_parte >= ?", "fecha_parte <= date('now', 'localtime', '+1 day')", "TRIM(COALESCE(ci, '')) <> ''"]
    params: list = [FECHA_INICIO_CONTROL_HOROMETRO]
    if ci and ci.strip():
        condiciones.append("UPPER(TRIM(ci)) = UPPER(TRIM(?))")
        params.append(ci.strip())
    cte = f"""
        inc_base AS (
            SELECT id, UPPER(TRIM(ci)) AS ci_n, fecha_parte, turno, nro_parte,
                   {_hm_valor_sql('hs_inicio')} AS hi, {_hm_valor_sql('hs_final')} AS hf,
                   {_hm_valor_sql('km_inicio')} AS ki, {_hm_valor_sql('km_final')} AS kf
            FROM horas_maquinas WHERE {' AND '.join(condiciones)}
        ),
        inc_lag AS (
            SELECT id, hi, hf, ki,
                   LAG(hf) OVER w AS p_hf, LAG(kf) OVER w AS p_kf,
                   LAG(TRIM(nro_parte)) OVER w AS p_nro, LAG(fecha_parte) OVER w AS p_fecha
            FROM inc_base WINDOW w AS (PARTITION BY ci_n ORDER BY {HM_ORDEN_CRONOLOGICO})
        ),
        inc_calc AS (
            SELECT id AS inc_id, p_nro AS inc_prev_nro, p_fecha AS inc_prev_fecha,
                   CASE WHEN hi IS NOT NULL AND p_hf IS NOT NULL AND ABS(hi - p_hf) > 0.05 THEN p_hf END AS inc_hs_esperado,
                   CASE WHEN ki IS NOT NULL AND p_kf IS NOT NULL AND ABS(ki - p_kf) > 0.05 THEN p_kf END AS inc_km_esperado,
                   CASE WHEN hi IS NOT NULL AND hf IS NOT NULL AND hf < hi THEN 1 ELSE 0 END AS inc_hs_invertido
            FROM inc_lag
        ),
        inc AS (
            SELECT * FROM inc_calc
            WHERE inc_hs_esperado IS NOT NULL OR inc_km_esperado IS NOT NULL OR inc_hs_invertido = 1
        )"""
    return cte, params


def _hm_orden_correlativo(alias: str = "", desc: bool = True) -> str:
    """ORDER BY de los partes: fecha, Hs inicio (horómetro), Km inicio y N.º de parte, para que los turnos
    de un mismo día queden seguidos y las horas correlativas. hs_inicio y nro_parte se guardan como texto
    ("5404", "7463.2", "s/p"): se comparan como número (la coma decimal se toma como punto)."""
    a = f"{alias}." if alias else ""
    d = " DESC" if desc else ""
    return (
        f"{a}fecha_parte{d}, "
        f"CAST(REPLACE(TRIM({a}hs_inicio), ',', '.') AS REAL){d}, "
        f"CAST(REPLACE(TRIM({a}km_inicio), ',', '.') AS REAL){d}, "
        f"CAST(TRIM({a}nro_parte) AS INTEGER){d}, {a}id{d}"
    )


def _consultar_horas_maquinas_filas(conn, ci: str | None, fecha_desde: str | None, fecha_hasta: str | None, q: str | None,
                                    obra: str | None = None, legajo: str | None = None, estado: str | None = None,
                                    origen: str | None = None):
    condiciones = ["1=1"]
    params = []
    if ci and ci.strip():
        condiciones.append("UPPER(ci) = UPPER(?)")
        params.append(ci.strip())
    # Obra, operador, estado y origen: mismo criterio que el Panel (/operaciones/dashboard-partes).
    if obra and obra.strip():
        condiciones.append("COALESCE(NULLIF(TRIM(obra), ''), 'Sin centro de costos') = ?")
        params.append(obra.strip())
    if legajo and legajo.strip():
        condiciones.append("TRIM(COALESCE(legajo_empleado, '')) = ?")
        params.append(legajo.strip())
    if estado == "pendientes":
        condiciones.append("TRIM(COALESCE(control, '')) = ''")
    elif estado == "controlados":
        condiciones.append("TRIM(COALESCE(control, '')) != ''")
    if origen == "app":
        condiciones.append("origen_carga = 'APP_OPERADOR'")
    elif origen == "escritorio":
        condiciones.append("COALESCE(origen_carga, '') != 'APP_OPERADOR'")
    if fecha_desde and fecha_desde.strip():
        condiciones.append("fecha_parte >= ?")
        params.append(fecha_desde.strip())
    if fecha_hasta and fecha_hasta.strip():
        condiciones.append("fecha_parte <= ?")
        params.append(fecha_hasta.strip())
    if q and q.strip():
        busq = f"%{q.strip()}%"
        condiciones.append(
            """(
                nro_parte LIKE ? OR
                maquinista LIKE ? OR
                obra LIKE ? OR
                proyecto LIKE ? OR
                cliente LIKE ? OR
                descripcion_trabajos LIKE ? OR
                novedades LIKE ? OR
                legajo_empleado LIKE ? OR
                acoplado LIKE ? OR
                turno LIKE ? OR
                firma_parte LIKE ?
            )"""
        )
        params.extend([busq] * 11)

    where_clause = " AND ".join(condiciones)
    return where_clause, params


@app.get("/operaciones/horas-maquinas")
@app.get("/api/horas-maquinas")
def listar_horas_maquinas(
    request: Request,
    ci: str | None = Query(None),
    fecha_desde: str | None = Query(None),
    fecha_hasta: str | None = Query(None),
    q: str | None = Query(None),
    busqueda: str | None = Query(None),
    obra: str | None = Query(None),
    legajo: str | None = Query(None),
    estado: str | None = Query(None),
    origen: str | None = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(30, ge=1, le=500),
    solo_inconsistencias: bool = Query(False),
):
    _requiere_accion(request, "operaciones", "carga_partes_diarios", "consultar")
    search_term = q or busqueda
    with get_sqlite_connection() as conn:
        where_clause, params = _consultar_horas_maquinas_filas(conn, ci, fecha_desde, fecha_hasta, search_term,
                                                               obra, legajo, estado, origen)
        # El control se calcula sobre todos los partes del equipo (no solo la página) y se une a cada fila.
        inc_cte, inc_params = _hm_inconsistencias_cte(ci)
        desde_sql = f"FROM horas_maquinas LEFT JOIN inc ON inc.inc_id = horas_maquinas.id WHERE {where_clause}"

        conteo = conn.execute(
            f"WITH {inc_cte} SELECT COUNT(*), COUNT(inc.inc_id) {desde_sql}",
            inc_params + params,
        ).fetchone()
        inconsistencias = conteo[1] if conteo else 0
        if solo_inconsistencias:
            desde_sql += " AND inc.inc_id IS NOT NULL"
        total = inconsistencias if solo_inconsistencias else (conteo[0] if conteo else 0)

        offset = (page - 1) * limit
        query = f"""
            WITH {inc_cte}
            SELECT horas_maquinas.*, inc.*,
                   (SELECT r.usuario || '|' || r.fecha || '|' || json_array_length(r.cambios_json) FROM partes_revisiones r
                     WHERE r.parte_id = horas_maquinas.id AND r.deshecha_en IS NULL ORDER BY r.id DESC LIMIT 1) AS revision {desde_sql}
            ORDER BY {_hm_orden_correlativo()}
            LIMIT ? OFFSET ?
        """
        filas = conn.execute(query, inc_params + params + [limit, offset]).fetchall()
        data = [dict(f) for f in filas]

        total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1

        return {
            "ok": True,
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": total_pages,
            "ci_seleccionado": ci or "",
            "inconsistencias": inconsistencias,
            "fecha_inicio_control": FECHA_INICIO_CONTROL_HOROMETRO,
            "data": data
        }

@app.get("/operaciones/horas-maquinas/ultimo-horometro")
@app.get("/api/horas-maquinas/ultimo-horometro")
def obtener_ultimo_horometro(request: Request, ci: str = Query(..., min_length=1)):
    _requiere_panel(request, "operaciones", "carga_partes_diarios")
    with get_sqlite_connection() as conn:
        fila = conn.execute(
            f"""
            SELECT hs_final, fecha_parte, nro_parte, id
            FROM horas_maquinas
            WHERE UPPER(TRIM(ci)) = UPPER(TRIM(?))
              AND hs_final IS NOT NULL
              AND TRIM(CAST(hs_final AS TEXT)) != ''
            ORDER BY ({OP_FECHA_VALIDA}) DESC, fecha_parte DESC,
                     CASE WHEN LOWER(COALESCE(turno, '')) LIKE '%noche%' THEN 1 ELSE 0 END DESC,
                     CAST(TRIM(nro_parte) AS INTEGER) DESC, id DESC
            LIMIT 1
            """,
            (ci.strip(),),
        ).fetchone()

        if not fila:
            return {"ok": True, "encontrado": False, "hs_final": None}

        return {
            "ok": True,
            "encontrado": True,
            "hs_final": float(fila["hs_final"] or 0),
            "fecha_parte": fila["fecha_parte"] or "",
            "id": fila["id"],
        }


@app.get("/operaciones/horas-maquinas/ultimo-kilometro")
@app.get("/api/horas-maquinas/ultimo-kilometro")
def obtener_ultimo_kilometro(request: Request, ci: str = Query(..., min_length=1)):
    _requiere_panel(request, "operaciones", "carga_partes_diarios")
    with get_sqlite_connection() as conn:
        fila = conn.execute(
            f"""
            SELECT km_final, fecha_parte, nro_parte, id
            FROM horas_maquinas
            WHERE UPPER(TRIM(ci)) = UPPER(TRIM(?))
              AND km_final IS NOT NULL
              AND TRIM(CAST(km_final AS TEXT)) != ''
            ORDER BY ({OP_FECHA_VALIDA}) DESC, fecha_parte DESC,
                     CASE WHEN LOWER(COALESCE(turno, '')) LIKE '%noche%' THEN 1 ELSE 0 END DESC,
                     CAST(TRIM(nro_parte) AS INTEGER) DESC, id DESC
            LIMIT 1
            """,
            (ci.strip(),),
        ).fetchone()

        if not fila:
            return {"ok": True, "encontrado": False, "km_final": None}

        return {
            "ok": True,
            "encontrado": True,
            "km_final": float(fila["km_final"] or 0),
            "fecha_parte": fila["fecha_parte"] or "",
            "id": fila["id"],
        }


@app.get("/operaciones/horas-maquinas-exportar")
@app.get("/operaciones/horas-maquinas/exportar")
@app.get("/api/horas-maquinas-exportar")
@app.get("/api/horas-maquinas/exportar")
def exportar_horas_maquinas_excel(
    request: Request,
    ci: str | None = Query(None),
    fecha_desde: str | None = Query(None),
    fecha_hasta: str | None = Query(None),
    q: str | None = Query(None),
    busqueda: str | None = Query(None),
    obra: str | None = Query(None),
    legajo: str | None = Query(None),
    estado: str | None = Query(None),
    origen: str | None = Query(None),
    columnas: str | None = Query(None),
    subtotales: bool = Query(False),
    limit: int | None = Query(None, ge=1, le=10000),
):
    perfil = _requiere_accion(request, "operaciones", "carga_partes_diarios", "exportar_excel")
    if columnas is not None:
        # Exportación del Panel de operaciones: mismos filtros que la tarjeta "Partes cargados", sin tope.
        return _hm_exportar_panel(perfil, fecha_desde, fecha_hasta, origen, estado, obra, legajo, ci, columnas, subtotales)
    search_term = q or busqueda

    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"No se pudo cargar generador Excel: {exc}")

    with get_sqlite_connection() as conn:
        where_clause, params = _consultar_horas_maquinas_filas(conn, ci, fecha_desde, fecha_hasta, search_term,
                                                               obra, legajo, estado, origen)
        limite_sql = limit if limit and limit > 0 else 5000
        query = f"""
            SELECT * FROM horas_maquinas
            WHERE {where_clause}
            ORDER BY {_hm_orden_correlativo()}
            LIMIT {int(limite_sql)}
        """
        filas = conn.execute(query, params).fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = f"Partes_{ci or 'General'}"[:31]

    # Encabezados
    columnas_export = [
        ("ID", "id"),
        ("CI", "ci"),
        ("FECHA PARTE", "fecha_parte"),
        ("NRO PARTE", "nro_parte"),
        ("LEGAJO", "legajo_empleado"),
        ("MAQUINISTA", "maquinista"),
        ("OBRA", "obra"),
        ("PROYECTO", "proyecto"),
        ("DESCRIPCIÓN TRABAJOS", "descripcion_trabajos"),
        ("TURNO", "turno"),
        ("ACOPLADO", "acoplado"),
        ("CLIENTE", "cliente"),
        ("ORDEN COMPRA", "orden_compra"),
        ("HS INICIO", "hs_inicio"),
        ("HS FINAL", "hs_final"),
        ("TOTAL HS", "total_hs"),
        ("KM INICIO", "km_inicio"),
        ("KM FINAL", "km_final"),
        ("KM TOTAL", "km_total"),
        ("VIAJES", "viajes"),
        ("GASOIL (LTS)", "gasoil"),
        ("ACEITE (LTS)", "aceite"),
        ("NOVEDADES", "novedades"),
        ("FIRMA PARTE", "firma_parte"),
        ("HS DESPLAZAMIENTO", "hs_desplazamiento"),
        ("HS MANTENIMIENTO", "hs_mantenimiento"),
        ("HS REPARACIONES", "hs_reparaciones"),
        ("HS DISPOSICION", "hs_disposicion"),
        ("TOTAL HS CONTROL", "total_hs_control"),
        ("NO PROGRAMADAS", "no_programadas"),
        ("CERTIFICADO", "certificado"),
        ("ESTADO SUB ALQUILER", "estado_sub_alquiler"),
        ("CONTROL SUPERVISOR", "control_supervisor"),
        ("CONTROL", "control"),
    ]

    header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1")
    )

    ws.append([c[0] for c in columnas_export])
    for col_idx in range(1, len(columnas_export) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = thin_border

    row_font = Font(name="Segoe UI", size=10)
    for r_idx, f in enumerate(filas, start=2):
        row_data = []
        for _, col_name in columnas_export:
            val = f[col_name] if col_name in f.keys() else ""
            if val is None:
                val = ""
            row_data.append(val)
        ws.append(row_data)
        for col_idx in range(1, len(columnas_export) + 1):
            cell = ws.cell(row=r_idx, column=col_idx)
            cell.font = row_font
            cell.border = thin_border

    for column_cells in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in column_cells)
        ws.column_dimensions[column_cells[0].column_letter].width = min(max(12, max_len + 3), 45)

    sin_controlar = sum(1 for f in filas if not am.controlado(dict(f)))
    if sin_controlar:  # al pie y en el encabezado de impresión: la fila 1 sigue siendo la de títulos
        leyenda = am.leyenda_preliminar(sin_controlar, len(filas))
        ws.append([])
        ws.append([leyenda])
        ws.cell(ws.max_row, 1).font = Font(name="Segoe UI", size=11, bold=True, color="B45309")
        ws.oddHeader.center.text = leyenda

    out = io.BytesIO()
    wb.save(out)
    contenido = out.getvalue()
    out.close()

    tag_ci = f"_{ci}" if ci else ""
    nombre = f"Partes_Diarios{tag_ci}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@app.get("/operaciones/horas-maquinas/{id_parte}")
@app.get("/api/horas-maquinas/{id_parte}")
def obtener_hora_maquina_detalle(request: Request, id_parte: int):
    _requiere_accion(request, "operaciones", "carga_partes_diarios", "consultar")
    with get_sqlite_connection() as conn:
        fila = conn.execute(
            "SELECT * FROM horas_maquinas WHERE id = ?",
            (id_parte,),
        ).fetchone()
        if not fila:
            raise HTTPException(status_code=404, detail="Parte diario no encontrado")
        data = dict(fila)
        data["foto"] = _foto_info(conn, fila)
        data["revisiones"] = supervisor_obra.revisiones(conn, id_parte)
        return {"ok": True, "data": data}


def _insertar_parte_diario(conn, payload: dict, origen_carga=None):
    """Valida y registra un parte diario; lo usan el escritorio y la app de operadores.

    No hace commit: devuelve (id, ci, nro_parte) y el llamador confirma la transacción.
    """
    ci = str(payload.get("ci") or "").strip()
    fecha_parte = str(payload.get("fecha_parte") or "").strip()
    nro_parte = str(payload.get("nro_parte") or "").strip()
    maquinista = str(payload.get("maquinista") or "").strip()
    descripcion_trabajos = str(payload.get("descripcion_trabajos") or "").strip()

    if not ci:
        raise HTTPException(status_code=400, detail="El Código Interno del Equipo (CI) es obligatorio.")
    if not fecha_parte:
        raise HTTPException(status_code=400, detail="La Fecha de Parte es obligatoria.")
    if not nro_parte:
        raise HTTPException(status_code=400, detail="El Nº de Parte es obligatorio.")
    if not maquinista:
        raise HTTPException(status_code=400, detail="El Maquinista es obligatorio.")
    if not descripcion_trabajos:
        raise HTTPException(status_code=400, detail="La Descripción de Trabajos Realizados es obligatoria.")

    # Validar duplicados por ci + fecha_parte + nro_parte
    ci = _validar_ci_operaciones(conn, ci)
    centro_costo = _validar_centro_costo_operaciones(conn, payload.get("obra") or payload.get("proyecto"))
    cliente = _validar_cliente_operaciones(conn, payload.get("cliente"))
    control_supervisor = _validar_control_supervisor_operaciones(conn, payload.get("control_supervisor"))
    legajo_empleado, maquinista = _normalizar_maquinista_operaciones(
        conn, payload.get("legajo_empleado"), maquinista
    )
    dup = conn.execute(
        """
        SELECT id FROM horas_maquinas
        WHERE UPPER(ci) = UPPER(?) AND fecha_parte = ? AND UPPER(nro_parte) = UPPER(?)
        """,
        (ci, fecha_parte, nro_parte),
    ).fetchone()
    if dup:
        raise HTTPException(
            status_code=400,
            detail=f"Ya existe un parte registrado con el Nº {nro_parte} para el equipo {ci} en la fecha {fecha_parte}."
        )

    # Calculo y validaciones numericas
    hs_inicio = _parse_op_entero(payload.get("hs_inicio"), "El horómetro inicial")
    hs_final = _parse_op_entero(payload.get("hs_final"), "El horómetro final")
    total_hs = _parse_op_entero(payload.get("total_hs"), "El total de horas")
    if hs_final >= hs_inicio and hs_final > 0:
        total_hs = hs_final - hs_inicio

    km_inicio = _parse_op_entero(payload.get("km_inicio"), "El kilómetro inicial")
    km_final = _parse_op_entero(payload.get("km_final"), "El kilómetro final")
    km_total = _parse_op_entero(payload.get("km_total"), "El total de kilómetros")
    if km_final >= km_inicio and km_final > 0:
        km_total = km_final - km_inicio

    hs_desplazamiento = _parse_op_num(payload.get("hs_desplazamiento"), 0.0)
    hs_mantenimiento = _parse_op_num(payload.get("hs_mantenimiento"), 0.0)
    hs_reparaciones = _parse_op_num(payload.get("hs_reparaciones"), 0.0)
    hs_disposicion = _parse_op_num(payload.get("hs_disposicion"), 0.0)
    hs_reales = round(total_hs + hs_desplazamiento + hs_mantenimiento + hs_reparaciones + hs_disposicion, 2)
    total_hs_control = hs_reales

    viajes = _parse_op_num(payload.get("viajes") or payload.get("total_viajes"), 0.0)
    gasoil = _parse_op_num(payload.get("gasoil"), 0.0)
    aceite = _parse_op_num(payload.get("aceite"), 0.0)

    no_programadas = str(payload.get("no_programadas") or "").strip()

    # Control del horómetro (Mantenimiento): bloquea una jornada imposible; retrocesos y saltos frente al parte
    # anterior del equipo se cargan igual y quedan como «lecturas a revisar».
    bloqueo_lectura, avisos_lectura = mpv.revisar_lecturas(conn, ci, fecha_parte, hs_inicio, hs_final, km_inicio, km_final)
    if bloqueo_lectura:
        raise HTTPException(status_code=400, detail=bloqueo_lectura)

    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO horas_maquinas (
            ci, fecha_parte, nro_parte, legajo_empleado, maquinista,
            obra, proyecto, descripcion_trabajos, turno, acoplado,
            cliente, orden_compra, hs_inicio, hs_final, total_hs,
            km_inicio, km_final, km_total, viajes, gasoil, aceite,
            novedades, firma_parte, hs_desplazamiento, hs_mantenimiento,
            hs_reparaciones, hs_disposicion, total_hs_control, no_programadas,
            certificado, estado_sub_alquiler, control_supervisor, control, origen_carga, created_at
        ) VALUES (
            ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?, ?, CURRENT_TIMESTAMP
        )
        """,
        (
            ci,
            fecha_parte,
            nro_parte,
            legajo_empleado,
            maquinista,
            centro_costo,
            centro_costo,
            descripcion_trabajos,
            str(payload.get("turno") or "").strip(),
            str(payload.get("acoplado") or "").strip(),
            cliente,
            str(payload.get("orden_compra") or "").strip(),
            str(payload.get("hs_inicio") or hs_inicio),
            str(payload.get("hs_final") or hs_final),
            total_hs,
            km_inicio,
            km_final,
            km_total,
            viajes,
            gasoil,
            aceite,
            str(payload.get("novedades") or "").strip(),
            str(payload.get("firma_parte") or "").strip(),
            hs_desplazamiento,
            hs_mantenimiento,
            hs_reparaciones,
            hs_disposicion,
            total_hs_control,
            no_programadas,
            str(payload.get("certificado") or "").strip() or None,
            str(payload.get("estado_sub_alquiler") or "").strip() or None,
            control_supervisor or None,
            str(payload.get("control") or "").strip() or None,
            origen_carga,
        ),
    )
    mpv.registrar_observadas(conn, cursor.lastrowid, ci, fecha_parte, avisos_lectura, origen_carga or "ESCRITORIO")
    return cursor.lastrowid, ci, nro_parte


@app.post("/operaciones/horas-maquinas")
@app.post("/api/horas-maquinas")
async def crear_hora_maquina(request: Request, payload: dict = Body(...)):
    _requiere_accion(request, "operaciones", "carga_partes_diarios", "crear")
    with get_sqlite_connection() as conn:
        nuevo_id, ci, nro_parte = _insertar_parte_diario(conn, payload)
        conn.commit()
    _mt_revisar_preventivo(ci)  # la lectura nueva puede vencer un preventivo
    return {
        "ok": True,
        "id": nuevo_id,
        "mensaje": f"Parte Diario Nº {nro_parte} cargado exitosamente para el equipo {ci}."
    }


@app.put("/operaciones/horas-maquinas/{id_parte}")
@app.put("/api/horas-maquinas/{id_parte}")
async def actualizar_hora_maquina(request: Request, id_parte: int, payload: dict = Body(...)):
    perfil = _requiere_accion(request, "operaciones", "carga_partes_diarios", "editar")
    with get_sqlite_connection() as conn:
        nro_parte = _actualizar_parte_diario(conn, id_parte, payload)
        conn.commit()
    return {
        "ok": True,
        "id": id_parte,
        "mensaje": f"Parte Diario Nº {nro_parte} actualizado exitosamente."
    }


def _actualizar_parte_diario(conn, id_parte: int, payload: dict) -> str:
    """Valida y modifica un parte diario; lo usan el escritorio y la revisión del supervisor de obra.

    Cliente, Supervisor SMG, CI y obra que el parte ya tenía se aceptan aunque hoy no sean válidos (partes viejos o importados).
    No hace commit: devuelve el N.º de parte y el llamador confirma la transacción.
    """
    ci = str(payload.get("ci") or "").strip()
    fecha_parte = str(payload.get("fecha_parte") or "").strip()
    nro_parte = str(payload.get("nro_parte") or "").strip()
    maquinista = str(payload.get("maquinista") or "").strip()
    descripcion_trabajos = str(payload.get("descripcion_trabajos") or "").strip()

    if not ci:
        raise HTTPException(status_code=400, detail="El Código Interno del Equipo (CI) es obligatorio.")
    if not fecha_parte:
        raise HTTPException(status_code=400, detail="La Fecha de Parte es obligatoria.")
    if not nro_parte:
        raise HTTPException(status_code=400, detail="El Nº de Parte es obligatorio.")
    if not maquinista:
        raise HTTPException(status_code=400, detail="El Maquinista es obligatorio.")
    if not descripcion_trabajos:
        raise HTTPException(status_code=400, detail="La Descripción de Trabajos Realizados es obligatoria.")

    anterior_ci = conn.execute("SELECT * FROM horas_maquinas WHERE id = ?", (id_parte,)).fetchone()
    ci = _validar_ci_operaciones(conn, ci, anterior_ci["ci"] if anterior_ci else "")
    centro_costo = _validar_centro_costo_operaciones(conn, payload.get("obra") or payload.get("proyecto"),
                                                     (anterior_ci["obra"] or "") if anterior_ci else "")
    cliente = _validar_cliente_operaciones(conn, payload.get("cliente"), (anterior_ci["cliente"] or "") if anterior_ci else None)
    control_supervisor = _validar_control_supervisor_operaciones(conn, payload.get("control_supervisor"),
                                                                (anterior_ci["control_supervisor"] or "") if anterior_ci else None)
    legajo_empleado, maquinista = _normalizar_maquinista_operaciones(
        conn, payload.get("legajo_empleado"), maquinista
    )
    actual = conn.execute("SELECT id FROM horas_maquinas WHERE id = ?", (id_parte,)).fetchone()
    if not actual:
        raise HTTPException(status_code=404, detail="El registro a modificar no existe.")

    # Validar duplicados contra otros registros
    dup = conn.execute(
        """
        SELECT id FROM horas_maquinas
        WHERE UPPER(ci) = UPPER(?) AND fecha_parte = ? AND UPPER(nro_parte) = UPPER(?) AND id != ?
        """,
        (ci, fecha_parte, nro_parte, id_parte),
    ).fetchone()
    if dup:
        raise HTTPException(
            status_code=400,
            detail=f"Ya existe otro parte registrado con el Nº {nro_parte} para el equipo {ci} en la fecha {fecha_parte}."
        )

    hs_inicio = _parse_op_entero(payload.get("hs_inicio"), "El horómetro inicial")
    hs_final = _parse_op_entero(payload.get("hs_final"), "El horómetro final")
    total_hs = _parse_op_entero(payload.get("total_hs"), "El total de horas")
    if hs_final >= hs_inicio and hs_final > 0:
        total_hs = hs_final - hs_inicio

    km_inicio = _parse_op_entero(payload.get("km_inicio"), "El kilómetro inicial")
    km_final = _parse_op_entero(payload.get("km_final"), "El kilómetro final")
    km_total = _parse_op_entero(payload.get("km_total"), "El total de kilómetros")
    if km_final >= km_inicio and km_final > 0:
        km_total = km_final - km_inicio

    hs_desplazamiento = _parse_op_num(payload.get("hs_desplazamiento"), 0.0)
    hs_mantenimiento = _parse_op_num(payload.get("hs_mantenimiento"), 0.0)
    hs_reparaciones = _parse_op_num(payload.get("hs_reparaciones"), 0.0)
    hs_disposicion = _parse_op_num(payload.get("hs_disposicion"), 0.0)

    hs_reales = round(total_hs + hs_desplazamiento + hs_mantenimiento + hs_reparaciones + hs_disposicion, 2)
    total_hs_control = hs_reales

    viajes = _parse_op_num(payload.get("viajes") or payload.get("total_viajes"), 0.0)
    gasoil = _parse_op_num(payload.get("gasoil"), 0.0)
    aceite = _parse_op_num(payload.get("aceite"), 0.0)
    no_programadas = str(payload.get("no_programadas") or "").strip()

    conn.execute(
        """
        UPDATE horas_maquinas SET
            ci = ?,
            fecha_parte = ?,
            nro_parte = ?,
            legajo_empleado = ?,
            maquinista = ?,
            obra = ?,
            proyecto = ?,
            descripcion_trabajos = ?,
            turno = ?,
            acoplado = ?,
            cliente = ?,
            orden_compra = ?,
            hs_inicio = ?,
            hs_final = ?,
            total_hs = ?,
            km_inicio = ?,
            km_final = ?,
            km_total = ?,
            viajes = ?,
            gasoil = ?,
            aceite = ?,
            novedades = ?,
            firma_parte = ?,
            hs_desplazamiento = ?,
            hs_mantenimiento = ?,
            hs_reparaciones = ?,
            hs_disposicion = ?,
            total_hs_control = ?,
            no_programadas = ?,
            certificado = ?,
            estado_sub_alquiler = ?,
            control_supervisor = ?,
            control = ?
        WHERE id = ?
        """,
        (
            ci,
            fecha_parte,
            nro_parte,
            legajo_empleado,
            maquinista,
            centro_costo,
            centro_costo,
            descripcion_trabajos,
            str(payload.get("turno") or "").strip(),
            str(payload.get("acoplado") or "").strip(),
            cliente,
            str(payload.get("orden_compra") or "").strip(),
            str(payload.get("hs_inicio") or hs_inicio),
            str(payload.get("hs_final") or hs_final),
            total_hs,
            km_inicio,
            km_final,
            km_total,
            viajes,
            gasoil,
            aceite,
            str(payload.get("novedades") or "").strip(),
            str(payload.get("firma_parte") or "").strip(),
            hs_desplazamiento,
            hs_mantenimiento,
            hs_reparaciones,
            hs_disposicion,
            total_hs_control,
            no_programadas,
            str(payload.get("certificado") or "").strip() or None,
            str(payload.get("estado_sub_alquiler") or "").strip() or None,
            control_supervisor or None,
            str(payload.get("control") or "").strip() or None,
            id_parte,
        ),
    )
    # Un parte importado con centro_costo_id sigue a la obra elegida (si no, el cambio de obra no lo movería).
    if anterior_ci and "centro_costo_id" in anterior_ci.keys() and anterior_ci["centro_costo_id"] is not None \
            and centro_costo != (anterior_ci["obra"] or "").strip():
        numero = re.match(r"^\s*(\d+)\s*-", centro_costo)
        conn.execute("UPDATE horas_maquinas SET centro_costo_id = ? WHERE id = ?", (int(numero.group(1)) if numero else None, id_parte))
    return nro_parte


@app.post("/operaciones/horas-maquinas/{id_parte}/controlar")
@app.post("/api/horas-maquinas/{id_parte}/controlar")
def controlar_hora_maquina(request: Request, id_parte: int):
    perfil = _requiere_accion(request, "operaciones", "carga_partes_diarios", "controlar")
    usuario = str(perfil.get("usuario") or perfil.get("nombre_apellido") or "").strip()
    if not usuario:
        raise HTTPException(status_code=401, detail="No se pudo identificar al usuario de la sesión.")

    with get_sqlite_connection() as conn:
        parte = conn.execute(
            "SELECT id, nro_parte, control FROM horas_maquinas WHERE id = ?",
            (id_parte,),
        ).fetchone()
        if not parte:
            raise HTTPException(status_code=404, detail="Parte diario no encontrado")

        completo = conn.execute("SELECT id, nro_parte, ci, fecha_parte FROM horas_maquinas WHERE id = ?", (id_parte,)).fetchone()
        if parte["control"]:
            return {
                "ok": True,
                "id": id_parte,
                "control": parte["control"],
                "foto": _foto_info(conn, completo),
                "mensaje": f"El parte diario Nº {parte['nro_parte'] or id_parte} ya fue controlado.",
            }

        conn.execute(
            "UPDATE horas_maquinas SET control = ? WHERE id = ?",
            (usuario, id_parte),
        )
        conn.commit()

        return {
            "ok": True,
            "id": id_parte,
            "control": usuario,
            "foto": _foto_info(conn, completo),
            "mensaje": f"Parte diario Nº {parte['nro_parte'] or id_parte} controlado por {usuario}.",
        }


@app.post("/operaciones/horas-maquinas/{id_parte}/revisiones/{revision_id}/deshacer")
def deshacer_revision_parte(request: Request, id_parte: int, revision_id: int):
    """Vuelve el parte a como estaba antes de la última revisión del supervisor de obra."""
    perfil = _requiere_accion(request, "operaciones", "carga_partes_diarios", "editar")
    usuario = str(perfil.get("usuario") or perfil.get("nombre_apellido") or "").strip()
    return _am_ejecutar(lambda conn: supervisor_obra.deshacer_revision(conn, id_parte, revision_id, usuario, fecha_actual_iso()))


@app.delete("/operaciones/horas-maquinas/{id_parte}")
@app.delete("/api/horas-maquinas/{id_parte}")
def eliminar_hora_maquina(request: Request, id_parte: int):
    perfil = _requiere_accion(request, "operaciones", "carga_partes_diarios", "eliminar")

    with get_sqlite_connection() as conn:
        fila = conn.execute("SELECT id, nro_parte, ci FROM horas_maquinas WHERE id = ?", (id_parte,)).fetchone()
        if not fila:
            raise HTTPException(status_code=404, detail="El parte diario a eliminar no existe.")

        foto = conn.execute("SELECT archivo FROM partes_fotos WHERE parte_id = ?", (id_parte,)).fetchone()
        conn.execute("DELETE FROM horas_maquinas WHERE id = ?", (id_parte,))
        conn.execute("DELETE FROM partes_fotos WHERE parte_id = ?", (id_parte,))
        conn.commit()
        if foto and foto["archivo"]:
            _foto_borrar_archivo(foto["archivo"])

        return {
            "ok": True,
            "mensaje": f"Parte Diario Nº {fila['nro_parte'] or id_parte} del equipo {fila['ci']} eliminado correctamente."
        }


@app.get("/compras", response_class=HTMLResponse)
def compras_view(request: Request):
    try:
        _requiere_modulo(request, "compras")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(COMPRAS_PATH)


@app.get("/compras/metadata")
def compras_metadata(request: Request):
    _requiere_accion_compras(request, "solicitud_compra", "crear_solicitud")

    with get_sqlite_connection() as conn:
        _ensure_prioridades_y_estados_compras(conn)
        ultimo_registro = conn.execute(
            "SELECT numero_solicitud FROM solicitud_compra ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if ultimo_registro and ultimo_registro["numero_solicitud"]:
            ultimo_numero_texto = ultimo_registro["numero_solicitud"]
            ultimo_numero_digitos = ''.join(ch for ch in ultimo_numero_texto if ch.isdigit())
            try:
                ultimo_id = int(ultimo_numero_digitos)
            except ValueError:
                ultimo_id = 0
        else:
            ultimo_id = 0

        personal = [
            dict(r)
            for r in conn.execute(
                "SELECT legajo, nombre FROM personal WHERE UPPER(COALESCE(activo, 'ACTIVO')) = 'ACTIVO' ORDER BY nombre"
            ).fetchall()
        ]

        proyectos = [
            dict(r)
            for r in conn.execute(
                "SELECT id, nombre FROM proyectos WHERE COALESCE(activo, 1) = 1 ORDER BY nombre"
            ).fetchall()
        ]

        centros_costos = [
            dict(r)
            for r in conn.execute(
                "SELECT id, nombre FROM centros_costos WHERE COALESCE(activo, 1) = 1 ORDER BY id"
            ).fetchall()
        ]

        vehiculos = [
            {
                "codigo": r["codigo"],
                "nombre_equipo": ((r["marca"] or "").strip() + " " + (r["modelo"] or "").strip()).strip(),
            }
            for r in conn.execute(
                f"SELECT codigo, marca, modelo FROM vehiculos WHERE {VEHICULO_ACTIVO_SQL} ORDER BY codigo"
            ).fetchall()
        ]

        productos = [
            {
                "codigo": r["codigo"],
                "descripcion": r["descripcion"],
            }
            for r in conn.execute(
                "SELECT codigo, descripcion FROM productos ORDER BY codigo"
            ).fetchall()
        ]

        unidades_medida = [
            dict(r)
            for r in conn.execute(
                "SELECT id, nombre FROM unidades_medida WHERE COALESCE(activo, 1) = 1 ORDER BY nombre"
            ).fetchall()
        ]

        prioridades = [
            dict(r)
            for r in conn.execute(
                "SELECT id, nombre FROM prioridades_compra WHERE COALESCE(activo, 1) = 1 ORDER BY CASE nombre WHEN 'Baja' THEN 1 WHEN 'Media' THEN 2 WHEN 'Alta' THEN 3 WHEN 'Urgente' THEN 4 ELSE 5 END"
            ).fetchall()
        ]

        estados = [
            dict(r)
            for r in conn.execute(
                "SELECT id, nombre FROM estados_compra WHERE COALESCE(activo, 1) = 1 ORDER BY id"
            ).fetchall()
        ]

        if not prioridades:
            default_prioridades = [
                ("Baja", 1),
                ("Media", 1),
                ("Alta", 1),
                ("Urgente", 1),
            ]
            conn.executemany(
                "INSERT OR IGNORE INTO prioridades_compra (nombre, activo) VALUES (?, ?)",
                default_prioridades,
            )
            conn.commit()
            prioridades = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, nombre FROM prioridades_compra WHERE COALESCE(activo, 1) = 1 ORDER BY id"
                ).fetchall()
            ]

        if not estados:
            default_estados = [
                ("Borrador", 1),
                ("En revisión", 1),
                ("Aprobada", 1),
                ("Rechazada", 1),
                ("Comprada", 1),
            ]
            conn.executemany(
                "INSERT OR IGNORE INTO estados_compra (nombre, activo) VALUES (?, ?)",
                default_estados,
            )
            conn.commit()
            estados = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, nombre FROM estados_compra WHERE COALESCE(activo, 1) = 1 ORDER BY id"
                ).fetchall()
            ]

    numero_solicitud = f"SC-{ultimo_id + 1:05d}"
    return {
        "numero_solicitud": numero_solicitud,
        "personal": personal,
        "proyectos": proyectos,
        "centros_costos": centros_costos,
        "vehiculos": vehiculos,
        "productos": productos,
        "unidades_medida": unidades_medida,
        "prioridades": prioridades,
        "estados": estados,
    }


@app.get("/compras/solicitudes")
def compras_listar_solicitudes(request: Request):
    perfil = _requiere_accion_compras(request, "solicitudes_emitidas", "consultar")
    puede_ver_todas = _puede_visualizar_todas_solicitudes(perfil)
    nombre_usuario = str(perfil.get("nombre_apellido") or "").strip()

    with get_sqlite_connection() as conn:
        sql = """
            SELECT sc.id, sc.numero_solicitud, sc.fecha_solicitud,
                   COALESCE(p.nombre, '') AS solicitante,
                   COALESCE(pr.nombre, '') AS destino_compra,
                   COALESCE(pc.nombre, '') AS prioridad,
                   COALESCE(ec.nombre, '') AS estado
            FROM solicitud_compra sc
            LEFT JOIN personal p ON p.legajo = sc.id_solicitante
            LEFT JOIN proyectos pr ON pr.id = sc.id_proyecto
            LEFT JOIN prioridades_compra pc ON pc.id = sc.id_prioridad
            LEFT JOIN estados_compra ec ON ec.id = sc.id_estado
        """
        params = []
        if not puede_ver_todas:
            sql += " WHERE LOWER(TRIM(COALESCE(p.nombre, ''))) = LOWER(TRIM(?))"
            params.append(nombre_usuario)
        sql += " ORDER BY sc.id DESC"
        filas = conn.execute(sql, params).fetchall()
        _ensure_orden_compra_solicitudes(conn)
        conteos = _conteos_items_solicitudes(conn)
    return [_resumen_plazo_solicitud(dict(fila), conteos.get(fila["id"], {})) for fila in filas]


# Plazo de compra según la prioridad (mismo criterio que el dashboard de compras).
PLAZOS_PRIORIDAD_COMPRA = {"URGENTE": 7, "URGENTES": 7, "ALTA": 14, "MEDIA": 21, "BAJA": 30}


def _conteos_items_solicitudes(conn):
    """Por solicitud: total de ítems y cuántos hay en cada estado (el vínculo a una OC cuenta como gestionado)."""
    filas = conn.execute(
        """
        SELECT d.id_solicitud AS id,
               COUNT(*) AS total,
               SUM(CASE WHEN v.id IS NULL AND UPPER(COALESCE(d.estado_aprobacion, 'PENDIENTE')) NOT IN ('APROBADA', 'RECHAZADA', 'GESTIONADO') THEN 1 ELSE 0 END) AS sin_resolver,
               SUM(CASE WHEN v.id IS NULL AND d.gestion_fecha IS NULL AND UPPER(COALESCE(d.estado_aprobacion, '')) = 'APROBADA' THEN 1 ELSE 0 END) AS por_gestionar,
               SUM(CASE WHEN v.id IS NOT NULL OR UPPER(COALESCE(d.estado_aprobacion, '')) = 'GESTIONADO' THEN 1 ELSE 0 END) AS gestionados,
               SUM(CASE WHEN v.id IS NULL AND UPPER(COALESCE(d.estado_aprobacion, '')) = 'RECHAZADA' THEN 1 ELSE 0 END) AS rechazados
        FROM solicitud_compra_detalle d
        LEFT JOIN (SELECT MIN(id) AS id, solicitud_compra_detalle_id FROM OrdenCompraDetalleSolicitud GROUP BY solicitud_compra_detalle_id) v
               ON v.solicitud_compra_detalle_id = d.id
        GROUP BY d.id_solicitud
        """
    ).fetchall()
    return {fila["id"]: dict(fila) for fila in filas}


def _resumen_plazo_solicitud(solicitud, conteo):
    total = int(conteo.get("total") or 0)
    sin_resolver = int(conteo.get("sin_resolver") or 0)
    por_gestionar = int(conteo.get("por_gestionar") or 0)
    solicitud.update({
        "cantidad_items": total,
        "items_sin_resolver": sin_resolver,
        "items_por_gestionar": por_gestionar,
        "items_gestionados": int(conteo.get("gestionados") or 0),
        "items_rechazados": int(conteo.get("rechazados") or 0),
        "vencimiento": None,
        "fuera_plazo": False,
    })
    dias = PLAZOS_PRIORIDAD_COMPRA.get(str(solicitud.get("prioridad") or "").strip().upper())
    try:
        fecha = datetime.strptime(str(solicitud.get("fecha_solicitud") or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        fecha = None
    if dias is not None and fecha is not None:
        vencimiento = fecha + timedelta(days=dias)
        solicitud["vencimiento"] = vencimiento.isoformat()
        solicitud["fuera_plazo"] = bool(sin_resolver + por_gestionar) and datetime.now().date() > vencimiento
    return solicitud


@app.get("/compras/dashboard")
def compras_dashboard(
    request: Request,
    desde: str = Query(None),
    hasta: str = Query(None),
    centro_costo_id: str = Query(None),
    moneda: str = Query(None),
):
    _requiere_accion_compras_por_tipo(request, "dashboard", "ver", {"ADMINISTRADOR", "SUPERVISOR", "ASISTENTE"})

    desde_val = desde.strip() if desde and desde.strip() else None
    hasta_val = hasta.strip() if hasta and hasta.strip() else None
    cc_id_val = None
    if centro_costo_id and str(centro_costo_id).strip():
        try:
            cc_id_val = int(str(centro_costo_id).strip())
        except ValueError:
            cc_id_val = None

    with get_sqlite_connection() as conn:
        _ensure_orden_compra_solicitudes(conn)

        # Filtros para Solicitud de Compra
        sc_where = []
        sc_params = []
        if desde_val:
            sc_where.append("substr(sc.fecha_solicitud, 1, 10) >= ?")
            sc_params.append(desde_val)
        if hasta_val:
            sc_where.append("substr(sc.fecha_solicitud, 1, 10) <= ?")
            sc_params.append(hasta_val)
        if cc_id_val is not None:
            sc_where.append("EXISTS (SELECT 1 FROM solicitud_compra_detalle scd WHERE scd.id_solicitud = sc.id AND scd.id_centro_costo = ?)")
            sc_params.append(cc_id_val)
        sc_where_clause = ("WHERE " + " AND ".join(sc_where)) if sc_where else ""

        # Filtros para Orden de Compra
        oc_where = []
        oc_params = []
        if desde_val:
            oc_where.append("substr(oc.fecha, 1, 10) >= ?")
            oc_params.append(desde_val)
        if hasta_val:
            oc_where.append("substr(oc.fecha, 1, 10) <= ?")
            oc_params.append(hasta_val)
        if cc_id_val is not None:
            oc_where.append("EXISTS (SELECT 1 FROM OrdenCompraDetalle ocd WHERE ocd.orden_compra_id = oc.id AND ocd.centro_costo_id = ?)")
            oc_params.append(cc_id_val)
        moneda_val = str(moneda or "").strip().upper()
        moneda_val = moneda_val if moneda_val in compras_moneda.MONEDAS else None
        if moneda_val:
            oc_where.append("oc.moneda = ?")
            oc_params.append(moneda_val)
        oc_where_clause = ("WHERE " + " AND ".join(oc_where)) if oc_where else ""

        # Filtros para detalles de ítems de solicitud
        d_where = []
        d_params = []
        if desde_val:
            d_where.append("substr(sc.fecha_solicitud, 1, 10) >= ?")
            d_params.append(desde_val)
        if hasta_val:
            d_where.append("substr(sc.fecha_solicitud, 1, 10) <= ?")
            d_params.append(hasta_val)
        if cc_id_val is not None:
            d_where.append("d.id_centro_costo = ?")
            d_params.append(cc_id_val)
        d_where_clause = ("WHERE " + " AND ".join(d_where)) if d_where else ""

        solicitudes = conn.execute(
            f"SELECT COUNT(*) AS total FROM solicitud_compra sc {sc_where_clause}",
            sc_params
        ).fetchone()["total"]

        ordenes = conn.execute(
            f"SELECT COUNT(*) AS total FROM OrdenCompra oc {oc_where_clause}",
            oc_params
        ).fetchone()["total"]

        oc_anuladas_where = (oc_where[:] if oc_where else []) + ["UPPER(COALESCE(oc.estado, '')) = 'ANULADA'"]
        ordenes_anuladas = conn.execute(
            f"SELECT COUNT(*) AS total FROM OrdenCompra oc WHERE {' AND '.join(oc_anuladas_where)}",
            oc_params
        ).fetchone()["total"]

        proveedores = conn.execute("SELECT COUNT(*) AS total FROM proveedores").fetchone()["total"]

        # Items pendientes
        d_pend_where = (d_where[:] if d_where else []) + ["UPPER(COALESCE(d.estado_aprobacion, 'PENDIENTE')) IN ('PENDIENTE', 'APROBADA')"]
        items_pendientes = conn.execute(
            f'''
            SELECT COUNT(*) AS total
            FROM solicitud_compra_detalle d
            INNER JOIN solicitud_compra sc ON sc.id = d.id_solicitud
            WHERE {' AND '.join(d_pend_where)}
            ''',
            d_params
        ).fetchone()["total"]

        # Totales netos por moneda (nunca se suman ARS y USD sin convertir)
        montos_oc = compras_moneda.indicadores(conn, desde_val, hasta_val, cc_id_val, moneda_val)

        # Solicitudes aprobadas (ítems aprobados)
        d_aprob_where = (d_where[:] if d_where else []) + ["UPPER(COALESCE(d.estado_aprobacion, '')) = 'APROBADA'"]
        solicitudes_aprobadas = conn.execute(
            f'''
            SELECT COUNT(*) AS total
            FROM solicitud_compra_detalle d
            INNER JOIN solicitud_compra sc ON sc.id = d.id_solicitud
            WHERE {' AND '.join(d_aprob_where)}
            ''',
            d_params
        ).fetchone()["total"]

        estados_solicitudes = conn.execute(
            f'''
            SELECT COALESCE(ec.nombre, 'Sin estado') AS estado, COUNT(*) AS total
            FROM solicitud_compra sc
            LEFT JOIN estados_compra ec ON ec.id = sc.id_estado
            {sc_where_clause}
            GROUP BY COALESCE(ec.nombre, 'Sin estado')
            ORDER BY total DESC, estado
            ''',
            sc_params
        ).fetchall()

        estados_items = conn.execute(
            f'''
            SELECT CASE
                WHEN vinculo.id IS NOT NULL OR UPPER(COALESCE(d.estado_aprobacion, '')) = 'GESTIONADO' THEN 'Gestionado'
                WHEN UPPER(COALESCE(d.estado_aprobacion, 'PENDIENTE')) = 'APROBADA' THEN 'Pendiente de gestionar'
                WHEN UPPER(COALESCE(d.estado_aprobacion, 'PENDIENTE')) = 'RECHAZADA' THEN 'Rechazado'
                ELSE 'Pendiente'
            END AS estado, COUNT(*) AS total
            FROM solicitud_compra_detalle d
            INNER JOIN solicitud_compra sc ON sc.id = d.id_solicitud
            LEFT JOIN OrdenCompraDetalleSolicitud vinculo
                   ON vinculo.solicitud_compra_detalle_id = d.id
            {d_where_clause}
            GROUP BY estado
            ORDER BY total DESC, estado
            ''',
            d_params
        ).fetchall()

        detalles_items = conn.execute(
            f'''
            SELECT CASE
                WHEN vinculo.id IS NOT NULL OR UPPER(COALESCE(d.estado_aprobacion, '')) = 'GESTIONADO' THEN 'Gestionado'
                WHEN UPPER(COALESCE(d.estado_aprobacion, 'PENDIENTE')) = 'APROBADA' THEN 'Pendiente de gestionar'
                WHEN UPPER(COALESCE(d.estado_aprobacion, 'PENDIENTE')) = 'RECHAZADA' THEN 'Rechazado'
                ELSE 'Pendiente'
            END AS estado,
                   sc.numero_solicitud,
                   sc.fecha_solicitud,
                   COALESCE(p.nombre, '') AS solicitante,
                   COALESCE(d.descripcion_articulo, '') AS descripcion_articulo,
                   d.cantidad,
                   COALESCE(d.unidad_medida, '') AS unidad_medida,
                   ocd.precio_unitario,
                   ocd.subtotal AS total,
                   oc.moneda,
                   oc.numero_oc
            FROM solicitud_compra_detalle d
            INNER JOIN solicitud_compra sc ON sc.id = d.id_solicitud
            LEFT JOIN personal p ON p.legajo = sc.id_solicitante
            LEFT JOIN OrdenCompraDetalleSolicitud vinculo
                   ON vinculo.solicitud_compra_detalle_id = d.id
            LEFT JOIN OrdenCompraDetalle ocd
                   ON ocd.id = vinculo.orden_compra_detalle_id
            LEFT JOIN OrdenCompra oc
                   ON oc.id = ocd.orden_compra_id
            {d_where_clause}
            ORDER BY sc.id DESC, d.id
            ''',
            d_params
        ).fetchall()

        solicitudes_plazo = conn.execute(
            f'''
            SELECT sc.id, sc.numero_solicitud, sc.fecha_solicitud,
                   COALESCE(pc.nombre, 'Sin prioridad') AS prioridad,
                   COALESCE(sol.nombre, '') AS solicitante,
                   COALESCE(proy.nombre, '') AS destino_compra,
                   d.id AS detalle_id, d.descripcion_articulo, d.estado_aprobacion,
                   vinculo.id AS vinculo_id
            FROM solicitud_compra sc
            LEFT JOIN prioridades_compra pc ON pc.id = sc.id_prioridad
            LEFT JOIN personal sol ON sol.legajo = sc.id_solicitante
            LEFT JOIN proyectos proy ON proy.id = sc.id_proyecto
            LEFT JOIN solicitud_compra_detalle d ON d.id_solicitud = sc.id
            LEFT JOIN OrdenCompraDetalleSolicitud vinculo
                   ON vinculo.solicitud_compra_detalle_id = d.id
            {d_where_clause}
            ORDER BY sc.id
            ''',
            d_params
        ).fetchall()

    prioridad_config = {
        "BAJA": ("Baja", 30),
        "MEDIA": ("Media", 21),
        "ALTA": ("Alta", 14),
        "URGENTE": ("Urgente", 7),
        "URGENTES": ("Urgente", 7),
    }
    prioridad_resumen = {}
    solicitudes_agrupadas = {}
    for fila in solicitudes_plazo:
        solicitud_id = fila["id"]
        nombre_original = str(fila["prioridad"] or "Sin prioridad").strip()
        clave = nombre_original.upper()
        nombre, dias = prioridad_config.get(clave, (nombre_original, None))
        solicitud = solicitudes_agrupadas.setdefault(
            solicitud_id,
            {"prioridad": nombre, "dias": dias, "fecha": fila["fecha_solicitud"], "numero": fila["numero_solicitud"], "solicitante": fila["solicitante"], "destino_compra": fila["destino_compra"], "pendiente": False, "productos": []},
        )
        if fila["detalle_id"] is not None and fila["vinculo_id"] is None and str(fila["estado_aprobacion"] or "Pendiente").upper() not in {"RECHAZADA", "GESTIONADO"}:
            solicitud["pendiente"] = True
            descripcion = str(fila["descripcion_articulo"] or "").strip()
            if descripcion and descripcion not in solicitud["productos"]:
                solicitud["productos"].append(descripcion)

    hoy = datetime.now().date()
    for solicitud in solicitudes_agrupadas.values():
        clave = solicitud["prioridad"]
        resumen = prioridad_resumen.setdefault(clave, {"prioridad": clave, "dias": solicitud["dias"], "total": 0, "fuera_plazo": 0})
        resumen["total"] += 1
        if solicitud["pendiente"] and solicitud["dias"] is not None:
            try:
                fecha_solicitud = datetime.strptime(str(solicitud["fecha"] or "")[:10], "%Y-%m-%d").date()
                if hoy > fecha_solicitud + timedelta(days=solicitud["dias"]):
                    resumen["fuera_plazo"] += 1
                    resumen.setdefault("solicitudes", []).append({
                        "numero_solicitud": solicitud["numero"],
                        "solicitante": solicitud["solicitante"],
                        "destino_compra": solicitud["destino_compra"],
                        "productos": solicitud["productos"],
                    })
            except ValueError:
                pass
    prioridades_ordenadas = ["Urgente", "Alta", "Media", "Baja"]
    plazos_prioridad = {"Urgente": 7, "Alta": 14, "Media": 21, "Baja": 30}
    for prioridad in prioridades_ordenadas:
        prioridad_resumen.setdefault(
            prioridad,
            {"prioridad": prioridad, "dias": plazos_prioridad[prioridad], "total": 0, "fuera_plazo": 0, "solicitudes": []},
        )
    prioridades_dashboard = [prioridad_resumen[key] for key in prioridades_ordenadas]
    solicitudes_fuera_plazo = sum(item["fuera_plazo"] for item in prioridades_dashboard)
    items_por_estado = {}
    for item in detalles_items:
        item_dict = dict(item)
        items_por_estado.setdefault(item_dict["estado"], []).append(item_dict)

    return {
        "solicitudes": solicitudes,
        "ordenes": ordenes,
        "ordenes_anuladas": ordenes_anuladas,
        "proveedores": proveedores,
        "items_pendientes": items_pendientes,
        "solicitudes_aprobadas": solicitudes_aprobadas,
        "moneda": moneda_val,
        "montos_oc": montos_oc,
        "estados_solicitudes": [dict(item) for item in estados_solicitudes],
        "estados_items": [dict(item) for item in estados_items],
        "items_por_estado": items_por_estado,
        "prioridades": prioridades_dashboard,
        "solicitudes_fuera_plazo": solicitudes_fuera_plazo,
    }


@app.get("/compras/dashboard/items")
def compras_dashboard_items(
    request: Request,
    estado: str = Query(None),
    desde: str = Query(None),
    hasta: str = Query(None),
    centro_costo_id: str = Query(None),
    departamento: str = Query(None),
):
    _requiere_accion_compras_por_tipo(request, "dashboard", "ver", {"ADMINISTRADOR", "SUPERVISOR", "ASISTENTE"})
    estados_validos = {"Gestionado", "Pendiente de gestionar", "Rechazado", "Pendiente"}
    estado = (estado or "").strip() or None
    departamento = (departamento or "").strip() or None
    # Sin estado solo se permite al pedir todos los ítems de un departamento.
    if (estado not in estados_validos) and not (estado is None and departamento):
        raise HTTPException(status_code=400, detail="Estado de ítems inválido.")

    desde_val = desde.strip() if desde and desde.strip() else None
    hasta_val = hasta.strip() if hasta and hasta.strip() else None
    cc_id_val = None
    if centro_costo_id and str(centro_costo_id).strip():
        try:
            cc_id_val = int(str(centro_costo_id).strip())
        except ValueError:
            cc_id_val = None

    d_where = []
    d_params = []
    if estado:
        d_where.append(f"{compras_departamentos.SQL_ESTADO_ITEM} = ?")
        d_params.append(estado)
    if desde_val:
        d_where.append("substr(sc.fecha_solicitud, 1, 10) >= ?")
        d_params.append(desde_val)
    if hasta_val:
        d_where.append("substr(sc.fecha_solicitud, 1, 10) <= ?")
        d_params.append(hasta_val)
    if cc_id_val is not None:
        d_where.append("d.id_centro_costo = ?")
        d_params.append(cc_id_val)

    with get_sqlite_connection() as conn:
        _ensure_orden_compra_solicitudes(conn)
        if departamento:
            cond_depto, params_depto = compras_departamentos.condicion_departamento(conn, departamento)
            d_where.append(cond_depto)
            d_params.extend(params_depto)
        where_sql = ("WHERE " + " AND ".join(d_where)) if d_where else ""
        filas = conn.execute(
            f'''
            SELECT sc.numero_solicitud,
                   sc.fecha_solicitud,
                   COALESCE(p.nombre, '') AS solicitante,
                   COALESCE(d.descripcion_articulo, '') AS descripcion_articulo,
                   d.cantidad,
                   COALESCE(d.unidad_medida, '') AS unidad_medida,
                   ocd.precio_unitario,
                   ocd.subtotal AS total,
                   oc.moneda,
                   oc.numero_oc
            FROM solicitud_compra_detalle d
            INNER JOIN solicitud_compra sc ON sc.id = d.id_solicitud
            LEFT JOIN proyectos pr ON pr.id = sc.id_proyecto
            LEFT JOIN personal p ON p.legajo = sc.id_solicitante
            LEFT JOIN OrdenCompraDetalleSolicitud vinculo
                   ON vinculo.solicitud_compra_detalle_id = d.id
            LEFT JOIN OrdenCompraDetalle ocd
                   ON ocd.id = vinculo.orden_compra_detalle_id
            LEFT JOIN OrdenCompra oc
                   ON oc.id = ocd.orden_compra_id
            {where_sql}
            ORDER BY sc.id DESC, d.id
            ''',
            d_params,
        ).fetchall()
    return [dict(fila) for fila in filas]


@app.get("/compras/dashboard/items-por-departamento")
def compras_dashboard_items_por_departamento(
    request: Request,
    desde: str = Query(None),
    hasta: str = Query(None),
    centro_costo_id: str = Query(None),
):
    _requiere_accion_compras_por_tipo(request, "dashboard", "ver", {"ADMINISTRADOR", "SUPERVISOR", "ASISTENTE"})
    desde_val = desde.strip() if desde and desde.strip() else None
    hasta_val = hasta.strip() if hasta and hasta.strip() else None
    cc_id_val = None
    if centro_costo_id and str(centro_costo_id).strip():
        try:
            cc_id_val = int(str(centro_costo_id).strip())
        except ValueError:
            cc_id_val = None
    with get_sqlite_connection() as conn:
        _ensure_orden_compra_solicitudes(conn)
        return compras_departamentos.items_por_departamento(conn, desde_val, hasta_val, cc_id_val)


@app.get("/compras/dashboard/solicitudes")
def compras_dashboard_solicitudes(
    estado: str,
    request: Request,
    desde: str = Query(None),
    hasta: str = Query(None),
    centro_costo_id: str = Query(None),
):
    _requiere_accion_compras_por_tipo(request, "dashboard", "ver", {"ADMINISTRADOR", "SUPERVISOR", "ASISTENTE"})

    desde_val = desde.strip() if desde and desde.strip() else None
    hasta_val = hasta.strip() if hasta and hasta.strip() else None
    cc_id_val = None
    if centro_costo_id and str(centro_costo_id).strip():
        try:
            cc_id_val = int(str(centro_costo_id).strip())
        except ValueError:
            cc_id_val = None

    sc_where = ["COALESCE(ec.nombre, 'Sin estado') = ?"]
    sc_params = [estado]
    if desde_val:
        sc_where.append("substr(sc.fecha_solicitud, 1, 10) >= ?")
        sc_params.append(desde_val)
    if hasta_val:
        sc_where.append("substr(sc.fecha_solicitud, 1, 10) <= ?")
        sc_params.append(hasta_val)
    if cc_id_val is not None:
        sc_where.append("EXISTS (SELECT 1 FROM solicitud_compra_detalle scd WHERE scd.id_solicitud = sc.id AND scd.id_centro_costo = ?)")
        sc_params.append(cc_id_val)

    with get_sqlite_connection() as conn:
        filas = conn.execute(
            f'''
            SELECT sc.numero_solicitud,
                   sc.fecha_solicitud,
                   COALESCE(p.nombre, '') AS solicitante,
                   COALESCE(pr.nombre, '') AS destino_compra,
                   COALESCE(pc.nombre, '') AS prioridad
            FROM solicitud_compra sc
            LEFT JOIN personal p ON p.legajo = sc.id_solicitante
            LEFT JOIN proyectos pr ON pr.id = sc.id_proyecto
            LEFT JOIN prioridades_compra pc ON pc.id = sc.id_prioridad
            LEFT JOIN estados_compra ec ON ec.id = sc.id_estado
            WHERE {' AND '.join(sc_where)}
            ORDER BY sc.id DESC
            ''',
            sc_params,
        ).fetchall()
    return [dict(fila) for fila in filas]


@app.get("/compras/dashboard/excel")
def compras_dashboard_excel(
    request: Request,
    desde: str = Query(None),
    hasta: str = Query(None),
    centro_costo_id: str = Query(None),
):
    _requiere_accion_compras_por_tipo(request, "dashboard", "ver", {"ADMINISTRADOR", "SUPERVISOR", "ASISTENTE"})

    desde_val = desde.strip() if desde and desde.strip() else None
    hasta_val = hasta.strip() if hasta and hasta.strip() else None
    cc_id_val = None
    if centro_costo_id and str(centro_costo_id).strip():
        try:
            cc_id_val = int(str(centro_costo_id).strip())
        except ValueError:
            cc_id_val = None

    d_where = []
    d_params = []
    if desde_val:
        d_where.append("substr(sc.fecha_solicitud, 1, 10) >= ?")
        d_params.append(desde_val)
    if hasta_val:
        d_where.append("substr(sc.fecha_solicitud, 1, 10) <= ?")
        d_params.append(hasta_val)
    if cc_id_val is not None:
        d_where.append("d.id_centro_costo = ?")
        d_params.append(cc_id_val)
    d_where_clause = ("WHERE " + " AND ".join(d_where)) if d_where else ""

    with get_sqlite_connection() as conn:
        _ensure_orden_compra_solicitudes(conn)
        filas = conn.execute(
            f'''
            SELECT sc.numero_solicitud,
                   sc.fecha_solicitud,
                   COALESCE(p.nombre, '') AS solicitante,
                   COALESCE(cc.nombre, '') AS centro_costo,
                   COALESCE(d.descripcion_articulo, '') AS descripcion_articulo,
                   d.cantidad,
                   COALESCE(d.unidad_medida, '') AS unidad_medida,
                   CASE
                       WHEN vinculo.id IS NOT NULL OR UPPER(COALESCE(d.estado_aprobacion, '')) = 'GESTIONADO' THEN 'Gestionado'
                       WHEN UPPER(COALESCE(d.estado_aprobacion, 'PENDIENTE')) = 'APROBADA' THEN 'Pendiente de gestionar'
                       WHEN UPPER(COALESCE(d.estado_aprobacion, 'PENDIENTE')) = 'RECHAZADA' THEN 'Rechazado'
                       ELSE 'Pendiente'
                   END AS estado_item,
                   COALESCE(ec.nombre, 'Sin estado') AS estado_solicitud,
                   COALESCE(pc.nombre, 'Sin prioridad') AS prioridad,
                   oc.numero_oc,
                   oc.fecha AS fecha_oc,
                   COALESCE(prov."NOM_PROVEE", '') AS proveedor,
                   ocd.precio_unitario,
                   ocd.subtotal AS total,
                   oc.moneda
            FROM solicitud_compra_detalle d
            INNER JOIN solicitud_compra sc ON sc.id = d.id_solicitud
            LEFT JOIN centros_costos cc ON cc.id = d.id_centro_costo
            LEFT JOIN personal p ON p.legajo = sc.id_solicitante
            LEFT JOIN prioridades_compra pc ON pc.id = sc.id_prioridad
            LEFT JOIN estados_compra ec ON ec.id = sc.id_estado
            LEFT JOIN OrdenCompraDetalleSolicitud vinculo
                   ON vinculo.solicitud_compra_detalle_id = d.id
            LEFT JOIN OrdenCompraDetalle ocd
                   ON ocd.id = vinculo.orden_compra_detalle_id
            LEFT JOIN OrdenCompra oc
                   ON oc.id = ocd.orden_compra_id
            LEFT JOIN proveedores prov
                   ON prov.id = oc.proveedor_id
            {d_where_clause}
            ORDER BY sc.id DESC, d.id
            ''',
            d_params
        ).fetchall()

    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    except Exception as exc:
        return Response(content=f"No se pudo generar el XLSX: {exc}", status_code=500)

    wb = Workbook()
    ws = wb.active
    ws.title = "Indicadores Compras"

    headers = [
        "N.º Solicitud", "Fecha Solicitud", "Solicitante", "Centro de Costos",
        "Artículo / Descripción", "Cantidad", "Unidad", "Estado Ítem",
        "Estado Solicitud", "Prioridad", "N.º OC", "Fecha OC",
        "Proveedor", "Moneda", "Precio Unitario", "Total"
    ]
    ws.append(headers)

    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    thin_border = Border(
        left=Side(style='thin', color='D1D5DB'),
        right=Side(style='thin', color='D1D5DB'),
        top=Side(style='thin', color='D1D5DB'),
        bottom=Side(style='thin', color='D1D5DB')
    )

    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment

    for row_idx, fila in enumerate(filas, start=2):
        cant = float(fila["cantidad"]) if fila["cantidad"] is not None else 0.0
        pu = float(fila["precio_unitario"]) if fila["precio_unitario"] is not None else (0.0 if fila["numero_oc"] else None)
        tot = float(fila["total"]) if fila["total"] is not None else (0.0 if fila["numero_oc"] else None)

        valores = [
            fila["numero_solicitud"] or "",
            (fila["fecha_solicitud"] or "")[:10],
            fila["solicitante"] or "",
            fila["centro_costo"] or "",
            fila["descripcion_articulo"] or "",
            cant,
            fila["unidad_medida"] or "",
            fila["estado_item"] or "",
            fila["estado_solicitud"] or "",
            fila["prioridad"] or "",
            fila["numero_oc"] or "",
            (fila["fecha_oc"] or "")[:10],
            fila["proveedor"] or "",
            (fila["moneda"] or "A revisar") if fila["numero_oc"] else "",
            pu if pu is not None else "",
            tot if tot is not None else ""
        ]
        ws.append(valores)

        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.border = thin_border
            if col_idx in (1, 2, 7, 8, 9, 10, 11, 12, 14):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in (6, 15, 16):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                if col_idx in (15, 16) and isinstance(cell.value, (int, float)):
                    cell.number_format = compras_moneda.formato_excel(fila["moneda"])
                elif col_idx == 6 and isinstance(cell.value, (int, float)):
                    cell.number_format = '#,##0.00'

    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = col[0].column_letter
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 45)

    with get_sqlite_connection() as conn:
        datos_departamentos = compras_departamentos.items_por_departamento(conn, desde_val, hasta_val, cc_id_val)
    compras_departamentos.escribir_hoja_excel(wb, datos_departamentos)

    out = io.BytesIO()
    wb.save(out)
    contenido = out.getvalue()
    out.close()

    nombre = f"Dashboard_Compras_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@app.get("/compras/proveedores")
def compras_listar_proveedores(request: Request):
    _requiere_accion_compras(request, "proveedores", "consultar")

    with get_sqlite_connection() as conn:
        filas = conn.execute(
            '''
            SELECT id, "NOM_PROVEE" AS nombre, "DOMICILIO" AS domicilio,
                   "TELÉFONO_1" AS telefono_1, "TELÉFONO_2" AS telefono_2,
                   "DESC_COND" AS condicion_pago, "COND_IVA" AS condicion_iva,
                   "CUIT" AS cuit, "C_POSTAL" AS codigo_postal, "LOCALIDAD" AS localidad
            FROM proveedores
            ORDER BY "NOM_PROVEE"
            '''
        ).fetchall()
    return [dict(fila) for fila in filas]


def _ensure_orden_compra_historial(conn):
    conn.execute(
        '''
        CREATE TABLE IF NOT EXISTS OrdenCompraHistorial (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            orden_compra_id INTEGER NOT NULL,
            accion TEXT NOT NULL,
            detalle TEXT NOT NULL,
            usuario TEXT NOT NULL,
            usuario_nombre TEXT NOT NULL,
            fecha TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (orden_compra_id) REFERENCES OrdenCompra (id) ON DELETE CASCADE
        )
        '''
    )
    columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(OrdenCompraHistorial)").fetchall()}
    for nombre, definicion in {
        "usuario": "TEXT NOT NULL DEFAULT ''",
        "usuario_nombre": "TEXT NOT NULL DEFAULT ''",
        "fecha": "TEXT NOT NULL DEFAULT ''",
    }.items():
        if nombre not in columnas:
            conn.execute(f"ALTER TABLE OrdenCompraHistorial ADD COLUMN {nombre} {definicion}")


def _registrar_orden_compra_historial(conn, orden_compra_id, accion, detalle, perfil):
    usuario = str(perfil.get("usuario") or "").strip()
    nombre_usuario = str(perfil.get("nombre_apellido") or "").strip() or usuario
    conn.execute(
        '''
        INSERT INTO OrdenCompraHistorial (orden_compra_id, accion, detalle, usuario, usuario_nombre)
        VALUES (?, ?, ?, ?, ?)
        ''',
        (
            orden_compra_id,
            accion,
            detalle,
            usuario,
            nombre_usuario,
        ),
    )


def _nombre_descarga_orden_compra(numero_oc, proveedor):
    nombre_proveedor = " ".join(str(proveedor or "").split())
    nombre_proveedor = "".join(caracter for caracter in nombre_proveedor if caracter not in '\\/:*?"<>|')
    nombre_proveedor = " ".join(nombre_proveedor.split())
    return f"{numero_oc}-{nombre_proveedor}.pdf" if nombre_proveedor else f"{numero_oc}.pdf"


@app.get("/compras/ordenes-compra")
def compras_listar_ordenes_compra(request: Request):
    _requiere_accion_compras_por_tipo(request, "ordenes_compra_emitidas", "consultar", {"ADMINISTRADOR", "SUPERVISOR"})

    with get_sqlite_connection() as conn:
        _ensure_orden_compra_historial(conn)
        filas = conn.execute(
            '''
            SELECT oc.id, oc.numero_oc, oc.fecha, oc.estado,
                   COALESCE(p."NOM_PROVEE", '') AS proveedor,
                   COALESCE(SUM(ocd.subtotal), 0) AS total_neto,
                   COUNT(ocd.id) AS cantidad_items,
                   oc.moneda, oc.tc_valor, oc.tc_tipo,
                   COALESCE(GROUP_CONCAT(DISTINCT ocd.centro_costo_id), '') AS centros,
                   (SELECT COUNT(*) FROM OrdenCompraHistorial h
                     WHERE h.orden_compra_id = oc.id AND LOWER(TRIM(h.accion)) = 'editada') AS ediciones
            FROM OrdenCompra oc
            LEFT JOIN proveedores p ON p.id = oc.proveedor_id
            LEFT JOIN OrdenCompraDetalle ocd ON ocd.orden_compra_id = oc.id
            GROUP BY oc.id, oc.numero_oc, oc.fecha, oc.estado, p."NOM_PROVEE"
            ORDER BY oc.id DESC
            ''',
        ).fetchall()
    return [dict(fila) for fila in filas]


@app.get("/compras/ordenes-compra/{orden_compra_id}")
def compras_obtener_orden_compra(orden_compra_id: int, request: Request):
    _requiere_accion_compras_por_tipo(request, "ordenes_compra_emitidas", "consultar", {"ADMINISTRADOR", "SUPERVISOR"})

    with get_sqlite_connection() as conn:
        _ensure_orden_compra_historial(conn)
        cabecera = conn.execute(
            '''
            SELECT oc.id, oc.numero_oc, oc.fecha, oc.proveedor_id, oc.cotizacion, oc.moneda,
                   oc.tipo_cambio, oc.forma_pago, oc.lugar_entrega, oc.transporte,
                   oc.validez_oferta, oc.observaciones, oc.solicitante, oc.aprobador,
                   oc.estado, oc.fecha_creacion, oc.moneda_original, oc.clausula_tc,
                   oc.tc_valor, oc.tc_tipo, oc.tc_fuente, oc.tc_fecha, oc.tc_cargado_por, oc.tc_cargado_en,
                   COALESCE(p."NOM_PROVEE", '') AS proveedor,
                   COALESCE(p."DOMICILIO", '') AS domicilio,
                   COALESCE(p."TELÉFONO_1", '') AS telefono_1,
                   COALESCE(p."TELÉFONO_2", '') AS telefono_2,
                   COALESCE(p."COND_IVA", '') AS condicion_iva,
                   COALESCE(p."CUIT", '') AS cuit,
                   COALESCE(p."C_POSTAL", '') AS codigo_postal,
                   COALESCE(p."LOCALIDAD", '') AS localidad
            FROM OrdenCompra oc
            LEFT JOIN proveedores p ON p.id = oc.proveedor_id
            WHERE oc.id = ?
            ''',
            (orden_compra_id,),
        ).fetchone()
        if cabecera is None:
            raise HTTPException(status_code=404, detail="Orden de compra no encontrada.")

        detalles = conn.execute(
            '''
                        SELECT ocd.id, ocd.codigo_proveedor, ocd.descripcion, ocd.cantidad,
                                     ocd.centro_costo_id,
                   ocd.precio_unitario, ocd.subtotal,
                   COALESCE(cc.id, '') AS centro_costo,
                   COALESCE(GROUP_CONCAT(sc.numero_solicitud, ', '), '') AS solicitudes
            FROM OrdenCompraDetalle ocd
            LEFT JOIN centros_costos cc ON cc.id = ocd.centro_costo_id
            LEFT JOIN OrdenCompraDetalleSolicitud ocds ON ocds.orden_compra_detalle_id = ocd.id
            LEFT JOIN solicitud_compra_detalle scd ON scd.id = ocds.solicitud_compra_detalle_id
            LEFT JOIN solicitud_compra sc ON sc.id = scd.id_solicitud
            WHERE ocd.orden_compra_id = ?
            GROUP BY ocd.id, ocd.codigo_proveedor, ocd.descripcion, ocd.cantidad,
                     ocd.centro_costo_id, ocd.precio_unitario, ocd.subtotal, cc.id
            ORDER BY ocd.id
            ''',
            (orden_compra_id,),
        ).fetchall()
        historial = conn.execute(
            '''
            SELECT id, accion, detalle, usuario, usuario_nombre, fecha
            FROM OrdenCompraHistorial
            WHERE orden_compra_id = ?
            ORDER BY id DESC
            ''',
            (orden_compra_id,),
        ).fetchall()

    orden = dict(cabecera)
    orden["detalles"] = [dict(detalle) for detalle in detalles]
    orden["historial"] = [dict(item) for item in historial]
    emision = next((item for item in historial if str(item["accion"] or "").strip().lower() == "emitida"), None)
    orden["usuario_emisor"] = (emision["usuario_nombre"] if emision else "") or (emision["usuario"] if emision else "")
    return orden


@app.get("/compras/ordenes-compra/{orden_compra_id}/pdf")
def compras_descargar_orden_compra_pdf(orden_compra_id: int, request: Request):
    _requiere_accion_compras_por_tipo(request, "ordenes_compra_emitidas", "ver_pdf", {"ADMINISTRADOR", "SUPERVISOR"})

    orden = compras_obtener_orden_compra(orden_compra_id, request)
    pdf_path = os.path.join(DOC_ALMACEN_DIR, f"{orden['numero_oc']}.pdf")
    proveedor = {
        "nombre": orden["proveedor"], "cuit": orden["cuit"], "domicilio": orden["domicilio"],
        "condicion_iva": orden["condicion_iva"], "codigo_postal": orden["codigo_postal"],
        "localidad": orden["localidad"], "telefono_1": orden["telefono_1"],
    }
    generar_pdf_orden_compra(pdf_path, orden, proveedor, orden["detalles"], [])
    nombre_descarga = _nombre_descarga_orden_compra(orden["numero_oc"], orden["proveedor"])
    return FileResponse(pdf_path, media_type="application/pdf", filename=nombre_descarga)


@app.post("/compras/ordenes-compra/{orden_compra_id}/anular")
async def compras_anular_orden_compra(orden_compra_id: int, request: Request):
    perfil = _requiere_accion_compras_por_tipo(request, "ordenes_compra_emitidas", "anular", {"ADMINISTRADOR", "SUPERVISOR"})
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    motivo = str(payload.get("motivo") or "").strip()
    if not motivo:
        raise HTTPException(status_code=400, detail="Debe indicar el motivo de la anulación.")

    with get_sqlite_connection() as conn:
        _ensure_orden_compra_historial(conn)
        orden = conn.execute("SELECT estado FROM OrdenCompra WHERE id = ?", (orden_compra_id,)).fetchone()
        if orden is None:
            raise HTTPException(status_code=404, detail="Orden de compra no encontrada.")
        if str(orden["estado"] or "").strip().upper() == "ANULADA":
            raise HTTPException(status_code=400, detail="La orden de compra ya está anulada.")
        conn.execute("UPDATE OrdenCompra SET estado = 'Anulada' WHERE id = ?", (orden_compra_id,))
        _registrar_orden_compra_historial(conn, orden_compra_id, "Anulada", motivo, perfil)
        conn.commit()
    return {"mensaje": "Orden de compra anulada"}


@app.put("/compras/ordenes-compra/{orden_compra_id}/editar")
async def compras_editar_orden_compra(orden_compra_id: int, request: Request):
    perfil = _requiere_accion_compras_por_tipo(request, "ordenes_compra_emitidas", "editar", {"ADMINISTRADOR", "SUPERVISOR"})
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    motivo = str(payload.get("motivo") or "").strip()
    if not motivo:
        raise HTTPException(status_code=400, detail="Debe indicar el motivo de la edición.")
    detalles = payload.get("detalles")
    if not isinstance(detalles, list) or not detalles:
        raise HTTPException(status_code=400, detail="La orden debe conservar al menos un artículo.")

    with get_sqlite_connection() as conn:
        _ensure_orden_compra_historial(conn)
        orden = conn.execute("SELECT * FROM OrdenCompra WHERE id = ?", (orden_compra_id,)).fetchone()
        if orden is None:
            raise HTTPException(status_code=404, detail="Orden de compra no encontrada.")
        if str(orden["estado"] or "").strip().upper() == "ANULADA":
            raise HTTPException(status_code=400, detail="No se puede editar una orden anulada.")
        proveedor_id = payload.get("proveedor_id") or orden["proveedor_id"]
        if conn.execute("SELECT id FROM proveedores WHERE id = ?", (proveedor_id,)).fetchone() is None:
            raise HTTPException(status_code=400, detail="El proveedor seleccionado no existe.")

        originales = conn.execute(
            "SELECT id, codigo_proveedor, descripcion, cantidad, precio_unitario, centro_costo_id FROM OrdenCompraDetalle WHERE orden_compra_id = ? ORDER BY id",
            (orden_compra_id,),
        ).fetchall()
        if len(originales) != len(detalles) or {int(item.get("id") or 0) for item in detalles} != {int(item["id"]) for item in originales}:
            raise HTTPException(status_code=400, detail="No se pueden agregar ni quitar artículos al editar la orden.")

        if "moneda" in payload and str(payload.get("moneda") or "").strip().upper() != str(orden["moneda"] or "").strip().upper():
            raise HTTPException(status_code=400, detail="La moneda de una orden emitida no se puede modificar: anulala y emití una nueva.")
        clausula_tc = str(payload.get("clausula_tc") or "").strip() if orden["moneda"] == "USD" else ""
        anterior = {
            "proveedor_id": orden["proveedor_id"], "cotizacion": orden["cotizacion"], "clausula_tc": orden["clausula_tc"],
            "forma_pago": orden["forma_pago"], "lugar_entrega": orden["lugar_entrega"],
            "transporte": orden["transporte"], "validez_oferta": orden["validez_oferta"], "observaciones": orden["observaciones"],
            "solicitante": orden["solicitante"], "aprobador": orden["aprobador"],
            "detalles": [dict(item) for item in originales],
        }
        conn.execute(
            '''
            UPDATE OrdenCompra SET proveedor_id = ?, cotizacion = ?, clausula_tc = ?,
                forma_pago = ?, lugar_entrega = ?, transporte = ?, validez_oferta = ?, observaciones = ?,
                solicitante = ?, aprobador = ?
            WHERE id = ?
            ''',
            (
                proveedor_id, str(payload.get("cotizacion") or ""), clausula_tc or None,
                str(payload.get("forma_pago") or ""),
                str(payload.get("lugar_entrega") or ""), str(payload.get("transporte") or ""),
                str(payload.get("validez_oferta") or ""), str(payload.get("observaciones") or ""),
                str(payload.get("solicitante") or ""), str(payload.get("aprobador") or ""), orden_compra_id,
            ),
        )
        for item in detalles:
            try:
                cantidad = float(item.get("cantidad") or 0)
                precio = float(item.get("precio_unitario") or 0)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="Cantidad y precio unitario deben ser numéricos.")
            conn.execute(
                '''
                UPDATE OrdenCompraDetalle
                SET codigo_proveedor = ?, descripcion = ?, cantidad = ?, precio_unitario = ?, subtotal = ?, centro_costo_id = ?
                WHERE id = ? AND orden_compra_id = ?
                ''',
                (
                    str(item.get("codigo_proveedor") or ""), str(item.get("descripcion") or ""), cantidad,
                    precio, cantidad * precio, item.get("centro_costo_id") or None, item["id"], orden_compra_id,
                ),
            )
        actualizado = dict(payload)
        actualizado.pop("motivo", None)
        actualizado.pop("moneda", None)
        actualizado.pop("tipo_cambio", None)
        actualizado["clausula_tc"] = clausula_tc
        _registrar_orden_compra_historial(
            conn, orden_compra_id, "Editada",
            json.dumps({"motivo": motivo, "anterior": anterior, "actualizado": actualizado}, ensure_ascii=False, default=str),
            perfil,
        )
        conn.commit()
    return {"mensaje": "Orden de compra actualizada"}


@app.put("/compras/ordenes-compra/{orden_compra_id}/tipo-cambio")
async def compras_cargar_tipo_cambio_oc(orden_compra_id: int, request: Request):
    """Carga (o corrige) el tipo de cambio de una OC en USD ya emitida. Queda quién y cuándo."""
    perfil = _requiere_accion_compras_por_tipo(request, "ordenes_compra_emitidas", "editar", {"ADMINISTRADOR", "SUPERVISOR"})
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    try:
        datos = compras_moneda.validar_tc(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    usuario = str(perfil.get("nombre_apellido") or perfil.get("usuario") or "").strip()
    with get_sqlite_connection() as conn:
        _ensure_orden_compra_historial(conn)
        orden = conn.execute("SELECT * FROM OrdenCompra WHERE id = ?", (orden_compra_id,)).fetchone()
        if orden is None:
            raise HTTPException(status_code=404, detail="Orden de compra no encontrada.")
        if orden["moneda"] != "USD":
            raise HTTPException(status_code=400, detail="El tipo de cambio solo se carga en órdenes en dólares.")
        if str(orden["estado"] or "").strip().upper() == "ANULADA":
            raise HTTPException(status_code=400, detail="La orden está anulada.")
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            '''
            UPDATE OrdenCompra SET tc_valor = ?, tc_tipo = ?, tc_fuente = ?, tc_fecha = ?, tc_cargado_por = ?, tc_cargado_en = ?
            WHERE id = ?
            ''',
            (datos["tc_valor"], datos["tc_tipo"], datos["tc_fuente"], datos["tc_fecha"], usuario, ahora, orden_compra_id),
        )
        anterior = {k: orden[k] for k in ("tc_valor", "tc_tipo", "tc_fuente", "tc_fecha")}
        accion = "Tipo de cambio corregido" if orden["tc_valor"] else "Tipo de cambio cargado"
        _registrar_orden_compra_historial(
            conn, orden_compra_id, accion,
            json.dumps({"anterior": anterior, "actualizado": datos}, ensure_ascii=False, default=str), perfil,
        )
        conn.commit()
    return {"mensaje": accion, **datos, "tc_cargado_por": usuario, "tc_cargado_en": ahora}


@app.post("/compras/ordenes-compra/{orden_compra_id}/moneda")
async def compras_asignar_moneda_oc(orden_compra_id: int, request: Request):
    """Asigna la moneda a una OC histórica que quedó «a revisar». Solo administradores y una sola vez."""
    perfil = _requiere_accion_compras_por_tipo(request, "ordenes_compra_emitidas", "editar", {"ADMINISTRADOR"})
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    try:
        moneda_oc = compras_moneda.normalizar(payload.get("moneda"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    with get_sqlite_connection() as conn:
        _ensure_orden_compra_historial(conn)
        orden = conn.execute("SELECT id, moneda, moneda_original FROM OrdenCompra WHERE id = ?", (orden_compra_id,)).fetchone()
        if orden is None:
            raise HTTPException(status_code=404, detail="Orden de compra no encontrada.")
        if orden["moneda"]:
            raise HTTPException(status_code=400, detail="La orden ya tiene moneda y no se puede modificar.")
        conn.execute("UPDATE OrdenCompra SET moneda = ? WHERE id = ? AND moneda IS NULL", (moneda_oc, orden_compra_id))
        _registrar_orden_compra_historial(
            conn, orden_compra_id, "Moneda asignada",
            f"Moneda asignada: {compras_moneda.etiqueta(moneda_oc)}. Texto original: «{orden['moneda_original'] or ''}».", perfil,
        )
        conn.commit()
    return {"mensaje": "Moneda asignada", "moneda": moneda_oc}


def _proveedor_values(payload):
    nombre = str(payload.get("nombre") or "").strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre del proveedor es obligatorio.")
    return (
        nombre,
        str(payload.get("domicilio") or "").strip(),
        str(payload.get("telefono_1") or "").strip(),
        str(payload.get("telefono_2") or "").strip(),
        str(payload.get("condicion_pago") or "").strip(),
        str(payload.get("condicion_iva") or "").strip(),
        str(payload.get("cuit") or "").strip(),
        str(payload.get("codigo_postal") or "").strip(),
        str(payload.get("localidad") or "").strip(),
    )


def _cuit_digitos(valor):
    return re.sub(r"\D", "", str(valor or ""))


def _cuit_valido(digitos):
    if len(digitos) != 11:
        return False
    suma = sum(int(d) * m for d, m in zip(digitos[:10], (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)))
    verificador = 11 - suma % 11
    verificador = 0 if verificador == 11 else 9 if verificador == 10 else verificador
    return verificador == int(digitos[10])


def _validar_cuit_proveedor(conn, values, proveedor_id=None):
    """Valida el CUIT cuando se carga o se cambia (los registros con datos viejos se pueden seguir editando).
    Devuelve los valores con el CUIT en formato XX-XXXXXXXX-X."""
    digitos = _cuit_digitos(values[6])
    if not digitos:
        return values
    if proveedor_id is not None:
        actual = conn.execute('SELECT "CUIT" FROM proveedores WHERE id = ?', (proveedor_id,)).fetchone()
        if actual is not None and _cuit_digitos(actual[0]) == digitos:
            return values
    if not _cuit_valido(digitos):
        raise HTTPException(status_code=400, detail="El CUIT no es válido: revisá los 11 dígitos y el dígito verificador.")
    for fila in conn.execute('SELECT id, "NOM_PROVEE", "CUIT" FROM proveedores').fetchall():
        if fila[0] != proveedor_id and _cuit_digitos(fila[2]) == digitos:
            raise HTTPException(status_code=409, detail=f"Ya existe un proveedor con ese CUIT: {fila[1]}.")
    formateado = f"{digitos[:2]}-{digitos[2:10]}-{digitos[10]}"
    return values[:6] + (formateado,) + values[7:]


@app.post("/compras/proveedores")
async def compras_crear_proveedor(request: Request):
    _requiere_accion_compras(request, "proveedores", "crear")
    values = _proveedor_values(await request.json())
    with get_sqlite_connection() as conn:
        values = _validar_cuit_proveedor(conn, values)
        conn.execute(
            '''
            INSERT INTO proveedores (
                "NOM_PROVEE", "DOMICILIO", "TELÉFONO_1", "TELÉFONO_2",
                "DESC_COND", "COND_IVA", "CUIT", "C_POSTAL", "LOCALIDAD"
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            values,
        )
        conn.commit()
    return {"mensaje": "Proveedor creado"}


@app.put("/compras/proveedores/{proveedor_id}")
async def compras_actualizar_proveedor(proveedor_id: int, request: Request):
    _requiere_accion_compras(request, "proveedores", "editar")
    values = _proveedor_values(await request.json())
    with get_sqlite_connection() as conn:
        if conn.execute("SELECT id FROM proveedores WHERE id = ?", (proveedor_id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="Proveedor no encontrado.")
        values = _validar_cuit_proveedor(conn, values, proveedor_id)
        conn.execute(
            '''
            UPDATE proveedores SET
                "NOM_PROVEE" = ?, "DOMICILIO" = ?, "TELÉFONO_1" = ?, "TELÉFONO_2" = ?,
                "DESC_COND" = ?, "COND_IVA" = ?, "CUIT" = ?, "C_POSTAL" = ?, "LOCALIDAD" = ?
            WHERE id = ?
            ''',
            (*values, proveedor_id),
        )
        conn.commit()
    return {"mensaje": "Proveedor actualizado"}


@app.delete("/compras/proveedores/{proveedor_id}")
def compras_eliminar_proveedor(proveedor_id: int, request: Request):
    _requiere_accion_compras(request, "proveedores", "eliminar")
    with get_sqlite_connection() as conn:
        if conn.execute("SELECT id FROM proveedores WHERE id = ?", (proveedor_id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="Proveedor no encontrado.")
        conn.execute("DELETE FROM proveedores WHERE id = ?", (proveedor_id,))
        conn.commit()
    return {"mensaje": "Proveedor eliminado"}




def _ensure_orden_compra_solicitudes(conn):
    conn.executescript(
        '''
        CREATE TABLE IF NOT EXISTS OrdenCompraDetalleSolicitud (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            orden_compra_detalle_id INTEGER NOT NULL,
            solicitud_compra_detalle_id INTEGER NOT NULL UNIQUE,
            fecha_vinculacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (orden_compra_detalle_id) REFERENCES OrdenCompraDetalle (id) ON DELETE CASCADE,
            FOREIGN KEY (solicitud_compra_detalle_id) REFERENCES solicitud_compra_detalle (id) ON DELETE RESTRICT,
            UNIQUE (orden_compra_detalle_id, solicitud_compra_detalle_id)
        );
        CREATE INDEX IF NOT EXISTS idx_oc_detalle_solicitud_oc_detalle
            ON OrdenCompraDetalleSolicitud (orden_compra_detalle_id);
        '''
    )
    columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(OrdenCompraDetalleSolicitud)").fetchall()}
    if "fecha_vinculacion" not in columnas:
        conn.execute(
            "ALTER TABLE OrdenCompraDetalleSolicitud ADD COLUMN fecha_vinculacion TEXT NOT NULL DEFAULT ''"
        )

    fk_info = conn.execute("PRAGMA foreign_key_list(OrdenCompraDetalleSolicitud)").fetchall()
    fk_rota_detalle = any(str(fk[2] or "").strip() == "solicitud_compra_detalle_old" for fk in fk_info)
    if fk_rota_detalle:
        backup_name = "OrdenCompraDetalleSolicitud_fk_old"
        if conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (backup_name,),
        ).fetchone():
            conn.execute(f"DROP TABLE {backup_name}")

        columnas_actuales = {fila[1] for fila in conn.execute("PRAGMA table_info(OrdenCompraDetalleSolicitud)").fetchall()}
        conn.execute("ALTER TABLE OrdenCompraDetalleSolicitud RENAME TO OrdenCompraDetalleSolicitud_fk_old")
        conn.execute(
            '''
            CREATE TABLE OrdenCompraDetalleSolicitud (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                orden_compra_detalle_id INTEGER NOT NULL,
                solicitud_compra_detalle_id INTEGER NOT NULL UNIQUE,
                fecha_vinculacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (orden_compra_detalle_id) REFERENCES OrdenCompraDetalle (id) ON DELETE CASCADE,
                FOREIGN KEY (solicitud_compra_detalle_id) REFERENCES solicitud_compra_detalle (id) ON DELETE RESTRICT,
                UNIQUE (orden_compra_detalle_id, solicitud_compra_detalle_id)
            )
            '''
        )
        if "fecha_vinculacion" in columnas_actuales:
            conn.execute(
                '''
                INSERT OR IGNORE INTO OrdenCompraDetalleSolicitud (
                    id, orden_compra_detalle_id, solicitud_compra_detalle_id, fecha_vinculacion
                )
                SELECT
                    id,
                    orden_compra_detalle_id,
                    solicitud_compra_detalle_id,
                    CASE
                        WHEN COALESCE(fecha_vinculacion, '') = '' THEN CURRENT_TIMESTAMP
                        ELSE fecha_vinculacion
                    END
                FROM OrdenCompraDetalleSolicitud_fk_old
                '''
            )
        else:
            conn.execute(
                '''
                INSERT OR IGNORE INTO OrdenCompraDetalleSolicitud (
                    id, orden_compra_detalle_id, solicitud_compra_detalle_id, fecha_vinculacion
                )
                SELECT
                    id,
                    orden_compra_detalle_id,
                    solicitud_compra_detalle_id,
                    CURRENT_TIMESTAMP
                FROM OrdenCompraDetalleSolicitud_fk_old
                '''
            )
        conn.execute("DROP TABLE OrdenCompraDetalleSolicitud_fk_old")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_oc_detalle_solicitud_oc_detalle ON OrdenCompraDetalleSolicitud (orden_compra_detalle_id)"
        )


@app.get("/compras/solicitudes-items")
def compras_listar_items_solicitud(request: Request):
    _requiere_accion_compras_por_tipo(request, "emision_orden_compra", "emitir", {"ADMINISTRADOR", "SUPERVISOR"})

    with get_sqlite_connection() as conn:
        _ensure_estado_detalle_compra(conn)
        _ensure_orden_compra_solicitudes(conn)
        filas = conn.execute(
            '''
            SELECT d.id, sc.numero_solicitud, d.descripcion_articulo, d.cantidad,
                   COALESCE(d.unidad_medida, '') AS unidad_medida,
                   COALESCE(cc.nombre, '') AS centro_costo,
                   COALESCE(d.estado_aprobacion, 'Pendiente') AS estado_aprobacion,
                   CASE
                       WHEN vinculacion.id IS NOT NULL THEN 'Gestionado'
                       WHEN COALESCE(d.estado_aprobacion, 'Pendiente') = 'Aprobada' THEN 'Pendiente de gestionar'
                       ELSE COALESCE(d.estado_aprobacion, 'Pendiente')
                   END AS estado_gestion,
                   vinculacion.orden_compra_detalle_id
            FROM solicitud_compra_detalle d
            INNER JOIN solicitud_compra sc ON sc.id = d.id_solicitud
            LEFT JOIN centros_costos cc ON cc.id = d.id_centro_costo
            LEFT JOIN OrdenCompraDetalleSolicitud vinculacion
                   ON vinculacion.solicitud_compra_detalle_id = d.id
            WHERE COALESCE(d.estado_aprobacion, 'Pendiente') <> 'Rechazada'
            ORDER BY sc.fecha_solicitud DESC, d.id DESC
            '''
        ).fetchall()
    return [dict(fila) for fila in filas]


def generar_pdf_orden_compra(path_pdf, orden, proveedor, detalles, contactos):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader

    page_width, page_height = A4
    margin = 22
    content_width = page_width - (margin * 2)
    rows_per_page = 16
    pages = [detalles[index:index + rows_per_page] for index in range(0, len(detalles), rows_per_page)] or [[]]
    pdf = canvas.Canvas(path_pdf, pagesize=A4)
    pdf.setTitle(f"Orden de Compra {orden['numero_oc']}")

    def text(value):
        return str(value or "").replace("\n", " ")

    def draw_text(value, x, y, max_width, font="Helvetica", size=8, italic=False):
        value = text(value)
        font_name = f"{font}-Oblique" if italic and font == "Helvetica" else font
        while value and stringWidth(value, font_name, size) > max_width:
            value = value[:-1]
        pdf.setFont(font_name, size)
        pdf.drawString(x, y, value)

    moneda_oc = orden.get("moneda")

    def money(value):
        return compras_moneda.fmt_importe(value, moneda_oc)

    def format_date(value):
        try:
            return datetime.strptime(text(value), "%Y-%m-%d").strftime("%d/%m/%Y")
        except ValueError:
            return text(value)

    for page_index, page_details in enumerate(pages, start=1):
        y = page_height - margin
        pdf.setStrokeColor(colors.black)
        pdf.setLineWidth(0.8)
        pdf.rect(margin, y - 48, content_width, 48)
        pdf.line(margin + 168, y, margin + 168, y - 48)
        pdf.line(margin + 348, y, margin + 348, y - 48)
        if os.path.exists(MEMBRETE_LOGO_PATH):
            pdf.drawImage(ImageReader(MEMBRETE_LOGO_PATH), margin + 12, y - 41, width=110, height=33, preserveAspectRatio=True, mask='auto')
        pdf.setFont("Helvetica-BoldOblique", 14)
        pdf.drawCentredString(margin + 258, y - 29, "ORDEN DE COMPRA")
        pdf.setFont("Helvetica", 7)
        pdf.drawString(margin + 360, y - 15, "Fecha de Rev.: 19/07/2019")
        pdf.drawString(margin + 360, y - 26, f"Página: {page_index} de {len(pages)}")
        pdf.drawString(margin + 360, y - 37, "Revisión: 2")
        y -= 55

        if page_index == 1:
            pdf.setFont("Helvetica-BoldOblique", 9)
            pdf.drawString(margin, y, EMPRESA_MEMBRETE["razon_social"])
            pdf.setFont("Helvetica-Oblique", 8)
            pdf.drawString(margin, y - 11, "Santa Catalina N° 551 S/Colectora Ruta 66, Palpalá CP 4612")
            pdf.drawString(margin, y - 22, "San Salvador de Jujuy - Teléfono/Fax: 0388-4052871")
            pdf.drawString(margin, y - 33, f"CUIT: {EMPRESA_MEMBRETE['cuit']}")
            pdf.rect(margin + 325, y - 42, content_width - 325, 48)
            pdf.setFont("Helvetica-BoldOblique", 8)
            pdf.drawString(margin + 338, y - 8, "N° Orden de Compra:")
            pdf.drawString(margin + 338, y - 19, "Fecha:")
            pdf.drawString(margin + 338, y - 30, "Moneda:")
            pdf.drawString(margin + 338, y - 40, "N° Cotización Proveedor:")
            pdf.setFont("Helvetica", 9)
            pdf.drawString(margin + 470, y - 8, text(orden["numero_oc"]))
            pdf.drawString(margin + 470, y - 19, format_date(orden["fecha"]))
            draw_text(compras_moneda.etiqueta(moneda_oc), margin + 378, y - 30, content_width - 378 - 4, "Helvetica-Bold", 8)
            pdf.setFont("Helvetica", 9)
            pdf.drawString(margin + 470, y - 40, text(orden["cotizacion"]))
            y -= 55

            pdf.setFont("Helvetica-BoldOblique", 9)
            pdf.drawString(margin, y, "Datos del Proveedor")
            provider_top = y - 3
            pdf.setFillColor(colors.HexColor("#eef4df"))
            pdf.rect(margin, provider_top - 58, content_width, 58, fill=1, stroke=1)
            pdf.setFillColor(colors.black)
            labels = [("Nombre", proveedor["nombre"], margin + 4, provider_top - 13), ("CUIT", proveedor["cuit"], margin + 4, provider_top - 26), ("Domicilio", proveedor["domicilio"], margin + 4, provider_top - 39), ("IVA", proveedor["condicion_iva"], margin + 4, provider_top - 52), ("Código Postal", proveedor["codigo_postal"], margin + 292, provider_top - 26), ("Localidad", proveedor["localidad"], margin + 292, provider_top - 39), ("Teléfono 1", proveedor["telefono_1"], margin + 292, provider_top - 52)]
            for label, value, x, row_y in labels:
                pdf.setFont("Helvetica-BoldOblique", 7)
                pdf.drawString(x, row_y, f"{label}:")
                draw_text(value, x + 55, row_y, 205, "Helvetica-Oblique", 7)
            y = provider_top - 70

        pdf.setFont("Helvetica-Oblique", 8)
        pdf.drawString(margin, y, "Agradeceremos nos provean de lo siguiente:")
        y -= 4
        columns = [("N°", 22), ("Código\nproveedor", 58), ("Cant.", 36), ("Descripción", 210), ("Precio unitario", 78), ("NETO S/IVA", 78), ("Centro de Costo", 69)]
        header_height = 23
        x = margin
        pdf.setFillColor(colors.HexColor("#dce6f1"))
        pdf.rect(margin, y - header_height, content_width, header_height, fill=1, stroke=1)
        pdf.setFillColor(colors.black)
        for label, width in columns:
            pdf.rect(x, y - header_height, width, header_height, fill=0, stroke=1)
            pdf.setFont("Helvetica-BoldOblique", 7)
            for line_index, line in enumerate(label.split("\n")):
                pdf.drawCentredString(x + width / 2, y - 10 - (line_index * 8), line)
            x += width
        y -= header_height
        row_height = 20
        for row_index, item in enumerate(page_details, start=(page_index - 1) * rows_per_page + 1):
            x = margin
            values = [str(row_index), item["codigo_proveedor"], f"{float(item['cantidad'] or 0):g}", item["descripcion"], money(item["precio_unitario"]), money(item["subtotal"]), item["centro_costo"]]
            for (label, width), value in zip(columns, values):
                pdf.rect(x, y - row_height, width, row_height, fill=0, stroke=1)
                if label in {"N°", "Cant.", "Precio unitario", "NETO S/IVA"}:
                    pdf.setFont("Helvetica", 7)
                    pdf.drawCentredString(x + width / 2, y - 13, text(value))
                else:
                    draw_text(value, x + 3, y - 13, width - 6, "Helvetica-Oblique", 7)
                x += width
            y -= row_height

        if page_index == len(pages):
            total = sum(float(item["subtotal"] or 0) for item in detalles)
            pdf.setFillColor(colors.HexColor("#f4dede"))
            pdf.rect(margin + content_width - 146, y - 20, 146, 20, fill=1, stroke=1)
            pdf.setFillColor(colors.black)
            pdf.setFont("Helvetica-BoldOblique", 8)
            pdf.drawCentredString(margin + content_width - 73, y - 13, money(total))
            y -= 34
            pdf.setFont("Helvetica-BoldOblique", 9)
            pdf.drawString(margin, y, "NOTA:")
            pdf.setFont("Helvetica-Oblique", 6.5)
            notes = ["(1) SMG SRL es agente de retención del Impuesto a las Ganancias; informar situación impositiva.", "(2) Los pagos se realizarán contra factura original o proforma, remito de entrega y OC autorizada.", "(3) En factura, hacer referencia al número de Orden de Compra."]
            for note in notes:
                y -= 10
                pdf.setFillColor(colors.red)
                pdf.drawString(margin, y, note)
            pdf.setFillColor(colors.black)
            y -= 16
            pdf.setFont("Helvetica-BoldOblique", 8)
            pdf.drawString(margin, y, "Observaciones:")
            draw_text(orden["observaciones"], margin + 82, y, content_width - 82, "Helvetica", 8)
            y -= 18
            condiciones = [("Moneda", compras_moneda.etiqueta(moneda_oc))]
            if moneda_oc == "USD":
                condiciones.append(("Cláusula de TC", orden.get("clausula_tc") or "Sin cláusula de tipo de cambio"))
            condiciones += [("Forma de pago", orden["forma_pago"]), ("Lugar de entrega", orden["lugar_entrega"]), ("Transporte", orden["transporte"]), ("Validez de la oferta", orden["validez_oferta"])]
            for label, value in condiciones:
                pdf.setFont("Helvetica-BoldOblique", 7.5)
                pdf.drawRightString(margin + 95, y, f"{label}:")
                pdf.rect(margin + 100, y - 4, content_width - 100, 14, fill=0, stroke=1)
                draw_text(value, margin + 104, y, content_width - 108, "Helvetica-Oblique", 7.5)
                y -= 14
            pdf.setFont("Helvetica-BoldOblique", 7.5)
            pdf.drawString(margin, y, "Contactos:")
            for contact in contactos[:2]:
                pdf.setFont("Helvetica-Oblique", 7.5)
                pdf.drawString(margin + 58, y, text(contact.get("nombre")))
                pdf.drawString(margin + 215, y, text(contact.get("correo")))
                pdf.drawString(margin + 390, y, text(contact.get("telefono")))
                y -= 11
            y -= 8
            for label, value in [("Solicitó", orden["solicitante"]), ("Aprobó", orden["aprobador"]), ("Recepción Proveedor", "")]:
                width = content_width / 3
                x = margin + (["Solicitó", "Aprobó", "Recepción Proveedor"].index(label) * width)
                pdf.rect(x, y - 43, width, 43, fill=0, stroke=1)
                pdf.setFont("Helvetica-BoldOblique", 7)
                pdf.drawString(x + 4, y - 9, f"{label}:")
                pdf.setFont("Helvetica-Oblique", 8)
                pdf.drawString(x + 5, y - 30, text(value))
                pdf.setFont("Helvetica-Oblique", 6.5)
                pdf.drawString(x + 5, y - 39, "Firma y Aclaración")
            pdf.setFont("Helvetica-Oblique", 6.5)
            usuario_emisor = text(orden.get("usuario_emisor") or "Usuario no identificado")
            pdf.drawCentredString(
                page_width / 2,
                12,
                f"Documento emitido desde Sistema de Gestión SMG SRL, por usuario: {usuario_emisor}",
            )
        pdf.showPage()
    pdf.save()


@app.post("/compras/ordenes-compra")
async def compras_guardar_orden_compra(request: Request):
    _requiere_accion_compras_por_tipo(request, "emision_orden_compra", "emitir", {"ADMINISTRADOR", "SUPERVISOR"})
    perfil = _usuario_autenticado(request) or {}
    try:
        payload = await request.json()
    except Exception:
        payload = {}

    proveedor_id = payload.get("proveedor_id")
    items = payload.get("items", [])
    if not proveedor_id:
        raise HTTPException(status_code=400, detail="Debe seleccionar un proveedor.")
    if not isinstance(items, list) or not items:
        raise HTTPException(status_code=400, detail="Debe cargar al menos un artículo.")
    if len(items) > 25:
        raise HTTPException(status_code=400, detail="La orden de compra admite hasta 25 artículos.")

    contactos = payload.get("contactos", [])
    if not isinstance(contactos, list):
        contactos = []
    contactos = [contacto for contacto in contactos if isinstance(contacto, dict)][:2]
    try:
        moneda_oc = compras_moneda.normalizar(payload.get("moneda"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    clausula_tc = str(payload.get("clausula_tc") or "").strip() if moneda_oc == "USD" else ""

    try:
        with get_sqlite_connection() as conn:
            _ensure_orden_compra_solicitudes(conn)
            _ensure_orden_compra_historial(conn)
            proveedor = conn.execute(
                '''
                SELECT id, "NOM_PROVEE" AS nombre, "DOMICILIO" AS domicilio,
                       "TELÉFONO_1" AS telefono_1, "TELÉFONO_2" AS telefono_2,
                       "COND_IVA" AS condicion_iva, "CUIT" AS cuit,
                       "C_POSTAL" AS codigo_postal, "LOCALIDAD" AS localidad
                FROM proveedores WHERE id = ?
                ''',
                (proveedor_id,),
            ).fetchone()
            if proveedor is None:
                raise HTTPException(status_code=400, detail="El proveedor seleccionado no existe.")
            ultimo = conn.execute("SELECT numero_oc FROM OrdenCompra ORDER BY id DESC LIMIT 1").fetchone()
            ultimo_numero = ''.join(ch for ch in str(ultimo[0] if ultimo else "") if ch.isdigit())
            numero_oc = f"OC-{int(ultimo_numero or 0) + 1:05d}"
            cur = conn.execute(
                '''
                INSERT INTO OrdenCompra (
                    numero_oc, fecha, proveedor_id, cotizacion, moneda, moneda_original, clausula_tc,
                    forma_pago, lugar_entrega, transporte, validez_oferta, observaciones,
                    solicitante, aprobador, estado
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    numero_oc, str(payload.get("fecha") or datetime.now().strftime("%Y-%m-%d")), proveedor_id,
                    str(payload.get("cotizacion") or ""), moneda_oc, moneda_oc, clausula_tc or None,
                    str(payload.get("forma_pago") or ""),
                    str(payload.get("lugar_entrega") or ""), str(payload.get("transporte") or ""),
                    str(payload.get("validez_oferta") or ""), str(payload.get("observaciones") or ""),
                    str(payload.get("solicitante") or ""), str(payload.get("aprobador") or ""), "Emitida",
                ),
            )
            orden_compra_id = cur.lastrowid
            detalles_pdf = []
            for item in items:
                try:
                    cantidad = float(item.get("cantidad") or 0)
                    precio_unitario = float(item.get("precio_unitario") or 0)
                except (TypeError, ValueError):
                    raise HTTPException(status_code=400, detail="Cantidad y precio unitario deben ser numéricos.")
                ids_solicitudes = item.get("solicitud_detalle_ids") or []
                if not isinstance(ids_solicitudes, list) or len(ids_solicitudes) > 2:
                    raise HTTPException(status_code=400, detail="Cada artículo admite hasta dos ítems de solicitud.")
                try:
                    ids_solicitudes = list({int(item_id) for item_id in ids_solicitudes if str(item_id).strip()})
                except (TypeError, ValueError):
                    raise HTTPException(status_code=400, detail="Los ítems de solicitud vinculados son inválidos.")

                centro_costo_id = item.get("centro_costo_id")
                if str(centro_costo_id or "").strip() == "":
                    centro_costo_id = None
                else:
                    try:
                        centro_costo_id = int(centro_costo_id)
                    except (TypeError, ValueError):
                        raise HTTPException(status_code=400, detail="El centro de costo de un artículo no es válido.")

                cur_detalle = conn.execute(
                    '''
                    INSERT INTO OrdenCompraDetalle (
                        orden_compra_id, codigo_proveedor, articulo_id, descripcion, cantidad,
                        precio_unitario, subtotal, centro_costo_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ''',
                    (
                        orden_compra_id, str(item.get("codigo_proveedor") or ""), item.get("articulo_id") or None,
                        str(item.get("descripcion") or ""), cantidad, precio_unitario,
                        cantidad * precio_unitario, centro_costo_id,
                    ),
                )
                detalles_pdf.append({
                    "codigo_proveedor": str(item.get("codigo_proveedor") or ""),
                    "descripcion": str(item.get("descripcion") or ""),
                    "cantidad": cantidad,
                    "precio_unitario": precio_unitario,
                    "subtotal": cantidad * precio_unitario,
                    "centro_costo": str(centro_costo_id or ""),
                })
                for solicitud_detalle_id in ids_solicitudes:
                    disponible = conn.execute(
                        '''
                        SELECT d.id
                        FROM solicitud_compra_detalle d
                        LEFT JOIN OrdenCompraDetalleSolicitud vinculo
                               ON vinculo.solicitud_compra_detalle_id = d.id
                        WHERE d.id = ?
                          AND COALESCE(d.estado_aprobacion, 'Pendiente') = 'Aprobada'
                          AND vinculo.id IS NULL
                        ''',
                        (solicitud_detalle_id,),
                    ).fetchone()
                    if disponible is None:
                        raise HTTPException(status_code=400, detail="Uno de los ítems de solicitud ya fue gestionado o no está aprobado.")
                    conn.execute(
                        "INSERT INTO OrdenCompraDetalleSolicitud (orden_compra_detalle_id, solicitud_compra_detalle_id) VALUES (?, ?)",
                        (cur_detalle.lastrowid, solicitud_detalle_id),
                    )
                    conn.execute(
                        "UPDATE solicitud_compra_detalle SET estado_aprobacion = 'Gestionado' WHERE id = ?",
                        (solicitud_detalle_id,),
                    )
                _registrar_orden_compra_historial(conn, orden_compra_id, "Emitida", "Emisión inicial de la orden de compra.", perfil)
            conn.commit()
    except HTTPException:
        raise
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=400, detail=f"Error de integridad al emitir OC: {exc}")
    except sqlite3.OperationalError as exc:
        raise HTTPException(status_code=500, detail=f"Error de base de datos al emitir OC: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error inesperado al emitir OC: {exc}")
    orden_pdf = {
        "numero_oc": numero_oc,
        "fecha": str(payload.get("fecha") or datetime.now().strftime("%Y-%m-%d")),
        "cotizacion": str(payload.get("cotizacion") or ""),
        "moneda": moneda_oc,
        "clausula_tc": clausula_tc,
        "forma_pago": str(payload.get("forma_pago") or ""),
        "lugar_entrega": str(payload.get("lugar_entrega") or ""),
        "transporte": str(payload.get("transporte") or ""),
        "validez_oferta": str(payload.get("validez_oferta") or ""),
        "observaciones": str(payload.get("observaciones") or ""),
        "solicitante": str(payload.get("solicitante") or ""),
        "aprobador": str(payload.get("aprobador") or ""),
        "usuario_emisor": str(perfil.get("nombre_apellido") or perfil.get("usuario") or ""),
    }
    pdf_path = os.path.join(DOC_ALMACEN_DIR, f"{numero_oc}.pdf")
    try:
        generar_pdf_orden_compra(pdf_path, orden_pdf, dict(proveedor), detalles_pdf, contactos)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"La orden se guardó pero falló la generación de PDF: {exc}")
    nombre_descarga = _nombre_descarga_orden_compra(numero_oc, proveedor["nombre"])
    return FileResponse(pdf_path, media_type="application/pdf", filename=nombre_descarga)


@app.get("/compras/ordenes-para-gestion")
def compras_listar_ordenes_para_gestion(request: Request):
    _requiere_accion_compras(request, "solicitudes_emitidas", "gestionar_items")
    with get_sqlite_connection() as conn:
        filas = conn.execute(
            '''
            SELECT oc.id, oc.numero_oc, COALESCE(p."NOM_PROVEE", '') AS proveedor
            FROM OrdenCompra oc
            LEFT JOIN proveedores p ON p.id = oc.proveedor_id
            WHERE UPPER(COALESCE(oc.estado, '')) <> 'ANULADA'
            ORDER BY oc.id DESC
            '''
        ).fetchall()
    return [dict(fila) for fila in filas]


@app.get("/compras/solicitudes/{solicitud_id}")
def compras_obtener_solicitud(solicitud_id: int, request: Request):
    perfil = _requiere_accion_compras(request, "solicitudes_emitidas", "consultar")

    with get_sqlite_connection() as conn:
        _ensure_estado_detalle_compra(conn)
        _ensure_gestion_manual_detalle_compra(conn)
        _ensure_orden_compra_solicitudes(conn)
        cabecera = conn.execute(
            """
            SELECT sc.id, sc.numero_solicitud, sc.fecha_solicitud,
                   COALESCE(p.nombre, '') AS solicitante,
                   COALESCE(pr.nombre, '') AS destino_compra,
                   COALESCE(pc.nombre, '') AS prioridad,
                   COALESCE(ec.nombre, '') AS estado,
                   COALESCE(sc.observaciones, '') AS observaciones
            FROM solicitud_compra sc
            LEFT JOIN personal p ON p.legajo = sc.id_solicitante
            LEFT JOIN proyectos pr ON pr.id = sc.id_proyecto
            LEFT JOIN prioridades_compra pc ON pc.id = sc.id_prioridad
            LEFT JOIN estados_compra ec ON ec.id = sc.id_estado
            WHERE sc.id = ?
            """,
            (solicitud_id,),
        ).fetchone()
        if cabecera is None:
            raise HTTPException(status_code=404, detail="Solicitud de compra no encontrada.")
        if (
            not _puede_visualizar_todas_solicitudes(perfil)
            and str(cabecera["solicitante"] or "").strip().casefold() != str(perfil.get("nombre_apellido") or "").strip().casefold()
        ):
            raise HTTPException(status_code=404, detail="Solicitud de compra no encontrada.")

        items = conn.execute(
            """
            SELECT d.id,
                   COALESCE(cc.nombre, '') AS centro_costo,
                   COALESCE(d.id_vehiculo, '') AS vehiculo,
                   d.descripcion_articulo, d.motivo_compra, d.cantidad,
                   COALESCE(d.unidad_medida, '') AS unidad_medida,
                   COALESCE(d.observacion, '') AS observacion,
                   COALESCE(d.estado_aprobacion, 'Pendiente') AS estado_aprobacion,
                   COALESCE(d.motivo_rechazo, '') AS motivo_rechazo,
                     COALESCE(d.usuario_resolucion, '') AS usuario_resolucion,
                     COALESCE(oc.numero_oc, '') AS gestion_orden_compra,
                     COALESCE(d.gestion_observacion, '') AS gestion_observacion,
                     COALESCE(d.gestion_usuario, '') AS gestion_usuario,
                     COALESCE(d.gestion_fecha, '') AS gestion_fecha,
                     COALESCE((
                         SELECT GROUP_CONCAT(DISTINCT voc.numero_oc)
                         FROM OrdenCompraDetalleSolicitud vds
                         INNER JOIN OrdenCompraDetalle vocd ON vocd.id = vds.orden_compra_detalle_id
                         INNER JOIN OrdenCompra voc ON voc.id = vocd.orden_compra_id
                         WHERE vds.solicitud_compra_detalle_id = d.id
                     ), '') AS oc_vinculada
            FROM solicitud_compra_detalle d
            LEFT JOIN centros_costos cc ON cc.id = d.id_centro_costo
                 LEFT JOIN OrdenCompra oc ON oc.id = d.gestion_orden_compra_id
            WHERE d.id_solicitud = ?
            ORDER BY d.id
            """,
            (solicitud_id,),
        ).fetchall()

    solicitud = dict(cabecera)
    solicitud["items"] = [dict(item) for item in items]
    solicitud["puede_aprobar"] = str(perfil.get("tipo_usuario", "")).upper() in {"ADMINISTRADOR", "SUPERVISOR"}
    return solicitud


@app.post("/compras/solicitudes/{solicitud_id}/resolver")
async def compras_resolver_solicitud(solicitud_id: int, request: Request):
    perfil = _requiere_accion_compras_por_tipo(request, "solicitudes_emitidas", "resolver", {"ADMINISTRADOR", "SUPERVISOR"})
    usuario_resolucion = str(perfil.get("usuario") or perfil.get("nombre_apellido") or "").strip()
    try:
        payload = await request.json()
    except Exception:
        payload = {}

    accion = str(payload.get("accion", "")).strip().lower()
    ids_items = payload.get("ids_items", [])
    motivo_rechazo = str(payload.get("motivo_rechazo", "")).strip()
    if accion not in {"aprobar", "rechazar"}:
        raise HTTPException(status_code=400, detail="Acción de aprobación inválida.")
    if not isinstance(ids_items, list) or not ids_items:
        raise HTTPException(status_code=400, detail="Seleccione al menos un ítem.")
    if accion == "rechazar" and not motivo_rechazo:
        raise HTTPException(status_code=400, detail="Debe indicar el motivo del rechazo.")

    try:
        ids_items = sorted({int(item_id) for item_id in ids_items})
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Los ítems seleccionados no son válidos.")

    with get_sqlite_connection() as conn:
        _ensure_prioridades_y_estados_compras(conn)
        _ensure_estado_detalle_compra(conn)
        solicitud = conn.execute("SELECT id FROM solicitud_compra WHERE id = ?", (solicitud_id,)).fetchone()
        if solicitud is None:
            raise HTTPException(status_code=404, detail="Solicitud de compra no encontrada.")

        placeholders = ", ".join("?" for _ in ids_items)
        items_validos = conn.execute(
            f"SELECT id FROM solicitud_compra_detalle WHERE id_solicitud = ? AND id IN ({placeholders})",
            (solicitud_id, *ids_items),
        ).fetchall()
        if len(items_validos) != len(ids_items):
            raise HTTPException(status_code=400, detail="Hay ítems que no pertenecen a esta solicitud.")

        nuevo_estado = "Aprobada" if accion == "aprobar" else "Rechazada"
        conn.execute(
            f"UPDATE solicitud_compra_detalle SET estado_aprobacion = ?, motivo_rechazo = ?, usuario_resolucion = ? WHERE id_solicitud = ? AND id IN ({placeholders})",
            (nuevo_estado, "" if accion == "aprobar" else motivo_rechazo, usuario_resolucion, solicitud_id, *ids_items),
        )

        resumen = conn.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN estado_aprobacion = 'Aprobada' THEN 1 ELSE 0 END) AS aprobados,
                   SUM(CASE WHEN estado_aprobacion = 'Rechazada' THEN 1 ELSE 0 END) AS rechazados
            FROM solicitud_compra_detalle WHERE id_solicitud = ?
            """,
            (solicitud_id,),
        ).fetchone()
        total = int(resumen["total"] or 0)
        aprobados = int(resumen["aprobados"] or 0)
        rechazados = int(resumen["rechazados"] or 0)
        if total and aprobados == total:
            estado_general = "Aprobada"
        elif total and rechazados == total:
            estado_general = "Rechazada"
        elif aprobados:
            estado_general = "Aprobada parcialmente"
        else:
            estado_general = "En revisión"

        estado = conn.execute("SELECT id FROM estados_compra WHERE nombre = ?", (estado_general,)).fetchone()
        conn.execute(
            "UPDATE solicitud_compra SET id_estado = ?, fecha_modificacion = datetime('now') WHERE id = ?",
            (estado["id"], solicitud_id),
        )
        conn.commit()

    return {"estado": estado_general}


@app.post("/compras/solicitudes/{solicitud_id}/gestionar-items")
async def compras_gestionar_items_solicitud(solicitud_id: int, request: Request):
    perfil = _requiere_accion_compras(request, "solicitudes_emitidas", "gestionar_items")
    try:
        payload = await request.json()
    except Exception:
        payload = {}

    ids_items = payload.get("ids_items", [])
    orden_compra_id = payload.get("orden_compra_id") or None
    observacion = str(payload.get("observacion", "")).strip()
    if not isinstance(ids_items, list) or not ids_items:
        raise HTTPException(status_code=400, detail="Seleccione al menos un ítem para gestionar.")
    try:
        ids_items = sorted({int(item_id) for item_id in ids_items})
        orden_compra_id = int(orden_compra_id) if orden_compra_id else None
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Los datos de gestión no son válidos.")
    if orden_compra_id is None and not observacion:
        raise HTTPException(status_code=400, detail="Indique una OC asociada o una observación de gestión.")

    usuario = str(perfil.get("usuario") or perfil.get("nombre_apellido") or "").strip()
    with get_sqlite_connection() as conn:
        _ensure_estado_detalle_compra(conn)
        _ensure_gestion_manual_detalle_compra(conn)
        _ensure_orden_compra_solicitudes(conn)
        solicitud = conn.execute("SELECT 1 FROM solicitud_compra WHERE id = ?", (solicitud_id,)).fetchone()
        if solicitud is None:
            raise HTTPException(status_code=404, detail="Solicitud de compra no encontrada.")
        if orden_compra_id is not None and conn.execute("SELECT 1 FROM OrdenCompra WHERE id = ?", (orden_compra_id,)).fetchone() is None:
            raise HTTPException(status_code=400, detail="La orden de compra asociada no existe.")

        placeholders = ", ".join("?" for _ in ids_items)
        disponibles = conn.execute(
            f'''
            SELECT d.id
            FROM solicitud_compra_detalle d
            LEFT JOIN OrdenCompraDetalleSolicitud vinculo
                   ON vinculo.solicitud_compra_detalle_id = d.id
            WHERE d.id_solicitud = ?
              AND d.id IN ({placeholders})
              AND UPPER(COALESCE(d.estado_aprobacion, 'PENDIENTE')) = 'APROBADA'
              AND vinculo.id IS NULL
              AND d.gestion_fecha IS NULL
            ''',
            (solicitud_id, *ids_items),
        ).fetchall()
        if len(disponibles) != len(ids_items):
            raise HTTPException(status_code=400, detail="Solo se pueden gestionar ítems aprobados que aún no estén gestionados.")

        conn.execute(
            f'''
            UPDATE solicitud_compra_detalle
               SET estado_aprobacion = 'Gestionado',
                   gestion_orden_compra_id = ?,
                   gestion_observacion = ?,
                   gestion_usuario = ?,
                   gestion_fecha = datetime('now')
             WHERE id_solicitud = ? AND id IN ({placeholders})
            ''',
            (orden_compra_id, observacion, usuario, solicitud_id, *ids_items),
        )
        conn.commit()

    return {"mensaje": "Ítems marcados como gestionados."}


@app.get("/compras/solicitudes/{solicitud_id}/pdf")
def compras_descargar_solicitud_pdf(solicitud_id: int, request: Request):
    perfil = _requiere_accion_compras(request, "solicitudes_emitidas", "consultar")

    with get_sqlite_connection() as conn:
        _ensure_estado_detalle_compra(conn)
        solicitud = conn.execute(
            """
            SELECT sc.numero_solicitud, sc.fecha_solicitud,
                   COALESCE(p.nombre, '') AS solicitante,
                   COALESCE(pr.nombre, '') AS destino_compra,
                   COALESCE(pc.nombre, '') AS prioridad,
                   COALESCE(ec.nombre, 'En revisión') AS estado,
                   COALESCE(sc.observaciones, '') AS observaciones
            FROM solicitud_compra sc
            LEFT JOIN personal p ON p.legajo = sc.id_solicitante
            LEFT JOIN proyectos pr ON pr.id = sc.id_proyecto
            LEFT JOIN prioridades_compra pc ON pc.id = sc.id_prioridad
            LEFT JOIN estados_compra ec ON ec.id = sc.id_estado
            WHERE sc.id = ?
            """,
            (solicitud_id,),
        ).fetchone()
        items = conn.execute(
            """
            SELECT d.descripcion_articulo, d.cantidad, COALESCE(d.unidad_medida, '') AS unidad_medida,
                   COALESCE(d.id_centro_costo, '') AS centro_costo, COALESCE(d.id_vehiculo, '') AS vehiculo,
                   d.motivo_compra, COALESCE(d.motivo_rechazo, '') AS motivo_rechazo,
                   COALESCE(d.estado_aprobacion, 'Pendiente') AS estado_aprobacion,
                   COALESCE(d.usuario_resolucion, '') AS usuario_resolucion
            FROM solicitud_compra_detalle d
            WHERE d.id_solicitud = ? ORDER BY d.id
            """,
            (solicitud_id,),
        ).fetchall()

    if solicitud is None:
        raise HTTPException(status_code=404, detail="Solicitud de compra no encontrada.")
    if (
        not _puede_visualizar_todas_solicitudes(perfil)
        and str(solicitud["solicitante"] or "").strip().casefold() != str(perfil.get("nombre_apellido") or "").strip().casefold()
    ):
        raise HTTPException(status_code=404, detail="Solicitud de compra no encontrada.")

    pdf_path = os.path.join(DOC_ALMACEN_DIR, f"{solicitud['numero_solicitud']}.pdf")
    if False and not os.path.isfile(pdf_path):
        raise HTTPException(status_code=404, detail="El PDF de la solicitud no está disponible.")

    motivos_rechazo, detalle_pdf = [], []
    for item in items:
        motivo_pdf = str(item["motivo_compra"] or "").strip()
        estado_item = str(item["estado_aprobacion"] or "Pendiente").strip()
        usuario_item = str(item["usuario_resolucion"] or "").strip()
        motivo = str(item["motivo_rechazo"] or "").strip()
        if motivo:
            detalle_rechazo = f"{motivo} — Rechazado por: {usuario_item}" if usuario_item else motivo
            if detalle_rechazo not in motivos_rechazo:
                motivos_rechazo.append(detalle_rechazo)
        detalle_pdf.append(
            (
                str(item["descripcion_articulo"] or ""), str(item["cantidad"] or ""),
                str(item["unidad_medida"] or ""), str(item["centro_costo"] or ""),
                str(item["vehiculo"] or ""), motivo_pdf,
            )
        )
    bloque_envio = [
        ("Destino de compra", solicitud["destino_compra"]),
        ("Observaciones", solicitud["observaciones"]),
    ]
    if motivos_rechazo:
        bloque_envio.append(("Motivos de rechazo", "\n".join(motivos_rechazo)))

    generar_pdf_remito(
        pdf_path,
        "SOLICITUD DE COMPRAS",
        [
            ("Solicitud Nro", solicitud["numero_solicitud"]),
            ("Fecha", solicitud["fecha_solicitud"]),
            ("Solicitante", solicitud["solicitante"]),
            ("Prioridad", solicitud["prioridad"]),
            ("Estado actual", solicitud["estado"]),
        ],
        detalle_pdf,
        columnas=[("Articulo", 40), ("Cantidad", 270), ("Unidad", 320), ("C.C.", 370), ("C.I.", 415), ("Motivo", 460)],
        bloque_envio=bloque_envio,
        bloque_envio_titulo="Resumen de Compra",
        bloque_pie_izq=[("Estado", solicitud["estado"])],
        bloque_pie_der=[("Total de ítems", str(len(items)))],
        departamento="Departamento de Compras",
        usuario_pie=f"Usuario {str(perfil.get('usuario') or perfil.get('nombre_apellido') or '').strip()}".strip(),
        columnas_multilinea={0, 5},
        layout_compacto=True,
    )

    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        filename=os.path.basename(pdf_path),
    )


def generar_numero_solicitud(conn):
    ultimo_registro = conn.execute(
        "SELECT numero_solicitud FROM solicitud_compra ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if ultimo_registro and ultimo_registro[0]:
        ultimo_numero_texto = ultimo_registro[0]
        ultimo_numero_digitos = ''.join(ch for ch in ultimo_numero_texto if ch.isdigit())
        try:
            ultimo_id = int(ultimo_numero_digitos)
        except ValueError:
            ultimo_id = 0
    else:
        ultimo_id = 0
    return f"SC-{ultimo_id + 1:05d}"


def _ensure_prioridades_y_estados_compras(conn):
    prioridades = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM prioridades_compra WHERE COALESCE(activo, 1) = 1"
        ).fetchall()
    ]
    estados = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM estados_compra WHERE COALESCE(activo, 1) = 1"
        ).fetchall()
    ]

    if not prioridades:
        conn.executemany(
            "INSERT OR IGNORE INTO prioridades_compra (nombre, activo) VALUES (?, ?)",
            [
                ("Baja", 1),
                ("Media", 1),
                ("Alta", 1),
                ("Urgente", 1),
            ],
        )
    if not estados:
        conn.executemany(
            "INSERT OR IGNORE INTO estados_compra (nombre, activo) VALUES (?, ?)",
            [
                ("Borrador", 1),
                ("En revisión", 1),
                ("Aprobada", 1),
                ("Rechazada", 1),
                ("Comprada", 1),
            ],
        )
    if not prioridades or not estados:
        conn.commit()
    conn.execute(
        "INSERT OR IGNORE INTO estados_compra (nombre, activo) VALUES (?, ?)",
        ("Aprobada parcialmente", 1),
    )
    conn.commit()


def _ensure_estado_detalle_compra(conn):
    columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(solicitud_compra_detalle)").fetchall()}
    if "estado_aprobacion" not in columnas:
        conn.execute("ALTER TABLE solicitud_compra_detalle ADD COLUMN estado_aprobacion TEXT NOT NULL DEFAULT 'Pendiente'")
    if "motivo_rechazo" not in columnas:
        conn.execute("ALTER TABLE solicitud_compra_detalle ADD COLUMN motivo_rechazo TEXT")
    if "usuario_resolucion" not in columnas:
        conn.execute("ALTER TABLE solicitud_compra_detalle ADD COLUMN usuario_resolucion TEXT")
    conn.commit()


def _ensure_gestion_manual_detalle_compra(conn):
    columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(solicitud_compra_detalle)").fetchall()}
    nuevas_columnas = {
        "gestion_orden_compra_id": "INTEGER",
        "gestion_observacion": "TEXT",
        "gestion_usuario": "TEXT",
        "gestion_fecha": "TEXT",
    }
    for columna, definicion in nuevas_columnas.items():
        if columna not in columnas:
            conn.execute(f"ALTER TABLE solicitud_compra_detalle ADD COLUMN {columna} {definicion}")
    conn.commit()


def _obtener_proyecto_id_por_nombre(conn, nombre):
    nombre_normalizado = str(nombre or "").strip()
    if not nombre_normalizado:
        return None
    row = conn.execute(
        "SELECT id FROM proyectos WHERE lower(nombre) = lower(?) LIMIT 1",
        (nombre_normalizado,),
    ).fetchone()
    if row:
        return row[0]
    codigo = ''.join(ch for ch in nombre_normalizado.upper() if ch.isalnum())[:8] or 'PROYECTO'
    codigo_base = codigo
    suffix = 1
    while conn.execute("SELECT 1 FROM proyectos WHERE codigo = ?", (codigo,)).fetchone():
        suffix += 1
        codigo = f"{codigo_base[:6]}{suffix}"
    cur = conn.execute(
        "INSERT INTO proyectos (codigo, nombre, activo) VALUES (?, ?, 1)",
        (codigo, nombre_normalizado),
    )
    return cur.lastrowid


def _ensure_detalle_compra_cc_nullable(conn):
    info = conn.execute("PRAGMA table_info(solicitud_compra_detalle)").fetchall()
    current_columns = {r[1]: r for r in info}
    fk_info = conn.execute("PRAGMA foreign_key_list(solicitud_compra_detalle)").fetchall()

    needs_migration = any(r[1] == 'id_centro_costo' and r[3] == 1 for r in info)
    if not needs_migration:
        id_maquinaria_info = current_columns.get('id_maquinaria')
        id_vehiculo_info = current_columns.get('id_vehiculo')
        if id_maquinaria_info is None or id_maquinaria_info[2].upper() != 'TEXT':
            needs_migration = True
        if id_vehiculo_info is None or id_vehiculo_info[2].upper() != 'TEXT':
            needs_migration = True
    if not needs_migration:
        for fk in fk_info:
            if fk[2] == 'vehiculos' and fk[3] in ('id_maquinaria', 'id_vehiculo') and fk[4] != 'codigo':
                needs_migration = True
                break

    if needs_migration:
        if conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='solicitud_compra_detalle_old'").fetchone():
            existing_rows = conn.execute("SELECT COUNT(*) FROM solicitud_compra_detalle_old").fetchone()[0]
            if existing_rows == 0:
                conn.execute("DROP TABLE solicitud_compra_detalle_old")
            else:
                raise RuntimeError(
                    "There is already a non-empty backup table solicitud_compra_detalle_old. "
                    "Please remove or rename it before retrying."
                )
        conn.execute("ALTER TABLE solicitud_compra_detalle RENAME TO solicitud_compra_detalle_old")
        conn.execute('''
            CREATE TABLE solicitud_compra_detalle (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                id_solicitud INTEGER NOT NULL,
                id_centro_costo INTEGER,
                id_vehiculo TEXT,
                id_maquinaria TEXT,
                descripcion_articulo TEXT NOT NULL,
                motivo_compra TEXT NOT NULL,
                cantidad REAL NOT NULL,
                unidad_medida TEXT,
                observacion TEXT,
                FOREIGN KEY (id_solicitud) REFERENCES solicitud_compra (id) ON DELETE CASCADE,
                FOREIGN KEY (id_centro_costo) REFERENCES centros_costos (id) ON DELETE RESTRICT,
                FOREIGN KEY (id_vehiculo) REFERENCES vehiculos (codigo) ON DELETE SET NULL,
                FOREIGN KEY (id_maquinaria) REFERENCES vehiculos (codigo) ON DELETE SET NULL
            )
        ''')
        conn.execute(
            '''
            INSERT INTO solicitud_compra_detalle (
                id, id_solicitud, id_centro_costo, id_vehiculo, id_maquinaria,
                descripcion_articulo, motivo_compra, cantidad, unidad_medida, observacion
            )
            SELECT 
                id, id_solicitud, id_centro_costo, id_vehiculo, id_maquinaria,
                descripcion_articulo, motivo_compra, cantidad, unidad_medida, observacion
            FROM solicitud_compra_detalle_old
            '''
        )
        conn.execute("DROP TABLE solicitud_compra_detalle_old")
        _ensure_orden_compra_solicitudes(conn)


@app.post("/compras/emitir")
async def compras_emitir(request: Request):
    _requiere_accion_compras(request, "solicitud_compra", "crear_solicitud")

    perfil = _usuario_autenticado(request) or {}
    usuario_logueado = str(perfil.get("usuario") or perfil.get("nombre_apellido") or "").strip()

    try:
        payload = await request.json()
    except Exception:
        payload = {}

    numero_solicitud = str(payload.get("numero_solicitud", "")).strip()
    fecha_solicitud = str(payload.get("fecha_solicitud", "")).strip() or datetime.now().strftime("%Y-%m-%d")
    id_solicitante = payload.get("id_solicitante")
    destino_compra = str(payload.get("destino_compra", "")).strip()
    prioridad_id = payload.get("prioridad_id")
    observaciones = str(payload.get("observaciones", "")).strip()
    items = payload.get("items", [])

    if not isinstance(items, list) or len(items) == 0:
        raise HTTPException(status_code=400, detail="La solicitud debe contener al menos un artículo.")
    if not destino_compra:
        raise HTTPException(status_code=400, detail="Debe indicar el destino de compra.")
    if not id_solicitante:
        raise HTTPException(status_code=400, detail="Debe indicar quien solicita.")
    if not prioridad_id:
        raise HTTPException(status_code=400, detail="Debe seleccionar la prioridad de compra.")

    with get_sqlite_connection() as conn:
        _ensure_prioridades_y_estados_compras(conn)
        _ensure_detalle_compra_cc_nullable(conn)
        _ensure_estado_detalle_compra(conn)
        destino_compra = compras_departamentos.destino_canonico(conn, destino_compra)
        if not destino_compra:
            raise HTTPException(status_code=400, detail="El destino de compra debe ser un centro de costos de la lista.")
        numero_solicitud = generar_numero_solicitud(conn)
        id_proyecto = _obtener_proyecto_id_por_nombre(conn, destino_compra)

        cur = conn.execute(
            "INSERT INTO solicitud_compra (numero_solicitud, fecha_solicitud, id_solicitante, id_proyecto, id_prioridad, observaciones, id_estado, fecha_creacion) VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))",
            (
                numero_solicitud,
                fecha_solicitud,
                id_solicitante,
                id_proyecto,
                prioridad_id,
                observaciones,
                2,
            ),
        )
        solicitud_id = cur.lastrowid

        for item in items:
            descripcion_articulo = str(item.get("detalle", "")).strip()
            motivo_compra = str(item.get("motivo", "")).strip()
            unidad_medida = str(item.get("unidad", "")).strip()
            cantidad = item.get("cantidad")
            try:
                cantidad_value = float(cantidad)
            except (TypeError, ValueError):
                cantidad_value = 0.0
            id_centro_costo = item.get("centroCosto") or None
            id_vehiculo = item.get("ci") or None

            conn.execute(
                "INSERT INTO solicitud_compra_detalle (id_solicitud, id_centro_costo, id_vehiculo, descripcion_articulo, motivo_compra, cantidad, unidad_medida, observacion) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    solicitud_id,
                    id_centro_costo,
                    id_vehiculo,
                    descripcion_articulo,
                    motivo_compra,
                    cantidad_value,
                    unidad_medida,
                    "",
                ),
            )

        conn.commit()

    with get_sqlite_connection() as conn:
        datos_pdf = conn.execute(
            """
            SELECT COALESCE(p.nombre, '') AS solicitante,
                   COALESCE(pc.nombre, '') AS prioridad,
                   COALESCE(pr.nombre, '') AS destino_compra
            FROM solicitud_compra sc
            LEFT JOIN personal p ON p.legajo = sc.id_solicitante
            LEFT JOIN prioridades_compra pc ON pc.id = sc.id_prioridad
            LEFT JOIN proyectos pr ON pr.id = sc.id_proyecto
            WHERE sc.id = ?
            """,
            (solicitud_id,),
        ).fetchone()

    solicitante_nombre = str(datos_pdf["solicitante"] or "").strip() if datos_pdf else ""
    prioridad_nombre = str(datos_pdf["prioridad"] or "").strip() if datos_pdf else ""
    destino_nombre = str(datos_pdf["destino_compra"] or "").strip() if datos_pdf else ""

    pdf_path = os.path.join(DOC_ALMACEN_DIR, f"{numero_solicitud}.pdf")
    cabecera = [
        ("Solicitud Nº", numero_solicitud),
        ("Fecha", fecha_solicitud),
        ("Solicitante", solicitante_nombre),
        ("Prioridad", prioridad_nombre),
    ]
    bloque_envio = [
        ("Destino de compra", destino_nombre),
        ("Observaciones", observaciones),
    ]
    detalle_pdf = []
    for item in items:
        detalle_pdf.append(
            (
                str(item.get("detalle", "")),
                str(item.get("cantidad", "")),
                str(item.get("unidad", "")),
                str(item.get("centroCosto", "")),
                str(item.get("ci", "")),
                str(item.get("motivo", "")),
            )
        )
    columnas = [
        ("Artículo", 40),
        ("Cantidad", 270),
        ("Unidad", 320),
        ("C.C.", 370),
        ("C.I.", 415),
        ("Motivo", 460),
    ]
    generar_pdf_remito(
        pdf_path,
        "SOLICITUD DE COMPRAS",
        cabecera,
        detalle_pdf,
        columnas=columnas,
        bloque_envio=bloque_envio,
        bloque_envio_titulo="Resumen de Compra",
        bloque_pie_izq=[("Estado", "En revisión")],
        bloque_pie_der=[("Total de ítems", str(len(items)))],
        departamento="Departamento de Compras",
        usuario_pie=f"Usuario {usuario_logueado}" if usuario_logueado else "Usuario",
        columnas_multilinea={0, 5},
        layout_compacto=True,
    )

    with get_sqlite_connection() as conn:
        responsables = _obtener_destinatarios_responsables(conn, "compras")
    _enviar_notificacion_solicitud_compra(
        responsables, str(perfil.get("usuario") or ""), numero_solicitud,
        solicitante_nombre, prioridad_nombre, destino_nombre, observaciones, pdf_path,
    )

    return FileResponse(pdf_path, media_type="application/pdf", filename=os.path.basename(pdf_path))


@app.get("/dashboard.html", response_class=HTMLResponse)
def dashboard_html(request: Request):
    try:
        _requiere_panel(request, "logistica", "dashboard")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(DASHBOARD_PATH)


@app.get("/gestion_operativa", response_class=HTMLResponse)
def gestion_operativa_view(request: Request):
    try:
        _requiere_panel(request, "logistica", "gestion_operativa")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(GESTION_OPERATIVA_PATH)
    
@app.put("/estado/{id_viaje}")
def cambiar_estado(id_viaje: int, estado: str, request: Request):
    perfil = _usuario_autenticado(request)
    if perfil is None:
        raise HTTPException(status_code=401, detail="Sesión no válida")

    estado_normalizado = str(estado).strip().upper()
    if estado_normalizado not in {"PENDIENTE", "APROBADO", "AUTORIZADO", "RECHAZADO", "ANULADO"}:
        raise HTTPException(status_code=400, detail=f"Estado '{estado}' no válido")

    if estado_normalizado == "AUTORIZADO":
        estado_normalizado = "APROBADO"

    with get_sqlite_connection() as conn:
        row = conn.execute("SELECT raw_json FROM viajes WHERE id = ?", (id_viaje,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Viaje no encontrado")

        viaje = parse_json_dict(row["raw_json"], default={})
        estado_actual = str(viaje.get("estado") or "PENDIENTE").strip().upper()
        if estado_actual == "AUTORIZADO":
            estado_actual = "APROBADO"

        es_admin = bool(perfil.get("es_desarrollador") or str(perfil.get("tipo_usuario", "")).upper() == "ADMINISTRADOR")
        if not es_admin:
            acciones_dash = (perfil.get("acciones", {}) or {}).get("logistica", {}).get("dashboard", []) or []
            acciones_sol = (perfil.get("acciones", {}) or {}).get("logistica", {}).get("solicitud_viaje", []) or []
            paneles_log = (perfil.get("paneles", {}) or {}).get("logistica", []) or []
            if "dashboard" not in paneles_log and "solicitud_viaje" not in paneles_log:
                raise HTTPException(status_code=403, detail="No tiene acceso al panel de viajes")

            tiene_configuracion_acciones = bool(acciones_dash or acciones_sol)
            if tiene_configuracion_acciones:
                acciones_total = set(acciones_dash + acciones_sol)
                tiene_gestionar = "gestionar_estado" in acciones_total
                tiene_cambiar_veredicto = "cambiar_veredicto" in acciones_total or tiene_gestionar

                if estado_actual in {"APROBADO", "RECHAZADO", "ANULADO"}:
                    if not tiene_cambiar_veredicto:
                        raise HTTPException(status_code=403, detail="No tiene permisos para cambiar el veredicto de una solicitud ya resuelta")
                else:
                    if estado_normalizado == "APROBADO" and not ("aprobar_solicitud" in acciones_total or tiene_cambiar_veredicto):
                        raise HTTPException(status_code=403, detail="No tiene permisos para aprobar solicitudes de viaje")
                    elif estado_normalizado == "RECHAZADO" and not ("rechazar_solicitud" in acciones_total or tiene_cambiar_veredicto):
                        raise HTTPException(status_code=403, detail="No tiene permisos para rechazar solicitudes de viaje")
                    elif estado_normalizado == "ANULADO" and not ("anular_solicitud" in acciones_total or tiene_cambiar_veredicto):
                        raise HTTPException(status_code=403, detail="No tiene permisos para anular solicitudes de viaje")

        viaje["estado"] = estado_normalizado
        guardar_viaje_sql(conn, viaje)
        conn.commit()

    return {"ok": True, "mensaje": f"Estado actualizado a {estado_normalizado}"}


@app.get("/form", response_class=HTMLResponse)
def form_viaje(request: Request):
    try:
        _requiere_panel(request, "logistica", "solicitud_viaje")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(FORM_VIAJE_PATH)


@app.get("/recursos_form", response_class=HTMLResponse)
def form_recursos(request: Request):
    try:
        _requiere_panel(request, "logistica", "asignar_recursos")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(FORM_RECURSOS_PATH)


def _orden_salida_esta_cerrada(orden: dict) -> bool:
    """Replica en el backend la logica de bloqueo usada en ordenes_view.html (estaOrdenCerrada)."""
    if not isinstance(orden, dict):
        return False
    estado_orden = str(orden.get("estado") or "").upper()
    viaje = orden.get("viaje") if isinstance(orden.get("viaje"), dict) else {}
    estado_viaje = str(viaje.get("estado") or "").upper()
    cierre = orden.get("cierre_logistica") if isinstance(orden.get("cierre_logistica"), dict) else {}
    cerrado_por_cierre = bool(cierre.get("cerrado")) or bool(cierre.get("fecha_guardado"))
    return cerrado_por_cierre or estado_orden.startswith("CERRAD") or estado_viaje.startswith("CERRAD")


@app.get("/ordenes")
def obtener_ordenes():
    return obtener_ordenes_data()


# -------- GESTIÓN OPERATIVA › Resoluciones de horas compensables (ver hs_compensables.py) --------
@app.get("/gestion_operativa/resoluciones", response_class=HTMLResponse)
def hs_resoluciones_view(request: Request):
    try:
        _requiere_panel(request, "logistica", "gestion_operativa")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(HS_RESOLUCIONES_PATH)


def _hs_comp_ejecutar(operacion, escritura=True, sincronizar=False):
    try:
        with get_sqlite_connection() as conn:
            if sincronizar:   # cierres nuevos o corregidos entran al borrador
                reconciliar_gestion_operativa_cerradas(conn)
                hs_compensables.sincronizar_lineas(conn)
            resultado = operacion(conn)
            conn.commit()
            return resultado
    except hs_compensables.HsCompError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.mensaje)


# Acción del panel Gestión operativa que se habilita por usuario desde Administración: crear, confirmar y descartar
# resoluciones. Sin ella, las resoluciones se ven en modo lectura.
HS_COMP_ACCION = "resolver_hs_compensables"


def _requiere_resolver_hs_comp(request: Request):
    return _requiere_accion(request, "logistica", "gestion_operativa", HS_COMP_ACCION)


@app.get("/gestion_operativa/hs-comp/resoluciones")
def hs_comp_listar(request: Request):
    _requiere_panel(request, "logistica", "gestion_operativa")
    return _hs_comp_ejecutar(hs_compensables.listar, sincronizar=True)


@app.post("/gestion_operativa/hs-comp/resoluciones")
async def hs_comp_crear(request: Request):
    perfil = _requiere_resolver_hs_comp(request)
    datos = await request.json()
    return _hs_comp_ejecutar(lambda conn: hs_compensables.crear_borrador(conn, datos or {}, perfil.get("usuario")), sincronizar=True)


@app.get("/gestion_operativa/hs-comp/resoluciones/{rid}")
def hs_comp_obtener(request: Request, rid: int):
    _requiere_panel(request, "logistica", "gestion_operativa")
    return _hs_comp_ejecutar(lambda conn: hs_compensables.obtener(conn, rid), sincronizar=True)


@app.put("/gestion_operativa/hs-comp/resoluciones/{rid}")
async def hs_comp_actualizar(request: Request, rid: int):
    perfil = _requiere_resolver_hs_comp(request)
    datos = await request.json()
    return _hs_comp_ejecutar(lambda conn: hs_compensables.actualizar_borrador(conn, rid, datos or {}, perfil.get("usuario")))


@app.post("/gestion_operativa/hs-comp/resoluciones/{rid}/confirmar")
def hs_comp_confirmar(request: Request, rid: int):
    perfil = _requiere_resolver_hs_comp(request)
    return _hs_comp_ejecutar(lambda conn: hs_compensables.confirmar(conn, rid, perfil.get("usuario")), sincronizar=True)


@app.delete("/gestion_operativa/hs-comp/resoluciones/{rid}")
def hs_comp_eliminar(request: Request, rid: int):
    perfil = _requiere_resolver_hs_comp(request)
    return _hs_comp_ejecutar(lambda conn: hs_compensables.eliminar_borrador(conn, rid, perfil.get("usuario")))


@app.post("/gestion_operativa/hs-comp/resoluciones/{rid}/reabrir")
async def hs_comp_reabrir(request: Request, rid: int):
    perfil = _requiere_resolver_hs_comp(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    return _hs_comp_ejecutar(lambda conn: hs_compensables.reabrir(conn, rid, perfil.get("usuario"), (datos or {}).get("motivo")),
                             sincronizar=True)


@app.post("/gestion_operativa/hs-comp/resoluciones/{rid}/anular")
async def hs_comp_anular(request: Request, rid: int):
    perfil = _requiere_resolver_hs_comp(request)
    datos = await request.json()
    return _hs_comp_ejecutar(lambda conn: hs_compensables.anular(conn, rid, perfil.get("usuario"), (datos or {}).get("motivo")))


# Export al vuelo (sin archivo en disco): lo puede bajar quien ve el panel, como el informe de una OT.
# ?filtro=todos (por defecto) | aplican | no_aplican: qué empleados entran en el detalle.
@app.get("/gestion_operativa/hs-comp/resoluciones/{rid}/export.{formato}")
def hs_comp_exportar(request: Request, rid: int, formato: str, filtro: str = "todos"):
    import hs_comp_export
    if formato not in ("pdf", "xlsx"):
        raise HTTPException(status_code=404, detail="Formato no disponible: use pdf o xlsx.")
    if filtro not in hs_comp_export.FILTROS:
        raise HTTPException(status_code=422, detail="Filtro no válido: use todos, aplican o no_aplican.")
    _requiere_panel(request, "logistica", "gestion_operativa")
    detalle = _hs_comp_ejecutar(lambda conn: hs_compensables.obtener(conn, rid), sincronizar=True)
    if formato == "pdf":
        contenido, tipo = hs_comp_export.pdf(detalle, MEMBRETE_LOGO_PATH, filtro), "application/pdf"
    else:
        contenido, tipo = hs_comp_export.xlsx(detalle, filtro), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    nombre = hs_comp_export.nombre_archivo(detalle["resolucion"], formato, filtro)
    return Response(content=contenido, media_type=tipo,
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"', "Cache-Control": "no-store"})


@app.get("/gestion_operativa/hs-comp/config")
def hs_comp_config(request: Request):
    _requiere_panel(request, "logistica", "gestion_operativa")
    return _hs_comp_ejecutar(hs_compensables.config_con_historial, escritura=False)


@app.put("/gestion_operativa/hs-comp/config")
async def hs_comp_config_guardar(request: Request):
    perfil = _requiere_panel_por_tipo(request, "logistica", "gestion_operativa", ("ADMINISTRADOR",))
    datos = await request.json()
    return _hs_comp_ejecutar(lambda conn: hs_compensables.guardar_config(conn, datos or {}, perfil.get("usuario")))


@app.get("/gestion_operativa/filtros")
def gestion_operativa_filtros():
    with get_sqlite_connection() as conn:
        reconciliar_gestion_operativa_cerradas(conn)

        ordenes = [
            str(r["valor"])
            for r in conn.execute(
                """
                SELECT DISTINCT TRIM(COALESCE(nro_orden, '')) AS valor
                FROM gestion_operativa
                WHERE TRIM(COALESCE(nro_orden, '')) <> ''
                ORDER BY LOWER(TRIM(COALESCE(nro_orden, '')))
                """
            ).fetchall()
        ]

        proyectos = [
            str(r["valor"])
            for r in conn.execute(
                """
                SELECT DISTINCT TRIM(COALESCE(proyecto, '')) AS valor
                FROM gestion_operativa
                WHERE TRIM(COALESCE(proyecto, '')) <> ''
                ORDER BY LOWER(TRIM(COALESCE(proyecto, '')))
                """
            ).fetchall()
        ]

        centros = [
            str(r["valor"])
            for r in conn.execute(
                """
                SELECT DISTINCT TRIM(COALESCE(centro_costo, '')) AS valor
                FROM gestion_operativa
                WHERE TRIM(COALESCE(centro_costo, '')) <> ''
                ORDER BY LOWER(TRIM(COALESCE(centro_costo, '')))
                """
            ).fetchall()
        ]

        empleados = [
            str(r["valor"])
            for r in conn.execute(
                """
                SELECT DISTINCT TRIM(COALESCE(nombre, '')) AS valor
                FROM gestion_operativa
                WHERE TRIM(COALESCE(nombre, '')) <> ''
                ORDER BY LOWER(TRIM(COALESCE(nombre, '')))
                """
            ).fetchall()
        ]

    return {
        "ordenes": ordenes,
        "proyectos": proyectos,
        "centros_costo": centros,
        "empleados": empleados,
    }


@app.get("/gestion_operativa/resumen")
def gestion_operativa_resumen(
    desde: str = "",
    hasta: str = "",
    nro_orden: str = "",
    proyecto: str = "",
    centro_costo: str = "",
    empleado: str = "",
):
    with get_sqlite_connection() as conn:
        payload = _gestion_operativa_resumen_payload(
            conn,
            desde=desde,
            hasta=hasta,
            nro_orden=nro_orden,
            proyecto=proyecto,
            centro_costo=centro_costo,
            empleado=empleado,
        )
    return payload


def _formatear_fecha_corta(valor):
    texto = str(valor or "").strip()
    if len(texto) >= 10 and texto[4] == "-" and texto[7] == "-":
        return f"{texto[8:10]}/{texto[5:7]}/{texto[0:4]}"
    return texto


def _go_fecha_iso(valor) -> str:
    """Fecha de gestion_operativa a 'yyyy-mm-dd' ('' si no se reconoce).

    Las fechas del viaje vienen de formularios distintos: yyyy-mm-dd, yyyy-mm-ddTHH:MM, yyyy-mm-dd HH:MM:SS
    y, en cargas viejas, dd/mm/yyyy o dd-mm-yyyy. Compararlas como texto da resultados erráticos.
    """
    texto = str(valor or "").strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", texto)
    if m:
        a, me, d = m.groups()
    else:
        m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})", texto)
        if not m:
            return ""
        d, me, a = m.groups()
    try:
        return datetime(int(a), int(me), int(d)).date().isoformat()
    except ValueError:
        return ""


def _go_periodo_viaje(r) -> tuple:
    """(inicio, fin) del viaje de una fila, en yyyy-mm-dd. Sin fecha de salida se usa la de la orden;
    sin fecha de regreso, el viaje termina el día que sale."""
    inicio = _go_fecha_iso(r.get("fecha_salida")) or _go_fecha_iso(r.get("fecha_orden"))
    fin = _go_fecha_iso(r.get("fecha_regreso")) or inicio
    if inicio and fin and fin < inicio:
        inicio, fin = fin, inicio
    return inicio, fin


def _go_costo_operativo(r) -> float:
    """Costo operativo de una fila = viático + su parte de "otros gastos" de la OS.

    costo_total ya guarda esa suma (al asignar y al cerrar la OS). Filas ASIGNADO cargadas antes de que se
    calculara al asignar tienen costo_total = 0: para ellas el costo es el viático.
    """
    return float(r.get("costo_total") or 0) or float(r.get("viatico") or 0)


def _gestion_operativa_resumen_payload(
    conn,
    desde: str = "",
    hasta: str = "",
    nro_orden: str = "",
    proyecto: str = "",
    centro_costo: str = "",
    empleado: str = "",
):
    where = []
    params = []
    if nro_orden:
        where.append("LOWER(TRIM(COALESCE(nro_orden, ''))) = ?")
        params.append(nro_orden.strip().lower())
    if proyecto:
        where.append("LOWER(COALESCE(proyecto, '')) LIKE ?")
        params.append(f"%{proyecto.strip().lower()}%")
    if centro_costo:
        where.append("LOWER(COALESCE(centro_costo, '')) LIKE ?")
        params.append(f"%{centro_costo.strip().lower()}%")
    if empleado:
        where.append("LOWER(COALESCE(nombre, '')) LIKE ?")
        params.append(f"%{empleado.strip().lower()}%")

    sql = "SELECT * FROM gestion_operativa"
    if where:
        sql += " WHERE " + " AND ".join(where)

    reconciliar_gestion_operativa_cerradas(conn)
    hs_compensables.sincronizar_lineas(conn)
    rows = [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]

    # Período: el del VIAJE (fecha_salida .. fecha_regreso, lo que la tabla muestra como inicio/fin de OS),
    # por solapamiento: entra toda OS que toque el rango, aunque empiece antes o termine después.
    # Se filtra acá, una sola vez, y tabla, KPIs y gráficos salen de este mismo `rows`.
    desde_iso = _go_fecha_iso(desde)
    hasta_iso = _go_fecha_iso(hasta)
    if desde and not desde_iso or hasta and not hasta_iso:
        raise HTTPException(status_code=422, detail="Fecha no válida: use el formato aaaa-mm-dd.")
    if desde_iso or hasta_iso:
        filtradas = []
        for r in rows:
            inicio, fin = _go_periodo_viaje(r)
            if not inicio:
                continue
            if hasta_iso and inicio > hasta_iso:
                continue
            if desde_iso and fin < desde_iso:
                continue
            filtradas.append(r)
        rows = filtradas

    for r in rows:
        r["_costo_operativo"] = _go_costo_operativo(r)

    # "Viaje ejecutado" = OS distinta (nro_orden) en estado CERRADO dentro de las filas filtradas.
    # El KPI y el gráfico por proyecto salen de este mismo conjunto: el KPI es siempre la suma de las barras.
    viajes_cerrados = {}
    for r in rows:
        nro = str(r.get("nro_orden") or "").strip()
        if nro and str(r.get("estado_orden") or "").upper() == "CERRADO":
            viajes_cerrados.setdefault(nro, str(r.get("proyecto") or "").strip() or "Sin proyecto")

    horas_hombre = round(sum(float(r.get("horas_totales") or 0) for r in rows), 2)
    horas_comp = round(sum(float(r.get("horas_compensables") or 0) for r in rows), 2)
    costo_operativo = round(sum(r["_costo_operativo"] for r in rows), 2)
    jornadas_filtradas = round(sum(float(r.get("jornadas") or 0) for r in rows), 2)
    viajes_ejecutados = len(viajes_cerrados)

    tabla_map = {}
    for r in rows:
        key = (
            str(r.get("nro_orden") or "").strip(),
            str(r.get("nombre") or "").strip(),
            str(r.get("rol") or "").strip(),
            str(r.get("proyecto") or "").strip() or "Sin proyecto",
            str(r.get("centro_costo") or "").strip() or "Sin centro",
            str(r.get("origen") or "").strip() or "Sin origen",
            str(r.get("destino") or "").strip() or "Sin destino",
        )
        if key not in tabla_map:
            tabla_map[key] = {
                "nro_orden": key[0],
                "empleado": key[1],
                "legajo": str(r.get("legajo") or "").strip(),
                "rol": key[2],
                "proyecto": key[3],
                "centro_costo": key[4],
                "origen": key[5],
                "destino": key[6],
                "fecha_inicio_os": str(r.get("fecha_salida") or "").strip(),
                "fecha_fin_os": str(r.get("fecha_regreso") or "").strip(),
                "jornadas": 0.0,
                "hh": 0.0,
                "compensables": 0.0,
                "viaticos": 0.0,
            }
        item = tabla_map[key]
        item["jornadas"] += float(r.get("jornadas") or 0)
        item["hh"] += float(r.get("horas_totales") or 0)
        item["compensables"] += float(r.get("horas_compensables") or 0)
        item["viaticos"] += float(r.get("viatico") or 0)

    tabla = []
    for item in tabla_map.values():
        tabla.append(
            {
                "nro_orden": item["nro_orden"],
                "empleado": item["empleado"],
                "legajo": item["legajo"],
                "rol": item["rol"],
                "proyecto": item["proyecto"],
                "centro_costo": item["centro_costo"],
                "origen": item["origen"],
                "destino": item["destino"],
                "fecha_inicio_os": item["fecha_inicio_os"],
                "fecha_fin_os": item["fecha_fin_os"],
                "jornadas": round(item["jornadas"], 2),
                "hh": round(item["hh"], 2),
                "compensables": round(item["compensables"], 2),
                "viaticos": round(item["viaticos"], 2),
            }
        )
    tabla.sort(key=lambda x: (x["nro_orden"], x["hh"], x["compensables"]), reverse=True)
    hs_compensables.anotar_filas(conn, tabla)
    pendientes = [f for f in tabla if f["res_estado"] in ("PENDIENTE", "EN_RESOLUCION")]

    def _ordenar(m):
        return [{"label": k, "value": round(v, 2)} for k, v in sorted(m.items(), key=lambda it: it[1], reverse=True)]

    def _acumular_por(campo, valor):
        m = {}
        for r in rows:
            k = str(r.get(campo) or "").strip() or f"Sin {campo}"
            m[k] = m.get(k, 0.0) + float(r.get(valor) or 0)
        return _ordenar(m)

    horas_proyecto = _acumular_por("proyecto", "horas_totales")
    horas_empleado = _acumular_por("nombre", "horas_totales")
    costos_proyecto = _acumular_por("proyecto", "_costo_operativo")

    viajes_proyecto_map = {}
    for proyecto_lbl in viajes_cerrados.values():
        viajes_proyecto_map[proyecto_lbl] = viajes_proyecto_map.get(proyecto_lbl, 0) + 1
    viajes_proyecto = [
        {"label": k, "value": v} for k, v in sorted(viajes_proyecto_map.items(), key=lambda it: it[1], reverse=True)
    ]

    # Mes del viaje (fecha de salida), el mismo eje que el filtro de período.
    comp_mes_map = {}
    for r in rows:
        inicio, _ = _go_periodo_viaje(r)
        mes = inicio[:7] if inicio else "Sin fecha"
        comp_mes_map[mes] = comp_mes_map.get(mes, 0.0) + float(r.get("horas_compensables") or 0)
    compensables_mes = [
        {"label": k, "value": round(v, 2)} for k, v in sorted(comp_mes_map.items(), key=lambda it: it[0])
    ]

    return {
        "kpis": {
            "horas_hombre_filtrado": horas_hombre,
            "horas_compensables_filtrado": horas_comp,
            "viajes_ejecutados": viajes_ejecutados,
            "costo_operativo_filtrado": costo_operativo,
            "jornadas_filtradas": jornadas_filtradas,
            "horas_compensables_pendientes": round(sum(f["compensables"] for f in pendientes), 2),
            "lineas_pendientes": len(pendientes),
        },
        "tabla": tabla,
        "graficos": {
            "horas_por_proyecto": horas_proyecto,
            "horas_por_empleado": horas_empleado,
            "horas_compensables_por_mes": compensables_mes,
            "viajes_por_proyecto": viajes_proyecto,
            "costos_por_proyecto": costos_proyecto,
        },
    }


@app.get("/gestion_operativa/pdf")
def gestion_operativa_pdf(
    desde: str = "",
    hasta: str = "",
    nro_orden: str = "",
    proyecto: str = "",
    centro_costo: str = "",
    empleado: str = "",
):
    with get_sqlite_connection() as conn:
        payload = _gestion_operativa_resumen_payload(
            conn,
            desde=desde,
            hasta=hasta,
            nro_orden=nro_orden,
            proyecto=proyecto,
            centro_costo=centro_costo,
            empleado=empleado,
        )

    filas = payload.get("tabla", []) if isinstance(payload, dict) else []

    try:
        from reportlab.lib.pagesizes import landscape, A4
        from reportlab.pdfgen import canvas
        from reportlab.lib.utils import ImageReader
        from reportlab.lib import colors
    except Exception as exc:
        return {"error": f"No se pudo generar el PDF: {exc}"}

    pdf_buffer = io.BytesIO()
    c = canvas.Canvas(pdf_buffer, pagesize=landscape(A4))
    ancho, alto = landscape(A4)

    if os.path.exists(MEMBRETE_LOGO_PATH):
        try:
            logo = ImageReader(MEMBRETE_LOGO_PATH)
            c.drawImage(logo, ancho - 185, alto - 92, width=140, height=45, preserveAspectRatio=True, mask="auto")
        except Exception:
            pass

    y = alto - 40
    c.setFont("Helvetica-Bold", 15)
    c.drawString(180, y, "Gestion Operativa")
    y -= 24
    c.setFont("Helvetica-Bold", 13)
    c.drawString(180, y, "Resumen Operativo")
    y -= 20

    c.setFont("Helvetica", 9)
    c.drawString(40, y, f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    y -= 14

    filtros = []
    if desde:
        filtros.append(f"Desde: {desde}")
    if hasta:
        filtros.append(f"Hasta: {hasta}")
    if nro_orden:
        filtros.append(f"Nro Orden: {nro_orden}")
    if proyecto:
        filtros.append(f"Proyecto: {proyecto}")
    if centro_costo:
        filtros.append(f"Centro: {centro_costo}")
    if empleado:
        filtros.append(f"Empleado: {empleado}")
    if filtros:
        c.drawString(40, y, " | ".join(filtros)[:165])
        y -= 16

    table_left = 30
    table_right = ancho - 30
    table_width = table_right - table_left
    col_specs = [
        ("Nro Orden", 62.0, "left"),
        ("Inicio OS", 58.0, "left"),
        ("Fin OS", 58.0, "left"),
        ("Empleado", 126.0, "left"),
        ("Rol", 75.0, "left"),
        ("Proyecto", 85.0, "left"),
        ("Centro Costos", 78.0, "left"),
        ("Origen", 126.0, "left"),
        ("Destino", 78.0, "left"),
        ("HH", 45.0, "right"),
        ("Comp.", 58.0, "right"),
        ("Viaticos", 62.0, "right"),
    ]
    total_base = sum(width for _, width, _ in col_specs)
    scale = min(1.0, table_width / total_base) if total_base > 0 else 1.0
    columnas = []
    x_cursor = table_left
    for titulo_col, width_base, align in col_specs:
        ancho_col = width_base * scale
        columnas.append({"titulo": titulo_col, "x": x_cursor, "w": ancho_col, "align": align})
        x_cursor += ancho_col
    if columnas:
        usado = columnas[-1]["x"] + columnas[-1]["w"]
        columnas[-1]["w"] += (table_right - usado)

    def texto_ajustado(valor: str, max_width: float, font_name: str, font_size: int) -> str:
        texto = str(valor or "")
        if c.stringWidth(texto, font_name, font_size) <= max_width:
            return texto
        sufijo = "..."
        if c.stringWidth(sufijo, font_name, font_size) > max_width:
            return ""
        low, high = 0, len(texto)
        while low < high:
            mid = (low + high + 1) // 2
            candidato = texto[:mid] + sufijo
            if c.stringWidth(candidato, font_name, font_size) <= max_width:
                low = mid
            else:
                high = mid - 1
        return texto[:low] + sufijo

    def dibujar_cabecera_tabla(y_pos: float):
        c.setFillColor(colors.HexColor("#1d4ed8"))
        c.rect(table_left, y_pos - 2, table_width, 16, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 8)
        pad = 4
        for col in columnas:
            max_txt = max(col["w"] - (pad * 2), 8)
            titulo = texto_ajustado(col["titulo"], max_txt, "Helvetica-Bold", 8)
            if col["align"] == "right":
                c.drawRightString(col["x"] + col["w"] - pad, y_pos + 2, titulo)
            else:
                c.drawString(col["x"] + pad, y_pos + 2, titulo)
        c.setFillColor(colors.black)
        c.setStrokeColor(colors.HexColor("#cbd5e1"))
        c.line(table_left, y_pos - 3, table_right, y_pos - 3)

    dibujar_cabecera_tabla(y)
    y -= 16
    c.setFont("Helvetica", 8)

    if not filas:
        c.drawString(40, y, "Sin registros para los filtros aplicados.")
    else:
        for fila in filas:
            if y < 42:
                c.showPage()
                y = alto - 42
                dibujar_cabecera_tabla(y)
                y -= 16
                c.setFont("Helvetica", 8)
            valores = [
                fila.get("nro_orden") or "",
                _formatear_fecha_corta(fila.get("fecha_inicio_os")),
                _formatear_fecha_corta(fila.get("fecha_fin_os")),
                fila.get("empleado") or "",
                fila.get("rol") or "",
                fila.get("proyecto") or "",
                fila.get("centro_costo") or "",
                fila.get("origen") or "",
                fila.get("destino") or "",
                format(float(fila.get("hh") or 0), ".2f"),
                format(float(fila.get("compensables") or 0), ".2f"),
                format(float(fila.get("viaticos") or 0), ".2f"),
            ]
            pad = 4
            for col, valor in zip(columnas, valores):
                max_txt = max(col["w"] - (pad * 2), 8)
                txt = texto_ajustado(valor, max_txt, "Helvetica", 8)
                if col["align"] == "right":
                    c.drawRightString(col["x"] + col["w"] - pad, y, txt)
                else:
                    c.drawString(col["x"] + pad, y, txt)
            y -= 12

    c.save()
    pdf_bytes = pdf_buffer.getvalue()
    pdf_buffer.close()
    nombre = f"Gestion_Operativa_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@app.get("/gestion_operativa/excel")
def gestion_operativa_excel(
    desde: str = "",
    hasta: str = "",
    nro_orden: str = "",
    proyecto: str = "",
    centro_costo: str = "",
    empleado: str = "",
):
    with get_sqlite_connection() as conn:
        payload = _gestion_operativa_resumen_payload(
            conn,
            desde=desde,
            hasta=hasta,
            nro_orden=nro_orden,
            proyecto=proyecto,
            centro_costo=centro_costo,
            empleado=empleado,
        )

    filas = payload.get("tabla", []) if isinstance(payload, dict) else []

    try:
        from openpyxl import Workbook
    except Exception as exc:
        return {"error": f"No se pudo generar el XLSX: {exc}"}

    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen Operativo"
    headers = ["Nro Orden", "Inicio OS", "Fin OS", "Empleado", "Rol", "Proyecto", "Centro de Costos", "Origen", "Destino", "HH", "Compensables", "Viaticos"]
    ws.append(headers)
    for fila in filas:
        ws.append([
            fila.get("nro_orden") or "",
            _formatear_fecha_corta(fila.get("fecha_inicio_os")),
            _formatear_fecha_corta(fila.get("fecha_fin_os")),
            fila.get("empleado") or "",
            fila.get("rol") or "",
            fila.get("proyecto") or "",
            fila.get("centro_costo") or "",
            fila.get("origen") or "",
            fila.get("destino") or "",
            float(fila.get("hh") or 0),
            float(fila.get("compensables") or 0),
            float(fila.get("viaticos") or 0),
        ])

    for column_cells in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in column_cells)
        ws.column_dimensions[column_cells[0].column_letter].width = min(max(12, max_len + 2), 40)

    out = io.BytesIO()
    wb.save(out)
    contenido = out.getvalue()
    out.close()

    nombre = f"Gestion_Operativa_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@app.post("/ordenes/{nro_orden}/cierre")
async def guardar_cierre_logistico(
    nro_orden: str,
    request: Request,
    payload: str = Form("{}"),
    checklist_mantenimiento: UploadFile | None = File(default=None),
    formulario_logistica_viaje: UploadFile | None = File(default=None),
):
    perfil = _requiere_panel(request, "logistica", "ordenes_salida")

    with get_sqlite_connection() as conn:
        orden_row = conn.execute(
            "SELECT raw_json FROM ordenes_salida WHERE nro_orden = ?",
            (nro_orden,),
        ).fetchone()
        if orden_row is None:
            return {"error": f"No se encontró la orden {nro_orden}"}

        orden = parse_json_dict(orden_row["raw_json"], default={})
        if not orden:
            return {"error": f"No se encontró la orden {nro_orden}"}

    if _orden_salida_esta_cerrada(orden) and str(perfil.get("tipo_usuario", "")).upper() not in {"JEFE DE AREA", "ADMINISTRADOR"}:
        raise HTTPException(status_code=403, detail="Solo un usuario con Rol Jefe de Area puede editar una Orden de Salida cerrada")

    try:
        payload_data = json.loads(payload or "{}")
    except json.JSONDecodeError:
        return {"error": "Payload de cierre inválido"}

    solicitud = payload_data.get("solicitud", {}) if isinstance(payload_data, dict) else {}
    asignacion = payload_data.get("asignacion", {}) if isinstance(payload_data, dict) else {}

    viaje_data = orden.get("viaje", {}) if isinstance(orden.get("viaje", {}), dict) else {}
    recursos_data = orden.get("recursos", {}) if isinstance(orden.get("recursos", {}), dict) else {}

    if solicitud:
        viaje_data["fecha_salida"] = solicitud.get("fecha_salida", viaje_data.get("fecha_salida", ""))
        viaje_data["fecha_regreso"] = solicitud.get("fecha_llegada", viaje_data.get("fecha_regreso", ""))
        viaje_data["solicitante"] = solicitud.get("quien_solicita", viaje_data.get("solicitante", ""))
        viaje_data["area"] = solicitud.get("area_solicita", viaje_data.get("area", ""))
        viaje_data["origen"] = solicitud.get("partida", viaje_data.get("origen", ""))
        viaje_data["destino"] = solicitud.get("destino", viaje_data.get("destino", ""))
        viaje_data["motivo"] = solicitud.get("motivo", viaje_data.get("motivo", ""))

        recursos_data["fecha"] = solicitud.get("fecha_emision", recursos_data.get("fecha", ""))
        recursos_data["centro_costo"] = solicitud.get("centro_costos", recursos_data.get("centro_costo", ""))
        recursos_data["datos_solicitante"] = solicitud.get("quien_solicita", recursos_data.get("datos_solicitante", ""))
        recursos_data["area_solicitante"] = solicitud.get("area_solicita", recursos_data.get("area_solicitante", ""))
        recursos_data["partida"] = solicitud.get("partida", recursos_data.get("partida", ""))
        recursos_data["destino"] = solicitud.get("destino", recursos_data.get("destino", ""))
        recursos_data["motivo_viaje"] = solicitud.get("motivo", recursos_data.get("motivo_viaje", ""))
        recursos_data["fecha_salida_viaje"] = solicitud.get("fecha_salida", recursos_data.get("fecha_salida_viaje", ""))
        recursos_data["fecha_regreso_viaje"] = solicitud.get("fecha_llegada", recursos_data.get("fecha_regreso_viaje", ""))
        recursos_data["hora_salida"] = solicitud.get("hora_salida", recursos_data.get("hora_salida", ""))
        recursos_data["hora_regreso"] = solicitud.get("hora_regreso", recursos_data.get("hora_regreso", ""))
        recursos_data["duracion_jornadas"] = solicitud.get("duracion_jornadas", recursos_data.get("duracion_jornadas", ""))

    if asignacion:
        recursos_data["chofer"] = asignacion.get("chofer", recursos_data.get("chofer", ""))
        recursos_data["vehiculo"] = asignacion.get("vehiculo", recursos_data.get("vehiculo", ""))
        recursos_data["chofer_viatico"] = asignacion.get("viatico_chofer", recursos_data.get("chofer_viatico", 0))
        recursos_data["otros_gastos"] = asignacion.get("otros_gastos", recursos_data.get("otros_gastos", 0))
        recursos_data["viaticos"] = asignacion.get("viaticos_sin_otros", recursos_data.get("viaticos", 0))
        recursos_data["medio_pago"] = asignacion.get("medio_pago", recursos_data.get("medio_pago", "Caja"))
        recursos_data["alojamiento"] = asignacion.get("alojamiento", recursos_data.get("alojamiento", "NO"))
        recursos_data["acompanantes"] = asignacion.get("acompanantes", recursos_data.get("acompanantes", []))
        recursos_data["acompanantes_con_viatico"] = asignacion.get(
            "acompanantes_con_viatico", recursos_data.get("acompanantes_con_viatico", [])
        )
        recursos_data["comprobacion_operaciones_logistica"] = asignacion.get(
            "comprobaciones", recursos_data.get("comprobacion_operaciones_logistica", {})
        )
        viaje_data["chofer"] = recursos_data.get("chofer", viaje_data.get("chofer", ""))
        viaje_data["vehiculo"] = recursos_data.get("vehiculo", viaje_data.get("vehiculo", ""))

    viaje_data["recursos"] = recursos_data
    viaje_data["estado"] = "CERRADO"
    orden["viaje"] = viaje_data
    orden["recursos"] = recursos_data
    orden["estado"] = "CERRADO"

    archivo_checklist = await guardar_adjunto_logistico(
        checklist_mantenimiento,
        nro_orden,
        "Check List emitido por Mantenimiento del Equipo",
    )
    archivo_formulario = await guardar_adjunto_logistico(
        formulario_logistica_viaje,
        nro_orden,
        "Formulario Logistica de Viaje",
    )

    cierre = {
        "fecha_guardado": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "datos": payload_data,
        "cerrado": True,
        "adjuntos": {
            "checklist_mantenimiento": archivo_checklist,
            "formulario_logistica_viaje": archivo_formulario,
        },
    }

    orden["cierre_logistica"] = cierre

    with get_sqlite_connection() as conn:
        conn.execute(
            """
            UPDATE ordenes_salida
               SET estado = ?,
                   cierre_logistica_json = ?,
                   raw_json = ?
             WHERE nro_orden = ?
            """,
            (
                "CERRADO",
                json.dumps(cierre, ensure_ascii=False),
                json.dumps(orden, ensure_ascii=False),
                nro_orden,
            ),
        )

        id_viaje = orden.get("id_viaje")
        viaje_row = conn.execute("SELECT raw_json FROM viajes WHERE id = ?", (id_viaje,)).fetchone()
        if viaje_row is not None:
            viaje_db = parse_json_dict(viaje_row["raw_json"], default={})
            viaje_db["estado"] = "CERRADO"
            viaje_db["recursos"] = recursos_data
            viaje_db["cierre_logistica"] = cierre
            guardar_viaje_sql(conn, viaje_db)
            guardar_recursos_sql(conn, id_viaje, recursos_data)

        sincronizar_gestion_operativa_cierre(conn, nro_orden, orden, payload_data, cierre["fecha_guardado"])

        conn.commit()

    return {
        "mensaje": "Cierre logístico guardado",
        "adjuntos": cierre["adjuntos"],
        "estado": "CERRADO",
    }


@app.get("/ordenes_view", response_class=HTMLResponse)
def ordenes_view(request: Request):
    try:
        _requiere_panel(request, "logistica", "ordenes_salida")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(ORDENES_VIEW_PATH)

@app.get("/print_viaje", response_class=HTMLResponse)
def print_viaje(request: Request):
    redirect = _requiere_login(request)
    if redirect is not None:
        return redirect
    return _leer_html(PRINT_VIAJE_PATH)

@app.get("/print_orden_salida", response_class=HTMLResponse)
def print_orden_salida(request: Request):
    redirect = _requiere_login(request)
    if redirect is not None:
        return redirect
    return _leer_html(PRINT_ORDEN_SALIDA_PATH)

@app.get("/personal_form", response_class=HTMLResponse)
def personal_form(request: Request):
    try:
        _requiere_panel(request, "logistica", "personal")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(PERSONAL_FORM_PATH)
    
    

    
@app.get("/recursos/centros-costos")
def centros_costos_para_recursos():
    with get_sqlite_connection() as conn:
        filas = conn.execute(
            "SELECT id, nombre FROM centros_costos WHERE COALESCE(activo, 1) = 1 ORDER BY id"
        ).fetchall()
    return [{"id": f["id"], "nombre": (f["nombre"] or "").strip()} for f in filas]


def agregar_estado_mantenimiento(vehiculos):
    """Agrega a cada vehículo su estado según Mantenimiento (Operativo / Funcional / Fuera de servicio).
    Única fuente: mt.listar_equipos, la misma lista de /mantenimiento#equipos (consultas agrupadas, no una por equipo).
    Los inactivos no figuran en Mantenimiento: quedan con estado_mt = None."""
    with get_sqlite_connection() as conn:
        estados = {e["ci"].upper(): e for e in mt.listar_equipos(conn)}
    for v in vehiculos:
        e = estados.get(str(v.get("codigo") or "").strip().upper())
        v["estado_mt"] = e["estado"] if e else None
        v["estado_mt_desde"] = e["estado_desde"] if e else None
        v["estado_mt_dias"] = e["dias_estado"] if e else None
        v["estado_mt_motivo"] = e["estado_motivo"] if e else None
        v["novedades_abiertas"] = e["novedades_abiertas"] if e else 0
        v["ot_activas"] = e["ot_activas"] if e else 0
        # Ubicación tal como la muestra Mantenimiento › Equipos: CC del último parte o el traslado manual (p. ej. a taller) si es posterior.
        v["ubicacion_mt"] = e["ubicacion"] if e else None
        v["ubicacion_mt_origen"] = e["ubicacion_origen"] if e else None
        v["ubicacion_mt_desde"] = e["ubicacion_desde"] if e else None
        v["ubicacion_mt_motivo"] = e["ubicacion_motivo"] if e else None
    return vehiculos


def _numero_parte(valor):
    try:
        n = float(str(valor).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def agregar_ultimo_parte(vehiculos):
    """Agrega a cada vehículo su último parte diario y las últimas lecturas de horómetro y km.
    Toma todos los partes de horas_maquinas, verificados o no (no mira la columna control).
    Acepta fechas aaaa-mm-dd y dd/mm/aaaa; descarta las fechas futuras (errores de carga).
    Las lecturas salen del último parte que tiene el valor (> 0), que puede ser anterior al último parte.
    Una sola lectura de la tabla, sin ordenar en SQL (ordenar 45 mil partes tarda más que recorrerlos)."""
    hoy = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%d")  # hora de Argentina
    ultimo, hs, km = {}, {}, {}
    with get_sqlite_connection() as conn:
        filas = conn.execute(
            "SELECT id, UPPER(TRIM(ci)) AS ci, fecha_parte, hs_final, km_final "
            "FROM horas_maquinas WHERE TRIM(COALESCE(ci, '')) <> ''"
        ).fetchall()
    for id_, ci, fecha, h, k in filas:
        fecha = str(fecha or "").strip()
        if re.match(r"\d{4}-[01]\d-[0-3]\d", fecha):
            fecha = fecha[:10]
        elif re.match(r"[0-3]\d/[01]\d/\d{4}", fecha):
            fecha = f"{fecha[6:10]}-{fecha[3:5]}-{fecha[0:2]}"
        else:
            continue
        if fecha > hoy:
            continue
        orden = (fecha, id_)
        if ci not in ultimo or orden > ultimo[ci]:
            ultimo[ci] = orden
        for valor, destino in ((_numero_parte(h), hs), (_numero_parte(k), km)):
            if valor is not None and (ci not in destino or orden > destino[ci][0]):
                destino[ci] = (orden, valor)
    for veh in vehiculos:
        ci = str(veh.get("codigo") or "").strip().upper()
        u, h, k = ultimo.get(ci), hs.get(ci), km.get(ci)
        veh["ultimo_parte"] = u[0] if u else None
        veh["hs_final"] = h[1] if h else None
        veh["hs_final_fecha"] = h[0][0] if h else None
        veh["km_final"] = k[1] if k else None
        veh["km_final_fecha"] = k[0][0] if k else None
    return vehiculos


@app.get("/vehiculos")
def obtener_vehiculos(incluir_inactivos: bool = False, con_estado: bool = False, con_partes: bool = False):
    vehiculos = obtener_vehiculos_data(incluir_inactivos)
    if con_estado:
        agregar_estado_mantenimiento(vehiculos)
    if con_partes:
        agregar_ultimo_parte(vehiculos)
    return vehiculos

@app.get("/choferes")
def obtener_choferes():
    return obtener_choferes_data()

@app.post("/vehiculos")
def crear_vehiculo(data: dict):
    codigo = str(data.get("codigo", "")).strip()
    if not codigo:
        return {"error": "Debe indicar un codigo de vehiculo"}

    with get_sqlite_connection() as conn:
        existe = conn.execute("SELECT 1 FROM vehiculos WHERE codigo = ?", (codigo,)).fetchone()
        if existe:
            return {"error": "El codigo de vehiculo ya existe"}
        try:  # el tipo sale del catálogo estándar (Vehículos › Tipos de equipo)
            data["tipo"] = mck.validar_tipo_vehiculo(conn, data.get("tipo"))
        except mt.MtError as exc:
            return {"error": exc.mensaje}
        data["activo"] = _vehiculo_activo_valor(data.get("activo"))

        conn.execute(
            """
            INSERT INTO vehiculos (
                codigo, propiedad, marca, tipo, modelo, dominio, anio, motor, chasis,
                sector, proyecto, operativo,
                habilitacion_pirquitas, habilitacion_exar, habilitacion_sdj,
                habilitacion_rincon, habilitacion_arli, activo, raw_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                codigo,
                data.get("propiedad"),
                data.get("marca"),
                data.get("tipo"),
                data.get("modelo"),
                data.get("dominio"),
                data.get("anio"),
                data.get("motor"),
                data.get("chasis"),
                data.get("sector"),
                data.get("proyecto"),
                data.get("operativo"),
                data.get("habilitacion_pirquitas"),
                data.get("habilitacion_exar"),
                data.get("habilitacion_sdj"),
                data.get("habilitacion_rincon"),
                data.get("habilitacion_arli"),
                data["activo"],
                json.dumps(data, ensure_ascii=False),
            ),
        )
        try:
            supervisor_obra.guardar_capacidades(conn, codigo, data)
        except am.AmError as exc:
            conn.rollback()
            return {"error": exc.mensaje}
        conn.commit()

    return {"mensaje": "Vehículo creado"}

@app.delete("/vehiculos/{codigo}")
def eliminar_vehiculo(codigo: str):
    with get_sqlite_connection() as conn:
        conn.execute("DELETE FROM vehiculos WHERE codigo = ?", (codigo,))
        conn.commit()

    return {"mensaje": "Vehículo eliminado"}

@app.get("/vehiculos_form", response_class=HTMLResponse)
def vehiculos_form(request: Request):
    try:
        _requiere_panel(request, "logistica", "vehiculos")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(os.path.join(BASE_DIR, "vehiculos.html"))

@app.put("/vehiculos/{codigo}")
def actualizar_vehiculo(codigo: str, data: dict):
    with get_sqlite_connection() as conn:
        row = conn.execute("SELECT tipo, activo, raw_json FROM vehiculos WHERE codigo = ?", (codigo,)).fetchone()
        if row is None:
            return {"error": "Vehículo no encontrado"}
        if "tipo" in data:
            try:  # un tipo nuevo tiene que ser del catálogo; si no cambia se acepta aunque falte estandarizarlo
                data["tipo"] = mck.validar_tipo_vehiculo(conn, data.get("tipo"), row["tipo"])
            except mt.MtError as exc:
                return {"error": exc.mensaje}

        base_data = {}
        try:
            base_data = json.loads(row["raw_json"] or "{}")
        except Exception:
            base_data = {}

        base_data.update(data)
        base_data["activo"] = _vehiculo_activo_valor(data.get("activo"), row["activo"] or "SI")

        conn.execute(
            """
            UPDATE vehiculos
               SET propiedad = ?,
                   marca = ?,
                   tipo = ?,
                   modelo = ?,
                   dominio = ?,
                   anio = ?,
                   motor = ?,
                   chasis = ?,
                   sector = ?,
                   proyecto = ?,
                   operativo = ?,
                   habilitacion_pirquitas = ?,
                   habilitacion_exar = ?,
                   habilitacion_sdj = ?,
                   habilitacion_rincon = ?,
                   habilitacion_arli = ?,
                   activo = ?,
                   raw_json = ?
             WHERE codigo = ?
            """,
            (
                base_data.get("propiedad"),
                base_data.get("marca"),
                base_data.get("tipo"),
                base_data.get("modelo"),
                base_data.get("dominio"),
                base_data.get("anio"),
                base_data.get("motor"),
                base_data.get("chasis"),
                base_data.get("sector"),
                base_data.get("proyecto"),
                base_data.get("operativo"),
                base_data.get("habilitacion_pirquitas"),
                base_data.get("habilitacion_exar"),
                base_data.get("habilitacion_sdj"),
                base_data.get("habilitacion_rincon"),
                base_data.get("habilitacion_arli"),
                base_data["activo"],
                json.dumps(base_data, ensure_ascii=False),
                codigo,
            ),
        )
        try:
            supervisor_obra.guardar_capacidades(conn, codigo, data)
        except am.AmError as exc:
            conn.rollback()
            return {"error": exc.mensaje}
        conn.commit()

    return {"mensaje": "Vehículo actualizado"}


# -------- PERSONAL --------


@app.get("/personal")
def obtener_personal():
    return obtener_personal_data()


def _normalizar_legajo(valor):
    """Normaliza un legajo para comparar duplicados sin importar ceros a la izquierda (ej: '0001' == '1')."""
    texto = str(valor or "").strip()
    if texto.isdigit():
        return str(int(texto))
    return texto.upper()


def _buscar_legajo_duplicado(conn, legajo, excluir_legajo=None):
    normalizado = _normalizar_legajo(legajo)
    filas = conn.execute("SELECT legajo FROM personal").fetchall()
    for fila in filas:
        existente = str(fila["legajo"])
        if excluir_legajo is not None and existente == str(excluir_legajo):
            continue
        if _normalizar_legajo(existente) == normalizado:
            return existente
    return None


# Tablas/columnas que referencian personal.legajo y deben actualizarse al corregir un legajo.
_TABLAS_REFERENCIAN_LEGAJO = [
    ("hs_comp_linea", "legajo"),
    ("hs_comp_linea", "empleado_clave"),
    ("hs_comp_resolucion_empleado", "legajo"),
    ("hs_comp_resolucion_empleado", "empleado_clave"),
    ("hs_comp_ajuste", "legajo"),
    ("hs_comp_ajuste", "empleado_clave"),
    ("remitos_ingreso", "responsable_legajo"),
    ("remitos_entrega", "entrega_legajo"),
    ("remitos_entrega", "recibe_legajo"),
    ("movimientos_stock", "responsable_legajo"),
    ("inventarios", "responsable_legajo"),
    ("ajustes_stock", "solicitado_por_legajo"),
    ("ajustes_stock", "aprobado_por_legajo"),
    ("personal_roles_almacen", "legajo"),
    ("personal_habilitaciones", "legajo"),
    ("solicitud_compra", "id_solicitante"),
    ("documentos", "responsable"),
    ("movimientos", "id_personal"),
    ("auditoria", "usuario"),
    ("tarja_registros", "legajo"),
    ("tarja_historial", "legajo"),
    ("personal_funcion_asignaciones", "legajo"),
    ("tarja_roles", "legajo"),
    ("mt_novedades", "legajo_reporta"),
    ("mt_novedad_confirmaciones", "legajo"),
    ("mt_ot_mecanicos", "legajo"),
    ("mt_ot_eventos", "legajo"),
    ("mt_ot_tiempos", "legajo"),
]


def _tabla_existe(conn, nombre_tabla):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?", (nombre_tabla,)
    ).fetchone() is not None


def _usuario_o_none(request: Request):
    perfil = _usuario_autenticado(request)
    return (perfil or {}).get("usuario")


@app.post("/personal")
def crear_personal(data: dict, request: Request):
    legajo = str(data.get("legajo", "")).strip()
    if not legajo:
        return {"error": "El legajo es obligatorio"}

    with get_sqlite_connection() as conn:
        if _buscar_legajo_duplicado(conn, legajo) is not None:
            return {"error": "El legajo ya existe"}
        data.pop("funcion_id", None)
        try:
            funciones_ids = personal_funciones.validar_ids(conn, data.pop("funciones", None))
        except personal_funciones.FuncionError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.mensaje)
        hs_comp = {k: data.pop(k) for k in ("aplica_hs_comp_override", "saldo_comp_inicial_hs") if k in data}

        conn.execute(
            """
            INSERT INTO personal (
                legajo, nombre, cuil, fecha_nacimiento, activo,
                habilitacion_pirquitas, habilitacion_exar, habilitacion_sdj,
                habilitacion_rincon, habilitacion_arli, raw_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                legajo,
                data.get("nombre"),
                data.get("cuil"),
                data.get("fecha_nacimiento"),
                data.get("activo", "ACTIVO"),
                data.get("habilitacion_pirquitas"),
                data.get("habilitacion_exar"),
                data.get("habilitacion_sdj"),
                data.get("habilitacion_rincon"),
                data.get("habilitacion_arli"),
                json.dumps(data, ensure_ascii=False),
            ),
        )
        personal_funciones.asignar(conn, legajo, funciones_ids, _usuario_o_none(request))
        _guardar_hs_comp_personal(conn, legajo, hs_comp)
        conn.commit()

    return {"mensaje": "Empleado agregado"}


def _guardar_hs_comp_personal(conn, legajo, data):
    """Horas compensables del legajo: marca manual (None = regla Mecánico, True / False) y saldo inicial en horas.
    Solo se tocan si vienen en data; no se guardan en raw_json."""
    if "aplica_hs_comp_override" in data:
        valor = data.pop("aplica_hs_comp_override")
        valor = None if valor in (None, "", "regla") else int(valor in (True, 1, "1", "si", "SI", "true"))
        conn.execute("UPDATE personal SET aplica_hs_comp_override = ? WHERE legajo = ?", (valor, str(legajo)))
    if "saldo_comp_inicial_hs" in data:
        valor = data.pop("saldo_comp_inicial_hs")
        try:
            valor = None if valor in (None, "") else round(float(str(valor).replace(",", ".")), 2)
        except ValueError:
            raise HTTPException(status_code=422, detail="Saldo inicial de horas compensables: ingresá un número.")
        conn.execute("UPDATE personal SET saldo_comp_inicial_hs = ? WHERE legajo = ?", (valor, str(legajo)))


@app.put("/personal/{legajo}")
def actualizar_personal(legajo: str, data: dict, request: Request):
    with get_sqlite_connection() as conn:
        row = conn.execute("SELECT raw_json FROM personal WHERE legajo = ?", (str(legajo),)).fetchone()
        if row is None:
            return {"error": "Empleado no encontrado"}

        base_data = {}
        try:
            base_data = json.loads(row["raw_json"] or "{}")
        except Exception:
            base_data = {}

        # Las funciones / roles van en personal_funcion_asignaciones, no en raw_json. Sin la clave "funciones" no se tocan.
        data.pop("funcion_id", None)
        if "funciones" in data:
            try:
                funciones_ids = personal_funciones.validar_ids(conn, data.pop("funciones"))
            except personal_funciones.FuncionError as exc:
                raise HTTPException(status_code=exc.status, detail=exc.mensaje)
            personal_funciones.asignar(conn, legajo, funciones_ids, _usuario_o_none(request))
        base_data.pop("funcion_id", None)
        base_data.pop("funciones", None)
        _guardar_hs_comp_personal(conn, legajo, data)
        base_data.update(data)

        conn.execute(
            """
            UPDATE personal
               SET nombre = ?,
                   cuil = ?,
                   fecha_nacimiento = ?,
                   activo = ?,
                   habilitacion_pirquitas = ?,
                   habilitacion_exar = ?,
                   habilitacion_sdj = ?,
                   habilitacion_rincon = ?,
                   habilitacion_arli = ?,
                   raw_json = ?
             WHERE legajo = ?
            """,
            (
                base_data.get("nombre"),
                base_data.get("cuil"),
                base_data.get("fecha_nacimiento"),
                base_data.get("activo", "ACTIVO"),
                base_data.get("habilitacion_pirquitas"),
                base_data.get("habilitacion_exar"),
                base_data.get("habilitacion_sdj"),
                base_data.get("habilitacion_rincon"),
                base_data.get("habilitacion_arli"),
                json.dumps(base_data, ensure_ascii=False),
                str(legajo),
            ),
        )
        conn.commit()

    return {"mensaje": "Empleado actualizado"}


@app.put("/personal/{legajo}/legajo")
def corregir_legajo_personal(legajo: str, request: Request, data: dict):
    """Permite al administrador corregir un legajo mal cargado, propagando el cambio a las tablas relacionadas."""
    _requiere_administrador(request)

    legajo_actual = str(legajo).strip()
    nuevo_legajo = str((data or {}).get("nuevo_legajo", "")).strip()
    if not nuevo_legajo:
        raise HTTPException(status_code=400, detail="El nuevo legajo es obligatorio")

    with get_sqlite_connection() as conn:
        existente = conn.execute("SELECT 1 FROM personal WHERE legajo = ?", (legajo_actual,)).fetchone()
        if existente is None:
            raise HTTPException(status_code=404, detail="Empleado no encontrado")

        duplicado = _buscar_legajo_duplicado(conn, nuevo_legajo, excluir_legajo=legajo_actual)
        if duplicado is not None:
            raise HTTPException(status_code=400, detail=f"El legajo {nuevo_legajo} ya esta en uso (legajo {duplicado})")

        if nuevo_legajo == legajo_actual:
            return {"mensaje": "El legajo no tuvo cambios"}

        try:
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("BEGIN")
            conn.execute("UPDATE personal SET legajo = ? WHERE legajo = ?", (nuevo_legajo, legajo_actual))
            for tabla, columna in _TABLAS_REFERENCIAN_LEGAJO:
                if not _tabla_existe(conn, tabla):
                    continue
                conn.execute(
                    f"UPDATE {tabla} SET {columna} = ? WHERE {columna} = ?",
                    (nuevo_legajo, legajo_actual),
                )
            inconsistencias = conn.execute("PRAGMA foreign_key_check").fetchall()
            if inconsistencias:
                conn.execute("ROLLBACK")
                raise HTTPException(status_code=409, detail="No se pudo corregir el legajo por referencias inconsistentes")
            conn.commit()
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    return {"mensaje": "Legajo corregido correctamente", "legajo_anterior": legajo_actual, "legajo_nuevo": nuevo_legajo}


# -------- PERSONAL › Funciones / roles (catálogo editable; ver personal_funciones.py) --------
def _funciones_ejecutar(operacion, escritura=True):
    try:
        with get_sqlite_connection() as conn:
            resultado = operacion(conn)
            if escritura:
                conn.commit()
            return resultado
    except personal_funciones.FuncionError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.mensaje)


@app.get("/personal/funciones")
def listar_funciones_personal(request: Request):
    _requiere_panel(request, "logistica", "personal")
    return _funciones_ejecutar(personal_funciones.listar, escritura=False)


@app.post("/personal/funciones")
async def crear_funcion_personal(request: Request):
    perfil = _requiere_panel(request, "logistica", "personal")
    datos = await request.json()
    return _funciones_ejecutar(lambda conn: personal_funciones.crear(conn, datos, perfil.get("usuario")))


@app.get("/personal/funciones/informe")
def informe_funciones_personal(request: Request, desde: str = "", hasta: str = "", sitio: str = ""):
    """Indicadores por función / rol: dotación, en obra hoy (Tarja), días / horas en obra del período, detalle de
    operadores por rol y ranking de polivalentes. sitio = clave del sitio de habilitación (filtro Sitio de Personal)."""
    _requiere_panel(request, "logistica", "personal")
    hoy = datetime.now(timezone(timedelta(hours=-3))).date()
    try:
        d = datetime.strptime(desde, "%Y-%m-%d").date() if desde else hoy.replace(day=1)
        h = datetime.strptime(hasta, "%Y-%m-%d").date() if hasta else hoy
    except ValueError:
        raise HTTPException(status_code=422, detail="Fecha inválida (use AAAA-MM-DD).")
    return _funciones_ejecutar(lambda conn: personal_funciones.informe(conn, d.isoformat(), h.isoformat(), hoy.isoformat(),
                                                                            sitio.strip() or None),
                               escritura=False)


@app.put("/personal/funciones/{funcion_id}")
async def actualizar_funcion_personal(request: Request, funcion_id: int):
    perfil = _requiere_panel(request, "logistica", "personal")
    datos = await request.json()
    return _funciones_ejecutar(lambda conn: personal_funciones.actualizar(conn, funcion_id, datos, perfil.get("usuario")))


@app.get("/personal/proyectos")
def listar_proyectos_habilitacion():
    with get_sqlite_connection() as conn:
        return obtener_proyectos_habilitacion(conn)


@app.get("/personal/{legajo}/habilitaciones")
def listar_habilitaciones_personal(legajo: str):
    with get_sqlite_connection() as conn:
        existe = conn.execute("SELECT 1 FROM personal WHERE legajo = ?", (str(legajo),)).fetchone()
        if not existe:
            raise HTTPException(status_code=404, detail="Empleado no encontrado")
        habilitaciones = obtener_habilitaciones_por_legajo(conn, legajo)
    return habilitaciones.get(str(legajo), {})


class PersonalHabilitacionPayload(BaseModel):
    proyecto_id: int
    fecha_vencimiento: str


@app.post("/personal/{legajo}/habilitaciones")
def guardar_habilitacion_personal(legajo: str, payload: PersonalHabilitacionPayload):
    fecha = (payload.fecha_vencimiento or "").strip()
    if not fecha:
        return {"error": "Debe indicar una fecha de vencimiento"}
    with get_sqlite_connection() as conn:
        existe = conn.execute("SELECT 1 FROM personal WHERE legajo = ?", (str(legajo),)).fetchone()
        if not existe:
            raise HTTPException(status_code=404, detail="Empleado no encontrado")
        proyecto = conn.execute(
            "SELECT id FROM proyectos_habilitacion WHERE id = ?", (payload.proyecto_id,)
        ).fetchone()
        if not proyecto:
            raise HTTPException(status_code=404, detail="Proyecto no encontrado")
        conn.execute(
            """
            INSERT INTO personal_habilitaciones (legajo, proyecto_id, fecha_vencimiento, updated_at)
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(legajo, proyecto_id) DO UPDATE SET
                fecha_vencimiento = excluded.fecha_vencimiento,
                updated_at = datetime('now')
            """,
            (str(legajo), payload.proyecto_id, fecha),
        )
        conn.commit()
    return {"mensaje": "Habilitación guardada"}


@app.delete("/personal/{legajo}/habilitaciones/{proyecto_id}")
def quitar_habilitacion_personal(legajo: str, proyecto_id: int):
    with get_sqlite_connection() as conn:
        conn.execute(
            "DELETE FROM personal_habilitaciones WHERE legajo = ? AND proyecto_id = ?",
            (str(legajo), proyecto_id),
        )
        conn.commit()
    return {"mensaje": "Habilitación quitada"}


# -------- PERSONAL › Control documental (vencimientos de SICOP / MINEXUS por proyecto; lógica en sicop.py) --------
SICOP_PAGE_PATH = os.path.join(BASE_DIR, "personal_sicop.html")
SICOP_API = "/personal/sicop/api"


def _sicop_ejecutar(operacion, escritura=True):
    conn = get_sqlite_connection()
    try:
        if escritura:
            conn.execute("BEGIN IMMEDIATE")
        resultado = operacion(conn)
        if escritura:
            conn.commit()
        return resultado
    except sicop.SicopError as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=exc.mensaje)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.get("/personal/sicop", response_class=HTMLResponse)
def sicop_pagina(request: Request):
    try:
        _requiere_panel(request, "logistica", sicop.PANEL)
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(SICOP_PAGE_PATH)


@app.get(SICOP_API + "/estado")
def sicop_estado(request: Request):
    _requiere_panel(request, "logistica", sicop.PANEL)

    def op(conn):
        datos = sicop.conciliacion(conn)
        for proyecto in datos["proyectos"]:
            proyecto["ultima_aplicacion"] = sicop.ultima_aplicacion(conn, proyecto["id"])
        datos["importaciones"] = sicop.importaciones(conn)
        return datos
    return _sicop_ejecutar(op, escritura=False)


async def _sicop_leer_archivos(archivos):
    leidos = []
    for archivo in archivos:
        contenido = await archivo.read()
        if len(contenido) > 15 * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"{archivo.filename}: el archivo supera 15 MB.")
        leidos.append((archivo.filename, contenido))
    return leidos


@app.post(SICOP_API + "/importar/revisar")
async def sicop_revisar(request: Request, archivos: list[UploadFile] = File(...)):
    """Primer paso: reconoce cada archivo y propone el proyecto. No escribe."""
    _requiere_panel(request, "logistica", sicop.PANEL)
    leidos = await _sicop_leer_archivos(archivos)
    return _sicop_ejecutar(lambda conn: [sicop.revisar_archivo(conn, contenido, nombre) for nombre, contenido in leidos],
                           escritura=False)


@app.post(SICOP_API + "/importar")
async def sicop_importar(request: Request, archivos: list[UploadFile] = File(...), proyectos: list[str] = Form(...)):
    """Segundo paso: importa cada archivo en el proyecto elegido (mismo orden). Todos o ninguno."""
    perfil = _requiere_panel(request, "logistica", sicop.PANEL)
    if len(proyectos) != len(archivos):
        raise HTTPException(status_code=422, detail="Elegí el proyecto de cada archivo.")
    leidos = await _sicop_leer_archivos(archivos)
    return _sicop_ejecutar(lambda conn: [sicop.importar(conn, contenido, nombre, perfil.get("usuario"), proyecto_id)
                                         for (nombre, contenido), proyecto_id in zip(leidos, proyectos)])


@app.put(SICOP_API + "/importaciones/{importacion_id}")
async def sicop_importacion_proyecto(request: Request, importacion_id: int):
    _requiere_panel(request, "logistica", sicop.PANEL)
    datos = await request.json()
    return _sicop_ejecutar(lambda conn: sicop.cambiar_proyecto_importacion(conn, importacion_id, datos.get("proyecto_id")))


@app.put(SICOP_API + "/documentos/{documento_id}")
async def sicop_documento(request: Request, documento_id: int):
    perfil = _requiere_panel(request, "logistica", sicop.PANEL)
    datos = await request.json()
    return _sicop_ejecutar(lambda conn: sicop.cambiar_criterio(conn, documento_id, datos.get("criterio"), perfil.get("usuario")))


@app.post(SICOP_API + "/vinculos")
async def sicop_vincular(request: Request):
    perfil = _requiere_panel(request, "logistica", sicop.PANEL)
    datos = await request.json()
    return _sicop_ejecutar(lambda conn: sicop.vincular(conn, datos, perfil.get("usuario")))


@app.delete(SICOP_API + "/vinculos/{vinculo_id}")
def sicop_desvincular(request: Request, vinculo_id: int):
    _requiere_panel(request, "logistica", sicop.PANEL)
    return _sicop_ejecutar(lambda conn: sicop.quitar_vinculo(conn, vinculo_id))


@app.get(SICOP_API + "/proyectos/{proyecto_id}/aplicar")
def sicop_vista_previa(request: Request, proyecto_id: int):
    _requiere_panel(request, "logistica", sicop.PANEL)
    return _sicop_ejecutar(lambda conn: sicop.plan_aplicacion(conn, proyecto_id), escritura=False)


@app.post(SICOP_API + "/proyectos/{proyecto_id}/aplicar")
async def sicop_aplicar(request: Request, proyecto_id: int):
    perfil = _requiere_panel(request, "logistica", sicop.PANEL)
    datos = await request.json()
    return _sicop_ejecutar(lambda conn: sicop.aplicar(conn, proyecto_id, perfil.get("usuario"), datos.get("esperados")))


@app.post(SICOP_API + "/proyectos/{proyecto_id}/deshacer")
def sicop_deshacer(request: Request, proyecto_id: int):
    perfil = _requiere_panel(request, "logistica", sicop.PANEL)
    return _sicop_ejecutar(lambda conn: sicop.deshacer(conn, proyecto_id, perfil.get("usuario")))


# -------- ALMACEN --------


class AlmacenSimplePayload(BaseModel):
    nombre: str
    activo: int = 1


class AlmacenUbicacionPayload(BaseModel):
    nombre: str
    parent_id: int | None = None
    activo: int = 1


class AlmacenProductoPayload(BaseModel):
    codigo: str
    descripcion: str
    marca: str = ""
    modelo: str = ""
    categoria_id: int | None = None
    tipo_producto_id: int | None = None
    unidad_medida_id: int | None = None
    stock_ingreso: float = 0
    punto_reposicion: float = 0
    ubicacion_id: int | None = None
    observaciones: str = ""


class AlmacenRemitoItemPayload(BaseModel):
    producto_id: int
    cantidad: float
    series: list[str] = []
    vehiculo_codigo: str = ""
    proyecto: str = ""
    instalacion: str = ""


class AlmacenRIPayload(BaseModel):
    proveedor: str = ""
    nro_remito_referencia: str = ""
    responsable_legajo: str | None = None
    fecha: str | None = None
    observaciones: str = ""
    items: list[AlmacenRemitoItemPayload]


class AlmacenREPayload(BaseModel):
    destinatario: str = ""
    razon_social: str = ""
    cuit_dni: str = ""
    direccion: str = ""
    localidad: str = ""
    provincia: str = ""
    telefono: str = ""
    codigo_postal: str = ""
    transporte: str = ""
    dominio: str = ""
    entrega_legajo: str | None = None
    recibe_legajo: str | None = None
    entrega_nombre: str = ""
    recibe_nombre: str = ""
    observaciones: str = ""
    fecha: str | None = None
    items: list[AlmacenRemitoItemPayload]


class AlmacenAutorizacionREPayload(BaseModel):
    autorizado_por: str = ""
    observaciones: str = ""


class AlmacenInventarioPayload(BaseModel):
    responsable_legajo: str | None = None
    observaciones: str = ""


class AlmacenConteoPayload(BaseModel):
    stock_fisico: float
    observaciones: str = ""


class AlmacenRolPayload(BaseModel):
    nombre: str
    permisos_json: str = "{}"


class AlmacenAsignacionRolPayload(BaseModel):
    legajo: str
    rol_id: int


def obtener_siguiente_numero(conn, tabla: str, prefijo: str):
    row = conn.execute(f"SELECT numero FROM {tabla}").fetchall()
    max_num = 0
    for r in row:
        nro = str(r["numero"] or "")
        if nro.startswith(prefijo):
            try:
                val = int(nro.split("-")[1])
                max_num = max(max_num, val)
            except Exception:
                continue
    return f"{prefijo}-{max_num + 1:06d}"


def ajustar_stock_producto(conn, producto_id: int, delta: float):
    producto = conn.execute(
        """
         SELECT p.id, p.codigo, p.descripcion,
             f.id AS id_familia,
             m.id AS id_marca,
             md.id AS id_modelo,
             u.id AS id_unidad,
             ub.id AS id_ubicacion,
               COALESCE(f.nombre, '') AS familia_nombre,
               COALESCE(m.nombre, '') AS marca_nombre,
               COALESCE(md.nombre, '') AS modelo_nombre,
               COALESCE(u.nombre, '') AS unidad_nombre
        FROM productos p
        LEFT JOIN familias f ON f.id = p.id_familia
        LEFT JOIN marcas m ON m.id = p.id_marca
        LEFT JOIN modelos md ON md.id = p.id_modelo
        LEFT JOIN unidades_medida u ON u.id = COALESCE(p.id_unidad, p.unidad_medida_id)
         LEFT JOIN ubicaciones ub ON ub.id = p.ubicacion_id
        WHERE p.id = ?
        """,
        (producto_id,),
    ).fetchone()
    if producto is None:
        raise ValueError(f"Producto inexistente: {producto_id}")

    actual_row = conn.execute(
        "SELECT stock_actual FROM stock WHERE producto_id = ?",
        (producto_id,),
    ).fetchone()
    actual = float(actual_row["stock_actual"] or 0) if actual_row else 0.0
    nuevo = actual + float(delta)
    if nuevo < 0:
        raise ValueError(f"Stock insuficiente para producto {producto_id}")

    payload_json = json.dumps(
        {
            "producto_id": producto_id,
            "id_familia": producto["id_familia"],
            "id_marca": producto["id_marca"],
            "id_modelo": producto["id_modelo"],
            "id_unidad": producto["id_unidad"],
            "id_ubicacion": producto["id_ubicacion"],
            "producto_codigo": producto["codigo"] or "",
            "producto_descripcion": producto["descripcion"] or "",
            "familia_nombre": producto["familia_nombre"] or "",
            "marca_nombre": producto["marca_nombre"] or "",
            "modelo_nombre": producto["modelo_nombre"] or "",
            "unidad_nombre": producto["unidad_nombre"] or "",
            "stock_actual": nuevo,
        },
        ensure_ascii=False,
    )

    if actual_row is None:
        conn.execute(
            """
            INSERT INTO stock (
                producto_id, id_familia, id_marca, id_modelo, id_unidad, id_ubicacion,
                producto_codigo, producto_descripcion,
                familia_nombre, marca_nombre, modelo_nombre, unidad_nombre,
                stock_actual, updated_at, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                producto_id,
                producto["id_familia"],
                producto["id_marca"],
                producto["id_modelo"],
                producto["id_unidad"],
                producto["id_ubicacion"],
                producto["codigo"] or "",
                producto["descripcion"] or "",
                producto["familia_nombre"] or "",
                producto["marca_nombre"] or "",
                producto["modelo_nombre"] or "",
                producto["unidad_nombre"] or "",
                nuevo,
                fecha_actual_iso(),
                payload_json,
            ),
        )
    else:
        conn.execute(
            """
            UPDATE stock
               SET id_familia = ?,
                   id_marca = ?,
                   id_modelo = ?,
                   id_unidad = ?,
                   id_ubicacion = ?,
                   producto_codigo = ?,
                   producto_descripcion = ?,
                   familia_nombre = ?,
                   marca_nombre = ?,
                   modelo_nombre = ?,
                   unidad_nombre = ?,
                   stock_actual = ?,
                   updated_at = ?,
                   raw_json = ?
             WHERE producto_id = ?
            """,
            (
                producto["id_familia"],
                producto["id_marca"],
                producto["id_modelo"],
                producto["id_unidad"],
                producto["id_ubicacion"],
                producto["codigo"] or "",
                producto["descripcion"] or "",
                producto["familia_nombre"] or "",
                producto["marca_nombre"] or "",
                producto["modelo_nombre"] or "",
                producto["unidad_nombre"] or "",
                nuevo,
                fecha_actual_iso(),
                payload_json,
                producto_id,
            ),
        )


def asegurar_tabla_stock(conn):
    tablas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "stock" not in tablas:
        conn.execute(
            """
            CREATE TABLE stock (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                producto_id INTEGER NOT NULL UNIQUE,
                id_familia INTEGER,
                id_marca INTEGER,
                id_modelo INTEGER,
                id_unidad INTEGER,
                id_ubicacion INTEGER,
                producto_codigo TEXT,
                producto_descripcion TEXT,
                familia_nombre TEXT,
                marca_nombre TEXT,
                modelo_nombre TEXT,
                unidad_nombre TEXT,
                stock_actual REAL NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT,
                raw_json TEXT,
                FOREIGN KEY (producto_id) REFERENCES productos (id) ON DELETE RESTRICT,
                FOREIGN KEY (id_familia) REFERENCES familias (id) ON DELETE SET NULL,
                FOREIGN KEY (id_marca) REFERENCES marcas (id) ON DELETE SET NULL,
                FOREIGN KEY (id_modelo) REFERENCES modelos (id) ON DELETE SET NULL,
                FOREIGN KEY (id_unidad) REFERENCES unidades_medida (id) ON DELETE SET NULL,
                FOREIGN KEY (id_ubicacion) REFERENCES ubicaciones (id) ON DELETE SET NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_stock_producto ON stock (producto_id)")
        return

    columnas_stock = {r[1] for r in conn.execute("PRAGMA table_info(stock)").fetchall()}
    if "stock_actual" not in columnas_stock:
        conn.execute("DROP TABLE IF EXISTS stock_new")
        conn.execute(
            """
            CREATE TABLE stock_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                producto_id INTEGER NOT NULL UNIQUE,
                id_familia INTEGER,
                id_marca INTEGER,
                id_modelo INTEGER,
                id_unidad INTEGER,
                id_ubicacion INTEGER,
                producto_codigo TEXT,
                producto_descripcion TEXT,
                familia_nombre TEXT,
                marca_nombre TEXT,
                modelo_nombre TEXT,
                unidad_nombre TEXT,
                stock_actual REAL NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT,
                raw_json TEXT,
                FOREIGN KEY (producto_id) REFERENCES productos (id) ON DELETE RESTRICT,
                FOREIGN KEY (id_familia) REFERENCES familias (id) ON DELETE SET NULL,
                FOREIGN KEY (id_marca) REFERENCES marcas (id) ON DELETE SET NULL,
                FOREIGN KEY (id_modelo) REFERENCES modelos (id) ON DELETE SET NULL,
                FOREIGN KEY (id_unidad) REFERENCES unidades_medida (id) ON DELETE SET NULL,
                FOREIGN KEY (id_ubicacion) REFERENCES ubicaciones (id) ON DELETE SET NULL
            )
            """
        )

        filas = conn.execute(
            """
            SELECT p.id AS producto_id,
                     f.id AS id_familia,
                     m.id AS id_marca,
                     md.id AS id_modelo,
                     u.id AS id_unidad,
                     ub.id AS id_ubicacion,
                   p.codigo AS producto_codigo,
                   p.descripcion AS producto_descripcion,
                   COALESCE(f.nombre, '') AS familia_nombre,
                   COALESCE(m.nombre, '') AS marca_nombre,
                   COALESCE(md.nombre, '') AS modelo_nombre,
                   COALESCE(u.nombre, '') AS unidad_nombre,
                   COALESCE(ri.total_ingresado, 0) - COALESCE(re.total_salida, 0) AS stock_total
            FROM productos p
            LEFT JOIN (
                SELECT producto_id, SUM(cantidad) AS total_ingresado
                FROM remitos_ingreso_detalle
                GROUP BY producto_id
            ) ri ON ri.producto_id = p.id
            LEFT JOIN (
                SELECT d.producto_id, SUM(d.cantidad) AS total_salida
                FROM remitos_entrega_detalle d
                JOIN remitos_entrega r ON r.id = d.remito_id
                WHERE UPPER(COALESCE(r.estado_autorizacion, 'AUTORIZADO')) = 'AUTORIZADO'
                GROUP BY d.producto_id
            ) re ON re.producto_id = p.id
            LEFT JOIN familias f ON f.id = p.id_familia
            LEFT JOIN marcas m ON m.id = p.id_marca
            LEFT JOIN modelos md ON md.id = p.id_modelo
            LEFT JOIN unidades_medida u ON u.id = COALESCE(p.id_unidad, p.unidad_medida_id)
            LEFT JOIN ubicaciones ub ON ub.id = p.ubicacion_id
            WHERE COALESCE(ri.total_ingresado, 0) <> 0 OR COALESCE(re.total_salida, 0) <> 0
            """
        ).fetchall()

        for fila in filas:
            stock_total = float(fila["stock_total"] or 0)
            conn.execute(
                """
                INSERT INTO stock_new (
                    producto_id, id_familia, id_marca, id_modelo, id_unidad, id_ubicacion,
                    producto_codigo, producto_descripcion,
                    familia_nombre, marca_nombre, modelo_nombre, unidad_nombre,
                    stock_actual, updated_at, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fila["producto_id"],
                    fila["id_familia"],
                    fila["id_marca"],
                    fila["id_modelo"],
                    fila["id_unidad"],
                    fila["id_ubicacion"],
                    fila["producto_codigo"] or "",
                    fila["producto_descripcion"] or "",
                    fila["familia_nombre"] or "",
                    fila["marca_nombre"] or "",
                    fila["modelo_nombre"] or "",
                    fila["unidad_nombre"] or "",
                    stock_total,
                    fecha_actual_iso(),
                    json.dumps(
                        {
                            "producto_id": fila["producto_id"],
                            "stock_actual": stock_total,
                        },
                        ensure_ascii=False,
                    ),
                ),
            )

        conn.execute("DROP TABLE stock")
        conn.execute("ALTER TABLE stock_new RENAME TO stock")

    columnas_stock = {r[1] for r in conn.execute("PRAGMA table_info(stock)").fetchall()}
    columnas_extra = {
        "id_familia": "INTEGER",
        "id_marca": "INTEGER",
        "id_modelo": "INTEGER",
        "id_unidad": "INTEGER",
        "id_ubicacion": "INTEGER",
        "familia_nombre": "TEXT",
        "marca_nombre": "TEXT",
        "modelo_nombre": "TEXT",
        "unidad_nombre": "TEXT",
        "updated_at": "TEXT",
    }
    for nombre_col, tipo_col in columnas_extra.items():
        if nombre_col not in columnas_stock:
            conn.execute(f"ALTER TABLE stock ADD COLUMN {nombre_col} {tipo_col}")

    conn.execute(
        """
        UPDATE stock
           SET id_familia = (
                   SELECT f.id
                   FROM productos p
                   LEFT JOIN familias f ON f.id = p.id_familia
                   WHERE p.id = stock.producto_id
               ),
               id_marca = (
                   SELECT m.id
                   FROM productos p
                   LEFT JOIN marcas m ON m.id = p.id_marca
                   WHERE p.id = stock.producto_id
               ),
               id_modelo = (
                   SELECT md.id
                   FROM productos p
                   LEFT JOIN modelos md ON md.id = p.id_modelo
                   WHERE p.id = stock.producto_id
               ),
               id_unidad = (
                   SELECT u.id
                   FROM productos p
                   LEFT JOIN unidades_medida u ON u.id = COALESCE(p.id_unidad, p.unidad_medida_id)
                   WHERE p.id = stock.producto_id
               ),
               id_ubicacion = (
                   SELECT ub.id
                   FROM productos p
                   LEFT JOIN ubicaciones ub ON ub.id = p.ubicacion_id
                   WHERE p.id = stock.producto_id
               ),
               familia_nombre = COALESCE((
                   SELECT f.nombre
                   FROM productos p
                   LEFT JOIN familias f ON f.id = p.id_familia
                   WHERE p.id = stock.producto_id
               ), ''),
               marca_nombre = COALESCE((
                   SELECT m.nombre
                   FROM productos p
                   LEFT JOIN marcas m ON m.id = p.id_marca
                   WHERE p.id = stock.producto_id
               ), ''),
               modelo_nombre = COALESCE((
                   SELECT md.nombre
                   FROM productos p
                   LEFT JOIN modelos md ON md.id = p.id_modelo
                   WHERE p.id = stock.producto_id
               ), ''),
               unidad_nombre = COALESCE((
                   SELECT u.nombre
                   FROM productos p
                   LEFT JOIN unidades_medida u ON u.id = COALESCE(p.id_unidad, p.unidad_medida_id)
                   WHERE p.id = stock.producto_id
               ), '')
            WHERE id_familia IS NULL
                OR id_marca IS NULL
                OR id_modelo IS NULL
                OR id_unidad IS NULL
                OR id_ubicacion IS NULL
                OR COALESCE(familia_nombre, '') = ''
            OR COALESCE(marca_nombre, '') = ''
            OR COALESCE(modelo_nombre, '') = ''
            OR COALESCE(unidad_nombre, '') = ''
        """
    )

    conn.execute("CREATE INDEX IF NOT EXISTS idx_stock_producto ON stock (producto_id)")


def obtener_stock_actual(conn, producto_id: int):
    # Garantiza migracion de esquema/datos aun si existe una tabla stock de formato viejo.
    asegurar_tabla_stock(conn)
    migrar_tabla_stock(conn)
    row = conn.execute(
        "SELECT COALESCE(stock_actual, 0) AS stock_actual FROM stock WHERE producto_id = ?",
        (producto_id,),
    ).fetchone()
    return float(row["stock_actual"] or 0) if row else 0.0


def obtener_stock_reservado(conn, producto_id: int, excluir_remito_id: int | None = None):
    query = """
        SELECT COALESCE(SUM(d.cantidad), 0) AS reservado
        FROM remitos_entrega_detalle d
        JOIN remitos_entrega r ON r.id = d.remito_id
        WHERE d.producto_id = ?
          AND UPPER(COALESCE(r.estado_autorizacion, 'AUTORIZADO')) = 'PENDIENTE'
    """
    params: list = [producto_id]
    if excluir_remito_id is not None:
        query += " AND r.id <> ?"
        params.append(excluir_remito_id)
    row = conn.execute(query, tuple(params)).fetchone()
    return float(row["reservado"] or 0) if row else 0.0


def obtener_stock_disponible(conn, producto_id: int, excluir_remito_id: int | None = None):
    stock_actual = obtener_stock_actual(conn, producto_id)
    reservado = obtener_stock_reservado(conn, producto_id, excluir_remito_id=excluir_remito_id)
    disponible = stock_actual - reservado
    return round(disponible, 2)


def descontar_stock(conn, producto_id: int, cantidad: float):
    ajustar_stock_producto(conn, producto_id, -float(cantidad))


def migrar_tabla_stock(conn):
    asegurar_tabla_stock(conn)
    conn.execute("CREATE TABLE IF NOT EXISTS stock_migracion (id INTEGER PRIMARY KEY CHECK (id = 1), fecha TEXT)")
    if conn.execute("SELECT 1 FROM stock_migracion WHERE id = 1").fetchone():
        return
    conn.execute("INSERT OR IGNORE INTO stock_migracion (id, fecha) VALUES (1, ?)", (fecha_actual_iso(),))
    total = conn.execute("SELECT COUNT(*) AS total FROM stock").fetchone()["total"]
    if total:
        return

    filas = conn.execute(
        """
        SELECT p.id AS producto_id,
             f.id AS id_familia,
             m.id AS id_marca,
             md.id AS id_modelo,
             u.id AS id_unidad,
             ub.id AS id_ubicacion,
               p.codigo AS producto_codigo,
               p.descripcion AS producto_descripcion,
               COALESCE(f.nombre, '') AS familia_nombre,
               COALESCE(m.nombre, '') AS marca_nombre,
               COALESCE(md.nombre, '') AS modelo_nombre,
               COALESCE(u.nombre, '') AS unidad_nombre,
               COALESCE(ri.total_ingresado, 0) - COALESCE(re.total_salida, 0) AS stock_total
        FROM productos p
        LEFT JOIN (
            SELECT producto_id, SUM(cantidad) AS total_ingresado
            FROM remitos_ingreso_detalle
            GROUP BY producto_id
        ) ri ON ri.producto_id = p.id
        LEFT JOIN (
            SELECT d.producto_id, SUM(d.cantidad) AS total_salida
            FROM remitos_entrega_detalle d
            JOIN remitos_entrega r ON r.id = d.remito_id
            WHERE UPPER(COALESCE(r.estado_autorizacion, 'AUTORIZADO')) = 'AUTORIZADO'
            GROUP BY d.producto_id
        ) re ON re.producto_id = p.id
        LEFT JOIN familias f ON f.id = p.id_familia
        LEFT JOIN marcas m ON m.id = p.id_marca
        LEFT JOIN modelos md ON md.id = p.id_modelo
        LEFT JOIN unidades_medida u ON u.id = COALESCE(p.id_unidad, p.unidad_medida_id)
        LEFT JOIN ubicaciones ub ON ub.id = p.ubicacion_id
        WHERE COALESCE(ri.total_ingresado, 0) <> 0 OR COALESCE(re.total_salida, 0) <> 0
        """
    ).fetchall()

    for fila in filas:
        stock_total = float(fila["stock_total"] or 0)
        conn.execute(
            """
            INSERT INTO stock (
                producto_id, id_familia, id_marca, id_modelo, id_unidad, id_ubicacion,
                producto_codigo, producto_descripcion,
                familia_nombre, marca_nombre, modelo_nombre, unidad_nombre,
                stock_actual, updated_at, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fila["producto_id"],
                fila["id_familia"],
                fila["id_marca"],
                fila["id_modelo"],
                fila["id_unidad"],
                fila["id_ubicacion"],
                fila["producto_codigo"] or "",
                fila["producto_descripcion"] or "",
                fila["familia_nombre"] or "",
                fila["marca_nombre"] or "",
                fila["modelo_nombre"] or "",
                fila["unidad_nombre"] or "",
                stock_total,
                fecha_actual_iso(),
                json.dumps(
                    {
                        "producto_id": fila["producto_id"],
                        "stock_actual": stock_total,
                    },
                    ensure_ascii=False,
                ),
            ),
        )


def obtener_persona_por_legajo(conn, legajo: str | None):
    if not legajo:
        return None
    return conn.execute("SELECT legajo, nombre FROM personal WHERE legajo = ?", (str(legajo),)).fetchone()


def registrar_movimiento_stock(
    conn,
    *,
    fecha: str,
    producto_id: int,
    documento: str,
    tipo: str,
    cantidad: float,
    responsable_legajo: str | None,
    responsable_nombre: str,
    observaciones: str,
    remito_id: int | None = None,
    vehiculo_codigo: str = "",
    proyecto: str = "",
    instalacion: str = "",
):
    stock_anterior = obtener_stock_actual(conn, producto_id)
    if tipo.upper() == "SALIDA":
        stock_nuevo = stock_anterior - float(cantidad)
    else:
        stock_nuevo = stock_anterior + float(cantidad)

    conn.execute(
        """
        INSERT INTO movimientos_stock (
            fecha, producto_id, documento, tipo, cantidad,
            stock_anterior, stock_nuevo,
            responsable_legajo, responsable_nombre, observaciones,
            remito_id, vehiculo_codigo, proyecto, instalacion, raw_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            fecha,
            producto_id,
            documento,
            tipo,
            float(cantidad),
            stock_anterior,
            stock_nuevo,
            responsable_legajo,
            responsable_nombre,
            observaciones,
            remito_id,
            vehiculo_codigo,
            proyecto,
            instalacion,
            json.dumps(
                {
                    "fecha": fecha,
                    "producto_id": producto_id,
                    "documento": documento,
                    "tipo": tipo,
                    "cantidad": cantidad,
                    "stock_anterior": stock_anterior,
                    "stock_nuevo": stock_nuevo,
                },
                ensure_ascii=False,
            ),
        ),
    )
    return stock_anterior, stock_nuevo


def generar_pdf_remito(
    path_pdf: str,
    titulo: str,
    cabecera: list[tuple[str, str]],
    detalle: list[tuple[str, ...]],
    columnas: list[tuple[str, int]] | None = None,
    incluir_firmas: bool = False,
    firmas_layout: str = "simple",
    firma_entrega_nombre: str = "",
    firma_recibe_nombre: str = "",
    bloque_envio: list[tuple[str, str]] | None = None,
    bloque_envio_titulo: str = "Datos de envio",
    bloque_destinatarios_titulo: str = "",
    bloque_pie_izq: list[tuple[str, str]] | None = None,
    bloque_pie_der: list[tuple[str, str]] | None = None,
    observaciones_pie: str = "",
    departamento: str = "Departamento de Almacen",
    usuario_pie: str = "",
    columnas_multilinea: set[int] | None = None,
    layout_compacto: bool = False,
):
    # layout_compacto: resumen con ajuste de línea, tabla en 8pt, salto de página por alto
    # disponible real y pie inmediatamente después de la última fila (Solicitud de Compras).
    columnas = columnas or [("Producto", 40), ("Cantidad", 250), ("Series", 330), ("Proyecto", 470)]
    columnas_multilinea = columnas_multilinea or set()
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        from reportlab.lib.utils import ImageReader
    except Exception:
        with open(path_pdf, "w", encoding="utf-8") as f:
            f.write(f"{titulo}\n")
            f.write("\nMEMBRETE EMPRESA\n")
            f.write(f"Razon Social: {EMPRESA_MEMBRETE['razon_social']}\n")
            f.write(f"Telefono: {EMPRESA_MEMBRETE['telefono']}\n")
            f.write(f"Cod.Postal: {EMPRESA_MEMBRETE['codigo_postal']}\n")
            f.write(f"Direccion: {EMPRESA_MEMBRETE['direccion']}\n")
            f.write(f"CUIT: {EMPRESA_MEMBRETE['cuit']}\n")
            for k, v in cabecera:
                f.write(f"{k}: {v}\n")
            if bloque_envio:
                f.write(f"\n{(bloque_envio_titulo or 'Datos').upper()}\n")
                for k, v in bloque_envio:
                    f.write(f"{k}: {v}\n")
            f.write("\nDETALLE\n")
            f.write(" | ".join(titulo_columna for titulo_columna, _ in columnas) + "\n")
            for fila in detalle:
                f.write(" | ".join(str(valor) for valor in fila) + "\n")
            if bloque_pie_izq or bloque_pie_der:
                f.write("\nDESTINATARIOS\n")
                for k, v in (bloque_pie_izq or []):
                    f.write(f"{k}: {v}\n")
                for k, v in (bloque_pie_der or []):
                    f.write(f"{k}: {v}\n")
            if incluir_firmas:
                if bloque_destinatarios_titulo:
                    f.write(f"\n{bloque_destinatarios_titulo.upper()}\n")
                if firmas_layout == "triple_entrega_recepcion":
                    f.write("\n\nENTREGA: _______________________________  Firma y Aclaracion: ____________________\n")
                    f.write("RECIBI CONFORME: _______________________  Firma y Aclaracion: ____________________\n")
                    f.write("RECIBI CONFORME: _______________________  Firma y Aclaracion: ____________________\n")
                else:
                    f.write("\n\nFirma de entrega: __________________________\n")
                    f.write("Firma de recepcion: ________________________\n")
            if usuario_pie:
                f.write(f"\n{usuario_pie}\n")
        return

    c = canvas.Canvas(path_pdf, pagesize=A4)
    ancho, alto = A4
    y = alto - 40

    def dibujar_usuario_pie():
        if usuario_pie:
            c.setFont("Helvetica-Oblique", 7)
            c.drawString(60, 18, usuario_pie)

    # Membrete fijo para todos los remitos
    if os.path.exists(MEMBRETE_LOGO_PATH):
        try:
            logo = ImageReader(MEMBRETE_LOGO_PATH)
            c.drawImage(logo, ancho - 185, alto - 92, width=140, height=45, preserveAspectRatio=True, mask="auto")
        except Exception:
            pass

    c.setFont("Helvetica-Bold", 15)
    c.drawString(190, y, departamento)
    y -= 24
    c.setFont("Helvetica-Bold", 13)
    c.drawString(190, y, titulo)
    y -= 20

    c.setFont("Helvetica-Bold", 9)
    c.drawString(40, y, "Razon Social :")
    c.drawString(40, y - 13, "Telefono :")
    c.drawString(40, y - 26, "Cod.Postal :")
    c.drawString(40, y - 39, "Direccion :")
    c.drawString(40, y - 52, "CUIT :")
    c.setFont("Helvetica", 9)
    c.drawString(120, y, EMPRESA_MEMBRETE["razon_social"])
    c.drawString(120, y - 13, EMPRESA_MEMBRETE["telefono"])
    c.drawString(120, y - 26, EMPRESA_MEMBRETE["codigo_postal"])
    c.drawString(120, y - 39, EMPRESA_MEMBRETE["direccion"])
    c.drawString(120, y - 52, EMPRESA_MEMBRETE["cuit"])
    y -= 72

    c.setFont("Helvetica", 10)
    for k, v in cabecera:
        c.drawString(40, y, f"{k}: {v}")
        y -= 14

    def _partir_texto(texto, ancho_disponible, fuente, tamano, ancho_primera=None):
        # Ajuste por palabras; una palabra más ancha que el renglón se corta por caracteres.
        palabras = str(texto or "").split()
        if not palabras:
            return [""]
        lineas, actual = [], ""

        def limite_actual():
            return ancho_primera if (ancho_primera is not None and not lineas) else ancho_disponible

        for palabra in palabras:
            candidata = f"{actual} {palabra}".strip()
            if c.stringWidth(candidata, fuente, tamano) <= limite_actual():
                actual = candidata
                continue
            if actual:
                lineas.append(actual)
                actual = ""
            while c.stringWidth(palabra, fuente, tamano) > limite_actual():
                corte = 1
                while corte < len(palabra) and c.stringWidth(palabra[:corte + 1], fuente, tamano) <= limite_actual():
                    corte += 1
                lineas.append(palabra[:corte])
                palabra = palabra[corte:]
            actual = palabra
        if actual:
            lineas.append(actual)
        return lineas

    if bloque_envio and layout_compacto:
        y -= 2
        c.setFont("Helvetica-Bold", 10)
        c.drawString(40, y, bloque_envio_titulo or "Datos")
        y -= 13
        tam, interlinea = 9, 11
        x_ini, x_fin = 40, ancho - 40
        for k, v in bloque_envio:
            rotulo = f"{k}: "
            ancho_rotulo = c.stringWidth(rotulo, "Helvetica-Bold", tam)
            partes = [p.strip() for p in str(v or "").split("\n") if p.strip()] or [""]
            c.setFont("Helvetica-Bold", tam)
            c.drawString(x_ini, y, rotulo)
            if len(partes) == 1:
                lineas = _partir_texto(partes[0], x_fin - x_ini, "Helvetica", tam, x_fin - x_ini - ancho_rotulo)
                c.setFont("Helvetica", tam)
                for idx, linea in enumerate(lineas):
                    c.drawString(x_ini + (ancho_rotulo if idx == 0 else 0), y, linea)
                    y -= interlinea
            else:
                y -= interlinea
                c.setFont("Helvetica", tam)
                for parte in partes:
                    for idx, linea in enumerate(_partir_texto("• " + parte, x_fin - x_ini - 18, "Helvetica", tam)):
                        c.drawString(x_ini + (10 if idx == 0 else 18), y, linea)
                        y -= interlinea
        y -= 6
    elif bloque_envio:
        y -= 2
        c.setFont("Helvetica-Bold", 10)
        c.drawString(40, y, bloque_envio_titulo or "Datos")
        y -= 14
        c.setFont("Helvetica", 9)
        x_izq, x_der = 40, 320
        y_base_envio = y
        filas_izq, filas_der = [], []
        for k, v in bloque_envio:
            etiqueta = (k or "").strip().lower()
            if etiqueta in {"telefono", "codigo postal", "transporte", "dominio", "sucursal destino"}:
                filas_der.append((k, v))
            else:
                filas_izq.append((k, v))
        for idx, (k, v) in enumerate(filas_izq):
            c.drawString(x_izq, y_base_envio - (idx * 12), f"{k}: {v}")
        for idx, (k, v) in enumerate(filas_der):
            c.drawString(x_der, y_base_envio - (idx * 12), f"{k}: {v}")
        y = y_base_envio - (max(len(filas_izq), len(filas_der)) * 12) - 10

    tam_cab_tabla = 9 if layout_compacto else 10
    tam_tabla = 8 if layout_compacto else 9
    alto_linea = 10 if layout_compacto else 12
    margen_inferior = 40 if layout_compacto else 280

    def dibujar_cabecera_tabla(y_cab):
        c.setFont("Helvetica-Bold", tam_cab_tabla)
        for titulo_columna, posicion in columnas:
            c.drawString(posicion, y_cab, titulo_columna)
        y_cab -= alto_linea
        c.line(40, y_cab, ancho - 40, y_cab)
        y_cab -= alto_linea + (1 if layout_compacto else 0)
        c.setFont("Helvetica", tam_tabla)
        return y_cab

    y -= 6
    y = dibujar_cabecera_tabla(y)

    def dividir_en_lineas(texto, ancho_disponible):
        return _partir_texto(texto, ancho_disponible, "Helvetica", tam_tabla)

    for fila in detalle:
        lineas_por_columna = []
        for idx, (_, posicion) in enumerate(columnas):
            valor = fila[idx] if idx < len(fila) else ""
            if idx in columnas_multilinea:
                siguiente_posicion = columnas[idx + 1][1] if idx + 1 < len(columnas) else ancho - 40
                lineas_por_columna.append(dividir_en_lineas(valor, siguiente_posicion - posicion - 6))
            else:
                limite = 14 if idx == 0 else 32
                lineas_por_columna.append([str(valor)[:limite]])

        alto_fila = max(len(lineas) for lineas in lineas_por_columna) * alto_linea
        if y - alto_fila < margen_inferior:
            dibujar_usuario_pie()
            c.showPage()
            y = dibujar_cabecera_tabla(alto - 40)
        for idx, (_, posicion) in enumerate(columnas):
            for linea_idx, linea in enumerate(lineas_por_columna[idx]):
                c.drawString(posicion, y - (linea_idx * alto_linea), linea)
        y -= alto_fila

    if layout_compacto:
        filas_pie = max(len(bloque_pie_izq or []), len(bloque_pie_der or []))
        if filas_pie:
            y += alto_linea - 4
            c.line(40, y, ancho - 40, y)
            y -= 16
            if y - (filas_pie - 1) * 14 < margen_inferior:
                dibujar_usuario_pie()
                c.showPage()
                y = alto - 50
            c.setFont("Helvetica-Bold", 10)
            for idx, (k, v) in enumerate(bloque_pie_izq or []):
                c.drawString(40, y - (idx * 14), f"{k}: {v}")
            for idx, (k, v) in enumerate(bloque_pie_der or []):
                c.drawString(320, y - (idx * 14), f"{k}: {v}")
            y -= filas_pie * 14
        incluir_firmas = False
        observaciones_pie = ""

    y_bloque_pie = 185
    if layout_compacto:
        bloque_pie_izq = bloque_pie_der = None
    if bloque_pie_izq or bloque_pie_der:
        c.setFont("Helvetica", 11)
        fila_alt = 15
        for idx, (k, v) in enumerate(bloque_pie_izq or []):
            c.drawString(50, y_bloque_pie - (idx * fila_alt), f"{k}: {v}")
        for idx, (k, v) in enumerate(bloque_pie_der or []):
            c.drawString(320, y_bloque_pie - (idx * fila_alt), f"{k}: {v}")
        y = min(y, y_bloque_pie - (max(len(bloque_pie_izq or []), len(bloque_pie_der or [])) * fila_alt) - 8)

    if incluir_firmas:
        if firmas_layout == "triple_entrega_recepcion":
            y = min(y, 124)
            if bloque_destinatarios_titulo:
                c.setFont("Helvetica-Bold", 10)
                c.drawString(60, y, bloque_destinatarios_titulo)
                y -= 12
            filas_firma = [
                ("ENTREGA:", (firma_entrega_nombre or "").strip()),
                ("RECIBI CONFORME:", (firma_recibe_nombre or "").strip()),
                ("RECIBI CONFORME:", ""),
            ]
            for etiqueta, nombre in filas_firma:
                c.setFont("Helvetica-Bold", 9)
                c.drawString(60, y - 10, etiqueta)
                c.rect(185, y - 20, 160, 22, stroke=1, fill=0)
                if nombre:
                    c.setFont("Helvetica-Bold", 9)
                    c.drawCentredString(265, y - 7, nombre[:24])
                c.line(385, y - 5, 530, y - 5)
                c.setFont("Helvetica-Bold", 8)
                c.drawCentredString(457, y - 17, "Firma y Aclaracion")
                y -= 38
        else:
            if y < 120:
                dibujar_usuario_pie()
                c.showPage()
                y = alto - 70
            else:
                y -= 20
            c.setFont("Helvetica", 10)
            c.line(60, y, 250, y)
            c.drawString(60, y - 14, "Firma de entrega")
            c.line(340, y, 530, y)
            c.drawString(340, y - 14, "Firma de recepcion")
            y -= 30

    if observaciones_pie:
        c.setFont("Helvetica", 10)
        if incluir_firmas and firmas_layout == "triple_entrega_recepcion":
            y_obs = max(12, y - 4)
        else:
            y_obs = max(24, y - 10)
        prefijo = "Observaciones: "
        texto = (observaciones_pie or "").strip()
        ancho_max = 470

        palabras = texto.split()
        lineas = []
        actual = ""
        for palabra in palabras:
            candidato = f"{actual} {palabra}".strip()
            ancho_candidato = c.stringWidth((prefijo if not lineas else "") + candidato, "Helvetica", 10)
            if ancho_candidato <= ancho_max:
                actual = candidato
            else:
                if actual:
                    lineas.append(actual)
                actual = palabra
                if len(lineas) >= 2:
                    break
        if actual and len(lineas) < 2:
            lineas.append(actual)

        if len(lineas) > 2:
            lineas = lineas[:2]
        if len(lineas) == 2:
            restante = " ".join(palabras[len(" ".join(lineas).split()):]).strip()
            if restante:
                base = lineas[1]
                while base and c.stringWidth(base + "...", "Helvetica", 10) > ancho_max:
                    base = base[:-1]
                lineas[1] = (base.rstrip() + "...") if base else "..."

        if not lineas:
            lineas = [""]

        c.drawString(60, y_obs, f"{prefijo}{lineas[0]}")
        if len(lineas) > 1:
            c.drawString(60, y_obs - 12, lineas[1])

    dibujar_usuario_pie()

    c.save()


@app.get("/almacen", response_class=HTMLResponse)
def almacen_view(request: Request):
    try:
        perfil = _requiere_modulo(request, "almacen")
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    if not (perfil.get("es_desarrollador") or (perfil.get("paneles", {}) or {}).get("almacen")):
        return RedirectResponse("/", status_code=302)
    return _leer_html(ALMACEN_V2_PATH)


@app.get("/almacen/categorias")
def almacen_categorias():
    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT * FROM categorias ORDER BY nombre").fetchall()
    return [dict(r) for r in rows]


@app.post("/almacen/categorias")
def crear_categoria(payload: AlmacenSimplePayload):
    nombre = (payload.nombre or "").strip()
    if not nombre:
        return {"error": "Nombre requerido"}
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO categorias (nombre) VALUES (?)", (nombre,))
        conn.commit()
    return {"mensaje": "Categoria creada"}


@app.delete("/almacen/categorias/{item_id}")
def eliminar_categoria(item_id: int):
    with get_sqlite_connection() as conn:
        conn.execute("DELETE FROM categorias WHERE id = ?", (item_id,))
        conn.commit()
    return {"mensaje": "Categoria eliminada"}


@app.get("/almacen/tipos_producto")
def almacen_tipos_producto():
    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT * FROM tipos_producto ORDER BY nombre").fetchall()
    return [dict(r) for r in rows]


@app.post("/almacen/tipos")
def crear_tipo_producto(payload: AlmacenSimplePayload):
    nombre = (payload.nombre or "").strip()
    if not nombre:
        return {"error": "Nombre requerido"}
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO tipos_producto (nombre, activo) VALUES (?, ?)",
            (nombre, 1 if payload.activo else 0),
        )
        conn.commit()
    return {"mensaje": "Tipo creado"}


@app.delete("/almacen/tipos_producto/{item_id}")
def eliminar_tipo_producto(item_id: int):
    with get_sqlite_connection() as conn:
        conn.execute("DELETE FROM tipos_producto WHERE id = ?", (item_id,))
        conn.commit()
    return {"mensaje": "Tipo eliminado"}


@app.get("/almacen/unidades_medida")
def almacen_unidades_medida():
    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT * FROM unidades_medida ORDER BY nombre").fetchall()
    return [dict(r) for r in rows]


@app.post("/almacen/unidades")
def crear_unidad_medida(payload: AlmacenSimplePayload):
    nombre = (payload.nombre or "").strip()
    if not nombre:
        return {"error": "Nombre requerido"}
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO unidades_medida (nombre, activo) VALUES (?, ?)",
            (nombre, 1 if payload.activo else 0),
        )
        conn.commit()
    return {"mensaje": "Unidad creada"}


@app.delete("/almacen/unidades_medida/{item_id}")
def eliminar_unidad_medida(item_id: int):
    with get_sqlite_connection() as conn:
        conn.execute("DELETE FROM unidades_medida WHERE id = ?", (item_id,))
        conn.commit()
    return {"mensaje": "Unidad eliminada"}


@app.get("/almacen/ubicaciones")
def almacen_ubicaciones():
    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT * FROM ubicaciones ORDER BY COALESCE(ruta, nombre), nombre").fetchall()
    return [dict(r) for r in rows]


@app.post("/almacen/ubicaciones")
def crear_ubicacion(payload: AlmacenUbicacionPayload):
    nombre = (payload.nombre or "").strip()
    if not nombre:
        return {"error": "Nombre requerido"}
    with get_sqlite_connection() as conn:
        ruta = nombre
        if payload.parent_id:
            parent = conn.execute("SELECT ruta, nombre FROM ubicaciones WHERE id = ?", (payload.parent_id,)).fetchone()
            if parent is None:
                return {"error": "Ubicacion padre inexistente"}
            ruta_padre = parent["ruta"] or parent["nombre"]
            ruta = f"{ruta_padre} / {nombre}"
        conn.execute(
            "INSERT INTO ubicaciones (nombre, parent_id, ruta, activo) VALUES (?, ?, ?, ?)",
            (nombre, payload.parent_id, ruta, 1 if payload.activo else 0),
        )
        conn.commit()
    return {"mensaje": "Ubicacion creada"}


@app.delete("/almacen/ubicaciones/{item_id}")
def eliminar_ubicacion(item_id: int):
    with get_sqlite_connection() as conn:
        conn.execute("DELETE FROM ubicaciones WHERE id = ?", (item_id,))
        conn.commit()
    return {"mensaje": "Ubicacion eliminada"}


@app.get("/almacen/productos")
def listar_productos_almacen():
    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT * FROM productos ORDER BY codigo").fetchall()
    return [dict(r) for r in rows]


@app.post("/almacen/productos")
def crear_producto_almacen(payload: AlmacenProductoPayload):
    codigo = (payload.codigo or "").strip()
    descripcion = (payload.descripcion or "").strip()
    if not codigo or not descripcion:
        return {"error": "Codigo y descripcion son obligatorios"}
    with get_sqlite_connection() as conn:
        existe = conn.execute("SELECT 1 FROM productos WHERE codigo = ?", (codigo,)).fetchone()
        if existe:
            return {"error": "El codigo ya existe"}
        cur = conn.execute(
            """
            INSERT INTO productos (
                codigo, descripcion, marca, modelo,
                categoria_id, tipo_producto_id, unidad_medida_id,
                stock_minimo, stock_maximo, punto_reposicion,
                ubicacion_id, observaciones, fecha_alta, usuario_alta,
                raw_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                codigo,
                descripcion,
                payload.marca,
                payload.modelo,
                payload.categoria_id,
                payload.tipo_producto_id,
                payload.unidad_medida_id,
                0,
                0,
                0,
                None,
                payload.observaciones,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                None,
                json.dumps(payload.model_dump(), ensure_ascii=False),
            ),
        )
        conn.commit()
    return {"mensaje": "Producto creado"}


@app.put("/almacen/productos/{producto_id}")
def actualizar_producto_almacen(producto_id: int, payload: AlmacenProductoPayload):
    codigo = (payload.codigo or "").strip()
    descripcion = (payload.descripcion or "").strip()
    if not codigo or not descripcion:
        return {"error": "Codigo y descripcion son obligatorios"}
    with get_sqlite_connection() as conn:
        existe = conn.execute("SELECT 1 FROM productos WHERE id = ?", (producto_id,)).fetchone()
        if existe is None:
            return {"error": "Producto inexistente"}
        existe_codigo = conn.execute(
            "SELECT 1 FROM productos WHERE codigo = ? AND id <> ?",
            (codigo, producto_id),
        ).fetchone()
        if existe_codigo:
            return {"error": "El codigo ya existe en otro producto"}
        conn.execute(
            """
            UPDATE productos
               SET codigo = ?,
                   descripcion = ?,
                   marca = ?,
                   modelo = ?,
                   categoria_id = ?,
                   tipo_producto_id = ?,
                   unidad_medida_id = ?,
                   stock_minimo = ?,
                   stock_maximo = ?,
                   punto_reposicion = ?,
                   ubicacion_id = ?,
                   observaciones = ?,
                   usuario_alta = ?,
                   raw_json = ?
             WHERE id = ?
            """,
            (
                codigo,
                descripcion,
                payload.marca,
                payload.modelo,
                payload.categoria_id,
                payload.tipo_producto_id,
                payload.unidad_medida_id,
                payload.stock_ingreso,
                0,
                payload.punto_reposicion,
                payload.ubicacion_id,
                payload.observaciones,
                None,
                json.dumps(payload.model_dump(), ensure_ascii=False),
                producto_id,
            ),
        )
        conn.commit()
    return {"mensaje": "Producto actualizado"}


@app.delete("/almacen/productos/{producto_id}")
def eliminar_producto_almacen(producto_id: int):
    with get_sqlite_connection() as conn:
        movimientos = conn.execute(
            "SELECT 1 FROM movimientos_stock WHERE producto_id = ? LIMIT 1",
            (producto_id,),
        ).fetchone()
        if movimientos:
            return {"error": "No se puede eliminar: el producto tiene movimientos"}
        conn.execute("DELETE FROM productos WHERE id = ?", (producto_id,))
        conn.commit()
    return {"mensaje": "Producto eliminado"}


@app.get("/almacen/stock")
def consulta_stock_almacen(
    codigo: str = "",
    descripcion: str = "",
    categoria_id: int | None = Query(default=None),
    ubicacion_id: int | None = Query(default=None),
):
    codigo_like = f"%{(codigo or '').strip()}%"
    descripcion_like = f"%{(descripcion or '').strip()}%"
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
                 SELECT p.id, p.codigo, p.descripcion, p.punto_reposicion,
                   c.nombre AS categoria,
                   u.ruta AS ubicacion
            FROM productos p
            LEFT JOIN categorias c ON c.id = p.categoria_id
            LEFT JOIN ubicaciones u ON u.id = p.ubicacion_id
            WHERE p.codigo LIKE ?
              AND p.descripcion LIKE ?
              AND (? IS NULL OR p.categoria_id = ?)
              AND (? IS NULL OR p.ubicacion_id = ?)
            ORDER BY p.codigo
            """,
            (codigo_like, descripcion_like, categoria_id, categoria_id, ubicacion_id, ubicacion_id),
        ).fetchall()

        result = []
        for r in rows:
            stock_actual = obtener_stock_actual(conn, r["id"])
            item = dict(r)
            item["stock_actual"] = stock_actual
            result.append(item)
    return result


@app.post("/almacen/remitos_ingreso")
def crear_remito_ingreso(payload: AlmacenRIPayload):
    if not payload.items:
        return {"error": "Debe indicar al menos un item"}
    fecha = payload.fecha or datetime.now().strftime("%Y-%m-%d")
    with get_sqlite_connection() as conn:
        error_series = _validar_series_remito(conn, payload.items)
        if error_series:
            return {"error": error_series}
        migrar_tabla_stock(conn)   # antes de escribir el detalle: la reconstrucción no debe ver este remito
        numero = obtener_siguiente_numero(conn, "remitos_ingreso", "RI")
        responsable = obtener_persona_por_legajo(conn, payload.responsable_legajo)
        responsable_nombre = responsable["nombre"] if responsable else ""

        cur = conn.execute(
            """
            INSERT INTO remitos_ingreso (
                numero, proveedor, nro_remito_referencia, responsable_legajo, responsable_nombre,
                fecha, observaciones, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                numero,
                payload.proveedor,
                payload.nro_remito_referencia,
                payload.responsable_legajo,
                responsable_nombre,
                fecha,
                payload.observaciones,
                json.dumps(payload.model_dump(), ensure_ascii=False),
            ),
        )
        remito_id = cur.lastrowid

        for item in payload.items:
            if item.cantidad <= 0:
                return {"error": "Cantidad invalida en items"}

            producto = conn.execute(
                """
                SELECT p.id, p.codigo, p.descripcion,
                       COALESCE(f.nombre, '') AS familia_nombre,
                       COALESCE(m.nombre, '') AS marca_nombre,
                       COALESCE(md.nombre, '') AS modelo_nombre,
                       COALESCE(u.nombre, '') AS unidad_nombre
                FROM productos p
                LEFT JOIN familias f ON f.id = p.id_familia
                LEFT JOIN marcas m ON m.id = p.id_marca
                LEFT JOIN modelos md ON md.id = p.id_modelo
                LEFT JOIN unidades_medida u ON u.id = COALESCE(p.id_unidad, p.unidad_medida_id)
                WHERE p.id = ?
                """,
                (item.producto_id,),
            ).fetchone()
            if producto is None:
                return {"error": f"Producto inexistente: {item.producto_id}"}

            conn.execute(
                """
                INSERT INTO remitos_ingreso_detalle (
                    remito_id, producto_id, cantidad, series_json, observaciones,
                    vehiculo_codigo, proyecto, instalacion
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    remito_id,
                    item.producto_id,
                    item.cantidad,
                    json.dumps(item.series, ensure_ascii=False),
                    payload.observaciones,
                    item.vehiculo_codigo,
                    item.proyecto,
                    item.instalacion,
                ),
            )

            registrar_movimiento_stock(
                conn,
                fecha=fecha,
                producto_id=item.producto_id,
                documento=numero,
                tipo="ENTRADA",
                cantidad=item.cantidad,
                responsable_legajo=payload.responsable_legajo,
                responsable_nombre=responsable_nombre,
                observaciones=payload.observaciones,
                remito_id=remito_id,
                vehiculo_codigo=item.vehiculo_codigo,
                proyecto=item.proyecto,
                instalacion=item.instalacion,
            )

            ajustar_stock_producto(conn, item.producto_id, float(item.cantidad))

        conn.commit()

        det_rows = conn.execute(
            """
            SELECT p.codigo, p.descripcion, d.cantidad, d.instalacion
            FROM remitos_ingreso_detalle d
            JOIN productos p ON p.id = d.producto_id
            WHERE d.remito_id = ?
            ORDER BY d.id
            """,
            (remito_id,),
        ).fetchall()
        ubicacion_ingreso = ""
        for r in det_rows:
            if (r["instalacion"] or "").strip():
                ubicacion_ingreso = (r["instalacion"] or "").strip()
                break
        detalle_pdf = [
            (
                str(idx),
                str(r["codigo"] or ""),
                str(r["descripcion"] or ""),
                str(r["cantidad"]),
            )
            for idx, r in enumerate(det_rows, start=1)
        ]
        pdf_path = os.path.join(DOC_ALMACEN_DIR, f"{numero}.pdf")
        generar_pdf_remito(
            pdf_path,
            f"Remito de Ingreso {numero}",
            [
                ("Fecha", fecha),
            ],
            detalle_pdf,
            [("N°", 40), ("Codigo", 85), ("Descripcion", 180), ("Cantidad", 470)],
            incluir_firmas=True,
            bloque_envio=[
                ("Proveedor", payload.proveedor or ""),
                ("Remito prov./interno", payload.nro_remito_referencia or ""),
                ("Responsable", responsable_nombre),
                ("Ubicacion", ubicacion_ingreso),
            ],
            bloque_envio_titulo="Datos de ingreso",
            observaciones_pie=payload.observaciones or "",
        )
        responsables = _obtener_destinatarios_responsables(conn, "almacen")

    _enviar_notificacion_remito(
        responsables=responsables,
        tipo="Remito de Ingreso",
        numero=numero,
        fecha=fecha,
        detalle_principal=f"Proveedor: {payload.proveedor or '-'}",
        total_items=len(det_rows),
        pdf_path=pdf_path,
    )

    return {"mensaje": "Remito de ingreso creado", "numero": numero, "id": remito_id}


@app.get("/almacen/remitos_ingreso")
def listar_remitos_ingreso():
    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT * FROM remitos_ingreso ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


@app.get("/almacen/remitos_ingreso/{remito_id}/pdf")
def pdf_remito_ingreso(remito_id: int):
    with get_sqlite_connection() as conn:
        row = conn.execute("SELECT * FROM remitos_ingreso WHERE id = ?", (remito_id,)).fetchone()
        det_rows = conn.execute(
            """
            SELECT p.codigo, p.descripcion, d.cantidad, d.instalacion
            FROM remitos_ingreso_detalle d
            JOIN productos p ON p.id = d.producto_id
            WHERE d.remito_id = ?
            ORDER BY d.id
            """,
            (remito_id,),
        ).fetchall()
    if row is None:
        return {"error": "Remito no encontrado"}

    detalle_pdf = [
        (
            str(idx),
            str(r["codigo"] or ""),
            str(r["descripcion"] or ""),
            str(r["cantidad"]),
        )
        for idx, r in enumerate(det_rows, start=1)
    ]
    ubicacion_ingreso = ""
    for r in det_rows:
        if (r["instalacion"] or "").strip():
            ubicacion_ingreso = (r["instalacion"] or "").strip()
            break

    path_pdf = os.path.join(DOC_ALMACEN_DIR, f"{row['numero']}.pdf")
    generar_pdf_remito(
        path_pdf,
        f"Remito de Ingreso {row['numero']}",
        [
            ("Fecha", row["fecha"] or ""),
        ],
        detalle_pdf,
        [("N°", 40), ("Codigo", 85), ("Descripcion", 180), ("Cantidad", 470)],
        incluir_firmas=True,
        bloque_envio=[
            ("Proveedor", row["proveedor"] or ""),
            ("Remito prov./interno", row["nro_remito_referencia"] or ""),
            ("Responsable", row["responsable_nombre"] or ""),
            ("Ubicacion", ubicacion_ingreso),
        ],
        bloque_envio_titulo="Datos de ingreso",
        observaciones_pie=row["observaciones"] or "",
    )

    if not os.path.exists(path_pdf):
        return {"error": "PDF no disponible"}
    return FileResponse(path_pdf, media_type="application/pdf", filename=os.path.basename(path_pdf))


def _estado_remito_entrega(estado: str | None):
    valor = str(estado or "AUTORIZADO").strip().upper()
    if valor in {"PENDIENTE", "AUTORIZADO", "NO_AUTORIZADO"}:
        return valor
    return "AUTORIZADO"


def _detalle_remito_entrega_rows(conn, remito_id: int):
    return conn.execute(
        """
        SELECT d.*, p.codigo, p.descripcion
        FROM remitos_entrega_detalle d
        JOIN productos p ON p.id = d.producto_id
        WHERE d.remito_id = ?
        ORDER BY d.id
        """,
        (remito_id,),
    ).fetchall()


def _generar_pdf_remito_entrega(conn, row, det_rows):
    estado = _estado_remito_entrega(row["estado_autorizacion"])
    numero = str(row["numero"] or "")
    detalle_pdf = [
        (
            str(idx),
            str(r["codigo"] or ""),
            str(r["descripcion"] or ""),
            str(r["cantidad"]),
        )
        for idx, r in enumerate(det_rows, start=1)
    ]
    sucursal_destino = ""
    for r in det_rows:
        if (r["instalacion"] or "").strip():
            sucursal_destino = (r["instalacion"] or "").strip()
            break

    datos_envio_pdf = [
        ("Razon social", row["razon_social"] or row["destinatario"] or ""),
        ("CUIT/DNI", row["cuit_dni"] or ""),
        ("Obra/Direccion", row["direccion"] or ""),
        ("Provincia", row["provincia"] or ""),
        ("Localidad", row["localidad"] or ""),
        ("Telefono", row["telefono"] or ""),
        ("Codigo postal", row["codigo_postal"] or ""),
    ]
    bloque_pie_izq = [
        ("Destinatario", row["destinatario"] or ""),
        ("Entrega", row["entrega_nombre"] or ""),
        ("Recibe", row["recibe_nombre"] or ""),
    ]
    bloque_pie_der = [
        ("Transporte", row["transporte"] or ""),
        ("Dominio", row["dominio"] or ""),
        ("Sucursal destino", sucursal_destino),
    ]

    estado_txt = {
        "PENDIENTE": "Pendiente de autorizacion",
        "AUTORIZADO": "Autorizado",
        "NO_AUTORIZADO": "No autorizado",
    }.get(estado, estado)
    aviso_estado = ""
    if estado == "PENDIENTE":
        aviso_estado = "MOVIMIENTO NO AUTORIZADO - Estado pendiente de autorizacion. Sin impacto en inventario."
    elif estado == "NO_AUTORIZADO":
        aviso_estado = "MOVIMIENTO NO AUTORIZADO."

    observaciones_parts = [x for x in [row["observaciones"] or "", aviso_estado] if str(x or "").strip()]

    campos_cabecera = [
        ("Fecha", row["fecha"] or ""),
        ("Estado", estado_txt),
    ]
    if estado == "AUTORIZADO" and (row["autorizado_por"] or "").strip():
        campos_cabecera.append(("Autorizado por", (row["autorizado_por"] or "").strip()))
    if estado == "AUTORIZADO" and (row["fecha_autorizacion"] or "").strip():
        campos_cabecera.append(("Fecha autorizacion", (row["fecha_autorizacion"] or "").strip()))

    pdf_path = os.path.join(DOC_ALMACEN_DIR, f"{numero}.pdf")
    generar_pdf_remito(
        pdf_path,
        f"Remito de Entrega {numero}",
        campos_cabecera,
        detalle_pdf,
        [("N°", 40), ("Codigo", 85), ("Detalle", 180), ("Cantidad", 470)],
        incluir_firmas=(estado == "AUTORIZADO"),
        firmas_layout="triple_entrega_recepcion",
        firma_entrega_nombre=row["entrega_nombre"] or "",
        firma_recibe_nombre=row["recibe_nombre"] or "",
        bloque_envio=datos_envio_pdf,
        bloque_destinatarios_titulo="Destinatarios",
        bloque_pie_izq=bloque_pie_izq,
        bloque_pie_der=bloque_pie_der,
        observaciones_pie=" | ".join(observaciones_parts),
    )
    return pdf_path


def _procesar_movimientos_remito_entrega(conn, row, det_rows):
    fecha = row["fecha"] or datetime.now().strftime("%Y-%m-%d")
    for d in det_rows:
        registrar_movimiento_stock(
            conn,
            fecha=fecha,
            producto_id=int(d["producto_id"]),
            documento=row["numero"],
            tipo="SALIDA",
            cantidad=float(d["cantidad"] or 0),
            responsable_legajo=row["entrega_legajo"],
            responsable_nombre=row["entrega_nombre"] or "",
            observaciones=row["observaciones"] or "",
            remito_id=int(row["id"]),
            vehiculo_codigo=d["vehiculo_codigo"] or "",
            proyecto=d["proyecto"] or "",
            instalacion=d["instalacion"] or "",
        )
        descontar_stock(conn, int(d["producto_id"]), float(d["cantidad"] or 0))


@app.post("/almacen/remitos_entrega")
def crear_remito_entrega(payload: AlmacenREPayload):
    if not payload.items:
        return {"error": "Debe indicar al menos un item"}
    if len(payload.items) > 25:
        return {"error": "La salida admite hasta 25 items"}

    fecha = payload.fecha or datetime.now().strftime("%Y-%m-%d")
    with get_sqlite_connection() as conn:
        migrar_remitos_entrega_autorizacion(conn)
        error_series = _validar_series_remito(conn, payload.items)
        if error_series:
            return {"error": error_series}
        migrar_tabla_stock(conn)
        numero = obtener_siguiente_numero(conn, "remitos_entrega", "RE")
        entrega = obtener_persona_por_legajo(conn, payload.entrega_legajo)
        recibe = obtener_persona_por_legajo(conn, payload.recibe_legajo)
        entrega_nombre = (entrega["nombre"] if entrega else payload.entrega_nombre or "").strip()
        recibe_nombre = (recibe["nombre"] if recibe else payload.recibe_nombre or "").strip()

        for item in payload.items:
            producto = conn.execute(
                "SELECT id, codigo FROM productos WHERE id = ?",
                (item.producto_id,),
            ).fetchone()
            if producto is None:
                return {"error": f"Producto inexistente: {item.producto_id}"}
            stock_disponible = obtener_stock_disponible(conn, item.producto_id)
            if stock_disponible < float(item.cantidad):
                return {
                    "error": f"Stock insuficiente para {producto['codigo']} (disponible {stock_disponible}, requerido {item.cantidad})"
                }

        cur = conn.execute(
            """
            INSERT INTO remitos_entrega (
                numero, destinatario, razon_social, cuit_dni, direccion,
                localidad, provincia, telefono, codigo_postal,
                transporte, dominio,
                entrega_legajo, entrega_nombre, recibe_legajo, recibe_nombre,
                observaciones, fecha,
                estado_autorizacion, fecha_autorizacion, autorizado_por, observaciones_autorizacion,
                raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                numero,
                payload.destinatario,
                payload.razon_social,
                payload.cuit_dni,
                payload.direccion,
                payload.localidad,
                payload.provincia,
                payload.telefono,
                payload.codigo_postal,
                payload.transporte,
                payload.dominio,
                payload.entrega_legajo,
                entrega_nombre,
                payload.recibe_legajo,
                recibe_nombre,
                payload.observaciones,
                fecha,
                "PENDIENTE",
                None,
                "",
                "",
                json.dumps(payload.model_dump(), ensure_ascii=False),
            ),
        )
        remito_id = cur.lastrowid

        for item in payload.items:
            conn.execute(
                """
                INSERT INTO remitos_entrega_detalle (
                    remito_id, producto_id, cantidad, series_json, observaciones,
                    vehiculo_codigo, proyecto, instalacion
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    remito_id,
                    item.producto_id,
                    item.cantidad,
                    json.dumps(item.series, ensure_ascii=False),
                    payload.observaciones,
                    item.vehiculo_codigo,
                    item.proyecto,
                    item.instalacion,
                ),
            )

        row = conn.execute("SELECT * FROM remitos_entrega WHERE id = ?", (remito_id,)).fetchone()
        det_rows = _detalle_remito_entrega_rows(conn, remito_id)
        pdf_path = _generar_pdf_remito_entrega(conn, row, det_rows)
        responsables = _obtener_destinatarios_responsables(conn, "almacen")
        conn.commit()

    _enviar_notificacion_remito(
        responsables=responsables,
        tipo="Remito de Entrega",
        numero=numero,
        fecha=fecha,
        detalle_principal=f"Destinatario: {payload.destinatario or '-'}",
        total_items=len(det_rows),
        pdf_path=pdf_path,
    )

    return {"mensaje": "Remito de entrega registrado en estado PENDIENTE", "numero": numero, "id": remito_id, "estado_autorizacion": "PENDIENTE"}


@app.get("/almacen/remitos_entrega")
def listar_remitos_entrega():
    with get_sqlite_connection() as conn:
        migrar_remitos_entrega_autorizacion(conn)
        rows = conn.execute("SELECT * FROM remitos_entrega ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


@app.get("/almacen/remitos_entrega/pendientes")
def listar_remitos_entrega_pendientes():
    with get_sqlite_connection() as conn:
        migrar_remitos_entrega_autorizacion(conn)
        rows = conn.execute(
            """
            SELECT r.id, r.numero, r.fecha, r.destinatario, r.observaciones,
                   COUNT(d.id) AS total_items,
                   COALESCE(SUM(d.cantidad), 0) AS cantidad_total
            FROM remitos_entrega r
            LEFT JOIN remitos_entrega_detalle d ON d.remito_id = r.id
            WHERE UPPER(COALESCE(r.estado_autorizacion, 'AUTORIZADO')) = 'PENDIENTE'
            GROUP BY r.id, r.numero, r.fecha, r.destinatario, r.observaciones
            ORDER BY r.id DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/almacen/remitos_entrega/{remito_id}/autorizar")
def autorizar_remito_entrega(remito_id: int, payload: AlmacenAutorizacionREPayload):
    with get_sqlite_connection() as conn:
        migrar_remitos_entrega_autorizacion(conn)
        row = conn.execute("SELECT * FROM remitos_entrega WHERE id = ?", (remito_id,)).fetchone()
        if row is None:
            return {"error": "Remito no encontrado"}

        estado = _estado_remito_entrega(row["estado_autorizacion"])
        if estado == "AUTORIZADO":
            return {"mensaje": "El remito ya esta autorizado", "estado_autorizacion": "AUTORIZADO"}
        if estado == "NO_AUTORIZADO":
            return {"error": "El remito fue marcado como NO AUTORIZADO"}

        det_rows = _detalle_remito_entrega_rows(conn, remito_id)
        for d in det_rows:
            stock_disponible = obtener_stock_disponible(conn, int(d["producto_id"]), excluir_remito_id=remito_id)
            if stock_disponible < float(d["cantidad"] or 0):
                return {
                    "error": f"Stock insuficiente para {d['codigo']} (disponible {stock_disponible}, requerido {d['cantidad']})"
                }

        _procesar_movimientos_remito_entrega(conn, row, det_rows)
        conn.execute(
            """
            UPDATE remitos_entrega
               SET estado_autorizacion = 'AUTORIZADO',
                   fecha_autorizacion = ?,
                   autorizado_por = ?,
                   observaciones_autorizacion = ?
             WHERE id = ?
            """,
            (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                (payload.autorizado_por or "").strip(),
                (payload.observaciones or "").strip(),
                remito_id,
            ),
        )

        row_new = conn.execute("SELECT * FROM remitos_entrega WHERE id = ?", (remito_id,)).fetchone()
        _generar_pdf_remito_entrega(conn, row_new, det_rows)
        conn.commit()

    return {"mensaje": "Remito autorizado y movimiento ejecutado", "estado_autorizacion": "AUTORIZADO"}


@app.post("/almacen/remitos_entrega/{remito_id}/no_autorizar")
def no_autorizar_remito_entrega(remito_id: int, payload: AlmacenAutorizacionREPayload):
    with get_sqlite_connection() as conn:
        migrar_remitos_entrega_autorizacion(conn)
        row = conn.execute("SELECT * FROM remitos_entrega WHERE id = ?", (remito_id,)).fetchone()
        if row is None:
            return {"error": "Remito no encontrado"}

        estado = _estado_remito_entrega(row["estado_autorizacion"])
        if estado == "AUTORIZADO":
            return {"error": "El remito ya fue autorizado y ejecutado"}

        conn.execute(
            """
            UPDATE remitos_entrega
               SET estado_autorizacion = 'NO_AUTORIZADO',
                   fecha_autorizacion = ?,
                   autorizado_por = ?,
                   observaciones_autorizacion = ?
             WHERE id = ?
            """,
            (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                (payload.autorizado_por or "").strip(),
                (payload.observaciones or "").strip(),
                remito_id,
            ),
        )
        row_new = conn.execute("SELECT * FROM remitos_entrega WHERE id = ?", (remito_id,)).fetchone()
        det_rows = _detalle_remito_entrega_rows(conn, remito_id)
        _generar_pdf_remito_entrega(conn, row_new, det_rows)
        conn.commit()

    return {"mensaje": "Remito marcado como NO AUTORIZADO", "estado_autorizacion": "NO_AUTORIZADO"}


@app.get("/almacen/remitos_entrega/{remito_id}/pdf")
def pdf_remito_entrega(remito_id: int):
    with get_sqlite_connection() as conn:
        migrar_remitos_entrega_autorizacion(conn)
        row = conn.execute("SELECT * FROM remitos_entrega WHERE id = ?", (remito_id,)).fetchone()
        if row is None:
            return {"error": "Remito no encontrado"}
        det_rows = _detalle_remito_entrega_rows(conn, remito_id)
        path_pdf = _generar_pdf_remito_entrega(conn, row, det_rows)
    if not os.path.exists(path_pdf):
        return {"error": "PDF no disponible"}
    return FileResponse(path_pdf, media_type="application/pdf", filename=os.path.basename(path_pdf))


@app.get("/almacen/movimientos")
def listar_movimientos_almacen(
    fecha_desde: str = "",
    fecha_hasta: str = "",
    producto_id: int | None = Query(default=None),
    tipo: str = "",
):
    tipo = (tipo or "").strip().upper()
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT m.*, p.codigo AS producto_codigo, p.descripcion AS producto_descripcion
            FROM movimientos_stock m
            JOIN productos p ON p.id = m.producto_id
            WHERE (? = '' OR m.fecha >= ?)
              AND (? = '' OR m.fecha <= ?)
              AND (? IS NULL OR m.producto_id = ?)
              AND (? = '' OR UPPER(m.tipo) = ?)
            ORDER BY m.id DESC
            LIMIT 1000
            """,
            (fecha_desde, fecha_desde, fecha_hasta, fecha_hasta, producto_id, producto_id, tipo, tipo),
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/almacen/dashboard_data")
def dashboard_almacen_data():
    with get_sqlite_connection() as conn:
        total_productos = conn.execute("SELECT COUNT(*) AS total FROM productos").fetchone()["total"]
        productos_activos = total_productos

        stock_rows = conn.execute(
            "SELECT id, punto_reposicion FROM productos"
        ).fetchall()
        sin_stock = 0
        stock_critico = 0
        for r in stock_rows:
            stock_actual = obtener_stock_actual(conn, r["id"])
            if stock_actual <= 0:
                sin_stock += 1
            if stock_actual <= float(r["punto_reposicion"] or 0):
                stock_critico += 1

        productos_por_categoria = conn.execute(
            """
            SELECT c.nombre, COUNT(*) AS total
            FROM productos p
            LEFT JOIN categorias c ON c.id = p.categoria_id
            GROUP BY c.nombre
            ORDER BY total DESC
            """
        ).fetchall()

        mov_mensuales = conn.execute(
            """
            SELECT SUBSTR(COALESCE(fecha, ''), 1, 7) AS mes, COUNT(*) AS total
            FROM movimientos_stock
            WHERE SUBSTR(COALESCE(fecha, ''), 1, 7) <> ''
            GROUP BY SUBSTR(COALESCE(fecha, ''), 1, 7)
            ORDER BY mes DESC
            LIMIT 12
            """
        ).fetchall()

        stock_por_ubicacion_raw = conn.execute(
            """
            SELECT p.id, u.ruta AS ubicacion
            FROM productos p
            LEFT JOIN ubicaciones u ON u.id = p.ubicacion_id
            """
        ).fetchall()
        acumulado = {}
        for r in stock_por_ubicacion_raw:
            key = r["ubicacion"] or "Sin ubicacion"
            acumulado[key] = acumulado.get(key, 0.0) + obtener_stock_actual(conn, r["id"])
        stock_por_ubicacion = [{"nombre": k, "total": v} for k, v in acumulado.items()]

        ultimos_mov = conn.execute(
            """
            SELECT m.fecha, m.documento, m.tipo, m.cantidad, m.responsable_nombre,
                   p.codigo AS producto_codigo, p.descripcion AS producto_descripcion
            FROM movimientos_stock m
            JOIN productos p ON p.id = m.producto_id
            ORDER BY m.id DESC
            LIMIT 25
            """
        ).fetchall()

    return {
        "total_productos": total_productos,
        "productos_activos": productos_activos,
        "stock_critico": stock_critico,
        "sin_stock": sin_stock,
        "productos_por_categoria": [dict(r) for r in productos_por_categoria],
        "movimientos_mensuales": [dict(r) for r in reversed(mov_mensuales)],
        "stock_por_ubicacion": stock_por_ubicacion,
        "ultimos_movimientos": [dict(r) for r in ultimos_mov],
    }


@app.post("/almacen/inventarios")
def crear_inventario(payload: AlmacenInventarioPayload):
    with get_sqlite_connection() as conn:
        numero = obtener_siguiente_numero(conn, "inventarios", "INV")
        fecha = datetime.now().strftime("%Y-%m-%d")
        responsable = obtener_persona_por_legajo(conn, payload.responsable_legajo)
        responsable_nombre = responsable["nombre"] if responsable else ""

        cur = conn.execute(
            """
            INSERT INTO inventarios (
                numero, fecha, estado, responsable_legajo, responsable_nombre,
                observaciones, raw_json
            ) VALUES (?, ?, 'PENDIENTE', ?, ?, ?, ?)
            """,
            (
                numero,
                fecha,
                payload.responsable_legajo,
                responsable_nombre,
                payload.observaciones,
                json.dumps(payload.model_dump(), ensure_ascii=False),
            ),
        )
        inventario_id = cur.lastrowid

        productos = conn.execute("SELECT id FROM productos ORDER BY codigo").fetchall()
        for p in productos:
            stock_sistema = obtener_stock_actual(conn, p["id"])
            conn.execute(
                """
                INSERT INTO inventarios_detalle (
                    inventario_id, producto_id, stock_sistema, estado
                ) VALUES (?, ?, ?, 'PENDIENTE')
                """,
                (inventario_id, p["id"], stock_sistema),
            )

        conn.commit()

    return {"mensaje": "Inventario generado", "id": inventario_id, "numero": numero}


@app.get("/almacen/inventarios")
def listar_inventarios():
    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT * FROM inventarios ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


@app.get("/almacen/inventarios/{inventario_id}/detalle")
def detalle_inventario(inventario_id: int):
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT d.*, p.codigo AS producto_codigo, p.descripcion AS producto_descripcion
            FROM inventarios_detalle d
            JOIN productos p ON p.id = d.producto_id
            WHERE d.inventario_id = ?
            ORDER BY p.codigo
            """,
            (inventario_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.put("/almacen/inventarios/detalle/{detalle_id}")
def registrar_conteo_inventario(detalle_id: int, payload: AlmacenConteoPayload):
    with get_sqlite_connection() as conn:
        row = conn.execute(
            "SELECT * FROM inventarios_detalle WHERE id = ?",
            (detalle_id,),
        ).fetchone()
        if row is None:
            return {"error": "Detalle de inventario inexistente"}

        diferencia = float(payload.stock_fisico) - float(row["stock_sistema"] or 0)
        estado = "OK" if abs(diferencia) < 1e-9 else "CON_DIFERENCIA"
        conn.execute(
            """
            UPDATE inventarios_detalle
               SET stock_fisico = ?,
                   diferencia = ?,
                   estado = ?,
                   observaciones = ?
             WHERE id = ?
            """,
            (payload.stock_fisico, diferencia, estado, payload.observaciones, detalle_id),
        )

        if abs(diferencia) > 1e-9:
            inv_row = conn.execute(
                "SELECT id, responsable_legajo, responsable_nombre FROM inventarios WHERE id = ?",
                (row["inventario_id"],),
            ).fetchone()
            ajuste_existente = conn.execute(
                "SELECT id FROM ajustes_stock WHERE inventario_detalle_id = ?",
                (detalle_id,),
            ).fetchone()
            if ajuste_existente is None:
                conn.execute(
                    """
                    INSERT INTO ajustes_stock (
                        inventario_id, inventario_detalle_id, producto_id,
                        cantidad_ajuste, estado,
                        solicitado_por_legajo, solicitado_por_nombre,
                        fecha_solicitud, observaciones, raw_json
                    ) VALUES (?, ?, ?, ?, 'PENDIENTE_APROBACION', ?, ?, ?, ?, ?)
                    """,
                    (
                        row["inventario_id"],
                        detalle_id,
                        row["producto_id"],
                        diferencia,
                        inv_row["responsable_legajo"] if inv_row else None,
                        inv_row["responsable_nombre"] if inv_row else "",
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        payload.observaciones,
                        json.dumps(
                            {
                                "detalle_id": detalle_id,
                                "stock_sistema": row["stock_sistema"],
                                "stock_fisico": payload.stock_fisico,
                                "diferencia": diferencia,
                            },
                            ensure_ascii=False,
                        ),
                    ),
                )

        conn.commit()
    return {"mensaje": "Conteo guardado", "diferencia": diferencia, "estado": estado}


@app.get("/almacen/ajustes")
def listar_ajustes_almacen():
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT a.*, p.codigo AS producto_codigo, p.descripcion AS producto_descripcion
            FROM ajustes_stock a
            JOIN productos p ON p.id = a.producto_id
            ORDER BY a.id DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/almacen/roles")
def listar_roles_almacen():
    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT * FROM roles_almacen ORDER BY nombre").fetchall()
    return [dict(r) for r in rows]


@app.post("/almacen/roles")
def crear_rol_almacen(payload: AlmacenRolPayload):
    nombre = (payload.nombre or "").strip()
    if not nombre:
        return {"error": "Nombre requerido"}
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO roles_almacen (nombre, permisos_json, activo) VALUES (?, ?, 1)",
            (nombre, payload.permisos_json or "{}"),
        )
        conn.commit()
    return {"mensaje": "Rol creado"}


@app.post("/almacen/roles/asignar")
def asignar_rol_almacen(payload: AlmacenAsignacionRolPayload):
    with get_sqlite_connection() as conn:
        persona = conn.execute("SELECT 1 FROM personal WHERE legajo = ?", (payload.legajo,)).fetchone()
        rol = conn.execute("SELECT 1 FROM roles_almacen WHERE id = ?", (payload.rol_id,)).fetchone()
        if persona is None:
            return {"error": "Legajo inexistente"}
        if rol is None:
            return {"error": "Rol inexistente"}
        conn.execute(
            "INSERT OR IGNORE INTO personal_roles_almacen (legajo, rol_id) VALUES (?, ?)",
            (payload.legajo, payload.rol_id),
        )
        conn.commit()
    return {"mensaje": "Rol asignado"}


# -------- ALMACEN V2 (Tomos I-IV) --------


ALMACEN_V2_CATALOGOS = {
    "categorias": "categorias",
    "familias": "familias",
    "marcas": "marcas",
    "modelos": "modelos",
    "unidades": "unidades_medida",
    "ubicaciones": "ubicaciones",
    "proyectos": "proyectos",
    "instalaciones": "instalaciones",
}

TIPOS_DOCUMENTO_VALIDOS = {"RI", "RE", "RD", "RT", "AJ", "INV"}


class CatalogoV2Payload(BaseModel):
    nombre: str
    codigo: str | None = None
    descripcion: str | None = None
    activo: int = 1
    id_categoria: int | None = None
    id_marca: int | None = None
    id_proyecto: int | None = None
    cliente: str | None = None
    id_padre: int | None = None
    abreviatura: str | None = None


class ProductoV2Payload(BaseModel):
    codigo: str
    descripcion: str
    id_categoria: int | None = None
    id_familia: int | None = None
    id_marca: int | None = None
    id_modelo: int | None = None
    id_unidad: int | None = None
    id_ubicacion: int | None = None
    tipo_control: str = "CONSUMIBLE"   # SERIALIZADO: cada unidad lleva N.º de serie en ingresos y salidas
    stock_ingreso: float = 0           # en desuso: se acepta por compatibilidad y se ignora
    punto_reposicion: float = 0
    observaciones: str = ""


class PuntoReposicionItem(BaseModel):
    id: int
    punto_reposicion: float


class PuntoReposicionLotePayload(BaseModel):
    items: list[PuntoReposicionItem]


class CatalogoV2EdicionPayload(BaseModel):
    nombre: str | None = None
    activo: int | None = None


class CatalogoV2UnificarPayload(BaseModel):
    origen_ids: list[int]
    destino_id: int


def _tipo_control_producto(valor) -> str:
    return "SERIALIZADO" if str(valor or "").strip().upper() == "SERIALIZADO" else "CONSUMIBLE"


def _validar_series_remito(conn, items):
    """Productos serializados: la cantidad debe ser entera y coincidir con los N.º de serie (sin repetir)."""
    for item in items:
        fila = conn.execute("SELECT codigo, tipo_control FROM productos WHERE id = ?", (item.producto_id,)).fetchone()
        if fila is None or _tipo_control_producto(fila["tipo_control"]) != "SERIALIZADO":
            continue
        series = [str(s).strip() for s in (item.series or []) if str(s).strip()]
        if len({s.lower() for s in series}) != len(series):
            return f"N.º de serie repetido en {fila['codigo']}"
        cantidad = float(item.cantidad or 0)
        if cantidad != int(cantidad) or len(series) != int(cantidad):
            return f"{fila['codigo']} requiere un N.º de serie por unidad (cantidad {cantidad:g}, series {len(series)})"
    return None


class DocumentoDetalleV2Payload(BaseModel):
    id_producto: int | None = None
    cantidad: float = 0
    id_vehiculo: str | None = None
    id_proyecto: int | None = None
    id_instalacion: int | None = None
    observaciones: str = ""


class DocumentoV2Payload(BaseModel):
    tipo: str
    fecha: str | None = None
    responsable: str | None = None
    observaciones: str = ""
    detalles: list[DocumentoDetalleV2Payload]


class InventarioConteoV2Payload(BaseModel):
    stock_fisico: float
    observaciones: str = ""


def fecha_actual_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def numero_documento_v2(conn, tipo: str):
    prefijo = tipo.upper()
    rows = conn.execute("SELECT numero FROM documentos WHERE tipo = ?", (prefijo,)).fetchall()
    max_num = 0
    for r in rows:
        nro = str(r["numero"] or "")
        if nro.startswith(f"{prefijo}-"):
            try:
                max_num = max(max_num, int(nro.split("-")[1]))
            except Exception:
                pass
    return f"{prefijo}-{max_num + 1:06d}"


def stock_actual_v2(conn, id_producto: int):
    row = conn.execute(
        "SELECT stock_nuevo FROM movimientos WHERE id_producto = ? ORDER BY id DESC LIMIT 1",
        (id_producto,),
    ).fetchone()
    return float(row["stock_nuevo"] or 0) if row else 0.0


def auditar_v2(conn, usuario: str | None, accion: str, tabla: str, registro: int | None, anterior=None, nuevo=None):
    conn.execute(
        """
        INSERT INTO auditoria (fecha, usuario, accion, tabla, registro, valor_anterior, valor_nuevo)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            fecha_actual_iso(),
            usuario,
            accion,
            tabla,
            registro,
            json.dumps(anterior, ensure_ascii=False) if anterior is not None else None,
            json.dumps(nuevo, ensure_ascii=False) if nuevo is not None else None,
        ),
    )


def producto_v2_por_id(conn, id_producto: int):
    return conn.execute("SELECT * FROM productos WHERE id = ?", (id_producto,)).fetchone()


def movimiento_v2_registrar(
    conn,
    *,
    tipo: str,
    documento: str,
    id_documento: int | None,
    id_producto: int | None,
    cantidad: float,
    id_personal: str | None,
    id_vehiculo: str | None,
    id_proyecto: int | None,
    id_instalacion: int | None,
    observaciones: str,
):
    stock_anterior = 0.0
    stock_nuevo = 0.0
    if id_producto is not None:
        stock_anterior = stock_actual_v2(conn, id_producto)
        if tipo in {"RI", "RD"}:
            stock_nuevo = stock_anterior + float(cantidad)
        elif tipo in {"RE", "RT"}:
            stock_nuevo = stock_anterior - float(cantidad)
        elif tipo in {"AJ", "INV"}:
            stock_nuevo = stock_anterior + float(cantidad)
        else:
            stock_nuevo = stock_anterior

    cur = conn.execute(
        """
        INSERT INTO movimientos (
            fecha, tipo, documento, id_documento, id_producto,
            cantidad, stock_anterior, stock_nuevo,
            id_personal, id_vehiculo, id_proyecto, id_instalacion,
            observaciones, raw_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            fecha_actual_iso(),
            tipo,
            documento,
            id_documento,
            id_producto,
            cantidad,
            stock_anterior,
            stock_nuevo,
            id_personal,
            id_vehiculo,
            id_proyecto,
            id_instalacion,
            observaciones,
            json.dumps(
                {
                    "tipo": tipo,
                    "documento": documento,
                    "id_producto": id_producto,
                    "cantidad": cantidad,
                    "stock_anterior": stock_anterior,
                    "stock_nuevo": stock_nuevo,
                },
                ensure_ascii=False,
            ),
        ),
    )

    if id_producto is not None:
        conn.execute(
            """
            INSERT INTO stock_consumibles (id_producto, stock_actual, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(id_producto) DO UPDATE SET
                stock_actual = excluded.stock_actual,
                updated_at = excluded.updated_at
            """,
            (id_producto, stock_nuevo, fecha_actual_iso()),
        )

    return cur.lastrowid, stock_anterior, stock_nuevo


@app.get("/almacen/v2/dashboard")
def dashboard_almacen_v2(top_n: int = Query(default=10, ge=1, le=50)):
    mes_actual = datetime.now().strftime("%Y-%m")
    with get_sqlite_connection() as conn:
        total_productos = conn.execute("SELECT COUNT(*) AS n FROM productos").fetchone()["n"]
        total_consumibles = total_productos
        stock_base = conn.execute(
            """
            SELECT
                p.id,
                COALESCE(s.stock_actual, 0) AS stock_actual,
                COALESCE(p.punto_reposicion, 0) AS punto_reposicion
            FROM productos p
            LEFT JOIN stock s ON s.producto_id = p.id
            """
        ).fetchall()
        stock_critico = sum(
            1
            for r in stock_base
            if float(r["stock_actual"] or 0) > 0 and float(r["stock_actual"] or 0) <= float(r["punto_reposicion"] or 0)
        )
        sin_stock = sum(1 for r in stock_base if float(r["stock_actual"] or 0) <= 0)

        ingresos_mes = conn.execute(
            """
            SELECT COALESCE(SUM(cantidad), 0) AS total
            FROM movimientos_stock
            WHERE SUBSTR(COALESCE(fecha, ''), 1, 7) = ?
              AND UPPER(tipo) = 'ENTRADA'
            """,
            (mes_actual,),
        ).fetchone()["total"]
        entregas_mes = conn.execute(
            """
            SELECT COALESCE(SUM(cantidad), 0) AS total
            FROM movimientos_stock
            WHERE SUBSTR(COALESCE(fecha, ''), 1, 7) = ?
              AND UPPER(tipo) = 'SALIDA'
            """,
            (mes_actual,),
        ).fetchone()["total"]

        movimientos_mensuales = conn.execute(
            """
            SELECT
                SUBSTR(COALESCE(fecha, ''), 1, 7) AS mes,
                COALESCE(SUM(CASE WHEN UPPER(tipo) = 'ENTRADA' THEN cantidad ELSE 0 END), 0) AS ingresos,
                COALESCE(SUM(CASE WHEN UPPER(tipo) = 'SALIDA' THEN cantidad ELSE 0 END), 0) AS entregas
            FROM movimientos_stock
            WHERE SUBSTR(COALESCE(fecha, ''), 1, 7) <> ''
            GROUP BY SUBSTR(COALESCE(fecha, ''), 1, 7)
            ORDER BY mes DESC
            LIMIT 12
            """
        ).fetchall()
        por_categoria = conn.execute(
            """
            SELECT
                COALESCE(c.nombre, 'Sin categoria') AS categoria,
                COALESCE(SUM(COALESCE(s.stock_actual, 0)), 0) AS total,
                COUNT(*) AS productos,
                SUM(CASE WHEN COALESCE(s.stock_actual, 0) > 0 THEN 1 ELSE 0 END) AS con_stock
            FROM productos p
            LEFT JOIN categorias c ON c.id = p.categoria_id
            LEFT JOIN stock s ON s.producto_id = p.id
            GROUP BY COALESCE(c.nombre, 'Sin categoria')
            ORDER BY productos DESC, categoria ASC
            """
        ).fetchall()

        # Destino tal como quedo registrado en el remito de salida ("Obra o Direccion");
        # si falta, el proyecto del movimiento. Sin limite para que la suma coincida con las salidas.
        consumo_por_centro_costos = conn.execute(
            """
            SELECT
                COALESCE(NULLIF(TRIM(r.direccion), ''), NULLIF(TRIM(m.proyecto), ''), 'Sin centro de costos') AS centro_costos,
                COALESCE(SUM(m.cantidad), 0) AS total,
                COUNT(DISTINCT m.remito_id) AS remitos
            FROM movimientos_stock m
            LEFT JOIN remitos_entrega r ON r.id = m.remito_id
            WHERE UPPER(m.tipo) = 'SALIDA'
            GROUP BY COALESCE(NULLIF(TRIM(r.direccion), ''), NULLIF(TRIM(m.proyecto), ''), 'Sin centro de costos')
            ORDER BY total DESC, centro_costos ASC
            """
        ).fetchall()

        top_materiales = conn.execute(
            """
            SELECT
                p.codigo,
                p.descripcion,
                COALESCE(SUM(m.cantidad), 0) AS total
            FROM movimientos_stock m
            JOIN productos p ON p.id = m.producto_id
            WHERE UPPER(m.tipo) = 'SALIDA'
            GROUP BY p.id
            ORDER BY total DESC, p.codigo ASC
            LIMIT ?
            """,
            (top_n,),
        ).fetchall()

        alertas_criticas = conn.execute(
            """
            SELECT
                p.codigo,
                p.descripcion,
                COALESCE(c.nombre, 'Sin categoria') AS categoria,
                COALESCE(u.ruta, 'Sin ubicacion') AS ubicacion,
                COALESCE(s.stock_actual, 0) AS stock_actual,
                COALESCE(p.punto_reposicion, 0) AS punto_reposicion
            FROM productos p
            LEFT JOIN categorias c ON c.id = p.categoria_id
            LEFT JOIN ubicaciones u ON u.id = p.ubicacion_id
            LEFT JOIN stock s ON s.producto_id = p.id
            WHERE COALESCE(s.stock_actual, 0) > 0
              AND COALESCE(s.stock_actual, 0) <= COALESCE(p.punto_reposicion, 0)
            ORDER BY (COALESCE(p.punto_reposicion, 0) - COALESCE(s.stock_actual, 0)) DESC, p.codigo ASC
            LIMIT 10
            """
        ).fetchall()

        sin_stock_items = conn.execute(
            """
            SELECT
                p.codigo,
                p.descripcion,
                COALESCE(c.nombre, 'Sin categoria') AS categoria,
                COALESCE(u.ruta, 'Sin ubicacion') AS ubicacion,
                COALESCE(s.stock_actual, 0) AS stock_actual,
                COALESCE(p.punto_reposicion, 0) AS punto_reposicion
            FROM productos p
            LEFT JOIN categorias c ON c.id = p.categoria_id
            LEFT JOIN ubicaciones u ON u.id = p.ubicacion_id
            LEFT JOIN stock s ON s.producto_id = p.id
            WHERE COALESCE(s.stock_actual, 0) <= 0
            ORDER BY p.codigo ASC
            LIMIT 10
            """
        ).fetchall()
    return {
        "total_productos": total_productos,
        "total_consumibles": total_consumibles,
        "ingresos_mes": ingresos_mes,
        "entregas_mes": entregas_mes,
        "stock_critico": stock_critico,
        "sin_stock": sin_stock,
        "movimientos_mensuales": [dict(r) for r in movimientos_mensuales],
        "stock_por_categoria": [dict(r) for r in por_categoria],
        "consumo_por_centro_costos": [dict(r) for r in consumo_por_centro_costos],
        "top_materiales": [dict(r) for r in top_materiales],
        "alertas_criticas": [dict(r) for r in alertas_criticas],
        "sin_stock_items": [dict(r) for r in sin_stock_items],
    }


# Columna de productos que referencia a cada catálogo (los demás catálogos no tienen productos asociados).
ALMACEN_V2_CATALOGO_COLUMNA_PRODUCTO = {
    "categorias": "categoria_id",
    "familias": "id_familia",
    "marcas": "id_marca",
    "modelos": "id_modelo",
    "unidades": "COALESCE(id_unidad, unidad_medida_id)",
    "ubicaciones": "ubicacion_id",
}
# Nombre cacheado en la tabla stock (se mantiene en línea al renombrar o unificar).
ALMACEN_V2_CATALOGO_CACHE_STOCK = {
    "familias": ("id_familia", "familia_nombre"),
    "marcas": ("id_marca", "marca_nombre"),
    "modelos": ("id_modelo", "modelo_nombre"),
    "unidades": ("id_unidad", "unidad_nombre"),
}


def _productos_por_catalogo(conn, tipo: str) -> dict:
    columna = ALMACEN_V2_CATALOGO_COLUMNA_PRODUCTO.get(tipo)
    if not columna:
        return {}
    rows = conn.execute(f"SELECT {columna} AS k, COUNT(*) AS n FROM productos WHERE {columna} IS NOT NULL GROUP BY {columna}").fetchall()
    return {int(r["k"]): int(r["n"]) for r in rows if r["k"] is not None}


def _columnas_tabla(conn, tabla: str) -> set:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({tabla})").fetchall()}


@app.get("/almacen/v2/catalogos/{tipo}")
def listar_catalogo_v2(tipo: str):
    tabla = ALMACEN_V2_CATALOGOS.get(tipo)
    if not tabla:
        return {"error": "Catalogo no soportado"}
    with get_sqlite_connection() as conn:
        rows = conn.execute(f"SELECT * FROM {tabla} ORDER BY id DESC").fetchall()
        usos = _productos_por_catalogo(conn, tipo)
    out = []
    for r in rows:
        item = dict(r)
        item["productos"] = usos.get(int(item["id"]), 0)
        out.append(item)
    return out


@app.put("/almacen/v2/catalogos/{tipo}/{item_id}")
def editar_catalogo_v2(tipo: str, item_id: int, payload: CatalogoV2EdicionPayload, request: Request):
    _requiere_panel(request, "almacen", "catalogos")
    tabla = ALMACEN_V2_CATALOGOS.get(tipo)
    if not tabla:
        return {"error": "Catalogo no soportado"}
    with get_sqlite_connection() as conn:
        prev = conn.execute(f"SELECT * FROM {tabla} WHERE id = ?", (item_id,)).fetchone()
        if prev is None:
            return {"error": "Registro inexistente"}
        columnas = _columnas_tabla(conn, tabla)
        cambios = {}
        if payload.nombre is not None:
            nombre = " ".join(payload.nombre.split())
            if not nombre:
                return {"error": "El nombre es obligatorio"}
            clave = _clave_catalogo(nombre)
            for r in conn.execute(f"SELECT id, nombre FROM {tabla} WHERE id <> ?", (item_id,)).fetchall():
                if _clave_catalogo(r["nombre"]) == clave:
                    return {"error": f"Ya existe «{r['nombre']}». Usá «Unificar» para juntarlos."}
            cambios["nombre"] = nombre
            if tabla == "ubicaciones" and "ruta" in columnas and (prev["ruta"] or "") in ("", prev["nombre"]):
                cambios["ruta"] = nombre
        if payload.activo is not None:
            if "activo" not in columnas:
                return {"error": "Este catálogo no se puede desactivar"}
            cambios["activo"] = 1 if payload.activo else 0
        if not cambios:
            return {"error": "No hay cambios para guardar"}
        conn.execute(
            f"UPDATE {tabla} SET {', '.join(f'{k} = ?' for k in cambios)} WHERE id = ?",
            (*cambios.values(), item_id),
        )
        cache = ALMACEN_V2_CATALOGO_CACHE_STOCK.get(tipo)
        if cache and "nombre" in cambios:
            conn.execute(f"UPDATE stock SET {cache[1]} = ? WHERE {cache[0]} = ?", (cambios["nombre"], item_id))
        auditar_v2(conn, None, "UPDATE", tabla, item_id, dict(prev), cambios)
        conn.commit()
    return {"mensaje": "Registro actualizado"}


@app.post("/almacen/v2/catalogos/{tipo}/unificar")
def unificar_catalogo_v2(tipo: str, payload: CatalogoV2UnificarPayload, request: Request):
    """Pasa los productos de los registros de origen al de destino y borra los de origen."""
    _requiere_panel(request, "almacen", "catalogos")
    tabla = ALMACEN_V2_CATALOGOS.get(tipo)
    columna = ALMACEN_V2_CATALOGO_COLUMNA_PRODUCTO.get(tipo)
    if not tabla or not columna:
        return {"error": "Este catálogo no se puede unificar"}
    origenes = sorted({int(x) for x in payload.origen_ids if int(x) != int(payload.destino_id)})
    if not origenes:
        return {"error": "Elegí al menos un registro distinto del destino"}
    with get_sqlite_connection() as conn:
        destino = conn.execute(f"SELECT * FROM {tabla} WHERE id = ?", (payload.destino_id,)).fetchone()
        if destino is None:
            return {"error": "El registro de destino no existe"}
        previos = conn.execute(
            f"SELECT * FROM {tabla} WHERE id IN ({','.join('?' * len(origenes))})", origenes
        ).fetchall()
        if len(previos) != len(origenes):
            return {"error": "Algún registro de origen ya no existe"}
        marcas_q = ",".join("?" * len(origenes))
        columnas_prod = ["id_unidad", "unidad_medida_id"] if tipo == "unidades" else [columna]
        movidos = conn.execute(
            f"SELECT COUNT(*) FROM productos WHERE {columna} IN ({marcas_q})", origenes
        ).fetchone()[0]
        for col in columnas_prod:
            conn.execute(f"UPDATE productos SET {col} = ? WHERE {col} IN ({marcas_q})", (payload.destino_id, *origenes))
        if tipo == "marcas":
            conn.execute(f"UPDATE modelos SET id_marca = ? WHERE id_marca IN ({marcas_q})", (payload.destino_id, *origenes))
        if tipo == "ubicaciones":
            conn.execute(f"UPDATE stock SET id_ubicacion = ? WHERE id_ubicacion IN ({marcas_q})", (payload.destino_id, *origenes))
        cache = ALMACEN_V2_CATALOGO_CACHE_STOCK.get(tipo)
        if cache:
            conn.execute(
                f"UPDATE stock SET {cache[0]} = ?, {cache[1]} = ? WHERE {cache[0]} IN ({marcas_q})",
                (payload.destino_id, destino["nombre"], *origenes),
            )
        conn.execute(f"DELETE FROM {tabla} WHERE id IN ({marcas_q})", origenes)
        for prev in previos:
            auditar_v2(conn, None, "MERGE", tabla, prev["id"], dict(prev), {"destino_id": payload.destino_id})
        conn.commit()
    return {"mensaje": f"Unificados en «{destino['nombre']}»", "productos": movidos, "eliminados": len(origenes)}


@app.post("/almacen/v2/catalogos/{tipo}")
def crear_catalogo_v2(tipo: str, payload: CatalogoV2Payload):
    tabla = ALMACEN_V2_CATALOGOS.get(tipo)
    if not tabla:
        return {"error": "Catalogo no soportado"}
    try:
        with get_sqlite_connection() as conn:
            if tabla == "categorias":
                cur = conn.execute("INSERT INTO categorias (nombre) VALUES (?)", (payload.nombre,))
            elif tabla == "familias":
                cur = conn.execute("INSERT INTO familias (nombre) VALUES (?)", (payload.nombre,))
            elif tabla == "modelos":
                cur = conn.execute(
                    "INSERT INTO modelos (id_marca, nombre, descripcion, activo) VALUES (?, ?, ?, ?)",
                    (payload.id_marca, payload.nombre, payload.descripcion, 1 if payload.activo else 0),
                )
            elif tabla == "proyectos":
                cur = conn.execute(
                    "INSERT INTO proyectos (codigo, nombre, cliente, activo) VALUES (?, ?, ?, ?)",
                    (payload.codigo or payload.nombre[:8].upper(), payload.nombre, payload.cliente, 1 if payload.activo else 0),
                )
            elif tabla == "instalaciones":
                cur = conn.execute(
                    "INSERT INTO instalaciones (id_proyecto, codigo, nombre, activo) VALUES (?, ?, ?, ?)",
                    (payload.id_proyecto, payload.codigo or payload.nombre[:6].upper(), payload.nombre, 1 if payload.activo else 0),
                )
            elif tabla == "ubicaciones":
                cur = conn.execute(
                    "INSERT INTO ubicaciones (parent_id, nombre, ruta, activo) VALUES (?, ?, ?, ?)",
                    (payload.id_padre, payload.nombre, payload.nombre, 1 if payload.activo else 0),
                )
            elif tabla == "unidades_medida":
                cur = conn.execute(
                    "INSERT INTO unidades_medida (nombre, activo) VALUES (?, ?)",
                    (payload.nombre, 1 if payload.activo else 0),
                )
            else:
                cur = conn.execute(
                    f"INSERT INTO {tabla} (nombre, activo) VALUES (?, ?)",
                    (payload.nombre, 1 if payload.activo else 0),
                )
            auditar_v2(conn, None, "CREATE", tabla, cur.lastrowid, None, payload.model_dump())
            conn.commit()
    except sqlite3.OperationalError as exc:
        if "database is locked" in str(exc).lower():
            return {"error": "Base de datos ocupada. Reintente en unos segundos."}
        raise
    return {"mensaje": "Registro creado"}


@app.delete("/almacen/v2/catalogos/{tipo}/{item_id}")
def eliminar_catalogo_v2(tipo: str, item_id: int):
    tabla = ALMACEN_V2_CATALOGOS.get(tipo)
    if not tabla:
        return {"error": "Catalogo no soportado"}
    with get_sqlite_connection() as conn:
        prev = conn.execute(f"SELECT * FROM {tabla} WHERE id = ?", (item_id,)).fetchone()
        if prev is None:
            return {"error": "Registro inexistente"}
        en_uso = _productos_por_catalogo(conn, tipo).get(int(item_id), 0)
        if en_uso:
            return {"error": f"No se puede eliminar: tiene {en_uso} producto(s) asociado(s). Desactivalo o unificalo con otro."}
        conn.execute(f"DELETE FROM {tabla} WHERE id = ?", (item_id,))
        auditar_v2(conn, None, "DELETE", tabla, item_id, dict(prev), None)
        conn.commit()
    return {"mensaje": "Registro eliminado"}


@app.get("/almacen/v2/productos")
def listar_productos_v2():
    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT * FROM productos ORDER BY codigo").fetchall()
    return [dict(r) for r in rows]


@app.get("/almacen/v2/productos/sugerencias-oc")
def sugerencias_productos_desde_ordenes_compra():
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            '''
            SELECT DISTINCT TRIM(ocd.codigo_proveedor) AS codigo,
                            TRIM(ocd.descripcion) AS descripcion
            FROM OrdenCompraDetalle ocd
            INNER JOIN OrdenCompra oc ON oc.id = ocd.orden_compra_id
            WHERE UPPER(COALESCE(oc.estado, '')) <> 'ANULADA'
              AND (TRIM(COALESCE(ocd.codigo_proveedor, '')) <> ''
                   OR TRIM(COALESCE(ocd.descripcion, '')) <> '')
            ORDER BY codigo, descripcion
            '''
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/almacen/v2/productos")
def crear_producto_v2(payload: ProductoV2Payload):
    if not payload.codigo.strip() or not payload.descripcion.strip():
        return {"error": "Codigo y descripcion son obligatorios"}
    try:
        with get_sqlite_connection() as conn:
            existe = conn.execute("SELECT 1 FROM productos WHERE codigo = ?", (payload.codigo.strip(),)).fetchone()
            if existe:
                return {"error": "Codigo duplicado"}
            cur = conn.execute(
                """
                INSERT INTO productos (
                    codigo, descripcion,
                    categoria_id, id_familia, id_marca, id_modelo,
                    id_unidad, unidad_medida_id,
                    tipo_control,
                    stock_minimo, stock_maximo, punto_reposicion,
                    ubicacion_id, observaciones,
                    fecha_alta, usuario_alta, raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.codigo.strip(),
                    payload.descripcion.strip(),
                    payload.id_categoria,
                    payload.id_familia,
                    payload.id_marca,
                    payload.id_modelo,
                    payload.id_unidad,
                    payload.id_unidad,
                    _tipo_control_producto(payload.tipo_control),
                    0,
                    0,
                    payload.punto_reposicion or 0,
                    payload.id_ubicacion,
                    payload.observaciones,
                    fecha_actual_iso(),
                    None,
                    json.dumps(payload.model_dump(), ensure_ascii=False),
                ),
            )
            auditar_v2(conn, None, "CREATE", "productos", cur.lastrowid, None, payload.model_dump())
            conn.commit()
    except sqlite3.OperationalError as exc:
        if "database is locked" in str(exc).lower():
            return {"error": "Base de datos ocupada. Reintente en unos segundos."}
        raise
    return {"mensaje": "Producto creado"}


@app.put("/almacen/v2/productos/lote/punto-reposicion")
def actualizar_punto_reposicion_lote_v2(payload: PuntoReposicionLotePayload, request: Request):
    _requiere_panel(request, "almacen", "productos")
    if not payload.items:
        return {"error": "No hay cambios para guardar"}
    if any(float(it.punto_reposicion) < 0 for it in payload.items):
        return {"error": "El punto de reposición no puede ser negativo"}
    with get_sqlite_connection() as conn:
        actualizados = 0
        for it in payload.items:
            prev = conn.execute("SELECT id, punto_reposicion FROM productos WHERE id = ?", (it.id,)).fetchone()
            if prev is None:
                continue
            conn.execute("UPDATE productos SET punto_reposicion = ? WHERE id = ?", (float(it.punto_reposicion), it.id))
            auditar_v2(conn, None, "UPDATE", "productos", it.id, {"punto_reposicion": prev["punto_reposicion"]}, {"punto_reposicion": float(it.punto_reposicion)})
            actualizados += 1
        conn.commit()
    return {"mensaje": "Punto de reposición actualizado", "actualizados": actualizados}


@app.put("/almacen/v2/productos/{producto_id}")
def actualizar_producto_v2(producto_id: int, payload: ProductoV2Payload):
    with get_sqlite_connection() as conn:
        prev = conn.execute("SELECT * FROM productos WHERE id = ?", (producto_id,)).fetchone()
        if prev is None:
            return {"error": "Producto no encontrado"}
        conn.execute(
            """
            UPDATE productos
               SET codigo = ?,
                   descripcion = ?,
                   categoria_id = ?,
                   id_familia = ?,
                   id_marca = ?,
                   id_modelo = ?,
                   id_unidad = ?,
                   unidad_medida_id = ?,
                   tipo_control = ?,
                   stock_minimo = ?,
                   stock_maximo = ?,
                   punto_reposicion = ?,
                   ubicacion_id = ?,
                   observaciones = ?,
                   usuario_alta = ?,
                   raw_json = ?
             WHERE id = ?
            """,
            (
                payload.codigo.strip(),
                payload.descripcion.strip(),
                payload.id_categoria,
                payload.id_familia,
                payload.id_marca,
                payload.id_modelo,
                payload.id_unidad,
                payload.id_unidad,
                _tipo_control_producto(payload.tipo_control),
                prev["stock_minimo"] or 0,
                0,
                payload.punto_reposicion or 0,
                payload.id_ubicacion,
                payload.observaciones,
                None,
                json.dumps(payload.model_dump(), ensure_ascii=False),
                producto_id,
            ),
        )
        auditar_v2(conn, None, "UPDATE", "productos", producto_id, dict(prev), payload.model_dump())
        conn.commit()
    return {"mensaje": "Producto actualizado"}


@app.delete("/almacen/v2/productos/{producto_id}")
def eliminar_producto_v2(producto_id: int):
    with get_sqlite_connection() as conn:
        prev = conn.execute("SELECT * FROM productos WHERE id = ?", (producto_id,)).fetchone()
        if prev is None:
            return {"error": "Producto no encontrado"}
        mov = conn.execute("SELECT 1 FROM movimientos WHERE id_producto = ? LIMIT 1", (producto_id,)).fetchone()
        if mov:
            return {"error": "No se puede eliminar: tiene movimientos"}
        conn.execute("DELETE FROM productos WHERE id = ?", (producto_id,))
        auditar_v2(conn, None, "DELETE", "productos", producto_id, dict(prev), None)
        conn.commit()
    return {"mensaje": "Producto eliminado"}


@app.get("/almacen/v2/stock")
def stock_v2(codigo: str = "", descripcion: str = "", id_categoria: int | None = Query(default=None), id_ubicacion: int | None = Query(default=None)):
    with get_sqlite_connection() as conn:
        return _stock_v2_rows(conn, codigo=codigo, descripcion=descripcion, id_categoria=id_categoria, id_ubicacion=id_ubicacion)


def _stock_v2_rows(
    conn,
    *,
    codigo: str = "",
    descripcion: str = "",
    id_categoria: int | None = None,
    id_ubicacion: int | None = None,
):
    codigo_like = f"%{(codigo or '').strip()}%"
    descripcion_like = f"%{(descripcion or '').strip()}%"
    # Inventarios v2 toma el stock directamente de la tabla stock.
    asegurar_tabla_stock(conn)
    migrar_tabla_stock(conn)
    rows = conn.execute(
        """
        SELECT
            s.producto_id AS id,
            COALESCE(NULLIF(s.producto_codigo, ''), p.codigo, '') AS codigo,
            COALESCE(NULLIF(s.producto_descripcion, ''), p.descripcion, '') AS descripcion,
            COALESCE(NULLIF(s.familia_nombre, ''), f.nombre, '') AS familia_nombre,
            COALESCE(NULLIF(s.marca_nombre, ''), m.nombre, '') AS marca_nombre,
            COALESCE(NULLIF(s.modelo_nombre, ''), md.nombre, '') AS modelo_nombre,
            COALESCE(NULLIF(s.unidad_nombre, ''), um.nombre, '') AS unidad_nombre,
            COALESCE(c.nombre, '') AS categoria,
            COALESCE(u.ruta, '') AS ubicacion,
            COALESCE(s.stock_actual, 0) AS stock_actual,
            COALESCE(p.punto_reposicion, 0) AS punto_reposicion
        FROM stock s
        LEFT JOIN productos p ON p.id = s.producto_id
        LEFT JOIN familias f ON f.id = COALESCE(s.id_familia, p.id_familia)
        LEFT JOIN marcas m ON m.id = COALESCE(s.id_marca, p.id_marca)
        LEFT JOIN modelos md ON md.id = COALESCE(s.id_modelo, p.id_modelo)
        LEFT JOIN unidades_medida um ON um.id = COALESCE(s.id_unidad, p.id_unidad, p.unidad_medida_id)
        LEFT JOIN categorias c ON c.id = p.categoria_id
        LEFT JOIN ubicaciones u ON u.id = COALESCE(s.id_ubicacion, p.ubicacion_id)
        WHERE COALESCE(NULLIF(s.producto_codigo, ''), p.codigo, '') LIKE ?
          AND COALESCE(NULLIF(s.producto_descripcion, ''), p.descripcion, '') LIKE ?
          AND (? IS NULL OR p.categoria_id = ?)
          AND (? IS NULL OR COALESCE(s.id_ubicacion, p.ubicacion_id) = ?)
        ORDER BY COALESCE(NULLIF(s.producto_codigo, ''), p.codigo, '')
        """,
        (codigo_like, descripcion_like, id_categoria, id_categoria, id_ubicacion, id_ubicacion),
    ).fetchall()

    out = []
    for r in rows:
        item = dict(r)
        reservado = obtener_stock_reservado(conn, int(item.get("id") or 0))
        item["stock_reservado"] = round(reservado, 2)
        item["stock_disponible"] = round(float(item.get("stock_actual") or 0) - reservado, 2)
        out.append(item)

    # Productos sin registro de stock (dados de alta y nunca ingresados): se listan con stock 0,
    # así Inventario y Productos muestran el mismo universo.
    sin_registro = conn.execute(
        """
        SELECT
            p.id,
            COALESCE(p.codigo, '') AS codigo,
            COALESCE(p.descripcion, '') AS descripcion,
            COALESCE(f.nombre, '') AS familia_nombre,
            COALESCE(m.nombre, '') AS marca_nombre,
            COALESCE(md.nombre, '') AS modelo_nombre,
            COALESCE(um.nombre, '') AS unidad_nombre,
            COALESCE(c.nombre, '') AS categoria,
            COALESCE(u.ruta, '') AS ubicacion,
            0 AS stock_actual,
            COALESCE(p.punto_reposicion, 0) AS punto_reposicion
        FROM productos p
        LEFT JOIN stock s ON s.producto_id = p.id
        LEFT JOIN familias f ON f.id = p.id_familia
        LEFT JOIN marcas m ON m.id = p.id_marca
        LEFT JOIN modelos md ON md.id = p.id_modelo
        LEFT JOIN unidades_medida um ON um.id = COALESCE(p.id_unidad, p.unidad_medida_id)
        LEFT JOIN categorias c ON c.id = p.categoria_id
        LEFT JOIN ubicaciones u ON u.id = p.ubicacion_id
        WHERE s.id IS NULL
          AND COALESCE(p.codigo, '') LIKE ?
          AND COALESCE(p.descripcion, '') LIKE ?
          AND (? IS NULL OR p.categoria_id = ?)
          AND (? IS NULL OR p.ubicacion_id = ?)
        """,
        (codigo_like, descripcion_like, id_categoria, id_categoria, id_ubicacion, id_ubicacion),
    ).fetchall()
    for r in sin_registro:
        item = dict(r)
        item["stock_reservado"] = 0
        item["stock_disponible"] = 0
        out.append(item)
    out.sort(key=lambda x: str(x.get("codigo") or ""))
    return out


def _filtrar_stock_v2_rows(
    filas,
    *,
    codigo: str = "",
    descripcion: str = "",
    categoria: str = "",
    ubicacion: str = "",
    familia: str = "",
    stock: str = "",
    q: str = "",
):
    familia_q = (familia or "").strip().lower()
    stock_q = (stock or "").strip().lower()
    texto_q = (q or "").strip().lower()
    if texto_q:   # misma búsqueda que la pantalla: código o descripción
        filas = [f for f in filas if texto_q in f"{f.get('codigo') or ''} {f.get('descripcion') or ''}".lower()]
    if familia_q or stock_q:
        def _pasa(fila):
            actual = float(fila.get("stock_actual") or 0)
            repo = float(fila.get("punto_reposicion") or 0)
            if familia_q and familia_q != str(fila.get("familia_nombre") or "").strip().lower():
                return False
            if stock_q == "con" and not actual > 0:
                return False
            if stock_q == "sin" and actual > 0:
                return False
            if stock_q == "repo" and not (actual > 0 and repo > 0 and actual <= repo):
                return False
            return True
        filas = [f for f in filas if _pasa(f)]
    codigo_q = (codigo or "").strip().lower()
    descripcion_q = (descripcion or "").strip().lower()
    categoria_q = (categoria or "").strip().lower()
    ubicacion_q = (ubicacion or "").strip().lower()

    out = []
    for fila in filas:
        codigo_v = str(fila.get("codigo") or "").lower()
        descripcion_v = str(fila.get("descripcion") or "").lower()
        categoria_v = str(fila.get("categoria") or "").lower()
        ubicacion_v = str(fila.get("ubicacion") or "").lower()
        if codigo_q and codigo_q not in codigo_v:
            continue
        if descripcion_q and descripcion_q not in descripcion_v:
            continue
        if categoria_q and categoria_q not in categoria_v:
            continue
        if ubicacion_q and ubicacion_q not in ubicacion_v:
            continue
        out.append(fila)
    return out


@app.get("/almacen/v2/inventarios/pdf")
def inventarios_v2_pdf(
    codigo: str = "",
    descripcion: str = "",
    categoria: str = "",
    ubicacion: str = "",
    familia: str = "",
    stock: str = "",
    q: str = "",
):
    with get_sqlite_connection() as conn:
        filas = _stock_v2_rows(conn)
    filas = _filtrar_stock_v2_rows(
        filas,
        codigo=codigo,
        descripcion=descripcion,
        categoria=categoria,
        ubicacion=ubicacion,
        familia=familia,
        stock=stock,
        q=q,
    )

    try:
        from reportlab.lib.pagesizes import landscape, A4
        from reportlab.pdfgen import canvas
        from reportlab.lib.utils import ImageReader
        from reportlab.lib import colors
    except Exception as exc:
        return {"error": f"No se pudo generar el PDF: {exc}"}

    pdf_buffer = io.BytesIO()
    c = canvas.Canvas(pdf_buffer, pagesize=landscape(A4))
    ancho, alto = landscape(A4)

    if os.path.exists(MEMBRETE_LOGO_PATH):
        try:
            logo = ImageReader(MEMBRETE_LOGO_PATH)
            c.drawImage(logo, ancho - 185, alto - 92, width=140, height=45, preserveAspectRatio=True, mask="auto")
        except Exception:
            pass

    y = alto - 40
    c.setFont("Helvetica-Bold", 15)
    c.drawString(190, y, "Departamento de Almacen")
    y -= 24
    c.setFont("Helvetica-Bold", 13)
    c.drawString(190, y, "Reporte de Inventario")
    y -= 20

    c.setFont("Helvetica-Bold", 9)
    c.drawString(40, y, "Razon Social :")
    c.drawString(40, y - 13, "Telefono :")
    c.drawString(40, y - 26, "Cod.Postal :")
    c.drawString(40, y - 39, "Direccion :")
    c.drawString(40, y - 52, "CUIT :")
    c.setFont("Helvetica", 9)
    c.drawString(120, y, EMPRESA_MEMBRETE["razon_social"])
    c.drawString(120, y - 13, EMPRESA_MEMBRETE["telefono"])
    c.drawString(120, y - 26, EMPRESA_MEMBRETE["codigo_postal"])
    c.drawString(120, y - 39, EMPRESA_MEMBRETE["direccion"])
    c.drawString(120, y - 52, EMPRESA_MEMBRETE["cuit"])
    y -= 72

    filtros = []
    if codigo:
        filtros.append(f"Codigo: {codigo}")
    if descripcion:
        filtros.append(f"Descripcion: {descripcion}")
    if categoria:
        filtros.append(f"Categoria: {categoria}")
    if ubicacion:
        filtros.append(f"Ubicacion: {ubicacion}")
    c.setFont("Helvetica", 9)
    c.drawString(40, y, f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    y -= 14
    if filtros:
        c.drawString(40, y, " | ".join(filtros)[:165])
        y -= 16

    table_left = 36
    table_right = ancho - 44
    table_width = table_right - table_left
    col_specs = [
        ("N°", 36.0, "right"),
        ("Codigo", 68.0, "left"),
        ("Descripcion", 145.0, "left"),
        ("Familia", 78.0, "left"),
        ("Marca", 78.0, "left"),
        ("Modelo", 78.0, "left"),
        ("Unidad", 56.0, "left"),
        ("Categoria", 86.0, "left"),
        ("Ubicacion", 122.0, "left"),
        ("Stock actual", 66.0, "right"),
    ]
    total_base = sum(width for _, width, _ in col_specs)
    scale = min(1.0, table_width / total_base) if total_base > 0 else 1.0
    columnas = []
    x_cursor = table_left
    for titulo_col, width_base, align in col_specs:
        ancho_col = width_base * scale
        columnas.append({"titulo": titulo_col, "x": x_cursor, "w": ancho_col, "align": align})
        x_cursor += ancho_col
    # Compensa deriva por redondeo para que la ultima columna cierre exactamente en el borde derecho.
    if columnas:
        usado = columnas[-1]["x"] + columnas[-1]["w"]
        columnas[-1]["w"] += (table_right - usado)

    def texto_ajustado(valor: str, max_width: float, font_name: str, font_size: int) -> str:
        texto = str(valor or "")
        if c.stringWidth(texto, font_name, font_size) <= max_width:
            return texto
        sufijo = "..."
        if c.stringWidth(sufijo, font_name, font_size) > max_width:
            return ""
        low, high = 0, len(texto)
        while low < high:
            mid = (low + high + 1) // 2
            candidato = texto[:mid] + sufijo
            if c.stringWidth(candidato, font_name, font_size) <= max_width:
                low = mid
            else:
                high = mid - 1
        return texto[:low] + sufijo

    def dibujar_cabecera_tabla(y_pos: float):
        c.setFillColor(colors.HexColor("#1d4ed8"))
        c.rect(table_left, y_pos - 2, table_width, 16, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 8)
        pad = 5
        for col in columnas:
            max_txt = max(col["w"] - (pad * 2), 8)
            titulo = texto_ajustado(col["titulo"], max_txt, "Helvetica-Bold", 8)
            if col["align"] == "right":
                c.drawRightString(col["x"] + col["w"] - pad, y_pos + 2, titulo)
            else:
                c.drawString(col["x"] + pad, y_pos + 2, titulo)
        c.setFillColor(colors.black)
        c.setStrokeColor(colors.HexColor("#cbd5e1"))
        c.line(table_left, y_pos - 3, table_right, y_pos - 3)

    dibujar_cabecera_tabla(y)
    y -= 16

    c.setFont("Helvetica", 8)
    if not filas:
        c.drawString(40, y, "Sin registros para los filtros aplicados.")
    else:
        for idx, fila in enumerate(filas, start=1):
            if y < 42:
                c.showPage()
                y = alto - 42
                dibujar_cabecera_tabla(y)
                y -= 16
                c.setFont("Helvetica", 8)

            valores = [
                idx,
                fila.get("codigo") or "",
                fila.get("descripcion") or "",
                fila.get("familia_nombre") or "",
                fila.get("marca_nombre") or "",
                fila.get("modelo_nombre") or "",
                fila.get("unidad_nombre") or "",
                fila.get("categoria") or "",
                fila.get("ubicacion") or "",
                f"{float(fila.get('stock_actual') or 0):g}",
            ]
            pad = 5
            for col, valor in zip(columnas, valores):
                max_txt = max(col["w"] - (pad * 2), 8)
                txt = texto_ajustado(valor, max_txt, "Helvetica", 8)
                if col["align"] == "right":
                    c.drawRightString(col["x"] + col["w"] - pad, y, txt)
                else:
                    c.drawString(col["x"] + pad, y, txt)
            y -= 12

    c.save()
    pdf_bytes = pdf_buffer.getvalue()
    pdf_buffer.close()
    nombre = f"Inventario_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@app.get("/almacen/v2/inventarios/excel")
def inventarios_v2_excel(
    codigo: str = "",
    descripcion: str = "",
    categoria: str = "",
    ubicacion: str = "",
    familia: str = "",
    stock: str = "",
    q: str = "",
):
    with get_sqlite_connection() as conn:
        filas = _stock_v2_rows(conn)
    filas = _filtrar_stock_v2_rows(
        filas,
        codigo=codigo,
        descripcion=descripcion,
        categoria=categoria,
        ubicacion=ubicacion,
        familia=familia,
        stock=stock,
        q=q,
    )

    try:
        from openpyxl import Workbook
    except Exception as exc:
        return {"error": f"No se pudo generar el XLSX: {exc}"}

    wb = Workbook()
    ws = wb.active
    ws.title = "Inventario"
    headers = ["N°", "Codigo", "Descripcion", "Familia", "Marca", "Modelo", "Unidad", "Categoria", "Ubicacion", "Stock actual"]
    ws.append(headers)
    for idx, fila in enumerate(filas, start=1):
        ws.append([
            idx,
            fila.get("codigo") or "",
            fila.get("descripcion") or "",
            fila.get("familia_nombre") or "",
            fila.get("marca_nombre") or "",
            fila.get("modelo_nombre") or "",
            fila.get("unidad_nombre") or "",
            fila.get("categoria") or "",
            fila.get("ubicacion") or "",
            float(fila.get("stock_actual") or 0),
        ])

    for column_cells in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in column_cells)
        ws.column_dimensions[column_cells[0].column_letter].width = min(max(12, max_len + 2), 50)

    out = io.BytesIO()
    wb.save(out)
    contenido = out.getvalue()
    out.close()

    nombre = f"Inventario_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@app.post("/almacen/v2/documentos")
def crear_documento_v2(payload: DocumentoV2Payload):
    tipo = (payload.tipo or "").strip().upper()
    if tipo not in TIPOS_DOCUMENTO_VALIDOS:
        return {"error": "Tipo de documento invalido"}
    if not payload.detalles:
        return {"error": "El documento requiere detalle"}

    fecha_doc = payload.fecha or datetime.now().strftime("%Y-%m-%d")
    with get_sqlite_connection() as conn:
        numero = numero_documento_v2(conn, tipo)
        cur_doc = conn.execute(
            """
            INSERT INTO documentos (tipo, numero, fecha, estado, responsable, observaciones, payload_json)
            VALUES (?, ?, ?, 'CONFIRMADO', ?, ?, ?)
            """,
            (tipo, numero, fecha_doc, payload.responsable, payload.observaciones, json.dumps(payload.model_dump(), ensure_ascii=False)),
        )
        id_documento = cur_doc.lastrowid

        for d in payload.detalles:
            if d.id_producto is None:
                return {"error": "Cada detalle requiere id_producto"}

            id_producto = d.id_producto

            prod = producto_v2_por_id(conn, id_producto)
            if prod is None:
                return {"error": f"Producto inexistente: {id_producto}"}

            cantidad = float(d.cantidad or 0)

            if tipo in {"RE", "RT"}:
                stock_now = stock_actual_v2(conn, id_producto)
                if stock_now < cantidad:
                    return {"error": f"Stock insuficiente para {prod['codigo']}"}

            cur_det = conn.execute(
                """
                INSERT INTO documentos_detalle (
                    id_documento, id_producto, cantidad,
                    id_vehiculo, id_proyecto, id_instalacion, observaciones
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    id_documento,
                    id_producto,
                    cantidad,
                    d.id_vehiculo,
                    d.id_proyecto,
                    d.id_instalacion,
                    d.observaciones,
                ),
            )

            movimiento_v2_registrar(
                conn,
                tipo=tipo,
                documento=numero,
                id_documento=id_documento,
                id_producto=id_producto,
                cantidad=cantidad,
                id_personal=payload.responsable,
                id_vehiculo=d.id_vehiculo,
                id_proyecto=d.id_proyecto,
                id_instalacion=d.id_instalacion,
                observaciones=d.observaciones or payload.observaciones,
            )

            auditar_v2(conn, payload.responsable, "CREATE", "documentos_detalle", cur_det.lastrowid, None, d.model_dump())

        auditar_v2(conn, payload.responsable, "CREATE", "documentos", id_documento, None, payload.model_dump())
        conn.commit()

        # PDF profesional reutilizando generador existente
        detalle_rows = conn.execute(
            """
            SELECT p.codigo, p.descripcion, d.cantidad, d.id_proyecto
            FROM documentos_detalle d
            LEFT JOIN productos p ON p.id = d.id_producto
            WHERE d.id_documento = ?
            ORDER BY d.id
            """,
            (id_documento,),
        ).fetchall()
        proy_map = {
            r["id"]: r["nombre"]
            for r in conn.execute("SELECT id, nombre FROM proyectos").fetchall()
        }
        detalle_pdf = [
            (
                f"{r['codigo'] or ''} - {r['descripcion'] or ''}",
                str(r["cantidad"]),
                "",
                proy_map.get(r["id_proyecto"], "") if r["id_proyecto"] else "",
            )
            for r in detalle_rows
        ]
        pdf_path = os.path.join(DOC_ALMACEN_DIR, f"{numero}.pdf")
        generar_pdf_remito(
            pdf_path,
            f"Documento {tipo} {numero}",
            [
                ("Fecha", fecha_doc),
                ("Responsable", payload.responsable or ""),
                ("Observaciones", payload.observaciones or ""),
            ],
            detalle_pdf,
        )

    return {"mensaje": "Documento creado", "id": id_documento, "numero": numero, "tipo": tipo}


@app.get("/almacen/v2/documentos")
def listar_documentos_v2(tipo: str = ""):
    tipo = (tipo or "").strip().upper()
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM documentos
            WHERE (? = '' OR tipo = ?)
            ORDER BY id DESC
            """,
            (tipo, tipo),
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/almacen/v2/remitos/{tipo}/{remito_id}/items")
def items_remito_v2(tipo: str, remito_id: int):
    tabla = {"RI": "remitos_ingreso_detalle", "RE": "remitos_entrega_detalle"}.get((tipo or "").strip().upper())
    if not tabla:
        return {"error": "Tipo de remito no soportado"}
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT d.id, d.producto_id, d.cantidad, d.series_json, d.instalacion, p.codigo, p.descripcion
            FROM {tabla} d
            LEFT JOIN productos p ON p.id = d.producto_id
            WHERE d.remito_id = ?
            ORDER BY d.id
            """,
            (remito_id,),
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        try:
            item["series"] = json.loads(item.pop("series_json") or "[]") or []
        except (TypeError, ValueError):
            item["series"] = []
        out.append(item)
    return out


@app.get("/almacen/v2/documentos/{id_documento}/detalle")
def detalle_documento_v2(id_documento: int):
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT d.*, p.codigo, p.descripcion
            FROM documentos_detalle d
            LEFT JOIN productos p ON p.id = d.id_producto
            WHERE d.id_documento = ?
            ORDER BY d.id
            """,
            (id_documento,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/almacen/v2/documentos/{id_documento}/pdf")
def documento_pdf_v2(id_documento: int):
    with get_sqlite_connection() as conn:
        row = conn.execute("SELECT numero FROM documentos WHERE id = ?", (id_documento,)).fetchone()
    if row is None:
        return {"error": "Documento inexistente"}
    path_pdf = os.path.join(DOC_ALMACEN_DIR, f"{row['numero']}.pdf")
    if not os.path.exists(path_pdf):
        return {"error": "PDF no disponible"}
    return FileResponse(path_pdf, media_type="application/pdf", filename=os.path.basename(path_pdf))


@app.get("/almacen/v2/movimientos")
def listar_movimientos_v2(
    fecha_desde: str = "",
    fecha_hasta: str = "",
    id_producto: int | None = Query(default=None),
    tipo: str = "",
):
    with get_sqlite_connection() as conn:
        return _listar_movimientos_v2_rows(conn, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta, id_producto=id_producto, tipo=tipo)


def _listar_movimientos_v2_rows(
    conn,
    *,
    fecha_desde: str = "",
    fecha_hasta: str = "",
    id_producto: int | None = None,
    tipo: str = "",
):
    tipo = (tipo or "").strip().upper()
    tipo_db = tipo
    if tipo == "RI":
        tipo_db = "ENTRADA"
    elif tipo == "RE":
        tipo_db = "SALIDA"

    rows = conn.execute(
        """
        SELECT
            m.*,
            p.codigo AS producto_codigo,
            p.descripcion AS producto_descripcion,
            re.destinatario AS re_destinatario
        FROM movimientos_stock m
        LEFT JOIN productos p ON p.id = m.producto_id
        LEFT JOIN remitos_entrega re ON re.id = m.remito_id
        WHERE (? = '' OR SUBSTR(m.fecha,1,10) >= ?)
          AND (? = '' OR SUBSTR(m.fecha,1,10) <= ?)
          AND (? IS NULL OR m.producto_id = ?)
          AND (? = '' OR m.tipo = ?)
        ORDER BY m.id DESC
        LIMIT 1200
        """,
        (fecha_desde, fecha_desde, fecha_hasta, fecha_hasta, id_producto, id_producto, tipo_db, tipo_db),
    ).fetchall()

    out = []
    for r in rows:
        reg = dict(r)
        tipo_mov = (reg.get("tipo") or "").strip().upper()
        nombre_personal = (reg.get("responsable_nombre") or "").strip()

        if tipo_mov == "SALIDA":
            reg["empleado"] = (
                (reg.get("re_destinatario") or "").strip()
                or nombre_personal
            )
        else:
            reg["empleado"] = nombre_personal

        reg.pop("re_destinatario", None)
        out.append(reg)

    return out


def _filtrar_movimientos_v2_rows(
    filas,
    *,
    documento: str = "",
    producto: str = "",
    tipo: str = "",
    codigo: str = "",
    detalle: str = "",
):
    codigo_filtro = (codigo or "").strip().lower()
    detalle_filtro = (detalle or "").strip().lower()
    documento_filtro = (documento or "").strip().lower()
    producto_filtro = (producto or "").strip().lower()
    tipo_filtro = (tipo or "").strip().upper()

    if not (documento_filtro or producto_filtro or tipo_filtro or codigo_filtro or detalle_filtro):
        return filas

    filtradas = []
    for fila in filas:
        tipo_mov = (fila.get("tipo") or "").strip().upper()
        if tipo_filtro:
            if tipo_filtro in {"ENTRADA", "RI"} and tipo_mov not in {"ENTRADA", "RI"}:
                continue
            if tipo_filtro in {"SALIDA", "RE"} and tipo_mov not in {"SALIDA", "RE"}:
                continue
            if tipo_filtro not in {"ENTRADA", "RI", "SALIDA", "RE"} and tipo_mov != tipo_filtro:
                continue

        documento_txt = (fila.get("documento") or "").strip().lower()
        producto_txt = f"{fila.get('producto_codigo') or ''} {fila.get('producto_descripcion') or ''}".strip().lower()
        if documento_filtro and documento_filtro not in documento_txt:
            continue
        if producto_filtro and producto_filtro not in producto_txt:
            continue
        if codigo_filtro and codigo_filtro not in (fila.get("producto_codigo") or "").strip().lower():
            continue
        if detalle_filtro and detalle_filtro not in (fila.get("observaciones") or "").strip().lower():
            continue
        filtradas.append(fila)

    return filtradas


def _formato_cantidad_movimiento(tipo_mov: str, cantidad: float) -> str:
    tipo_norm = (tipo_mov or "").strip().upper()
    signo = "+" if tipo_norm in {"RI", "ENTRADA"} else "-" if tipo_norm in {"RE", "SALIDA"} else ""
    return f"{signo}{cantidad:g}"


@app.get("/almacen/v2/movimientos/pdf")
def movimientos_v2_pdf(
    fecha_desde: str = "",
    fecha_hasta: str = "",
    documento: str = "",
    producto: str = "",
    tipo: str = "",
    codigo: str = "",
    detalle: str = "",
):
    with get_sqlite_connection() as conn:
        filas = _listar_movimientos_v2_rows(
            conn,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            tipo=tipo,
        )
    filas = _filtrar_movimientos_v2_rows(filas, documento=documento, producto=producto, tipo=tipo, codigo=codigo, detalle=detalle)

    try:
        from reportlab.lib.pagesizes import landscape, A4
        from reportlab.pdfgen import canvas
        from reportlab.lib.utils import ImageReader
        from reportlab.lib import colors
    except Exception as exc:
        return {"error": f"No se pudo generar el PDF: {exc}"}

    pdf_buffer = io.BytesIO()
    c = canvas.Canvas(pdf_buffer, pagesize=landscape(A4))
    ancho, alto = landscape(A4)

    if os.path.exists(MEMBRETE_LOGO_PATH):
        try:
            logo = ImageReader(MEMBRETE_LOGO_PATH)
            c.drawImage(logo, ancho - 185, alto - 92, width=140, height=45, preserveAspectRatio=True, mask="auto")
        except Exception:
            pass

    y = alto - 40
    c.setFont("Helvetica-Bold", 15)
    c.drawString(190, y, "Departamento de Almacen")
    y -= 24
    c.setFont("Helvetica-Bold", 13)
    c.drawString(190, y, "Reporte de Movimientos")
    y -= 20

    c.setFont("Helvetica-Bold", 9)
    c.drawString(40, y, "Razon Social :")
    c.drawString(40, y - 13, "Telefono :")
    c.drawString(40, y - 26, "Cod.Postal :")
    c.drawString(40, y - 39, "Direccion :")
    c.drawString(40, y - 52, "CUIT :")
    c.setFont("Helvetica", 9)
    c.drawString(120, y, EMPRESA_MEMBRETE["razon_social"])
    c.drawString(120, y - 13, EMPRESA_MEMBRETE["telefono"])
    c.drawString(120, y - 26, EMPRESA_MEMBRETE["codigo_postal"])
    c.drawString(120, y - 39, EMPRESA_MEMBRETE["direccion"])
    c.drawString(120, y - 52, EMPRESA_MEMBRETE["cuit"])
    y -= 72

    filtros = []
    if fecha_desde:
        filtros.append(f"Desde: {fecha_desde}")
    if fecha_hasta:
        filtros.append(f"Hasta: {fecha_hasta}")
    if tipo:
        filtros.append(f"Tipo: {tipo}")
    if documento:
        filtros.append(f"Documento: {documento}")
    if producto:
        filtros.append(f"Producto: {producto}")

    c.setFont("Helvetica", 9)
    c.drawString(40, y, f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    y -= 14
    if filtros:
        c.drawString(40, y, " | ".join(filtros)[:165])
        y -= 16

    table_left = 36
    table_right = ancho - 44
    table_width = table_right - table_left
    # Anchos base por columna (en puntos), luego se escalan si exceden el area util.
    col_specs = [
        ("Fecha", 52.0, "left"),
        ("Tipo", 44.0, "left"),
        ("Documento", 74.0, "left"),
        ("Producto", 190.0, "left"),
        ("Empleado", 150.0, "left"),
        ("Cantidad", 62.0, "right"),
        ("Stock ant", 62.0, "right"),
        ("Stock nuevo", 74.0, "right"),
    ]
    total_base = sum(width for _, width, _ in col_specs)
    scale = min(1.0, table_width / total_base) if total_base > 0 else 1.0
    columnas = []
    x_cursor = table_left
    for titulo_col, width_base, align in col_specs:
        ancho_col = width_base * scale
        columnas.append({"titulo": titulo_col, "x": x_cursor, "w": ancho_col, "align": align})
        x_cursor += ancho_col

    def texto_ajustado(valor: str, max_width: float, font_name: str, font_size: int) -> str:
        texto = str(valor or "")
        if c.stringWidth(texto, font_name, font_size) <= max_width:
            return texto
        sufijo = "..."
        if c.stringWidth(sufijo, font_name, font_size) > max_width:
            return ""
        low, high = 0, len(texto)
        while low < high:
            mid = (low + high + 1) // 2
            candidato = texto[:mid] + sufijo
            if c.stringWidth(candidato, font_name, font_size) <= max_width:
                low = mid
            else:
                high = mid - 1
        return texto[:low] + sufijo

    def dibujar_cabecera_tabla(y_pos: float):
        c.setFillColor(colors.HexColor("#1d4ed8"))
        c.rect(table_left, y_pos - 2, table_width, 16, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 8)
        pad = 4
        for col in columnas:
            max_txt = max(col["w"] - (pad * 2), 8)
            titulo = texto_ajustado(col["titulo"], max_txt, "Helvetica-Bold", 8)
            if col["align"] == "right":
                c.drawRightString(col["x"] + col["w"] - pad, y_pos + 2, titulo)
            else:
                c.drawString(col["x"] + pad, y_pos + 2, titulo)
        c.setFillColor(colors.black)
        c.setStrokeColor(colors.HexColor("#cbd5e1"))
        c.line(table_left, y_pos - 3, table_right, y_pos - 3)

    dibujar_cabecera_tabla(y)
    y -= 16

    c.setFont("Helvetica", 8)
    if not filas:
        c.drawString(40, y, "Sin registros para los filtros aplicados.")
    else:
        for fila in filas:
            if y < 42:
                c.showPage()
                y = alto - 42
                dibujar_cabecera_tabla(y)
                y -= 16
                c.setFont("Helvetica", 8)

            fecha_txt = (fila.get("fecha") or "")[:10]
            tipo_txt = fila.get("tipo") or ""
            doc_txt = fila.get("documento") or ""
            prod_txt = f"{fila.get('producto_codigo') or ''} {fila.get('producto_descripcion') or ''}".strip()
            emp_txt = fila.get("empleado") or ""
            cant_txt = _formato_cantidad_movimiento(fila.get("tipo") or "", float(fila.get("cantidad") or 0))
            stock_ant = f"{float(fila.get('stock_anterior') or 0):g}"
            stock_nuevo = f"{float(fila.get('stock_nuevo') or 0):g}"

            fila_valores = [fecha_txt, tipo_txt, doc_txt, prod_txt, emp_txt, cant_txt, stock_ant, stock_nuevo]
            pad = 4
            for col, valor in zip(columnas, fila_valores):
                max_txt = max(col["w"] - (pad * 2), 8)
                txt = texto_ajustado(valor, max_txt, "Helvetica", 8)
                if col["align"] == "right":
                    c.drawRightString(col["x"] + col["w"] - pad, y, txt)
                else:
                    c.drawString(col["x"] + pad, y, txt)
            y -= 12

    c.save()
    pdf_bytes = pdf_buffer.getvalue()
    pdf_buffer.close()
    nombre = f"Movimientos_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@app.get("/almacen/v2/movimientos/excel")
def movimientos_v2_excel(
    fecha_desde: str = "",
    fecha_hasta: str = "",
    documento: str = "",
    producto: str = "",
    tipo: str = "",
    codigo: str = "",
    detalle: str = "",
):
    with get_sqlite_connection() as conn:
        filas = _listar_movimientos_v2_rows(
            conn,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            tipo=tipo,
        )
    filas = _filtrar_movimientos_v2_rows(filas, documento=documento, producto=producto, tipo=tipo, codigo=codigo, detalle=detalle)

    try:
        from openpyxl import Workbook
    except Exception as exc:
        return {"error": f"No se pudo generar el XLSX: {exc}"}

    wb = Workbook()
    ws = wb.active
    ws.title = "Movimientos"
    headers = ["Fecha", "Tipo", "Documento", "Producto", "Empleado", "Cantidad", "Stock ant", "Stock nuevo"]
    ws.append(headers)

    for fila in filas:
        ws.append([
            (fila.get("fecha") or "")[:10],
            fila.get("tipo") or "",
            fila.get("documento") or "",
            f"{fila.get('producto_codigo') or ''} {fila.get('producto_descripcion') or ''}".strip(),
            fila.get("empleado") or "",
            _formato_cantidad_movimiento(fila.get("tipo") or "", float(fila.get("cantidad") or 0)),
            float(fila.get("stock_anterior") or 0),
            float(fila.get("stock_nuevo") or 0),
        ])

    # Ajuste rapido de ancho por legibilidad en Excel.
    for column_cells in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in column_cells)
        ws.column_dimensions[column_cells[0].column_letter].width = min(max(12, max_len + 2), 48)

    out = io.BytesIO()
    wb.save(out)
    contenido = out.getvalue()
    out.close()
    nombre = f"Movimientos_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@app.post("/almacen/v2/inventarios")
def crear_inventario_v2(responsable: str | None = None):
    with get_sqlite_connection() as conn:
        numero = numero_documento_v2(conn, "INV")
        cur = conn.execute(
            """
            INSERT INTO inventarios (numero, fecha, estado, responsable_legajo, responsable_nombre, observaciones, raw_json)
            VALUES (?, ?, 'PENDIENTE', ?, (SELECT nombre FROM personal WHERE legajo = ?), '', '{}')
            """,
            (numero, datetime.now().strftime("%Y-%m-%d"), responsable, responsable),
        )
        id_inv = cur.lastrowid
        productos = conn.execute("SELECT id FROM productos").fetchall()
        for p in productos:
            conn.execute(
                "INSERT INTO inventarios_detalle (inventario_id, producto_id, stock_sistema, estado) VALUES (?, ?, ?, 'PENDIENTE')",
                (id_inv, p["id"], stock_actual_v2(conn, p["id"])),
            )
        auditar_v2(conn, responsable, "CREATE", "inventarios", id_inv, None, {"numero": numero})
        conn.commit()
    return {"mensaje": "Inventario creado", "id": id_inv, "numero": numero}


@app.get("/almacen/v2/inventarios")
def listar_inventarios_v2():
    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT * FROM inventarios ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


@app.get("/almacen/v2/inventarios/{inventario_id}/detalle")
def detalle_inventarios_v2(inventario_id: int):
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT d.*, p.codigo AS producto_codigo, p.descripcion AS producto_descripcion
            FROM inventarios_detalle d
            JOIN productos p ON p.id = d.producto_id
            WHERE d.inventario_id = ?
            ORDER BY p.codigo
            """,
            (inventario_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.put("/almacen/v2/inventarios/detalle/{detalle_id}")
def conteo_inventario_v2(detalle_id: int, payload: InventarioConteoV2Payload):
    with get_sqlite_connection() as conn:
        row = conn.execute("SELECT * FROM inventarios_detalle WHERE id = ?", (detalle_id,)).fetchone()
        if row is None:
            return {"error": "Detalle inexistente"}
        diferencia = float(payload.stock_fisico) - float(row["stock_sistema"] or 0)
        estado = "OK" if abs(diferencia) < 1e-9 else "CON_DIFERENCIA"
        conn.execute(
            "UPDATE inventarios_detalle SET stock_fisico = ?, diferencia = ?, estado = ?, observaciones = ? WHERE id = ?",
            (payload.stock_fisico, diferencia, estado, payload.observaciones, detalle_id),
        )
        if abs(diferencia) > 1e-9:
            conn.execute(
                """
                INSERT INTO ajustes_stock (
                    inventario_id, inventario_detalle_id, producto_id, cantidad_ajuste,
                    estado, fecha_solicitud, observaciones, raw_json
                ) VALUES (?, ?, ?, ?, 'PENDIENTE', ?, ?, ?)
                """,
                (
                    row["inventario_id"],
                    detalle_id,
                    row["producto_id"],
                    diferencia,
                    fecha_actual_iso(),
                    payload.observaciones,
                    json.dumps(payload.model_dump(), ensure_ascii=False),
                ),
            )
        auditar_v2(conn, None, "UPDATE", "inventarios_detalle", detalle_id, dict(row), payload.model_dump())
        conn.commit()
    return {"mensaje": "Conteo guardado", "diferencia": diferencia, "estado": estado}


@app.get("/almacen/v2/ajustes")
def listar_ajustes_v2():
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT a.*, p.codigo AS producto_codigo, p.descripcion AS producto_descripcion
            FROM ajustes_stock a
            LEFT JOIN productos p ON p.id = a.producto_id
            ORDER BY a.id DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/almacen/v2/auditoria")
def listar_auditoria_v2(tabla: str = "", registro: int | None = Query(default=None), limit: int = 300):
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM auditoria
            WHERE (? = '' OR tabla = ?)
              AND (? IS NULL OR registro = ?)
            ORDER BY id DESC
            LIMIT ?
            """,
            (tabla, tabla, registro, registro, max(1, min(limit, 2000))),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/almacen/v2/adjuntos")
async def subir_adjunto_v2(
    archivo: UploadFile = File(...),
    tipo: str = Form(...),
    id_documento: int | None = Form(default=None),
    id_inventario: int | None = Form(default=None),
    id_ajuste: int | None = Form(default=None),
):
    ext = os.path.splitext(archivo.filename or "")[1].lower()
    permitidas = {".pdf", ".jpg", ".jpeg", ".png", ".docx", ".xlsx"}
    if ext not in permitidas:
        return {"error": "Extension no permitida"}

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    nombre = f"{stamp}_{(archivo.filename or 'adjunto').replace(' ', '_')}"
    destino = os.path.join(DOC_ALMACEN_ADJ_DIR, nombre)
    contenido = await archivo.read()
    with open(destino, "wb") as f:
        f.write(contenido)

    with get_sqlite_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO adjuntos (fecha, tipo, archivo, id_documento, id_inventario, id_ajuste)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (fecha_actual_iso(), tipo, nombre, id_documento, id_inventario, id_ajuste),
        )
        auditar_v2(conn, None, "CREATE", "adjuntos", cur.lastrowid, None, {"archivo": nombre, "tipo": tipo})
        conn.commit()

    return {
        "mensaje": "Adjunto cargado",
        "id": cur.lastrowid,
        "archivo": nombre,
        "url": f"/Doc_Almacen_Adjuntos/{nombre}",
    }


@app.get("/almacen/v2/adjuntos")
def listar_adjuntos_v2(
    id_documento: int | None = Query(default=None),
    id_inventario: int | None = Query(default=None),
    id_ajuste: int | None = Query(default=None),
):
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM adjuntos
            WHERE (? IS NULL OR id_documento = ?)
              AND (? IS NULL OR id_inventario = ?)
              AND (? IS NULL OR id_ajuste = ?)
            ORDER BY id DESC
            """,
                        (id_documento, id_documento, id_inventario, id_inventario, id_ajuste, id_ajuste),
        ).fetchall()
    salida = []
    for r in rows:
        d = dict(r)
        d["url"] = f"/Doc_Almacen_Adjuntos/{d['archivo']}"
        salida.append(d)
    return salida


# ============================================================================
# Facturación y Cobranzas (módulo independiente del Menú Principal)
# La lógica, los cálculos con Decimal y la migración están en facturacion.py; acá solo
# permisos, transacciones y forma de las respuestas. Tango sigue siendo el sistema oficial.
# ============================================================================
import facturacion as fac  # noqa: E402
import facturacion_pdf  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

FAC_API = "/api/facturacion"
FACTURACION_PATH = os.path.join(BASE_DIR, "facturacion.html")
FAC_ESTADO_HTTP = {"PERMISO": 403, "NO_EXISTE": 404, "DUPLICADO": 409}


@app.get("/facturacion", response_class=HTMLResponse)
def facturacion_view(request: Request):
    try:
        _requiere_modulo(request, fac.MODULO)
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(FACTURACION_PATH)


def _fac_perfil(request: Request, carga=False):
    """Consulta: cualquier usuario con el módulo. Carga: todos menos el perfil CONSULTOR."""
    perfil = _requiere_modulo(request, fac.MODULO)
    if carga and str(perfil.get("tipo_usuario", "")).upper() == "CONSULTOR":
        raise HTTPException(status_code=403, detail="Su perfil es de consulta: no puede registrar en Facturación y Cobranzas")
    return perfil


def _fac_es_responsable(conn, perfil):
    """Responsable = usuario nominal asignado en Administración › Responsables por módulo (no la cuenta de contingencia)."""
    if (perfil or {}).get("origen") != "usuarios" or not perfil.get("usuario_id"):
        return False
    return conn.execute("SELECT 1 FROM responsables_modulo WHERE modulo = ? AND usuario_id = ?",
                        (fac.MODULO, perfil["usuario_id"])).fetchone() is not None


def _fac_hoy():
    return datetime.now().strftime("%Y-%m-%d")


def _fac_error(exc):
    return JSONResponse({"detail": str(exc).split(": ", 1)[-1], "codigo": exc.codigo},
                        status_code=FAC_ESTADO_HTTP.get(exc.codigo, 400))


def _fac_ejecutar(operacion, escritura=True):
    """Escrituras en BEGIN IMMEDIATE (serializa saldos y numeración). Errores del servicio → JSON con código."""
    conn = get_sqlite_connection()
    try:
        if escritura:
            conn.execute("BEGIN IMMEDIATE")
        resultado = operacion(conn)
        if escritura:
            conn.commit()
        return _cert_json(resultado) if not isinstance(resultado, Response) else resultado
    except fac.FacError as exc:
        conn.rollback()
        return _fac_error(exc)
    except HTTPException:
        conn.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        return JSONResponse({"detail": f"La operación viola una regla de integridad: {exc}", "codigo": "INTEGRIDAD"}, status_code=409)
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        conn.rollback()
        return JSONResponse({"detail": f"Datos incompletos o inválidos ({exc})", "codigo": "DATOS"}, status_code=400)
    except sqlite3.Error as exc:
        conn.rollback()
        return JSONResponse({"detail": f"Error de base de datos: {exc}", "codigo": "BASE"}, status_code=500)
    finally:
        conn.close()


async def _fac_cuerpo(request: Request):
    cuerpo = await request.body()
    if not cuerpo.strip():
        return {}
    try:
        datos = json.loads(cuerpo)
    except ValueError:
        raise HTTPException(status_code=400, detail="El cuerpo no es JSON válido")
    if not isinstance(datos, dict):
        raise HTTPException(status_code=400, detail="Se esperaba un objeto JSON")
    return datos


def _fac_idempotencia(request: Request, datos):
    clave = request.headers.get("Idempotency-Key") or datos.get("idempotencia")
    datos["idempotencia"] = str(clave)[:80] if clave else None
    return datos["idempotencia"]


def _fac_alta(request, datos, entidad, registrar):
    """Alta con clave de idempotencia: un reintento devuelve el registro ya creado en lugar de duplicarlo."""
    clave = _fac_idempotencia(request, datos)

    def op(conn):
        previo = fac.buscar_idempotente(conn, entidad, clave)
        if previo:
            return {"id": previo, "repetido": True}
        return {"id": registrar(conn), "repetido": False}
    return _fac_ejecutar(op)


# ---------------------------------------------------------------- sesión, catálogos y configuración

@app.get(FAC_API + "/sesion")
def fac_sesion(request: Request):
    perfil = _fac_perfil(request)

    def op(conn):
        return {
            "usuario": perfil.get("usuario"), "nombre": perfil.get("nombre_apellido"), "hoy": _fac_hoy(),
            "puede_cargar": str(perfil.get("tipo_usuario", "")).upper() != "CONSULTOR",
            "es_responsable": _fac_es_responsable(conn, perfil),
            "config": {c: fac.leer_config(conn, c) for c in fac.CONFIG_INICIAL},
            "corte": fac.corte_actual(conn),
            "clientes_validados": conn.execute("SELECT count(*) FROM fac_estado_inicial WHERE estado = 'VIGENTE'").fetchone()[0],
        }
    return _fac_ejecutar(op, escritura=False)


@app.get(FAC_API + "/catalogos")
def fac_catalogos(request: Request):
    _fac_perfil(request)

    def op(conn):
        certificados = fac._filas(conn, """
            SELECT c.id, c.seguimiento_cc_id, c.numero, c.moneda, c.total_a_facturar, c.periodo_desde, c.periodo_hasta,
                   s.cliente_codigo, s.centro_costo_id
            FROM certificados_cliente c JOIN seguimiento_cc s ON s.id = c.seguimiento_cc_id
            WHERE c.estado = 'EMITIDO' ORDER BY c.seguimiento_cc_id, c.numero""")
        for c in certificados:
            c["numero_texto"] = _cert_numero_texto(c["seguimiento_cc_id"], c["numero"])
            c["facturado"] = fac.facturado_certificado(conn, c["id"])
            c["pendiente"] = fac.pendiente_certificado(conn, c["id"])
        return {
            "clientes": fac._filas(conn, "SELECT codigo, razon_social, cuit FROM clientes ORDER BY razon_social"),
            "certificados": certificados,
            "ordenes_compra": fac._filas(conn, "SELECT o.id, o.seguimiento_cc_id, o.orden_compra, o.revision, o.moneda, s.cliente_codigo "
                                               "FROM Orden_de_compra_cliente o LEFT JOIN seguimiento_cc s ON s.id = o.seguimiento_cc_id "
                                               "ORDER BY o.id"),
            "centros_costos": fac._filas(conn, "SELECT id, nombre FROM centros_costos WHERE COALESCE(activo, 1) = 1 ORDER BY id"),
        }
    return _fac_ejecutar(op, escritura=False)


@app.put(FAC_API + "/config/{clave}")
async def fac_config(request: Request, clave: str):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    if clave not in fac.CONFIG_INICIAL:
        raise HTTPException(status_code=400, detail="Clave de configuración desconocida")

    def op(conn):
        valor = datos.get("valor")
        if clave == "adjuntos_requeridos":
            if not isinstance(valor, dict) or set(valor) - set(fac.ENTIDADES_ADJUNTO):
                raise fac.FacError("CONFIG", "adjuntos_requeridos debe indicar true/false por entidad")
            valor = {e: bool(valor.get(e, False)) for e in fac.ENTIDADES_ADJUNTO}
        elif clave == "adjuntos_almacenamiento" and valor not in ("ENLACE", "DISCO"):
            raise fac.FacError("CONFIG", "almacenamiento: ENLACE o DISCO")
        fac.guardar_config(conn, clave, valor, perfil["usuario"], fecha_actual_iso(), _fac_es_responsable(conn, perfil))
        return {"ok": True, "clave": clave, "valor": fac.leer_config(conn, clave)}
    return _fac_ejecutar(op)


@app.get(FAC_API + "/tablero")
def fac_tablero(request: Request, cliente: str = Query(default="")):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.tablero(conn, _fac_hoy(), cliente or None), escritura=False)


@app.get(FAC_API + "/eventos")
def fac_eventos(request: Request, entidad: str, entidad_id: int):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.eventos_de(conn, entidad.upper(), entidad_id), escritura=False)


# ---------------------------------------------------------------- pedidos de facturación

@app.get(FAC_API + "/pedidos")
def fac_listar_pedidos(request: Request, cliente: str = Query(default=""), estado: str = Query(default="")):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.listar_pedidos(conn, cliente or None, estado or None), escritura=False)


@app.get(FAC_API + "/pedidos/{pedido_id}")
def fac_obtener_pedido(request: Request, pedido_id: int):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.detalle_pedido(conn, pedido_id), escritura=False)


@app.get(FAC_API + "/certificados/{certificado_id}/precarga")
def fac_precarga_certificado(request: Request, certificado_id: int):
    """Datos para un pedido desde un certificado EMITIDO (Operaciones › Seguimiento de Cliente)."""
    _fac_perfil(request)

    def op(conn):
        c = fac._filas(conn, """
            SELECT c.id, c.seguimiento_cc_id, c.numero, c.moneda, c.total_a_facturar, c.periodo_desde, c.periodo_hasta, c.estado,
                   c.orden_compra_cliente_id, s.cliente_codigo, s.cotizacion, s.centro_costo_id, s.condiciones_comerciales,
                   o.orden_compra, o.revision, cc.nombre AS centro_costo
            FROM certificados_cliente c JOIN seguimiento_cc s ON s.id = c.seguimiento_cc_id
            LEFT JOIN Orden_de_compra_cliente o ON o.id = c.orden_compra_cliente_id
            LEFT JOIN centros_costos cc ON cc.id = s.centro_costo_id WHERE c.id = ?""", (certificado_id,))
        if not c or c[0]["estado"] != "EMITIDO":
            raise fac.FacError("NO_EXISTE", "certificado inexistente o no emitido")
        c = c[0]
        oc = " ".join(x for x in (c["orden_compra"], c["revision"]) if x)
        comprometido = fac._cert_comprometido(conn, certificado_id, 0)
        pendiente = fac.r2(c["total_a_facturar"]) - comprometido
        periodo = f"Período {facturacion_pdf.fecha(c['periodo_desde'])} al {facturacion_pdf.fecha(c['periodo_hasta'])}"
        return {
            "tipo_solicitado": "FACTURA", "cliente_codigo": c["cliente_codigo"], "moneda": c["moneda"], "cotizacion": c["cotizacion"],
            "orden_compra_cliente_id": c["orden_compra_cliente_id"], "oc_texto": oc, "centro_costo_id": c["centro_costo_id"],
            "seguimiento_cc_id": c["seguimiento_cc_id"], "observaciones": f"Centro de Costo {c['centro_costo_id']}" if c["centro_costo_id"] else "",
            "condiciones_comerciales": c["condiciones_comerciales"], "total_a_facturar": c["total_a_facturar"],
            "comprometido_en_pedidos": comprometido, "pendiente": pendiente,
            "linea": {"cantidad": 1, "precio_unitario": pendiente, "alicuota_iva": "21", "certificado_id": certificado_id,
                      "detalle": "\n".join(x for x in (f"Certificado N°{c['numero']}", c["centro_costo"] or "", periodo,
                                                         f"OC {oc}" if oc else "") if x)},
        }
    return _fac_ejecutar(op, escritura=False)


@app.post(FAC_API + "/pedidos")
async def fac_crear_pedido(request: Request):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_alta(request, datos, "PEDIDO",
                     lambda conn: fac.guardar_pedido_borrador(conn, datos, perfil["usuario"], fecha_actual_iso()))


@app.put(FAC_API + "/pedidos/{pedido_id}")
async def fac_actualizar_pedido(request: Request, pedido_id: int):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: {"id": fac.guardar_pedido_borrador(conn, datos, perfil["usuario"], fecha_actual_iso(), pedido_id)})


@app.delete(FAC_API + "/pedidos/{pedido_id}")
def fac_descartar_pedido(request: Request, pedido_id: int):
    perfil = _fac_perfil(request, carga=True)
    return _fac_ejecutar(lambda conn: fac.descartar_pedido(conn, pedido_id, perfil["usuario"], fecha_actual_iso()) or {"ok": True})


@app.post(FAC_API + "/pedidos/{pedido_id}/emitir")
async def fac_emitir_pedido(request: Request, pedido_id: int):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)

    def op(conn):
        numero = fac.emitir_pedido(conn, pedido_id, perfil["usuario"], fecha_actual_iso(), facturacion_pdf.generar_pdf,
                                   datos.get("adjuntos") or ())
        return {"id": pedido_id, "numero_solicitud": numero}
    return _fac_ejecutar(op)


@app.post(FAC_API + "/pedidos/{pedido_id}/anular")
async def fac_anular_pedido(request: Request, pedido_id: int):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: fac.anular_pedido(conn, pedido_id, datos.get("motivo"), perfil["usuario"], fecha_actual_iso(),
                                                        _fac_es_responsable(conn, perfil)) or {"ok": True})


@app.get(FAC_API + "/pedidos/{pedido_id}/pdf")
def fac_pdf_pedido(request: Request, pedido_id: int):
    _fac_perfil(request)

    def op(conn):
        fila = conn.execute("SELECT estado, snapshot_json, pdf_sha256, numero_solicitud FROM fac_pedidos WHERE id = ?", (pedido_id,)).fetchone()
        if not fila:
            raise fac.FacError("NO_EXISTE", "pedido inexistente")
        if fila["estado"] == "BORRADOR":
            snapshot = fac.detalle_pedido(conn, pedido_id)
            contenido, nombre = facturacion_pdf.generar_pdf(snapshot, marca="BORRADOR"), f"pedido_{pedido_id}_borrador.pdf"
        else:
            snapshot = json.loads(fila["snapshot_json"])
            contenido = facturacion_pdf.generar_pdf(snapshot)
            if hashlib.sha256(contenido).hexdigest() != fila["pdf_sha256"]:
                raise fac.FacError("INTEGRIDAD_PDF", "el PDF regenerado no coincide con el emitido (SHA-256); revise la versión del generador")
            if fila["estado"] == "ANULADO":
                contenido = facturacion_pdf.generar_pdf(snapshot, marca="ANULADO")
            nombre = f"Solicitud_emision_{fila['numero_solicitud']}.pdf"
        return Response(content=contenido, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{nombre}"'})
    return _fac_ejecutar(op, escritura=False)


# ---------------------------------------------------------------- comprobantes (FC / ND / NC)

@app.get(FAC_API + "/documentos")
def fac_listar_documentos(request: Request, cliente: str = Query(default=""), tipo: str = Query(default=""),
                          moneda: str = Query(default=""), estado: str = Query(default=""), desde: str = Query(default=""),
                          hasta: str = Query(default=""), pendientes: int = Query(default=0)):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.listar_documentos(conn, _fac_hoy(), cliente or None, tipo or None, moneda or None,
                                                            estado or None, desde or None, hasta or None, bool(pendientes)),
                         escritura=False)


@app.get(FAC_API + "/documentos/{documento_id}")
def fac_obtener_documento(request: Request, documento_id: int):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.detalle_documento(conn, documento_id, _fac_hoy()), escritura=False)


@app.post(FAC_API + "/documentos/validar")
async def fac_validar_documento(request: Request):
    """Vista previa sin guardar: importes calculados por el servidor y avisos (posible duplicado)."""
    _fac_perfil(request)
    datos = await _fac_cuerpo(request)

    def op(conn):
        imp, avisos = fac.advertencias_documento(conn, datos)
        return {"importes": imp, "avisos": avisos}
    return _fac_ejecutar(op, escritura=False)


@app.post(FAC_API + "/documentos")
async def fac_registrar_documento(request: Request):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)

    def registrar(conn):
        ahora = fecha_actual_iso()
        doc_id = fac.registrar_documento(conn, datos, perfil["usuario"], ahora, datos.get("adjuntos") or ())
        for a in datos.get("aplicaciones") or ():
            fac.aplicar_nc(conn, doc_id, a["documento_id"], a["importe"], perfil["usuario"], ahora)
        return doc_id
    return _fac_alta(request, datos, "DOCUMENTO", registrar)


@app.post(FAC_API + "/documentos/{documento_id}/aplicaciones")
async def fac_aplicar_nc(request: Request, documento_id: int):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)

    def op(conn):
        ahora = fecha_actual_iso()
        ids = [fac.aplicar_nc(conn, documento_id, a["documento_id"], a["importe"], perfil["usuario"], ahora)
               for a in datos.get("aplicaciones") or ()]
        if not ids:
            raise fac.FacError("APLICACION", "indique al menos una aplicación")
        return {"ids": ids}
    return _fac_ejecutar(op)


@app.post(FAC_API + "/documentos/{documento_id}/anular")
async def fac_anular_documento(request: Request, documento_id: int):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: fac.anular_documento(conn, documento_id, datos.get("motivo"), perfil["usuario"], fecha_actual_iso(),
                                                           _fac_es_responsable(conn, perfil)) or {"ok": True})


@app.post(FAC_API + "/aplicaciones/{aplicacion_id}/anular")
async def fac_anular_aplicacion(request: Request, aplicacion_id: int):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: fac.anular_aplicacion(conn, aplicacion_id, datos.get("motivo"), perfil["usuario"],
                                                            fecha_actual_iso(), _fac_es_responsable(conn, perfil)) or {"ok": True})


# ---------------------------------------------------------------- cobranzas

@app.get(FAC_API + "/recibos")
def fac_listar_recibos(request: Request, cliente: str = Query(default="")):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.listar_recibos(conn, cliente or None), escritura=False)


@app.post(FAC_API + "/recibos/sugerencia")
async def fac_sugerir_asignacion(request: Request):
    _fac_perfil(request)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: fac.sugerir_asignacion(conn, datos["cliente_codigo"], datos["moneda"], datos["importe"],
                                                             datos.get("tipo_cambio")), escritura=False)


@app.post(FAC_API + "/recibos")
async def fac_registrar_recibo(request: Request):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_alta(request, datos, "RECIBO",
                     lambda conn: fac.registrar_recibo(conn, datos, perfil["usuario"], fecha_actual_iso(), datos.get("adjuntos") or ()))


@app.post(FAC_API + "/recibos/{recibo_id}/imputaciones")
async def fac_imputar_a_cuenta(request: Request, recibo_id: int):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: fac.imputar_a_cuenta(conn, recibo_id, datos.get("imputaciones") or [], perfil["usuario"],
                                                           fecha_actual_iso()) or {"ok": True})


@app.post(FAC_API + "/recibos/{recibo_id}/anular")
async def fac_anular_recibo(request: Request, recibo_id: int):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: fac.anular_recibo(conn, recibo_id, datos.get("motivo"), perfil["usuario"], fecha_actual_iso(),
                                                        _fac_es_responsable(conn, perfil)) or {"ok": True})


@app.post(FAC_API + "/imputaciones/{imputacion_id}/anular")
async def fac_anular_imputacion(request: Request, imputacion_id: int):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: fac.anular_imputacion(conn, imputacion_id, datos.get("motivo"), perfil["usuario"],
                                                            fecha_actual_iso(), _fac_es_responsable(conn, perfil)) or {"ok": True})


@app.get(FAC_API + "/cuenta-corriente")
def fac_cuenta_corriente(request: Request, cliente: str, moneda: str):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.cuenta_corriente(conn, cliente, moneda, _fac_hoy()), escritura=False)


# ---------------------------------------------------------------- adjuntos (opcionales; hoy solo enlaces)

@app.post(FAC_API + "/adjuntos")
async def fac_agregar_adjunto(request: Request):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    entidad = str(datos.get("entidad", "")).upper()
    tablas = {"PEDIDO": "fac_pedidos", "DOCUMENTO": "fac_documentos", "RECIBO": "fac_recibos", "CORTE": "fac_cortes"}
    if entidad not in tablas:
        raise HTTPException(status_code=400, detail="Entidad de adjunto inválida")

    def op(conn):
        if not conn.execute(f"SELECT 1 FROM {tablas[entidad]} WHERE id = ?", (datos.get("entidad_id"),)).fetchone():
            raise fac.FacError("NO_EXISTE", "el registro al que se adjunta no existe")
        fac.adjuntar(conn, entidad, int(datos["entidad_id"]), {"tipo": datos.get("tipo") or "COMPROBANTE", "nombre": datos.get("nombre"),
                                                               "url_externa": datos.get("url_externa"), "ruta": datos.get("ruta")},
                     perfil["usuario"], fecha_actual_iso())
        return {"ok": True}
    return _fac_ejecutar(op)


# ---------------------------------------------------------------- corte de saldos iniciales

@app.get(FAC_API + "/corte")
def fac_obtener_corte(request: Request):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.resumen_corte(conn, _fac_hoy()), escritura=False)


@app.post(FAC_API + "/corte")
async def fac_crear_corte(request: Request):
    """La fecha puede quedar vacía: está pendiente de confirmar con Contabilidad."""
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: {"id": fac.crear_corte(conn, perfil["usuario"], fecha_actual_iso(), datos.get("fecha_corte") or None,
                                                             datos.get("observaciones"))})


@app.put(FAC_API + "/corte/fecha")
async def fac_fijar_fecha_corte(request: Request):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: fac.fijar_fecha_corte(conn, datos["fecha_corte"], perfil["usuario"], fecha_actual_iso()) or {"ok": True})


@app.post(FAC_API + "/corte/conciliacion")
async def fac_cargar_conciliacion(request: Request):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)

    def op(conn):
        corte = fac.corte_actual(conn)
        if not corte or corte["estado"] != "BORRADOR":
            raise fac.FacError("CORTE_CERRADO", "la conciliación se carga con el corte en borrador")
        fac.cargar_conciliacion(conn, corte["id"], datos["cliente_codigo"], datos["moneda"], datos["saldo_tango"], datos.get("nota"),
                                perfil["usuario"], fecha_actual_iso())
        fac.evento(conn, "CORTE", corte["id"], "CONCILIACION_CARGADA", perfil["usuario"], fecha_actual_iso(), datos)
        return {"ok": True}
    return _fac_ejecutar(op)


@app.post(FAC_API + "/corte/estimar")
async def fac_estimar_cancelado(request: Request):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)

    def op(conn):
        corte = fac.corte_actual(conn)
        if not corte:
            raise fac.FacError("CORTE_INEXISTENTE", "no hay corte creado")
        return {"filas": fac.estimar_por_antiguedad(conn, corte["id"], datos["cliente_codigo"], datos["moneda"], datos["saldo_tango"],
                                                    perfil["usuario"], fecha_actual_iso()), "criterio": "ESTIMADO_ANTIGUEDAD"}
    return _fac_ejecutar(op)


@app.post(FAC_API + "/corte/revisar")
async def fac_revisar_cancelado(request: Request):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    nuevas = {int(k): v for k, v in (datos.get("nuevas") or {}).items()}
    return _fac_ejecutar(lambda conn: fac.revisar_cancelaciones(conn, datos["cliente_codigo"], datos["moneda"], nuevas, datos.get("criterio"),
                                                                datos.get("nota"), perfil["usuario"], fecha_actual_iso(),
                                                                _fac_es_responsable(conn, perfil)) or {"ok": True})


@app.post(FAC_API + "/corte/confirmar")
def fac_confirmar_corte(request: Request):
    perfil = _fac_perfil(request, carga=True)
    return _fac_ejecutar(lambda conn: fac.confirmar_corte(conn, perfil["usuario"], fecha_actual_iso(),
                                                          _fac_es_responsable(conn, perfil)) or {"ok": True})


# ---------------------------------------------------------------- puesta en marcha: estado inicial por cliente y antecedentes

@app.get(FAC_API + "/puesta-en-marcha")
def fac_puesta_en_marcha(request: Request):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.puesta_en_marcha(conn), escritura=False)


@app.get(FAC_API + "/puesta-en-marcha/{cliente}")
def fac_detalle_inicial_cliente(request: Request, cliente: str):
    _fac_perfil(request)
    return _fac_ejecutar(lambda conn: fac.detalle_inicial_cliente(conn, cliente, _fac_hoy()), escritura=False)


@app.post(FAC_API + "/puesta-en-marcha/{cliente}/validar")
async def fac_validar_estado_inicial(request: Request, cliente: str):
    """Control explícito: solo un responsable (usuario nominal) valida el estado inicial y habilita al cliente."""
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: {"id": fac.validar_estado_inicial(conn, cliente, datos.get("situacion"), datos.get("nota"),
                                                                        perfil["usuario"], fecha_actual_iso(),
                                                                        _fac_es_responsable(conn, perfil))})


@app.post(FAC_API + "/puesta-en-marcha/{cliente}/reabrir")
async def fac_reabrir_estado_inicial(request: Request, cliente: str):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: fac.reabrir_estado_inicial(conn, cliente, datos.get("motivo"), perfil["usuario"], fecha_actual_iso(),
                                                                 _fac_es_responsable(conn, perfil)) or {"ok": True})


@app.post(FAC_API + "/antecedentes")
async def fac_registrar_antecedente(request: Request):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_alta(request, datos, "ANTECEDENTE", lambda conn: fac.registrar_antecedente(conn, datos, perfil["usuario"], fecha_actual_iso()))


@app.post(FAC_API + "/antecedentes/{antecedente_id}/anular")
async def fac_anular_antecedente(request: Request, antecedente_id: int):
    perfil = _fac_perfil(request, carga=True)
    datos = await _fac_cuerpo(request)
    return _fac_ejecutar(lambda conn: fac.anular_antecedente(conn, antecedente_id, datos.get("motivo"), perfil["usuario"], fecha_actual_iso(),
                                                             _fac_es_responsable(conn, perfil)) or {"ok": True})


# --- App móvil de Operadores (/operador) --------------------------------------
# Página pensada para el teléfono: el operador (empleado de `personal`) entra con
# su legajo y un PIN que crea él mismo la primera vez (validando su DNI contra el
# CUIL). Solo carga partes diarios y consulta los propios. Usa una cookie y una
# tabla de sesiones separadas de las del sistema de escritorio, limitadas a /operador.
OPERADOR_PATH = os.path.join(BASE_DIR, "operador.html")
OP_COOKIE_NAME = "op_session"
OP_SESION_DIAS = 30
OP_PIN_RE = re.compile(r"^\d{4,6}$")
OP_INTENTOS_POR_TRAMO = 5
OP_INTENTOS_MAXIMOS = 10
OP_BLOQUEO_MINUTOS = 15
OP_BLOQUEO_PERMANENTE = "9999-12-31 00:00:00"
OP_PBKDF2_ITERACIONES = 200_000
OP_CAMPOS_PARTE = (
    "ci", "fecha_parte", "nro_parte", "obra", "descripcion_trabajos", "turno", "acoplado",
    "cliente", "orden_compra", "hs_inicio", "hs_final", "total_hs", "km_inicio", "km_final",
    "km_total", "hs_desplazamiento", "hs_mantenimiento", "hs_reparaciones", "hs_disposicion",
    "no_programadas", "viajes", "gasoil", "aceite", "novedades", "firma_parte", "control_supervisor",
)
# Períodos de "Mis partes": cantidad de días hacia atrás (anio = desde el 1/1; todo = sin límite).
OP_PERIODOS_PARTES = {"30d": 30, "90d": 90, "anio": None, "todo": None}
OP_MSG_BLOQUEO_PERMANENTE = "Acceso bloqueado por demasiados intentos. Pedí a Administración que lo desbloquee."
OP_MSG_BLOQUEO_TEMPORAL = f"Demasiados intentos. Esperá {OP_BLOQUEO_MINUTOS} minutos y volvé a probar."


def _op_pin_hash(pin: str) -> str:
    sal = secrets.token_bytes(16)
    derivado = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), sal, OP_PBKDF2_ITERACIONES)
    return "pbkdf2_sha256$%d$%s$%s" % (OP_PBKDF2_ITERACIONES, sal.hex(), derivado.hex())


def _op_pin_verificar(pin: str, almacenado: str) -> bool:
    try:
        _, iteraciones, sal_hex, hash_hex = str(almacenado or "").split("$")
        derivado = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(sal_hex), int(iteraciones))
    except (ValueError, TypeError):
        return False
    return secrets.compare_digest(derivado.hex(), hash_hex)


def _op_dni_de_cuil(cuil) -> str:
    digitos = re.sub(r"\D", "", str(cuil or ""))
    return digitos[2:10].lstrip("0") if len(digitos) == 11 else ""


def _op_personal(conn, legajo):
    """Empleado activo por legajo (acepta ceros a la izquierda: "0032" -> 32)."""
    texto = str(legajo or "").strip()
    if not texto:
        return None
    candidatos = [texto]
    if texto.isdigit() and int(texto) > 0 and texto != str(int(texto)):
        candidatos.append(str(int(texto)))
    for candidato in candidatos:
        fila = conn.execute(
            """
            SELECT legajo, nombre, cuil FROM personal
            WHERE TRIM(CAST(legajo AS TEXT)) = ? AND UPPER(COALESCE(activo, 'ACTIVO')) = 'ACTIVO'
            LIMIT 1
            """,
            (candidato,),
        ).fetchone()
        if fila:
            return fila
    return None


def _op_registro(conn, legajo: str):
    conn.execute(
        "INSERT INTO operador_pines (legajo, actualizado_en) VALUES (?, ?) ON CONFLICT(legajo) DO NOTHING",
        (legajo, _sesion_texto(_sesion_ahora())),
    )
    return conn.execute("SELECT * FROM operador_pines WHERE legajo = ?", (legajo,)).fetchone()


def _op_controlar_bloqueo(registro):
    hasta = registro["bloqueado_hasta"] if registro else None
    if not hasta or hasta <= _sesion_texto(_sesion_ahora()):
        return
    if hasta == OP_BLOQUEO_PERMANENTE:
        raise HTTPException(status_code=423, detail=OP_MSG_BLOQUEO_PERMANENTE)
    raise HTTPException(status_code=429, detail=OP_MSG_BLOQUEO_TEMPORAL)


def _op_registrar_fallo(conn, legajo: str, mensaje: str):
    """Suma un intento fallido (bloqueo temporal cada 5, permanente a los 10) y corta la request."""
    fila = conn.execute("SELECT intentos_fallidos FROM operador_pines WHERE legajo = ?", (legajo,)).fetchone()
    intentos = (int(fila["intentos_fallidos"] or 0) if fila else 0) + 1
    bloqueo = None
    if intentos >= OP_INTENTOS_MAXIMOS:
        bloqueo = OP_BLOQUEO_PERMANENTE
    elif intentos % OP_INTENTOS_POR_TRAMO == 0:
        bloqueo = _sesion_texto(_sesion_ahora() + timedelta(minutes=OP_BLOQUEO_MINUTOS))
    conn.execute(
        """
        UPDATE operador_pines
        SET intentos_fallidos = ?, bloqueado_hasta = COALESCE(?, bloqueado_hasta), actualizado_en = ?
        WHERE legajo = ?
        """,
        (intentos, bloqueo, _sesion_texto(_sesion_ahora()), legajo),
    )
    conn.commit()
    if bloqueo == OP_BLOQUEO_PERMANENTE:
        raise HTTPException(status_code=423, detail=OP_MSG_BLOQUEO_PERMANENTE)
    if bloqueo:
        raise HTTPException(status_code=429, detail=OP_MSG_BLOQUEO_TEMPORAL)
    raise HTTPException(status_code=401, detail=mensaje)


def _op_iniciar_sesion(conn, request: Request, legajo: str, nombre: str):
    token = secrets.token_urlsafe(32)
    ahora = _sesion_ahora()
    conn.execute(
        "DELETE FROM operador_sesiones WHERE expira_en < ? OR revocada_en < ?",
        (_sesion_texto(ahora - timedelta(days=7)),) * 2,
    )
    conn.execute(
        """
        INSERT INTO operador_sesiones (token_hash, legajo, creada_en, expira_en, ip, user_agent)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            _sesion_token_hash(token), legajo, _sesion_texto(ahora),
            _sesion_texto(ahora + timedelta(days=OP_SESION_DIAS)),
            request.client.host if request.client else "",
            request.headers.get("user-agent", "")[:300],
        ),
    )
    conn.execute(
        """
        UPDATE operador_pines
        SET intentos_fallidos = 0, bloqueado_hasta = NULL, ultimo_acceso = ?, actualizado_en = ?
        WHERE legajo = ?
        """,
        (_sesion_texto(ahora), _sesion_texto(ahora), legajo),
    )
    conn.commit()
    response = JSONResponse({"ok": True, "legajo": legajo, "nombre": nombre})
    response.set_cookie(
        OP_COOKIE_NAME, token, max_age=OP_SESION_DIAS * 24 * 3600, httponly=True,
        samesite="lax", secure=_sesion_es_https(request), path="/operador",
    )
    return response


def _op_operador(request: Request):
    """Devuelve {legajo, nombre} del operador con sesión vigente o corta con 401."""
    token = str(request.cookies.get(OP_COOKIE_NAME, "")).strip()
    if token:
        with get_sqlite_connection() as conn:
            fila = conn.execute(
                """
                SELECT s.legajo FROM operador_sesiones s
                JOIN operador_pines p ON p.legajo = s.legajo AND p.pin_hash IS NOT NULL
                WHERE s.token_hash = ? AND s.revocada_en IS NULL AND s.expira_en > ?
                """,
                (_sesion_token_hash(token), _sesion_texto(_sesion_ahora())),
            ).fetchone()
            persona = _op_personal(conn, fila["legajo"]) if fila else None
            if persona:
                return {"legajo": str(persona["legajo"]).strip(), "nombre": str(persona["nombre"] or "").strip()}
    raise HTTPException(status_code=401, detail="Sesión vencida. Ingresá de nuevo con tu PIN.")


@app.get("/operador", response_class=HTMLResponse)
def operador_app_view():
    with open(OPERADOR_PATH, "r", encoding="utf-8") as f:
        return HTMLResponse(_versionar_assets(f.read()), headers={"Cache-Control": "no-store"})


@app.get("/operador/manifest.webmanifest")
def operador_manifest():
    return JSONResponse(
        {
            "name": "SMG Partes Diarios",
            "short_name": "SMG Partes",
            "start_url": "/operador",
            "scope": "/operador",
            "display": "standalone",
            "background_color": "#0f172a",
            "theme_color": "#0f172a",
            "icons": [
                {"src": "/Imagenes/smg-icono-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/Imagenes/smg-icono-512.png", "sizes": "512x512", "type": "image/png"},
            ],
        },
        media_type="application/manifest+json",
    )


@app.post("/operador/api/identificar")
async def operador_identificar(payload: dict = Body(...)):
    with get_sqlite_connection() as conn:
        persona = _op_personal(conn, payload.get("legajo"))
        if not persona:
            raise HTTPException(status_code=404, detail="No encontramos un empleado activo con ese legajo.")
        legajo = str(persona["legajo"]).strip()
        registro = conn.execute(
            "SELECT pin_hash, bloqueado_hasta FROM operador_pines WHERE legajo = ?", (legajo,)
        ).fetchone()
        _op_controlar_bloqueo(registro)
        return {"ok": True, "legajo": legajo, "tiene_pin": bool(registro and registro["pin_hash"])}


@app.post("/operador/api/registrar")
async def operador_registrar_pin(request: Request, payload: dict = Body(...)):
    pin = str(payload.get("pin") or "").strip()
    if not OP_PIN_RE.match(pin):
        raise HTTPException(status_code=400, detail="El PIN debe tener entre 4 y 6 números.")
    if pin != str(payload.get("pin_confirmacion") or "").strip():
        raise HTTPException(status_code=400, detail="Los dos PIN no coinciden.")
    if len(set(pin)) == 1 or pin in "0123456789" or pin in "9876543210":
        raise HTTPException(status_code=400, detail="Elegí un PIN menos obvio (sin números repetidos ni consecutivos).")
    with get_sqlite_connection() as conn:
        persona = _op_personal(conn, payload.get("legajo"))
        if not persona:
            raise HTTPException(status_code=404, detail="No encontramos un empleado activo con ese legajo.")
        legajo = str(persona["legajo"]).strip()
        registro = _op_registro(conn, legajo)
        _op_controlar_bloqueo(registro)
        if registro["pin_hash"]:
            raise HTTPException(status_code=409, detail="Ya tenés un PIN creado. Si lo olvidaste, pedilo en Administración.")
        dni_esperado = _op_dni_de_cuil(persona["cuil"])
        if not dni_esperado:
            raise HTTPException(status_code=409, detail="Tu legajo no tiene CUIL cargado. Avisá a Administración.")
        dni = re.sub(r"\D", "", str(payload.get("dni") or "")).lstrip("0")
        if not dni or not secrets.compare_digest(dni, dni_esperado):
            _op_registrar_fallo(conn, legajo, "El DNI no coincide con el registrado para ese legajo.")
        ahora = _sesion_texto(_sesion_ahora())
        conn.execute(
            """
            UPDATE operador_pines
            SET pin_hash = ?, pin_cifrado = ?, pin_creado_en = ?, actualizado_en = ?
            WHERE legajo = ?
            """,
            (_op_pin_hash(pin), _cifrar_password(pin) or None, ahora, ahora, legajo),
        )
        return _op_iniciar_sesion(conn, request, legajo, str(persona["nombre"] or "").strip())


@app.post("/operador/api/login")
async def operador_login(request: Request, payload: dict = Body(...)):
    pin = str(payload.get("pin") or "").strip()
    with get_sqlite_connection() as conn:
        persona = _op_personal(conn, payload.get("legajo"))
        if not persona:
            raise HTTPException(status_code=404, detail="No encontramos un empleado activo con ese legajo.")
        legajo = str(persona["legajo"]).strip()
        registro = _op_registro(conn, legajo)
        _op_controlar_bloqueo(registro)
        if not registro["pin_hash"]:
            raise HTTPException(status_code=409, detail="Todavía no creaste tu PIN.")
        if not OP_PIN_RE.match(pin) or not _op_pin_verificar(pin, registro["pin_hash"]):
            _op_registrar_fallo(conn, legajo, "PIN incorrecto.")
        return _op_iniciar_sesion(conn, request, legajo, str(persona["nombre"] or "").strip())


@app.post("/operador/api/logout")
def operador_logout(request: Request):
    token = str(request.cookies.get(OP_COOKIE_NAME, "")).strip()
    if token:
        with get_sqlite_connection() as conn:
            conn.execute(
                """
                UPDATE operador_sesiones SET revocada_en = ?, motivo_revocacion = 'LOGOUT'
                WHERE token_hash = ? AND revocada_en IS NULL
                """,
                (_sesion_texto(_sesion_ahora()), _sesion_token_hash(token)),
            )
            conn.commit()
    response = JSONResponse({"ok": True})
    response.delete_cookie(OP_COOKIE_NAME, path="/operador")
    return response


@app.get("/operador/api/yo")
def operador_yo(request: Request):
    return {"ok": True, **_op_operador(request)}


@app.get("/operador/api/metadata")
def operador_metadata(request: Request):
    _op_operador(request)
    with get_sqlite_connection() as conn:
        datos = _operaciones_metadata_datos(conn)
        pestanas_visibles = _op_tabs_leer(conn)
    return {
        "equipos": [{"ci": e["ci"], "display": e["display"]} for e in datos["equipos"]],
        "centros_costos": datos["centros_costos"],
        "clientes": datos["clientes"],
        "acoplados": datos["acoplados"],
        "turnos": datos["turnos"],
        "no_programadas_opciones": datos["no_programadas_opciones"],
        "firmas_supervisores": datos["firmas_supervisores"],
        # Supervisor de turno SMG: empleados activos (solo el nombre, como en el escritorio).
        "supervisores_smg": [m["nombre"] for m in datos["maquinistas"] if str(m["nombre"] or "").strip()],
        "pestanas_visibles": pestanas_visibles,
    }


@app.get("/operador/api/ultimos")
def operador_ultimos_valores(request: Request, ci: str = Query(..., min_length=1)):
    """Último horómetro y kilometraje final del equipo, para precargar los iniciales."""
    _op_operador(request)
    with get_sqlite_connection() as conn:
        hs = conn.execute(
            """
            SELECT hs_final FROM horas_maquinas
            WHERE UPPER(TRIM(ci)) = UPPER(TRIM(?))
              AND TRIM(COALESCE(CAST(hs_final AS TEXT), '')) NOT IN ('', '0')
            ORDER BY id DESC LIMIT 1
            """,
            (ci,),
        ).fetchone()
        km = conn.execute(
            """
            SELECT km_final FROM horas_maquinas
            WHERE UPPER(TRIM(ci)) = UPPER(TRIM(?)) AND COALESCE(km_final, 0) > 0
            ORDER BY id DESC LIMIT 1
            """,
            (ci,),
        ).fetchone()
    return {
        "hs_final": _parse_op_num(hs["hs_final"], 0.0) if hs else None,
        "km_final": float(km["km_final"]) if km else None,
    }


@app.get("/operador/api/partes")
def operador_listar_partes(
    request: Request,
    periodo: str = Query("30d"),
    ci: str = Query(""),
    proyecto: str = Query(""),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=50),
):
    """Partes propios paginados. Por defecto los últimos 30 días; se puede filtrar por equipo
    y proyecto. `opciones` trae los equipos y proyectos del operador en ese período."""
    operador = _op_operador(request)
    dias = OP_PERIODOS_PARTES.get(periodo)
    if periodo not in OP_PERIODOS_PARTES:
        periodo, dias = "30d", OP_PERIODOS_PARTES["30d"]
    condiciones, params = ["legajo_empleado = ?"], [operador["legajo"]]
    if periodo != "todo":
        hoy = datetime.now().date()
        desde = hoy.replace(month=1, day=1) if periodo == "anio" else hoy - timedelta(days=dias - 1)
        condiciones.append(f"{OP_FECHA_VALIDA} AND fecha_parte BETWEEN ? AND ?")
        params += [desde.isoformat(), hoy.isoformat()]
    filtro_periodo = " AND ".join(condiciones)
    params_periodo = list(params)
    ci = str(ci or "").strip()
    proyecto = str(proyecto or "").strip()
    if ci:
        condiciones.append("UPPER(TRIM(ci)) = UPPER(?)")
        params.append(ci)
    if proyecto:
        condiciones.append("TRIM(COALESCE(obra, '')) = ?")
        params.append(proyecto)
    filtro = " AND ".join(condiciones)
    with get_sqlite_connection() as conn:
        resumen = conn.execute(
            f"SELECT COUNT(*) AS total, ROUND(COALESCE(SUM({OP_HS_PARTE}), 0), 1) AS hs FROM horas_maquinas WHERE {filtro}",
            params,
        ).fetchone()
        total = resumen["total"]
        paginas = max(1, -(-total // limit))
        page = min(page, paginas)
        filas = conn.execute(
            f"""
            SELECT id, fecha_parte, nro_parte, ci, obra, cliente, turno, total_hs, km_total,
                   descripcion_trabajos, origen_carga, control, created_at
            FROM horas_maquinas
            WHERE {filtro}
            ORDER BY ({OP_FECHA_VALIDA}) DESC, fecha_parte DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            params + [limit, (page - 1) * limit],
        ).fetchall()
        equipos = [
            f[0] for f in conn.execute(
                f"""
                SELECT UPPER(TRIM(ci)) AS c FROM horas_maquinas
                WHERE {filtro_periodo} AND TRIM(COALESCE(ci, '')) != ''
                GROUP BY c ORDER BY COUNT(*) DESC, c
                """,
                params_periodo,
            )
        ]
        proyectos = [
            f[0] for f in conn.execute(
                f"""
                SELECT TRIM(obra) AS o FROM horas_maquinas
                WHERE {filtro_periodo} AND TRIM(COALESCE(obra, '')) != ''
                GROUP BY o ORDER BY COUNT(*) DESC, o
                """,
                params_periodo,
            )
        ]
    return {
        "ok": True,
        "periodo": periodo,
        "total": total,
        "hs": resumen["hs"],
        "page": page,
        "paginas": paginas,
        "limit": limit,
        "opciones": {"equipos": equipos, "proyectos": proyectos},
        "data": [dict(f) for f in filas],
    }


@app.get("/operador/api/partes/{id_parte}")
def operador_detalle_parte(request: Request, id_parte: int):
    operador = _op_operador(request)
    with get_sqlite_connection() as conn:
        fila = conn.execute(
            "SELECT * FROM horas_maquinas WHERE id = ? AND legajo_empleado = ?",
            (id_parte, operador["legajo"]),
        ).fetchone()
        if fila:
            data = dict(fila)
            data["foto"] = _foto_info(conn, fila)
    if not fila:
        raise HTTPException(status_code=404, detail="Parte no encontrado.")
    return {"ok": True, "data": data}


@app.post("/operador/api/partes")
async def operador_crear_parte(request: Request):
    """Alta de parte desde el teléfono: multipart con `datos` (JSON) y `foto` (JPEG, obligatoria)."""
    operador = _op_operador(request)
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise HTTPException(status_code=400, detail="La foto del parte es obligatoria.")
    formulario = await request.form()
    try:
        payload = json.loads(str(formulario.get("datos") or "{}"))
    except ValueError:
        raise HTTPException(status_code=400, detail="Los datos del parte no son válidos.")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Los datos del parte no son válidos.")
    foto = formulario.get("foto")
    if foto is None or not hasattr(foto, "read"):
        raise HTTPException(status_code=400, detail="La foto del parte es obligatoria.")
    contenido = await foto.read(FOTO_PARTE_MAX_BYTES + 1)
    if len(contenido) > FOTO_PARTE_MAX_BYTES:
        raise HTTPException(status_code=400, detail="La foto es demasiado grande (máximo 3 MB).")
    if not contenido.startswith(b"\xff\xd8\xff"):
        raise HTTPException(status_code=400, detail="La foto debe ser una imagen JPEG.")
    # Solo los campos que carga el operador; los de control de oficina (certificado, control)
    # quedan para el escritorio. Legajo y maquinista salen de la sesión. El supervisor de turno
    # SMG se valida contra los empleados activos (igual que en el escritorio).
    datos = {campo: payload.get(campo) for campo in OP_CAMPOS_PARTE}
    datos["proyecto"] = datos.get("obra")
    datos["legajo_empleado"] = operador["legajo"]
    datos["maquinista"] = operador["nombre"]

    fecha = str(datos.get("fecha_parte") or "").strip()
    try:
        fecha_dt = datetime.strptime(fecha, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="La fecha del parte no es válida.")
    if fecha_dt > datetime.now().date():
        raise HTTPException(status_code=400, detail="La fecha del parte no puede ser futura.")
    for inicio, fin, nombre in (("hs_inicio", "hs_final", "horómetro"), ("km_inicio", "km_final", "kilómetro")):
        valor_inicio = _parse_op_num(datos.get(inicio), 0.0)
        valor_fin = _parse_op_num(datos.get(fin), 0.0)
        if valor_inicio < 0 or valor_fin < 0:
            raise HTTPException(status_code=400, detail=f"El {nombre} no puede ser negativo.")
        if valor_fin > 0 and valor_fin < valor_inicio:
            raise HTTPException(status_code=400, detail=f"El {nombre} final no puede ser menor al inicial.")
    if _parse_op_num(datos.get("hs_reparaciones"), 0.0) <= 0:
        datos["no_programadas"] = ""
    elif str(datos.get("no_programadas") or "").strip() not in ("", "RM", "RED", "LOG", "MO"):
        raise HTTPException(status_code=400, detail="El código de No Programadas no es válido.")

    archivo = None
    with get_sqlite_connection() as conn:
        try:
            nuevo_id, ci, nro_parte = _insertar_parte_diario(conn, datos, origen_carga="APP_OPERADOR")
            archivo = _foto_guardar_archivo(nuevo_id, contenido)
            conn.execute(
                "INSERT INTO partes_fotos (parte_id, archivo, bytes, subida_en, subida_por) VALUES (?, ?, ?, ?, ?)",
                (nuevo_id, archivo, len(contenido), _sesion_texto(_sesion_ahora()), operador["legajo"]),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            if archivo:
                _foto_borrar_archivo(archivo)
            raise
    _mt_revisar_preventivo(ci)  # la lectura nueva puede vencer un preventivo
    return {"ok": True, "id": nuevo_id, "mensaje": f"Parte Nº {nro_parte} del equipo {ci} cargado."}


# Administración de PINs de operadores (solo ADMINISTRADOR).
@app.get("/admin/operadores-pin")
def admin_operadores_pin(request: Request):
    _requiere_modulo_administracion(request)
    ahora = _sesion_texto(_sesion_ahora())
    with get_sqlite_connection() as conn:
        filas = conn.execute(
            """
            SELECT TRIM(CAST(p.legajo AS TEXT)) AS legajo, p.nombre,
                   UPPER(COALESCE(p.activo, 'ACTIVO')) AS activo,
                   o.pin_hash IS NOT NULL AS tiene_pin, o.pin_creado_en, o.ultimo_acceso,
                   COALESCE(o.intentos_fallidos, 0) AS intentos_fallidos, o.bloqueado_hasta,
                   COALESCE(a.partes, 0) AS partes_app
            FROM personal p
            LEFT JOIN operador_pines o ON o.legajo = TRIM(CAST(p.legajo AS TEXT))
            LEFT JOIN (
                SELECT legajo_empleado, COUNT(*) AS partes FROM horas_maquinas
                WHERE origen_carga = 'APP_OPERADOR' GROUP BY legajo_empleado
            ) a ON a.legajo_empleado = TRIM(CAST(p.legajo AS TEXT))
            ORDER BY p.nombre COLLATE NOCASE
            """
        ).fetchall()
    resultado = []
    for fila in filas:
        item = dict(fila)
        item["tiene_pin"] = bool(item["tiene_pin"])
        item["bloqueado"] = bool(item["bloqueado_hasta"] and item["bloqueado_hasta"] > ahora)
        item["bloqueo_permanente"] = item["bloqueado_hasta"] == OP_BLOQUEO_PERMANENTE
        resultado.append(item)
    return resultado


@app.get("/admin/operadores-pin/{legajo}/pin")
def admin_operador_ver_pin(legajo: str, request: Request):
    _requiere_modulo_administracion(request)
    with get_sqlite_connection() as conn:
        fila = conn.execute("SELECT pin_hash, pin_cifrado FROM operador_pines WHERE legajo = ?", (legajo,)).fetchone()
        if not fila or not fila["pin_hash"]:
            raise HTTPException(status_code=404, detail="Ese operador todavía no creó su PIN.")
        pin = _descifrar_password(fila["pin_cifrado"] or "")
        _registrar_acceso_admin(conn, request, "PIN_OPERADOR_VISUALIZADO", f"legajo={legajo}")
        conn.commit()
    if pin is None:
        return {"pin": None, "mensaje": "No disponible (falta PASSWORD_ENCRYPTION_KEY). Use 'Resetear' para que el operador cree uno nuevo."}
    return {"pin": pin}


@app.post("/admin/operadores-pin/{legajo}/reset")
def admin_operador_reset_pin(legajo: str, request: Request):
    """Borra el PIN y cierra sus sesiones: el operador vuelve a crearlo validando su DNI."""
    _requiere_modulo_administracion(request)
    ahora = _sesion_texto(_sesion_ahora())
    with get_sqlite_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE operador_pines
            SET pin_hash = NULL, pin_cifrado = NULL, pin_creado_en = NULL,
                intentos_fallidos = 0, bloqueado_hasta = NULL, actualizado_en = ?
            WHERE legajo = ?
            """,
            (ahora, legajo),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Ese operador no tiene PIN.")
        conn.execute(
            """
            UPDATE operador_sesiones SET revocada_en = ?, motivo_revocacion = 'PIN_RESETEADO'
            WHERE legajo = ? AND revocada_en IS NULL
            """,
            (ahora, legajo),
        )
        _registrar_acceso_admin(conn, request, "PIN_OPERADOR_RESETEADO", f"legajo={legajo}")
        conn.commit()
    return {"ok": True}


@app.post("/admin/operadores-pin/{legajo}/desbloquear")
def admin_operador_desbloquear(legajo: str, request: Request):
    _requiere_modulo_administracion(request)
    with get_sqlite_connection() as conn:
        conn.execute(
            """
            UPDATE operador_pines SET intentos_fallidos = 0, bloqueado_hasta = NULL, actualizado_en = ?
            WHERE legajo = ?
            """,
            (_sesion_texto(_sesion_ahora()), legajo),
        )
        _registrar_acceso_admin(conn, request, "PIN_OPERADOR_DESBLOQUEADO", f"legajo={legajo}")
        conn.commit()
    return {"ok": True}


# --- Menú principal del operador: indicadores y ranking ----------------------
# Horas = horas trabajadas del parte (total_hs). Un parte diario no puede superar
# 24 hs: los valores mayores (errores de carga históricos) se recortan a 24 para
# que no distorsionen el ranking. Solo cuentan fechas ISO válidas del período.
OP_PERIODOS = {"mes": "Este mes", "mes_anterior": "Mes anterior", "trimestre": "Últimos 3 meses", "anio": "Este año"}
OP_HS_PARTE = "MIN(MAX(COALESCE(total_hs, 0), 0), 24)"
OP_FECHA_VALIDA = "fecha_parte GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'"
# Los equipos cuyo código empieza con "V" (camionetas y minibuses) no cuentan para los indicadores.
OP_EQUIPO_COMPUTABLE = "UPPER(TRIM(COALESCE(ci, ''))) NOT LIKE 'V%'"


def _op_rango_periodo(periodo: str, hoy):
    """(desde, hasta, desde_anterior, hasta_anterior) del período; hasta nunca supera hoy."""
    if periodo == "mes_anterior":
        fin = hoy.replace(day=1) - timedelta(days=1)
        desde, hasta = fin.replace(day=1), fin
        fin_ant = desde - timedelta(days=1)
        return desde, hasta, fin_ant.replace(day=1), fin_ant
    if periodo == "trimestre":
        desde = hoy - timedelta(days=89)
        return desde, hoy, desde - timedelta(days=90), desde - timedelta(days=1)
    if periodo == "anio":
        desde = hoy.replace(month=1, day=1)
        hasta_ant = hoy - timedelta(days=366 if hoy.month > 2 and hoy.year % 4 == 0 else 365)
        return desde, hoy, desde.replace(year=desde.year - 1), hasta_ant
    desde = hoy.replace(day=1)
    fin_ant = desde - timedelta(days=1)
    # Mismo tramo del mes anterior (del 1 al mismo día), para comparar parejo.
    dia = min(hoy.day, fin_ant.day)
    return desde, hoy, fin_ant.replace(day=1), fin_ant.replace(day=dia)


def _op_nombre_corto(nombre: str) -> str:
    texto = " ".join(str(nombre or "").split())
    if "," in texto:
        apellido, resto = [p.strip() for p in texto.split(",", 1)]
        return f"{apellido}, {resto[:1]}." if resto else apellido
    partes = texto.split(" ")
    return f"{partes[0]} {partes[1][:1]}." if len(partes) > 1 else texto


def _op_base_indicadores():
    """Filtro común de indicadores (fecha válida en rango, con legajo, sin equipos "V")."""
    return (
        f"{OP_FECHA_VALIDA} AND fecha_parte BETWEEN ? AND ? AND TRIM(COALESCE(legajo_empleado, '')) != '' "
        f"AND {OP_EQUIPO_COMPUTABLE}"
    )


def _op_ranking(conn, rango, yo: str, proyecto: str = ""):
    """Ranking de horas por operador; con `proyecto` solo cuenta las horas en ese centro de costos."""
    condicion, params = _op_base_indicadores(), list(rango)
    if proyecto:
        condicion += " AND TRIM(COALESCE(h.obra, '')) = ?"
        params.append(proyecto)
    filas = conn.execute(
        f"""
        SELECT h.legajo_empleado AS legajo, MAX(COALESCE(p.nombre, h.maquinista)) AS nombre,
               COUNT(*) AS partes, ROUND(SUM({OP_HS_PARTE}), 1) AS hs,
               COUNT(DISTINCT h.fecha_parte) AS dias, COUNT(DISTINCT UPPER(TRIM(h.ci))) AS equipos
        FROM horas_maquinas h
        LEFT JOIN personal p ON TRIM(CAST(p.legajo AS TEXT)) = h.legajo_empleado
        WHERE {condicion}
        GROUP BY h.legajo_empleado
        ORDER BY hs DESC, partes DESC, nombre
        """,
        params,
    ).fetchall()
    return [
        {
            "posicion": posicion, "nombre": _op_nombre_corto(fila["nombre"]),
            "hs": fila["hs"] or 0, "partes": fila["partes"], "dias": fila["dias"],
            "equipos": fila["equipos"], "yo": fila["legajo"] == yo,
        }
        for posicion, fila in enumerate(filas, start=1)
    ]


def _op_top_ranking(ranking):
    """Top 10 y, si el operador quedó afuera, su fila al final."""
    top = ranking[:10]
    mio = next((r for r in ranking if r["yo"]), None)
    if mio and mio["posicion"] > 10:
        top.append(mio)
    return top


@app.get("/operador/api/resumen")
def operador_resumen(request: Request, periodo: str = Query("mes")):
    operador = _op_operador(request)
    if periodo not in OP_PERIODOS:
        periodo = "mes"
    hoy = datetime.now().date()
    desde, hasta, desde_ant, hasta_ant = _op_rango_periodo(periodo, hoy)
    rango = (desde.isoformat(), hasta.isoformat())
    base = _op_base_indicadores()
    yo = operador["legajo"]

    with get_sqlite_connection() as conn:
        ranking = _op_ranking(conn, rango, yo)
        mio = next((r for r in ranking if r["yo"]), None)

        k = conn.execute(
            f"""
            SELECT COUNT(*) AS partes, ROUND(COALESCE(SUM({OP_HS_PARTE}), 0), 1) AS hs,
                   COUNT(DISTINCT fecha_parte) AS dias, COUNT(DISTINCT UPPER(TRIM(ci))) AS equipos,
                   COUNT(DISTINCT CASE WHEN TRIM(COALESCE(obra, '')) != '' THEN obra END) AS proyectos,
                   ROUND(COALESCE(SUM(MAX(COALESCE(km_total, 0), 0)), 0)) AS km,
                   ROUND(COALESCE(SUM(MAX(COALESCE(gasoil, 0), 0)), 0)) AS gasoil,
                   COALESCE(SUM(CASE WHEN TRIM(COALESCE(control, '')) != '' THEN 1 ELSE 0 END), 0) AS controlados
            FROM horas_maquinas WHERE {base} AND legajo_empleado = ?
            """,
            rango + (yo,),
        ).fetchone()
        hs_anterior = conn.execute(
            f"SELECT COALESCE(SUM({OP_HS_PARTE}), 0) FROM horas_maquinas WHERE {base} AND legajo_empleado = ?",
            (desde_ant.isoformat(), hasta_ant.isoformat(), yo),
        ).fetchone()[0]

        # Serie temporal: por día (mes), por semana (3 meses) o por mes (año).
        if periodo in ("mes", "mes_anterior"):
            clave, granularidad = "fecha_parte", "dia"
        elif periodo == "trimestre":
            clave, granularidad = "date(fecha_parte, '-' || ((CAST(strftime('%w', fecha_parte) AS INTEGER) + 6) % 7) || ' days')", "semana"
        else:
            clave, granularidad = "substr(fecha_parte, 1, 7)", "mes"
        valores = {
            f["k"]: (f["hs"], f["partes"])
            for f in conn.execute(
                f"""
                SELECT {clave} AS k, ROUND(SUM({OP_HS_PARTE}), 1) AS hs, COUNT(*) AS partes
                FROM horas_maquinas WHERE {base} AND legajo_empleado = ? GROUP BY k
                """,
                rango + (yo,),
            )
        }
        serie = []
        if granularidad == "dia":
            dia = desde
            while dia <= hasta:
                hs, partes = valores.get(dia.isoformat(), (0, 0))
                serie.append({"k": dia.isoformat(), "hs": hs, "partes": partes})
                dia += timedelta(days=1)
        elif granularidad == "semana":
            lunes = desde - timedelta(days=desde.weekday())
            while lunes <= hasta:
                hs, partes = valores.get(lunes.isoformat(), (0, 0))
                serie.append({"k": lunes.isoformat(), "hs": hs, "partes": partes})
                lunes += timedelta(days=7)
        else:
            for mes in range(1, hasta.month + 1):
                k_mes = f"{hasta.year}-{mes:02d}"
                hs, partes = valores.get(k_mes, (0, 0))
                serie.append({"k": k_mes, "hs": hs, "partes": partes})

        por_equipo = [
            dict(f) for f in conn.execute(
                f"""
                SELECT UPPER(TRIM(h.ci)) AS ci, MAX(TRIM(COALESCE(v.marca, '') || ' ' || COALESCE(v.modelo, ''))) AS detalle,
                       ROUND(SUM({OP_HS_PARTE}), 1) AS hs, COUNT(*) AS partes
                FROM horas_maquinas h
                LEFT JOIN vehiculos v ON UPPER(TRIM(v.codigo)) = UPPER(TRIM(h.ci))
                WHERE {base} AND h.legajo_empleado = ?
                GROUP BY UPPER(TRIM(h.ci)) ORDER BY hs DESC, partes DESC LIMIT 6
                """,
                rango + (yo,),
            )
        ]
        por_proyecto = [
            dict(f) for f in conn.execute(
                f"""
                SELECT COALESCE(NULLIF(TRIM(obra), ''), 'Sin centro de costos') AS proyecto,
                       ROUND(SUM({OP_HS_PARTE}), 1) AS hs, COUNT(*) AS partes
                FROM horas_maquinas WHERE {base} AND legajo_empleado = ?
                GROUP BY proyecto ORDER BY hs DESC, partes DESC LIMIT 6
                """,
                rango + (yo,),
            )
        ]
        proyectos_disponibles = [
            dict(f) for f in conn.execute(
                f"""
                SELECT TRIM(obra) AS proyecto, ROUND(SUM({OP_HS_PARTE}), 1) AS hs, COUNT(*) AS partes
                FROM horas_maquinas WHERE {base} AND legajo_empleado = ? AND TRIM(COALESCE(obra, '')) != ''
                GROUP BY TRIM(obra) ORDER BY hs DESC, partes DESC
                """,
                rango + (yo,),
            )
        ]

    total_operadores = len(ranking)
    promedio = round(sum(r["hs"] for r in ranking) / total_operadores, 1) if total_operadores else 0
    return {
        "ok": True,
        "periodo": periodo,
        "periodo_nombre": OP_PERIODOS[periodo],
        "desde": rango[0],
        "hasta": rango[1],
        "kpis": {
            **dict(k),
            "pendientes": (k["partes"] or 0) - (k["controlados"] or 0),
            "hs_anterior": round(hs_anterior or 0, 1),
            "hs_por_dia": round(k["hs"] / k["dias"], 1) if k["dias"] else 0,
        },
        "posicion": mio["posicion"] if mio else None,
        "total_operadores": total_operadores,
        "promedio_hs": promedio,
        "lider_hs": ranking[0]["hs"] if ranking else 0,
        "ranking": _op_top_ranking(ranking),
        "proyectos_disponibles": proyectos_disponibles,
        "serie": {"granularidad": granularidad, "datos": serie},
        "por_equipo": por_equipo,
        "por_proyecto": por_proyecto,
    }


@app.get("/operador/api/ranking")
def operador_ranking(request: Request, periodo: str = Query("mes"), proyecto: str = Query("")):
    """Ranking de horas del período; con `proyecto` compara solo las horas hechas en ese proyecto.

    Solo se aceptan proyectos en los que el operador trabajó en el período.
    """
    operador = _op_operador(request)
    if periodo not in OP_PERIODOS:
        periodo = "mes"
    desde, hasta, _, _ = _op_rango_periodo(periodo, datetime.now().date())
    rango = (desde.isoformat(), hasta.isoformat())
    proyecto = str(proyecto or "").strip()
    with get_sqlite_connection() as conn:
        if proyecto:
            propio = conn.execute(
                f"""
                SELECT 1 FROM horas_maquinas
                WHERE {_op_base_indicadores()} AND legajo_empleado = ? AND TRIM(COALESCE(obra, '')) = ?
                LIMIT 1
                """,
                rango + (operador["legajo"], proyecto),
            ).fetchone()
            if not propio:
                raise HTTPException(status_code=400, detail="Ese proyecto no está entre los tuyos en este período.")
        ranking = _op_ranking(conn, rango, operador["legajo"], proyecto)
    mio = next((r for r in ranking if r["yo"]), None)
    return {
        "ok": True,
        "periodo": periodo,
        "proyecto": proyecto,
        "posicion": mio["posicion"] if mio else None,
        "total_operadores": len(ranking),
        "ranking": _op_top_ranking(ranking),
    }


# --- Foto del parte ----------------------------------------------------------
# El operador adjunta una foto (obligatoria) al cargar el parte. Queda en el servidor
# hasta que el parte se controla en el escritorio: ahí se guarda en la PC con el nombre
# Parte_<Nº>_<CI>_<fecha>.jpg y, confirmado el guardado, se borra del servidor.
DOC_PARTES_DIR = os.path.join(DATA_DIR, "Doc_Partes")
FOTO_PARTE_MAX_BYTES = 3 * 1024 * 1024  # el teléfono la manda comprimida (≤ ~600 KB)


def _foto_ruta(archivo: str) -> str:
    base = os.path.realpath(DOC_PARTES_DIR)
    ruta = os.path.realpath(os.path.join(base, archivo))
    if os.path.commonpath([base, ruta]) != base:
        raise HTTPException(status_code=400, detail="Ruta de foto inválida.")
    return ruta


def _foto_guardar_archivo(parte_id: int, contenido: bytes) -> str:
    ahora = datetime.now()
    relativo = os.path.join(f"{ahora:%Y}", f"{ahora:%m}", f"{parte_id}_{secrets.token_hex(6)}.jpg")
    ruta = _foto_ruta(relativo)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "wb") as f:
        f.write(contenido)
    return relativo


def _foto_borrar_archivo(archivo: str):
    try:
        os.remove(_foto_ruta(archivo))
    except FileNotFoundError:
        pass
    except OSError:
        logger.exception("No se pudo borrar la foto del parte %s", archivo)


def _foto_nombre_archivo(parte) -> str:
    """Parte_<Nº>_<CI>_<fecha>.jpg, sin caracteres que Windows no acepta en nombres de archivo."""
    def limpio(valor, defecto):
        texto = re.sub(r'[\\/:*?"<>|\s]+', "-", str(valor or "").strip()).strip("-.")
        return texto or defecto
    return f"Parte_{limpio(parte['nro_parte'], parte['id'])}_{limpio(parte['ci'], 'SIN-CI')}_{limpio(parte['fecha_parte'], 'sin-fecha')}.jpg"


def _foto_info(conn, parte):
    fila = conn.execute("SELECT * FROM partes_fotos WHERE parte_id = ?", (parte["id"],)).fetchone()
    if not fila:
        return None
    return {
        "en_servidor": bool(fila["archivo"]),
        "bytes": fila["bytes"],
        "subida_en": fila["subida_en"],
        "nombre_archivo": fila["nombre_archivo"] or _foto_nombre_archivo(parte),
        "archivada_en": fila["archivada_en"],
        "archivada_por": fila["archivada_por"],
    }


def _foto_respuesta(conn, parte, descargar: bool):
    fila = conn.execute("SELECT archivo FROM partes_fotos WHERE parte_id = ?", (parte["id"],)).fetchone()
    if not fila or not fila["archivo"]:
        raise HTTPException(status_code=404, detail="La foto de este parte ya no está en el servidor.")
    ruta = _foto_ruta(fila["archivo"])
    if not os.path.exists(ruta):
        raise HTTPException(status_code=404, detail="No se encontró el archivo de la foto.")
    return FileResponse(
        ruta, media_type="image/jpeg", filename=_foto_nombre_archivo(parte),
        content_disposition_type="attachment" if descargar else "inline",
        headers={"Cache-Control": "private, no-store"},
    )


@app.get("/operador/api/partes/{id_parte}/foto")
def operador_foto_parte(request: Request, id_parte: int):
    operador = _op_operador(request)
    with get_sqlite_connection() as conn:
        parte = conn.execute(
            "SELECT id, nro_parte, ci, fecha_parte FROM horas_maquinas WHERE id = ? AND legajo_empleado = ?",
            (id_parte, operador["legajo"]),
        ).fetchone()
        if not parte:
            raise HTTPException(status_code=404, detail="Parte no encontrado.")
        return _foto_respuesta(conn, parte, descargar=False)


@app.get("/operaciones/horas-maquinas/{id_parte}/foto")
def escritorio_foto_parte(request: Request, id_parte: int, descargar: int = Query(0)):
    _requiere_accion(request, "operaciones", "carga_partes_diarios", "consultar")
    with get_sqlite_connection() as conn:
        parte = conn.execute("SELECT id, nro_parte, ci, fecha_parte FROM horas_maquinas WHERE id = ?", (id_parte,)).fetchone()
        if not parte:
            raise HTTPException(status_code=404, detail="Parte diario no encontrado")
        return _foto_respuesta(conn, parte, descargar=bool(descargar))


@app.post("/operaciones/horas-maquinas/{id_parte}/foto/archivar")
def escritorio_archivar_foto(request: Request, id_parte: int):
    """Se llama cuando la foto ya se guardó en la PC: la quita del servidor y deja constancia."""
    perfil = _requiere_accion(request, "operaciones", "carga_partes_diarios", "controlar")
    usuario = str(perfil.get("usuario") or perfil.get("nombre_apellido") or "").strip()
    with get_sqlite_connection() as conn:
        parte = conn.execute(
            "SELECT id, nro_parte, ci, fecha_parte, control FROM horas_maquinas WHERE id = ?", (id_parte,)
        ).fetchone()
        if not parte:
            raise HTTPException(status_code=404, detail="Parte diario no encontrado")
        if not str(parte["control"] or "").strip():
            raise HTTPException(status_code=400, detail="Primero hay que controlar el parte.")
        fila = conn.execute("SELECT archivo FROM partes_fotos WHERE parte_id = ?", (id_parte,)).fetchone()
        if not fila:
            raise HTTPException(status_code=404, detail="Este parte no tiene foto.")
        if fila["archivo"]:
            conn.execute(
                """
                UPDATE partes_fotos SET archivo = NULL, archivada_en = ?, archivada_por = ?, nombre_archivo = ?
                WHERE parte_id = ?
                """,
                (_sesion_texto(_sesion_ahora()), usuario, _foto_nombre_archivo(parte), id_parte),
            )
            conn.commit()
            _foto_borrar_archivo(fila["archivo"])
        return {"ok": True, "foto": _foto_info(conn, parte)}


def _foto_purgar_controlados():
    """Una vez controlado el parte, la foto no se guarda en el servidor: al iniciar se borran
    las que hayan quedado pendientes (p. ej. de cuando existía la opción "Más tarde")."""
    try:
        with get_sqlite_connection() as conn:
            filas = conn.execute(
                """
                SELECT f.parte_id, f.archivo, h.id, h.nro_parte, h.ci, h.fecha_parte
                FROM partes_fotos f JOIN horas_maquinas h ON h.id = f.parte_id
                WHERE COALESCE(f.archivo, '') <> '' AND TRIM(COALESCE(h.control, '')) <> ''
                """
            ).fetchall()
            if not filas:
                return
            ahora = _sesion_texto(_sesion_ahora())
            for fila in filas:
                conn.execute(
                    """
                    UPDATE partes_fotos SET archivo = NULL, archivada_en = ?, archivada_por = ?, nombre_archivo = ?
                    WHERE parte_id = ?
                    """,
                    (ahora, "Sistema (limpieza)", _foto_nombre_archivo(fila), fila["parte_id"]),
                )
            conn.commit()
        for fila in filas:
            _foto_borrar_archivo(fila["archivo"])
        logger.info("Fotos de partes controlados eliminadas del servidor: %s", len(filas))
    except Exception:
        logger.exception("No se pudieron eliminar las fotos de partes controlados")


def _verificar_partes_hasta_20260730():
    """Migración única (2026-11-26): los partes pendientes con fecha hasta el 30/07/2026 pasan a
    verificados. Los que ya tenían control no se tocan; los posteriores quedan pendientes."""
    nombre = "verificar_partes_hasta_20260730"
    fecha = """CASE
        WHEN fecha_parte GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]*' THEN substr(fecha_parte, 1, 10)
        WHEN fecha_parte GLOB '[0-3][0-9]/[0-1][0-9]/[0-9][0-9][0-9][0-9]*'
            THEN substr(fecha_parte, 7, 4) || '-' || substr(fecha_parte, 4, 2) || '-' || substr(fecha_parte, 1, 2)
    END"""
    try:
        with get_sqlite_connection() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS migraciones_unicas (nombre TEXT PRIMARY KEY, aplicada_en TEXT, detalle TEXT)"
            )
            if conn.execute("SELECT 1 FROM migraciones_unicas WHERE nombre = ?", (nombre,)).fetchone():
                return
            n = conn.execute(
                f"""
                UPDATE horas_maquinas SET control = ?
                WHERE TRIM(COALESCE(control, '')) = '' AND ({fecha}) <= '2026-07-30'
                """,
                ("Verificado (masivo al 30/07/2026)",),
            ).rowcount
            conn.execute(
                "INSERT INTO migraciones_unicas (nombre, aplicada_en, detalle) VALUES (?, ?, ?)",
                (nombre, _sesion_texto(_sesion_ahora()), f"{n} partes marcados como verificados"),
            )
            conn.commit()
        logger.info("Partes hasta el 30/07/2026 marcados como verificados: %s", n)
    except Exception:
        logger.exception("No se pudieron marcar como verificados los partes hasta el 30/07/2026")


_verificar_partes_hasta_20260730()
_foto_purgar_controlados()


# --- Operaciones › Dashboard: partes diarios (app de operadores) -------------
# Solo lectura. Por defecto mira los partes cargados desde la app (origen_carga =
# 'APP_OPERADOR'); con origen=todos/escritorio incluye el resto. "Pendiente de
# revisión" = parte sin `control` (nadie lo marcó como controlado en Operaciones).
ADM_PARTES_ORIGENES = {"app", "todos", "escritorio"}
ADM_PARTES_PENDIENTE = "TRIM(COALESCE(h.control, '')) = ''"
ADM_PARTES_HS = "MIN(MAX(COALESCE(h.total_hs, 0), 0), 24)"
# Nombre por legajo; se une sobre filas ya agrupadas/limitadas (unir fila a fila es lento).
ADM_PER_CTE = "per AS (SELECT TRIM(CAST(legajo AS TEXT)) AS leg, MAX(nombre) AS nombre FROM personal GROUP BY 1)"


def _adm_obra(alias: str = "h") -> str:
    return f"COALESCE(NULLIF(TRIM({alias}.obra), ''), 'Sin centro de costos')"


def _adm_fecha_iso(valor: str, defecto):
    try:
        return datetime.strptime(str(valor or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return defecto


def _adm_partes_filtro(origen: str, desde: str, hasta: str, obra: str, legajo: str, ci: str, estado: str):
    condiciones = [
        "h.fecha_parte GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'",
        "h.fecha_parte BETWEEN ? AND ?",
    ]
    params = [desde, hasta]
    if origen == "app":
        condiciones.append("h.origen_carga = 'APP_OPERADOR'")
    elif origen == "escritorio":
        condiciones.append("COALESCE(h.origen_carga, '') != 'APP_OPERADOR'")
    if obra:
        condiciones.append(f"{_adm_obra()} = ?")
        params.append(obra)
    if legajo:
        condiciones.append("TRIM(COALESCE(h.legajo_empleado, '')) = ?")
        params.append(legajo)
    if ci:
        condiciones.append("UPPER(TRIM(COALESCE(h.ci, ''))) = ?")
        params.append(ci.upper())
    if estado == "pendientes":
        condiciones.append(ADM_PARTES_PENDIENTE)
    elif estado == "controlados":
        condiciones.append(f"NOT ({ADM_PARTES_PENDIENTE})")
    return " AND ".join(condiciones), params


def _hm_exportar_panel(perfil, desde, hasta, origen, estado, obra, legajo, ci, columnas, subtotales):
    """Excel del Panel de operaciones: los mismos partes que cuenta "Partes cargados" (_adm_partes_filtro),
    con las columnas elegidas (lista blanca en partes_excel.COLUMNAS) y en el orden fecha → equipo → turno."""
    import partes_excel as pex

    try:
        cols = pex.validar_columnas(columnas)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    hoy = datetime.now().date()
    d_hasta = _adm_fecha_iso(hasta, hoy)
    d_desde = _adm_fecha_iso(desde, d_hasta - timedelta(days=29))
    if d_desde > d_hasta:
        d_desde, d_hasta = d_hasta, d_desde
    origen = origen if origen in ADM_PARTES_ORIGENES else "app"
    estado = estado if estado in {"pendientes", "controlados"} else ""
    obra, legajo, ci = (obra or "").strip(), (legajo or "").strip(), (ci or "").strip()
    where, params = _adm_partes_filtro(origen, d_desde.isoformat(), d_hasta.isoformat(), obra, legajo, ci, estado)

    with get_sqlite_connection() as conn:
        filas = [dict(f) for f in conn.execute(f"SELECT h.* FROM horas_maquinas h WHERE {where}", params)]
        if not filas:
            raise HTTPException(status_code=404, detail="No hay partes para exportar")
        personal = {
            f[0]: (f[1] or "").strip()
            for f in conn.execute("SELECT TRIM(CAST(legajo AS TEXT)), MAX(nombre) FROM personal GROUP BY 1")
        }
        vehiculos = {
            f[0]: (f[1] or "").strip()
            for f in conn.execute(
                "SELECT UPPER(TRIM(codigo)), MAX(TRIM(COALESCE(tipo, '') || ' ' || COALESCE(marca, '') || ' ' || COALESCE(modelo, ''))) "
                "FROM vehiculos GROUP BY 1"
            )
        }
    for f in filas:
        f["_nombre_personal"] = personal.get(str(f.get("legajo_empleado") or "").strip(), "")

    clientes = sorted({str(f.get("cliente") or "").strip() for f in filas} - {""})
    operador = "Todos"
    if legajo:
        operador = f"{personal.get(legajo) or next((f['maquinista'] for f in filas if f.get('maquinista')), '')} ({legajo})".strip()
    contexto = [
        ("Obra / Centro de costos", obra or "Todos"),
        ("Cliente", (clientes[0] if len(clientes) == 1 else "Varios" if clientes else "—") if obra else "Todos"),
        ("Período", f"{d_desde:%d/%m/%Y} – {d_hasta:%d/%m/%Y}"),
        ("Equipo", ci.upper() or "Todos"),
        ("Operador", operador),
        ("Estado", pex.ESTADO_TXT.get(estado, "Todos")),
        ("Origen", pex.ORIGEN_TXT.get(origen, "Todos")),
    ]
    sin_controlar = sum(1 for f in filas if not am.controlado(f))
    if sin_controlar:
        contexto.append(("Estado del dato", am.leyenda_preliminar(sin_controlar, len(filas))))
    meta = {
        "empresa": EMPRESA_MEMBRETE,
        "usuario": perfil.get("nombre_apellido") or perfil.get("usuario") or "",
        "emitido": datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=3),  # hora de Argentina
        "contexto": contexto,
        "logo": os.path.join(BASE_DIR, "Imagenes", "smg-icono-192.png"),
        "vehiculos": vehiculos,
        "titulo_archivo": f"Partes diarios de equipos {d_desde:%d/%m/%Y} – {d_hasta:%d/%m/%Y}",
    }
    contenido = pex.generar(filas, cols, meta, subtotales=subtotales)
    nombre = pex.nombre_archivo(obra, d_desde, d_hasta)
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre}"',
            "X-Total-Partes": str(len(filas)),
            "Access-Control-Expose-Headers": "Content-Disposition, X-Total-Partes",
        },
    )


@app.get("/operaciones/dashboard-partes")
def operaciones_dashboard_partes(
    request: Request,
    desde: str = Query(""),
    hasta: str = Query(""),
    origen: str = Query("app"),
    obra: str = Query(""),
    legajo: str = Query(""),
    ci: str = Query(""),
    estado: str = Query(""),
):
    _requiere_accion(request, "operaciones", "dashboard", "ver")
    hoy = datetime.now().date()
    d_hasta = _adm_fecha_iso(hasta, hoy)
    d_desde = _adm_fecha_iso(desde, d_hasta - timedelta(days=29))
    if d_desde > d_hasta:
        d_desde, d_hasta = d_hasta, d_desde
    origen = origen if origen in ADM_PARTES_ORIGENES else "app"
    estado = estado if estado in {"pendientes", "controlados"} else ""
    obra, legajo, ci = obra.strip(), legajo.strip(), ci.strip()
    rango = (d_desde.isoformat(), d_hasta.isoformat())
    where, params = _adm_partes_filtro(origen, *rango, obra, legajo, ci, estado)
    # Las opciones de los filtros salen del período/origen sin los demás filtros, para poder cambiarlos.
    where_opc, params_opc = _adm_partes_filtro(origen, *rango, "", "", "", "")
    ahora_utc = _sesion_ahora().replace(tzinfo=None)
    ahora_txt = _sesion_texto(_sesion_ahora())
    # Pendiente "atrasado" = el parte es de hace más de 3 días y nadie lo controló.
    hace_3_dias = (hoy - timedelta(days=3)).isoformat()
    obra_sql = _adm_obra()

    with get_sqlite_connection() as conn:
        k = dict(conn.execute(
            f"""
            SELECT COUNT(*) AS partes,
                   COALESCE(SUM(CASE WHEN {ADM_PARTES_PENDIENTE} THEN 1 ELSE 0 END), 0) AS pendientes,
                   COALESCE(SUM(CASE WHEN {ADM_PARTES_PENDIENTE} AND h.fecha_parte < ? THEN 1 ELSE 0 END), 0) AS pendientes_viejos,
                   ROUND(COALESCE(SUM({ADM_PARTES_HS}), 0), 1) AS hs,
                   COUNT(DISTINCT NULLIF(UPPER(TRIM(h.ci)), '')) AS equipos,
                   COUNT(DISTINCT {obra_sql}) AS obras,
                   COUNT(DISTINCT NULLIF(TRIM(h.legajo_empleado), '')) AS operadores,
                   COUNT(DISTINCT h.fecha_parte) AS dias,
                   ROUND(COALESCE(SUM(MAX(COALESCE(h.km_total, 0), 0)), 0)) AS km,
                   ROUND(COALESCE(SUM(MAX(COALESCE(h.gasoil, 0), 0)), 0)) AS gasoil,
                   COALESCE(SUM(CASE WHEN TRIM(COALESCE(h.control_supervisor, '')) = '' THEN 1 ELSE 0 END), 0) AS sin_supervisor,
                   COALESCE(SUM(CASE WHEN COALESCE(h.total_hs, 0) > 24 THEN 1 ELSE 0 END), 0) AS mas_de_24hs,
                   COALESCE(SUM(CASE WHEN UPPER(COALESCE(h.turno, '')) LIKE 'N%' THEN 1 ELSE 0 END), 0) AS turno_noche
            FROM horas_maquinas h WHERE {where}
            """,
            [hace_3_dias] + params,
        ).fetchone())
        k["controlados"] = k["partes"] - k["pendientes"]
        k["pct_controlados"] = round(100 * k["controlados"] / k["partes"]) if k["partes"] else None
        k["turno_dia"] = k["partes"] - k["turno_noche"]

        # Fotos de partes del período que siguen en el servidor (se archivan al controlar en Operaciones).
        k["fotos_en_servidor"] = conn.execute(
            f"""
            SELECT COUNT(*) FROM horas_maquinas h JOIN partes_fotos f ON f.parte_id = h.id
            WHERE {where} AND f.archivo IS NOT NULL
            """,
            params,
        ).fetchone()[0]

        # Partes cargados hoy (created_at está en UTC; Argentina = UTC-3), sin importar el período.
        origen_cond = {
            "app": "origen_carga = 'APP_OPERADOR'",
            "escritorio": "COALESCE(origen_carga, '') != 'APP_OPERADOR'",
            "todos": "1 = 1",
        }[origen]
        k["cargados_hoy"] = conn.execute(
            f"SELECT COUNT(*) FROM horas_maquinas WHERE {origen_cond} AND date(created_at, '-3 hours') = ?",
            (hoy.isoformat(),),
        ).fetchone()[0]

        serie_db = {
            f["fecha"]: dict(f)
            for f in conn.execute(
                f"""
                SELECT h.fecha_parte AS fecha, COUNT(*) AS partes,
                       SUM(CASE WHEN {ADM_PARTES_PENDIENTE} THEN 1 ELSE 0 END) AS pendientes,
                       ROUND(SUM({ADM_PARTES_HS}), 1) AS hs
                FROM horas_maquinas h WHERE {where} GROUP BY h.fecha_parte
                """,
                params,
            )
        }
        serie = []
        if (d_hasta - d_desde).days <= 92:
            granularidad = "dia"
            dia = d_desde
            while dia <= d_hasta:
                f = serie_db.get(dia.isoformat(), {"partes": 0, "pendientes": 0, "hs": 0})
                serie.append({"k": dia.isoformat(), "partes": f["partes"], "pendientes": f["pendientes"], "hs": f["hs"] or 0})
                dia += timedelta(days=1)
        else:
            granularidad = "mes"
            meses = {}
            for fecha, f in serie_db.items():
                m = meses.setdefault(fecha[:7], {"k": fecha[:7], "partes": 0, "pendientes": 0, "hs": 0})
                m["partes"] += f["partes"]
                m["pendientes"] += f["pendientes"]
                m["hs"] = round(m["hs"] + (f["hs"] or 0), 1)
            mes = d_desde.replace(day=1)
            while mes <= d_hasta:
                serie.append(meses.get(f"{mes:%Y-%m}", {"k": f"{mes:%Y-%m}", "partes": 0, "pendientes": 0, "hs": 0}))
                mes = (mes + timedelta(days=32)).replace(day=1)

        por_obra = [
            dict(f) for f in conn.execute(
                f"""
                SELECT {obra_sql} AS obra, MAX(h.cliente) AS cliente, COUNT(*) AS partes,
                       ROUND(SUM({ADM_PARTES_HS}), 1) AS hs,
                       COUNT(DISTINCT NULLIF(UPPER(TRIM(h.ci)), '')) AS equipos,
                       COUNT(DISTINCT NULLIF(TRIM(h.legajo_empleado), '')) AS operadores,
                       SUM(CASE WHEN {ADM_PARTES_PENDIENTE} THEN 1 ELSE 0 END) AS pendientes,
                       MAX(h.fecha_parte) AS ultima_fecha
                FROM horas_maquinas h WHERE {where}
                GROUP BY 1 ORDER BY hs DESC, partes DESC
                """,
                params,
            )
        ]
        por_equipo = [
            dict(f) for f in conn.execute(
                f"""
                WITH base AS (
                    SELECT UPPER(TRIM(h.ci)) AS eq, h.fecha_parte, h.hs_final, h.legajo_empleado, h.control,
                           h.total_hs, h.km_total, {obra_sql} AS obra_n,
                           ROW_NUMBER() OVER (
                               PARTITION BY UPPER(TRIM(h.ci)) ORDER BY h.fecha_parte DESC, h.id DESC
                           ) AS orden
                    FROM horas_maquinas h WHERE {where} AND TRIM(COALESCE(h.ci, '')) != ''
                ),
                agg AS (
                    SELECT h.eq AS ci, COUNT(*) AS partes, ROUND(SUM({ADM_PARTES_HS}), 1) AS hs,
                           ROUND(SUM(MAX(COALESCE(h.km_total, 0), 0))) AS km,
                           COUNT(DISTINCT NULLIF(TRIM(h.legajo_empleado), '')) AS operadores,
                           SUM(CASE WHEN {ADM_PARTES_PENDIENTE} THEN 1 ELSE 0 END) AS pendientes,
                           MAX(h.fecha_parte) AS ultima_fecha,
                           MAX(CASE WHEN h.orden = 1 THEN h.hs_final END) AS ultimo_horometro,
                           MAX(CASE WHEN h.orden = 1 THEN h.obra_n END) AS ultima_obra
                    FROM base h GROUP BY h.eq
                ),
                veh AS (
                    SELECT UPPER(TRIM(codigo)) AS eq,
                           MAX(TRIM(COALESCE(tipo, '') || ' ' || COALESCE(marca, '') || ' ' || COALESCE(modelo, ''))) AS detalle
                    FROM vehiculos GROUP BY UPPER(TRIM(codigo))
                )
                SELECT a.*, veh.detalle FROM agg a LEFT JOIN veh ON veh.eq = a.ci
                ORDER BY a.hs DESC, a.partes DESC
                """,
                params,
            )
        ]
        por_operador = [
            dict(f) for f in conn.execute(
                f"""
                WITH agg AS (
                    SELECT TRIM(h.legajo_empleado) AS legajo, MAX(h.maquinista) AS maquinista,
                           COUNT(*) AS partes, ROUND(SUM({ADM_PARTES_HS}), 1) AS hs,
                           COUNT(DISTINCT h.fecha_parte) AS dias,
                           COUNT(DISTINCT NULLIF(UPPER(TRIM(h.ci)), '')) AS equipos,
                           SUM(CASE WHEN {ADM_PARTES_PENDIENTE} THEN 1 ELSE 0 END) AS pendientes,
                           MAX(h.fecha_parte) AS ultima_fecha, MAX(h.created_at) AS ultima_carga
                    FROM horas_maquinas h
                    WHERE {where} AND TRIM(COALESCE(h.legajo_empleado, '')) != ''
                    GROUP BY TRIM(h.legajo_empleado)
                ), {ADM_PER_CTE}
                SELECT a.legajo, COALESCE(per.nombre, a.maquinista) AS nombre, a.partes, a.hs, a.dias,
                       a.equipos, a.pendientes, a.ultima_fecha, a.ultima_carga,
                       o.ultimo_acceso, o.pin_hash IS NOT NULL AS usa_app
                FROM agg a
                LEFT JOIN per ON per.leg = a.legajo
                LEFT JOIN operador_pines o ON o.legajo = a.legajo
                ORDER BY a.hs DESC, a.partes DESC
                """,
                params,
            )
        ]
        pendientes = [
            dict(f) for f in conn.execute(
                f"""
                WITH sel AS (
                    SELECT h.id, h.nro_parte, h.fecha_parte, h.created_at, UPPER(TRIM(h.ci)) AS ci,
                           h.maquinista, TRIM(h.legajo_empleado) AS legajo, {obra_sql} AS obra, h.turno,
                           h.total_hs, h.control_supervisor, h.origen_carga, h.hs_inicio, h.km_inicio
                    FROM horas_maquinas h WHERE {where} AND {ADM_PARTES_PENDIENTE}
                    ORDER BY {_hm_orden_correlativo("h", desc=False)} LIMIT 300
                ), {ADM_PER_CTE}
                SELECT s.*, COALESCE(per.nombre, s.maquinista) AS operador, f.parte_id IS NOT NULL AS tiene_foto
                FROM sel s LEFT JOIN per ON per.leg = s.legajo LEFT JOIN partes_fotos f ON f.parte_id = s.id
                ORDER BY {_hm_orden_correlativo("s", desc=False)}
                """,
                params,
            )
        ]
        for fila in pendientes:
            fila["tiene_foto"] = bool(fila["tiene_foto"])
            fila["dias_espera"] = (hoy - _adm_fecha_iso(fila["fecha_parte"], hoy)).days
        recientes = [
            dict(f) for f in conn.execute(
                f"""
                WITH sel AS (
                    SELECT h.id, h.nro_parte, h.fecha_parte, h.created_at, UPPER(TRIM(h.ci)) AS ci,
                           h.maquinista, TRIM(h.legajo_empleado) AS legajo, {obra_sql} AS obra,
                           h.turno, h.total_hs, h.control, h.origen_carga
                    FROM horas_maquinas h WHERE {where} ORDER BY h.created_at DESC, h.id DESC LIMIT 15
                ), {ADM_PER_CTE}
                SELECT s.*, COALESCE(per.nombre, s.maquinista) AS operador
                FROM sel s LEFT JOIN per ON per.leg = s.legajo
                ORDER BY s.created_at DESC, s.id DESC
                """,
                params,
            )
        ]

        app_operadores = dict(conn.execute(
            """
            SELECT COUNT(*) AS con_pin,
                   COALESCE(SUM(CASE WHEN bloqueado_hasta > ? THEN 1 ELSE 0 END), 0) AS bloqueados,
                   COALESCE(SUM(CASE WHEN ultimo_acceso >= ? THEN 1 ELSE 0 END), 0) AS accedieron_7d
            FROM operador_pines WHERE pin_hash IS NOT NULL
            """,
            (ahora_txt, _sesion_texto(ahora_utc - timedelta(days=7))),
        ).fetchone())
        activos = {r["legajo"] for r in por_operador}
        app_operadores["con_pin_sin_partes"] = [
            dict(f) for f in conn.execute(
                """
                SELECT o.legajo, COALESCE(p.nombre, o.legajo) AS nombre, o.ultimo_acceso
                FROM operador_pines o LEFT JOIN personal p ON TRIM(CAST(p.legajo AS TEXT)) = o.legajo
                WHERE o.pin_hash IS NOT NULL ORDER BY nombre COLLATE NOCASE
                """
            )
            if f["legajo"] not in activos
        ]

        opciones = {
            "obras": [f[0] for f in conn.execute(
                f"SELECT DISTINCT {obra_sql} AS o FROM horas_maquinas h WHERE {where_opc} ORDER BY o COLLATE NOCASE",
                params_opc,
            )],
            "operadores": [dict(f) for f in conn.execute(
                f"""
                WITH agg AS (
                    SELECT TRIM(h.legajo_empleado) AS legajo, MAX(h.maquinista) AS maquinista
                    FROM horas_maquinas h WHERE {where_opc} AND TRIM(COALESCE(h.legajo_empleado, '')) != ''
                    GROUP BY TRIM(h.legajo_empleado)
                ), {ADM_PER_CTE}
                SELECT a.legajo, COALESCE(per.nombre, a.maquinista) AS nombre
                FROM agg a LEFT JOIN per ON per.leg = a.legajo ORDER BY nombre COLLATE NOCASE
                """,
                params_opc,
            )],
            "equipos": [f[0] for f in conn.execute(
                f"""
                SELECT DISTINCT UPPER(TRIM(h.ci)) AS c FROM horas_maquinas h
                WHERE {where_opc} AND TRIM(COALESCE(h.ci, '')) != '' ORDER BY c
                """,
                params_opc,
            )],
        }
        combustible_pendiente = combustible.pendientes(conn)

    return {
        "ok": True,
        "filtros": {"desde": rango[0], "hasta": rango[1], "origen": origen, "obra": obra, "legajo": legajo, "ci": ci, "estado": estado},
        "generado_en": ahora_txt,
        "kpis": k,
        "app_operadores": app_operadores,
        "serie": {"granularidad": granularidad, "datos": serie},
        "por_obra": por_obra,
        "por_equipo": por_equipo,
        "por_operador": por_operador,
        "pendientes": pendientes,
        "recientes": recientes,
        "opciones": opciones,
        "combustible": combustible_pendiente,
    }


# ============================================================================
# Operaciones › Actas de Medición: partes diarios de los equipos elegidos en un período,
# vinculados a los ítems de una OC del cliente para certificar. Lógica en actas_medicion.py.
# ============================================================================
import actas_medicion as am  # noqa: E402

AM_API = "/api/actas-medicion"
AM_JS_PATH = os.path.join(BASE_DIR, "actas_medicion.js")
AM_ESTADO_HTTP = {"PERMISO": 403, "NO_EXISTE": 404, "DUPLICADO": 409, "INMUTABLE": 409}
AM_SEG_RUTA = "/operaciones/seguimiento-cliente/{seguimiento_id}"


def _am_requiere(request: Request, accion: str):
    return _requiere_accion(request, "operaciones", am.PANEL, accion)


def _am_ejecutar(operacion, escritura=True):
    conn = get_sqlite_connection()
    try:
        if escritura:
            conn.execute("BEGIN IMMEDIATE")
        resultado = operacion(conn)
        if escritura:
            conn.commit()
        return resultado
    except am.AmError as exc:
        conn.rollback()
        return JSONResponse({"detail": exc.mensaje, "codigo": exc.codigo}, status_code=AM_ESTADO_HTTP.get(exc.codigo, 400))
    except HTTPException:
        conn.rollback()
        raise
    except sqlite3.Error as exc:
        conn.rollback()
        mensaje = str(exc)
        if "AM_INMUTABLE" in mensaje:
            return JSONResponse({"detail": mensaje.split(": ", 1)[-1], "codigo": "INMUTABLE"}, status_code=409)
        if isinstance(exc, sqlite3.IntegrityError):
            return JSONResponse({"detail": f"La operación viola una regla de integridad: {exc}", "codigo": "INTEGRIDAD"}, status_code=409)
        return JSONResponse({"detail": f"Error de base de datos: {exc}", "codigo": "BASE"}, status_code=500)
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        conn.rollback()
        return JSONResponse({"detail": f"Datos incompletos o inválidos ({exc})", "codigo": "DATOS"}, status_code=400)
    finally:
        conn.close()


async def _am_json(request: Request):
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="El cuerpo de la solicitud no es un JSON válido.")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="El cuerpo de la solicitud debe ser un objeto JSON.")
    return payload


@app.get("/operaciones/actas-medicion.js")
def am_script(request: Request):
    _requiere_modulo(request, "operaciones")
    return FileResponse(AM_JS_PATH, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get(AM_API + "/opciones")
def am_opciones(request: Request):
    _am_requiere(request, "consultar")
    return _am_ejecutar(am.opciones, escritura=False)


@app.get(AM_API + "/equipos-con-partes")
def am_equipos_con_partes(request: Request, desde: str, hasta: str):
    _am_requiere(request, "consultar")
    return _am_ejecutar(lambda conn: am.equipos_con_partes(conn, desde, hasta), escritura=False)


@app.get(AM_API + "/sugerencia")
def am_sugerencia(request: Request, oc: int):
    _am_requiere(request, "consultar")
    return _am_ejecutar(lambda conn: am.sugerencia(conn, oc), escritura=False)


@app.get(AM_API + "/actas")
def am_listar(request: Request, seguimiento: int = 0):
    _am_requiere(request, "consultar")
    return _am_ejecutar(lambda conn: am.listar(conn, seguimiento or None), escritura=False)


@app.post(AM_API + "/actas")
async def am_crear(request: Request):
    perfil = _am_requiere(request, "generar")
    datos = await _am_json(request)
    return _am_ejecutar(lambda conn: am.crear(conn, datos, perfil["usuario"]))


@app.post(AM_API + "/vista-previa")
async def am_vista_previa(request: Request):
    """Calcula sin guardar, para ver el resultado mientras se arma el acta."""
    _am_requiere(request, "consultar")
    datos = await _am_json(request)
    return _am_ejecutar(lambda conn: am.vista_previa(conn, datos), escritura=False)


@app.get(AM_API + "/actas/{acta_id}")
def am_obtener(request: Request, acta_id: int):
    _am_requiere(request, "consultar")
    return _am_ejecutar(lambda conn: am.obtener(conn, acta_id), escritura=False)


@app.put(AM_API + "/actas/{acta_id}")
async def am_actualizar(request: Request, acta_id: int):
    perfil = _am_requiere(request, "generar")
    datos = await _am_json(request)
    return _am_ejecutar(lambda conn: am.actualizar(conn, acta_id, datos, perfil["usuario"]))


@app.delete(AM_API + "/actas/{acta_id}")
def am_eliminar(request: Request, acta_id: int):
    perfil = _am_requiere(request, "generar")
    return _am_ejecutar(lambda conn: am.eliminar(conn, acta_id, perfil["usuario"]))


@app.post(AM_API + "/actas/{acta_id}/cerrar")
def am_cerrar(request: Request, acta_id: int):
    perfil = _am_requiere(request, "aprobar")
    return _am_ejecutar(lambda conn: am.cerrar(conn, acta_id, perfil["usuario"]))


@app.post(AM_API + "/actas/{acta_id}/reabrir")
def am_reabrir(request: Request, acta_id: int):
    perfil = _am_requiere(request, "aprobar")
    return _am_ejecutar(lambda conn: am.reabrir(conn, acta_id, perfil["usuario"]))


@app.post(AM_API + "/actas/{acta_id}/anular")
async def am_anular(request: Request, acta_id: int):
    perfil = _am_requiere(request, "anular")
    datos = await _am_json(request)
    return _am_ejecutar(lambda conn: am.anular(conn, acta_id, datos.get("motivo"), perfil["usuario"]))


@app.get(AM_API + "/actas/{acta_id}/excel")
def am_excel(request: Request, acta_id: int):
    _am_requiere(request, "consultar")

    def op(conn):
        contenido, nombre = am.exportar_excel(conn, acta_id)
        return Response(contenido, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"'})
    return _am_ejecutar(op, escritura=False)


@app.put(AM_API + "/actas/{acta_id}/graficos")
async def am_graficos(request: Request, acta_id: int):
    """Elige y ordena los gráficos KPI del acta (también en una cerrada: no cambia el resultado)."""
    perfil = _am_requiere(request, "generar")
    datos = await _am_json(request)
    return _am_ejecutar(lambda conn: am.guardar_graficos(conn, acta_id, datos.get("graficos"), perfil["usuario"]))


# ---- Conexión con Certificados del Seguimiento de Cliente (precarga) ----
@app.get(AM_SEG_RUTA + "/actas-medicion")
def am_cert_actas(request: Request, seguimiento_id: int, oc: int = 0):
    _cert_requiere(request, "certificar")
    return _am_ejecutar(lambda conn: am.actas_para_certificado(conn, seguimiento_id, oc or None), escritura=False)


@app.get(AM_SEG_RUTA + "/actas-medicion/{acta_id}/precarga")
def am_cert_precarga(request: Request, seguimiento_id: int, acta_id: int):
    _cert_requiere(request, "certificar")

    def op(conn):
        datos = am.precarga_certificado(conn, acta_id)
        if datos["seguimiento_cc_id"] != seguimiento_id:
            raise am.AmError("DATOS", "el acta es de otro seguimiento")
        return datos
    return _am_ejecutar(op, escritura=False)


@app.post(AM_SEG_RUTA + "/actas-medicion/{acta_id}/vincular")
async def am_cert_vincular(request: Request, seguimiento_id: int, acta_id: int):
    perfil = _cert_requiere(request, "certificar")
    datos = await _am_json(request)
    return _am_ejecutar(lambda conn: am.vincular_certificado(conn, acta_id, int(datos.get("certificado_id") or 0), perfil["usuario"]))


@app.get(AM_SEG_RUTA + "/certificados/{certificado_id}/acta-medicion")
def am_cert_acta_de(request: Request, seguimiento_id: int, certificado_id: int):
    _cert_requiere(request, "consultar")
    return _am_ejecutar(lambda conn: am.acta_de_certificado(conn, certificado_id) or {}, escritura=False)


# ============================================================================
# Operaciones › Supervisor de obra: sus obras, sin datos económicos. Lógica y alcance en supervisor_obra.py.
# ============================================================================
SO_JS_PATH = os.path.join(BASE_DIR, "supervisor_obra.js")


def _so_ejecutar(request: Request, operacion, escritura=False):
    """Corre operacion(conn, ccs) con los centros de costos del usuario: el supervisor, los asignados; el administrador, todos."""
    perfil = _usuario_autenticado(request)
    if _es_supervisor_obra(perfil):
        return _am_ejecutar(lambda conn: operacion(conn, perfil["centros_costos"]), escritura=escritura)
    _requiere_administrador(request)
    return _am_ejecutar(lambda conn: operacion(conn, supervisor_obra.centros_activos(conn)), escritura=escritura)


@app.get("/operaciones/obras", response_class=HTMLResponse)
def so_vista_administrador(request: Request):
    """La misma vista del supervisor, para el administrador. El supervisor la tiene en /operaciones."""
    try:
        _requiere_administrador(request)
    except HTTPException:
        return RedirectResponse("/operaciones", status_code=302)
    return _leer_html(SUPERVISOR_OBRA_PATH)


@app.get("/operaciones/supervisor-obra.js")
def so_script(request: Request):
    _requiere_modulo(request, "operaciones")
    return FileResponse(SO_JS_PATH, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get(supervisor_obra.API + "/contexto")
def so_contexto(request: Request):
    todas = not _es_supervisor_obra(_usuario_autenticado(request))
    return _so_ejecutar(request, lambda conn, ccs: {**supervisor_obra.contexto(conn, ccs), "todas": todas})


@app.get(supervisor_obra.API + "/panel")
def so_panel(request: Request, desde: str, hasta: str, cc: int = 0):
    return _so_ejecutar(request, lambda conn, ccs: supervisor_obra.panel(conn, ccs, desde, hasta, cc))


@app.get(supervisor_obra.API + "/equipos")
def so_equipos(request: Request, cc: int = 0):
    return _so_ejecutar(request, lambda conn, ccs: supervisor_obra.equipos(conn, ccs, cc))


@app.get(supervisor_obra.API + "/partes")
def so_partes(request: Request, desde: str, hasta: str, cc: int = 0, ci: str = "", estado: str = "", q: str = "", pagina: int = Query(1, ge=1)):
    return _so_ejecutar(request, lambda conn, ccs: supervisor_obra.partes_lista(conn, ccs, desde, hasta, cc, ci, estado, q, pagina))


@app.get(supervisor_obra.API + "/partes/opciones")
def so_partes_opciones(request: Request):
    """Catálogos para corregir un parte: los mismos del escritorio."""
    def opciones(conn, ccs):
        datos = _operaciones_metadata_datos(conn)
        return {"equipos": [{"ci": e["ci"], "display": e["display"]} for e in datos["equipos"]], "centros_costos": datos["centros_costos"],
                "clientes": datos["clientes"], "acoplados": datos["acoplados"], "turnos": datos["turnos"],
                "no_programadas": datos["no_programadas_opciones"], "firmas": datos["firmas_supervisores"],
                "operadores": [{"legajo": str(m["legajo"] or "").strip(), "nombre": str(m["nombre"] or "").strip()} for m in datos["maquinistas"]]}
    return _so_ejecutar(request, opciones)


@app.get(supervisor_obra.API + "/partes/{parte_id}")
def so_parte(request: Request, parte_id: int):
    return _so_ejecutar(request, lambda conn, ccs: supervisor_obra.parte_detalle(conn, ccs, parte_id))


@app.put(supervisor_obra.API + "/partes/{parte_id}")
def so_revisar_parte(request: Request, parte_id: int, payload: dict = Body(...)):
    """El supervisor corrige un parte sin controlar de sus obras. Se aplica y queda registrado para que Administración lo valide."""
    perfil = _usuario_autenticado(request)
    usuario = str(perfil.get("usuario") or perfil.get("nombre_apellido") or "").strip()

    def revisar(conn, ccs):
        actual = supervisor_obra.parte_para_revisar(conn, ccs, parte_id)
        nro = _actualizar_parte_diario(conn, parte_id, supervisor_obra.datos_revision(conn, actual, payload))
        nuevo = dict(conn.execute("SELECT * FROM horas_maquinas WHERE id = ?", (parte_id,)).fetchone())
        cambios = supervisor_obra.registrar_revision(conn, parte_id, usuario, fecha_actual_iso(), actual, nuevo)
        return {"ok": True, "cambios": cambios,
                "mensaje": f"Parte N.º {nro}: {len(cambios)} {'cambio guardado' if len(cambios) == 1 else 'cambios guardados'} para validar."
                           if cambios else f"Parte N.º {nro} marcado como revisado, sin cambios."}
    return _so_ejecutar(request, revisar, escritura=True)


@app.get(supervisor_obra.API + "/partes/{parte_id}/foto")
def so_parte_foto(request: Request, parte_id: int):
    return _so_ejecutar(request, lambda conn, ccs: _foto_respuesta(conn, supervisor_obra.parte_para_foto(conn, ccs, parte_id), descargar=False))


@app.get(supervisor_obra.API + "/combustible")
def so_combustible(request: Request, desde: str, hasta: str, cc: int = 0):
    return _so_ejecutar(request, lambda conn, ccs: supervisor_obra.combustible(conn, ccs, desde, hasta, cc))


@app.get(supervisor_obra.API + "/rendimiento")
def so_rendimiento(request: Request, desde: str, hasta: str, cc: int = 0):
    return _so_ejecutar(request, lambda conn, ccs: supervisor_obra.rendimiento(conn, ccs, desde, hasta, cc))


@app.get(supervisor_obra.API + "/indicadores")
def so_indicadores(request: Request, desde: str, hasta: str, cc: int = 0):
    return _so_ejecutar(request, lambda conn, ccs: supervisor_obra.indicadores(conn, ccs, desde, hasta, cc))


@app.get(supervisor_obra.API + "/actas")
def so_actas(request: Request):
    return _so_ejecutar(request, supervisor_obra.actas_lista)


@app.get(supervisor_obra.API + "/actas/{acta_id}")
def so_acta(request: Request, acta_id: int, cc: int = 0):
    return _so_ejecutar(request, lambda conn, ccs: supervisor_obra.acta(conn, ccs, acta_id, cc))


# ============================================================================
# Operaciones › Combustible: entregas del cliente, consumo de los partes, cierre valorizado y descuento en el acta.
# Lógica en combustible.py (errores am.AmError, como las actas); pantalla en combustible.js.
# ============================================================================
import combustible  # noqa: E402

CB_API = "/api/combustible"
CB_JS_PATH = os.path.join(BASE_DIR, "combustible.js")


def _cb_requiere(request: Request, accion: str):
    return _requiere_accion(request, "operaciones", combustible.PANEL, accion)


@app.get("/operaciones/combustible.js")
def cb_script(request: Request):
    _requiere_modulo(request, "operaciones")
    return FileResponse(CB_JS_PATH, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get(CB_API + "/opciones")
def cb_opciones(request: Request):
    _cb_requiere(request, "consultar")
    return _am_ejecutar(combustible.opciones, escritura=False)


@app.get(CB_API + "/periodo")
def cb_periodo(request: Request, cc: int, desde: str, hasta: str):
    _cb_requiere(request, "consultar")
    return _am_ejecutar(lambda conn: combustible.vista(conn, cc, desde, hasta), escritura=False)


@app.get(CB_API + "/excel")
def cb_excel(request: Request, cc: int, desde: str, hasta: str):
    _cb_requiere(request, "consultar")

    def op(conn):
        contenido, nombre = combustible.exportar_excel(conn, cc, desde, hasta)
        return Response(contenido, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"'})
    return _am_ejecutar(op, escritura=False)


@app.post(CB_API + "/entregas")
async def cb_entrega_crear(request: Request):
    perfil = _cb_requiere(request, "cargar")
    datos = await _am_json(request)
    return _am_ejecutar(lambda conn: combustible.guardar_entrega(conn, datos, perfil["usuario"]))


@app.put(CB_API + "/entregas/{entrega_id}")
async def cb_entrega_modificar(request: Request, entrega_id: int):
    perfil = _cb_requiere(request, "cargar")
    datos = await _am_json(request)
    return _am_ejecutar(lambda conn: combustible.guardar_entrega(conn, datos, perfil["usuario"], entrega_id))


@app.delete(CB_API + "/entregas/{entrega_id}")
def cb_entrega_eliminar(request: Request, entrega_id: int):
    perfil = _cb_requiere(request, "cargar")
    return _am_ejecutar(lambda conn: combustible.eliminar_entrega(conn, entrega_id, perfil["usuario"]))


@app.post(CB_API + "/periodos")
async def cb_periodo_abrir(request: Request):
    perfil = _cb_requiere(request, "cargar")
    d = await _am_json(request)
    return _am_ejecutar(lambda conn: combustible.abrir(conn, int(d.get("centro_costo_id") or 0), d.get("desde"), d.get("hasta"),
                                                       perfil["usuario"], d.get("saldo_inicial_litros")))


@app.delete(CB_API + "/periodos/{periodo_id}")
def cb_periodo_eliminar(request: Request, periodo_id: int):
    perfil = _cb_requiere(request, "cargar")
    return _am_ejecutar(lambda conn: combustible.eliminar_periodo(conn, periodo_id, perfil["usuario"]))


@app.put(CB_API + "/periodos/{periodo_id}/saldo-inicial")
async def cb_periodo_saldo(request: Request, periodo_id: int):
    perfil = _cb_requiere(request, "cargar")
    d = await _am_json(request)
    return _am_ejecutar(lambda conn: combustible.cambiar_saldo_inicial(conn, periodo_id, d.get("litros"), perfil["usuario"]))


@app.post(CB_API + "/periodos/{periodo_id}/cerrar")
async def cb_periodo_cerrar(request: Request, periodo_id: int):
    perfil = _cb_requiere(request, "cerrar")
    datos = await _am_json(request)
    return _am_ejecutar(lambda conn: combustible.cerrar(conn, periodo_id, datos, perfil["usuario"]))


@app.post(CB_API + "/periodos/{periodo_id}/reabrir")
def cb_periodo_reabrir(request: Request, periodo_id: int):
    perfil = _cb_requiere(request, "cerrar")
    return _am_ejecutar(lambda conn: combustible.reabrir(conn, periodo_id, perfil["usuario"]))


@app.post(CB_API + "/periodos/{periodo_id}/imputar")
async def cb_periodo_imputar(request: Request, periodo_id: int):
    perfil = _cb_requiere(request, "cerrar")
    d = await _am_json(request)
    return _am_ejecutar(lambda conn: combustible.imputar(conn, periodo_id, int(d.get("acta_id") or 0), perfil["usuario"]))


@app.put(CB_API + "/periodos/{periodo_id}/descuento")
async def cb_periodo_descuento(request: Request, periodo_id: int):
    """importe: número = descuento manual; null = volver al automático."""
    perfil = _cb_requiere(request, "cerrar")
    d = await _am_json(request)
    if "importe" not in d:
        raise HTTPException(status_code=400, detail="Falta el importe del descuento.")
    return _am_ejecutar(lambda conn: combustible.cambiar_descuento(conn, periodo_id, d["importe"], perfil["usuario"]))


# ============================================================================
# Operaciones › Tarja General (Registro Diario): un día por operador activo con centro de costo o código de estado.
# Lógica en tarja.py; pantalla en tarja.js.
# ============================================================================
import tarja  # noqa: E402

TARJA_API = "/api/tarja"
TARJA_JS_PATH = os.path.join(BASE_DIR, "tarja.js")
TARJA_ESTADO_HTTP = {"PERMISO": 403, "NO_EXISTE": 404, "DUPLICADO": 409, "VALIDACION": 422}


def _tarja_requiere(request: Request, accion: str):
    return _requiere_accion(request, "operaciones", tarja.PANEL, accion)


def _tarja_ejecutar(operacion, escritura=True):
    conn = get_sqlite_connection()
    try:
        if escritura:
            conn.execute("BEGIN IMMEDIATE")
        resultado = operacion(conn)
        if escritura:
            conn.commit()
        return resultado
    except tarja.TarjaError as exc:
        conn.rollback()
        cuerpo = {"detail": exc.mensaje, "codigo": exc.codigo}
        if exc.detalle:
            cuerpo["errores"] = exc.detalle
        return JSONResponse(cuerpo, status_code=TARJA_ESTADO_HTTP.get(exc.codigo, 400))
    except HTTPException:
        conn.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        return JSONResponse({"detail": f"La operación viola una regla de integridad: {exc}", "codigo": "INTEGRIDAD"}, status_code=409)
    except sqlite3.Error as exc:
        conn.rollback()
        return JSONResponse({"detail": f"Error de base de datos: {exc}", "codigo": "BASE"}, status_code=500)
    except (KeyError, TypeError, ValueError) as exc:
        conn.rollback()
        return JSONResponse({"detail": f"Datos incompletos o inválidos ({exc})", "codigo": "DATOS"}, status_code=400)
    finally:
        conn.close()


@app.get("/operaciones/tarja.js")
def tarja_script(request: Request):
    _requiere_modulo(request, "operaciones")
    return FileResponse(TARJA_JS_PATH, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get(TARJA_API + "/opciones")
def tarja_opciones(request: Request):
    _tarja_requiere(request, "consultar")

    def operacion(conn):
        import dotacion_requerida
        datos = tarja.opciones(conn)
        con = dotacion_requerida.centros_con_dotacion(conn)  # una sola consulta para todos los centros
        for c in datos["centros_costos"]:
            c["con_dotacion"] = c["id"] in con
        return datos
    return _tarja_ejecutar(operacion, escritura=False)


@app.get(TARJA_API + "/grilla")
def tarja_grilla(request: Request, desde: str = "", hasta: str = "", anio: int = 0, mes: int = 0):
    """Período desde/hasta (p. ej. 2026-10-20 a 2026-12-20) o un mes con anio/mes."""
    _tarja_requiere(request, "consultar")
    return _tarja_ejecutar(lambda conn: tarja.grilla(conn, *tarja.rango(desde, hasta, anio, mes)), escritura=False)


@app.post(TARJA_API + "/celdas")
async def tarja_celdas(request: Request):
    perfil = _tarja_requiere(request, "cargar")
    datos = await _am_json(request)
    return _tarja_ejecutar(lambda conn: tarja.guardar_celdas(conn, datos.get("cambios"), perfil["usuario"], tarja.rango_de(datos)))


@app.put(TARJA_API + "/registro")
async def tarja_registro(request: Request):
    perfil = _tarja_requiere(request, "editar_horas")
    datos = await _am_json(request)
    return _tarja_ejecutar(lambda conn: tarja.editar_registro(conn, datos, perfil["usuario"], tarja.rango_de(datos)))


@app.post(TARJA_API + "/extra")
async def tarja_extra(request: Request):
    """Marca o quita «jornada extra» en días ya cargados: trabajo fuera del régimen (adelanto de subida, corte del
    descanso, extensión del turno, viaje puntual durante el descanso; en Diario, sábados, domingos y feriados)."""
    perfil = _tarja_requiere(request, "cargar")
    datos = await _am_json(request)
    return _tarja_ejecutar(lambda conn: tarja.marcar_extra(conn, datos, perfil["usuario"], tarja.rango_de(datos)))


@app.get(TARJA_API + "/historial")
def tarja_historial(request: Request, legajo: str, fecha: str = ""):
    _tarja_requiere(request, "consultar")
    return _tarja_ejecutar(lambda conn: tarja.historial(conn, legajo, fecha or None), escritura=False)


# Informe de cambio de turno (Próximos movimientos): una fecha y un centro de costo, en PDF o Excel.
# A diferencia del informe de OT no se guarda (informe_archivo): la tarja se sigue editando, así que se genera en cada
# descarga. Solo lee. regimen / hasta = filtro de régimen y fin del rango que se ven en pantalla.
@app.get(TARJA_API + "/cambio-turno/{cc_id}/{fecha}")
def tarja_cambio_turno(request: Request, cc_id: int, fecha: str, formato: str = "pdf", regimen: str = "Rotativo",
                       hasta: str = ""):
    import informe_cambio_turno
    import tarja_cambio_turno as ct
    perfil = _tarja_requiere(request, "consultar")
    if formato not in ("pdf", "xlsx"):
        raise HTTPException(status_code=422, detail="Formato no disponible: use pdf o xlsx.")
    usuario = perfil.get("nombre_apellido") or perfil.get("usuario") or ""
    datos = _tarja_ejecutar(lambda conn: ct.armar(conn, cc_id, fecha, regimen, hasta or None, usuario), escritura=False)
    if isinstance(datos, Response):  # error de validación ya armado por _tarja_ejecutar
        return datos
    salida = io.BytesIO()
    if formato == "pdf":
        informe_cambio_turno.generar_pdf(datos, salida)
        tipo = "application/pdf"
    else:
        informe_cambio_turno.generar_xlsx(datos, salida)
        tipo = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(content=salida.getvalue(), media_type=tipo,
                    headers={"Content-Disposition": f'attachment; filename="{datos["numero"]}.{formato}"',
                             "Cache-Control": "no-store"})


# Control de extras (Tarja general › panel «Control de extras»): jornadas extra del período en tramos de días seguidos,
# en Excel con el formato del informe de OT. Se genera en cada descarga, no se guarda. cc / q = filtros del panel. Solo lee.
@app.get(TARJA_API + "/extras/excel")
def tarja_extras_excel(request: Request, desde: str = "", hasta: str = "", cc: str = "", q: str = ""):
    import tarja_extras
    perfil = _tarja_requiere(request, "consultar")
    usuario = perfil.get("nombre_apellido") or perfil.get("usuario") or ""
    datos = _tarja_ejecutar(lambda conn: tarja_extras.armar(conn, *tarja.rango(desde, hasta), cc=cc, q=q, usuario=usuario),
                            escritura=False)
    if isinstance(datos, Response):  # error de validación ya armado por _tarja_ejecutar
        return datos
    salida = io.BytesIO()
    tarja_extras.generar_xlsx(datos, salida)
    return Response(content=salida.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{datos["numero"]}.xlsx"', "Cache-Control": "no-store"})


@app.put(TARJA_API + "/rol")
async def tarja_rol(request: Request):
    """Rol con el que trabaja el operador en un turno (uno de sus roles de Personal); queda para los turnos siguientes."""
    perfil = _tarja_requiere(request, "cargar")
    datos = await _am_json(request)
    return _tarja_ejecutar(lambda conn: tarja.asignar_rol(conn, datos, perfil["usuario"]))


# ============================================================================
# Dotación requerida por centro de costo (Centros de costos) y su control en la Tarja General.
# Lógica en dotacion_requerida.py; pantalla en dotacion.js (pestaña de Centros de costos + panel lateral de la tarja).
# ============================================================================
import dotacion_requerida  # noqa: E402

DOTACION_JS_PATH = os.path.join(BASE_DIR, "dotacion.js")


def _dotacion_ejecutar(operacion, escritura=False):
    conn = get_sqlite_connection()
    try:
        if escritura:
            conn.execute("BEGIN IMMEDIATE")
        resultado = operacion(conn)
        if escritura:
            conn.commit()
        return resultado
    except (dotacion_requerida.DotacionError, tarja.TarjaError) as exc:
        conn.rollback()
        status = getattr(exc, "status", None) or TARJA_ESTADO_HTTP.get(getattr(exc, "codigo", ""), 400)
        return JSONResponse({"detail": exc.mensaje}, status_code=status)
    except HTTPException:
        conn.rollback()
        raise
    except sqlite3.Error as exc:
        conn.rollback()
        return JSONResponse({"detail": f"Error de base de datos: {exc}"}, status_code=500)
    finally:
        conn.close()


@app.get("/operaciones/dotacion.js")
def dotacion_script(request: Request):
    _requiere_modulo(request, "operaciones")
    return FileResponse(DOTACION_JS_PATH, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/operaciones/centros-costos/{id_centro}/dotacion")
@app.get("/api/operaciones/centros-costos/{id_centro}/dotacion")
def dotacion_obtener(request: Request, id_centro: int):
    # La consulta la usan Centros de costos y el panel de la tarja (enlace «Configurar»): alcanza con uno de los dos paneles.
    try:
        _requiere_panel(request, "operaciones", "centros_costos")
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        _tarja_requiere(request, "consultar")
    return _dotacion_ejecutar(lambda conn: dotacion_requerida.obtener(conn, id_centro))


@app.put("/operaciones/centros-costos/{id_centro}/dotacion")
@app.put("/api/operaciones/centros-costos/{id_centro}/dotacion")
async def dotacion_guardar(request: Request, id_centro: int, payload: dict = Body(...)):
    perfil = _requiere_accion(request, "operaciones", "centros_costos", "editar")
    return _dotacion_ejecutar(lambda conn: dotacion_requerida.guardar(conn, id_centro, payload, perfil["usuario"]),
                              escritura=True)


@app.get(TARJA_API + "/dotacion")
def tarja_dotacion(request: Request, cc: int, fecha: str = "", turno: str = "todos"):
    """Requerido contra asignado (dotación al cierre del día) de un centro de costo en una fecha; solo lee."""
    _tarja_requiere(request, "consultar")
    if turno != "todos":
        raise HTTPException(status_code=422, detail="La tarja no distingue día / noche: use turno=todos.")
    return _dotacion_ejecutar(lambda conn: dotacion_requerida.control(conn, cc, fecha or tarja.hoy().isoformat(), turno))


@app.put(TARJA_API + "/regimen")
async def tarja_regimen(request: Request):
    perfil = _tarja_requiere(request, "configurar")
    datos = await _am_json(request)
    return _tarja_ejecutar(lambda conn: tarja.cambiar_regimen(conn, datos.get("legajo"), datos.get("regimen"), perfil["usuario"]))


@app.put(TARJA_API + "/config")
async def tarja_config(request: Request):
    perfil = _tarja_requiere(request, "configurar")
    datos = await _am_json(request)
    return _tarja_ejecutar(lambda conn: tarja.guardar_config(conn, datos, perfil["usuario"]))


@app.post(TARJA_API + "/codigos")
async def tarja_codigo_crear(request: Request):
    perfil = _tarja_requiere(request, "configurar")
    datos = await _am_json(request)
    return _tarja_ejecutar(lambda conn: tarja.crear_codigo(conn, datos, perfil["usuario"]))


@app.put(TARJA_API + "/codigos/{codigo_id}")
async def tarja_codigo_actualizar(request: Request, codigo_id: int):
    perfil = _tarja_requiere(request, "configurar")
    datos = await _am_json(request)
    return _tarja_ejecutar(lambda conn: tarja.actualizar_codigo(conn, codigo_id, datos, perfil["usuario"]))


@app.post(TARJA_API + "/feriados")
async def tarja_feriado_agregar(request: Request):
    perfil = _tarja_requiere(request, "configurar")
    datos = await _am_json(request)
    return _tarja_ejecutar(lambda conn: tarja.agregar_feriado(conn, datos, perfil["usuario"]))


@app.delete(TARJA_API + "/feriados/{fecha}")
def tarja_feriado_borrar(request: Request, fecha: str):
    perfil = _tarja_requiere(request, "configurar")
    return _tarja_ejecutar(lambda conn: tarja.borrar_feriado(conn, fecha, perfil["usuario"]))


@app.get(TARJA_API + "/preferencias")
def tarja_preferencias(request: Request):
    perfil = _tarja_requiere(request, "consultar")
    return _tarja_ejecutar(lambda conn: tarja.preferencias(conn, perfil["usuario"]), escritura=False)


@app.put(TARJA_API + "/preferencias")
async def tarja_preferencias_guardar(request: Request):
    perfil = _tarja_requiere(request, "consultar")
    datos = await _am_json(request)
    return _tarja_ejecutar(lambda conn: tarja.guardar_preferencias(conn, perfil["usuario"], datos))


TARJA_IMPORTAR_MAX_BYTES = 60 * 1024 * 1024


def _tarja_importar(ruta, aplicar, usuario, nombre):
    import base64
    import collections
    import importar_tarja_excel as itx

    respaldo = None
    if aplicar:  # copia consistente de la base antes de grabar
        carpeta = os.path.join(DATA_DIR, "backups")
        os.makedirs(carpeta, exist_ok=True)
        respaldo = os.path.join(carpeta, f"dashboard_pre_import_tarja_{datetime.now():%Y%m%d_%H%M%S}.db")
        origen, copia = sqlite3.connect(SQLITE_DB_PATH, timeout=20), sqlite3.connect(respaldo)
        try:
            origen.backup(copia)
        finally:
            copia.close()
            origen.close()

    def op(conn):
        resumen, excepciones, mapeados, sin_mapear = itx.procesar(conn, ruta, aplicar, usuario=usuario, nombre_archivo=nombre)
        buf = io.BytesIO()
        itx.escribir_reporte(buf, resumen, excepciones, mapeados, sin_mapear)
        return {
            "resumen": resumen,
            "mapeados": [{"destino": k, "dias": v} for k, v in mapeados.most_common()],
            "sin_importar": [{"valor": v, "motivo": m, "celdas": n} for (v, m), n in sorted(sin_mapear.items(), key=lambda x: -x[1])],
            "filas_excluidas": collections.Counter(e[6] for e in excepciones if not e[3]).most_common(),
            "respaldo": os.path.relpath(respaldo, DATA_DIR) if respaldo else None,
            "reporte_nombre": f"Reporte_importacion_tarja_{datetime.now():%Y%m%d_%H%M}.xlsx",
            "reporte_b64": base64.b64encode(buf.getvalue()).decode(),
        }
    return _tarja_ejecutar(op, escritura=False)


@app.post(TARJA_API + "/importar")
async def tarja_importar(request: Request, archivo: UploadFile = File(...), aplicar: bool = Form(False)):
    """Histórico desde la planilla «TARJA GENERAL»: aplicar=false simula y devuelve el reporte; aplicar=true graba
    (antes respalda la base). Los días ya cargados no se pisan."""
    perfil = _tarja_requiere(request, "configurar")
    nombre = os.path.basename(archivo.filename or "")
    if not nombre.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Elija la planilla Excel (.xlsx o .xlsm) con la hoja TARJA GENERAL")
    contenido = await archivo.read(TARJA_IMPORTAR_MAX_BYTES + 1)
    if len(contenido) > TARJA_IMPORTAR_MAX_BYTES:
        raise HTTPException(status_code=413, detail="El archivo supera los 60 MB")
    temporal = tempfile.NamedTemporaryFile(prefix="import_tarja_", suffix=os.path.splitext(nombre)[1], dir=DATA_DIR, delete=False)
    try:
        with temporal:
            temporal.write(contenido)
        resultado = await run_in_threadpool(_tarja_importar, temporal.name, bool(aplicar), perfil["usuario"], nombre)
    finally:
        os.remove(temporal.name)
    if isinstance(resultado, dict):
        logger.info("Importación tarja por %s (%s): %s", perfil.get("usuario", ""), nombre, resultado["resumen"])
    return resultado


@app.post(TARJA_API + "/exportar")
async def tarja_exportar(request: Request):
    """Exporta la grilla del período: legajos = lo filtrado en pantalla (en ese orden); sin legajos = todos los activos."""
    _tarja_requiere(request, "consultar")
    datos = await _am_json(request)
    legajos = datos.get("legajos")

    def op(conn):
        contenido, nombre = tarja.exportar_excel(conn, *tarja.rango_de(datos) or tarja.rango(), legajos if isinstance(legajos, list) else None)
        return Response(contenido, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"'})
    return _tarja_ejecutar(op, escritura=False)


# ============================================================================
# Mantenimiento (reemplaza a FleetCare) · Etapa 1: novedades, OT, app del mecánico, estado y ubicación de equipos.
# Lógica en mantenimiento.py; pantalla web en mantenimiento.html; la app de operadores usa /operador/api/mt/*.
# Aprobador de novedades = acción novedades.aprobar; administrador de Mantenimiento = acción ordenes.finalizar
# (ambas se asignan por usuario en Administración).
# ============================================================================
import mantenimiento as mt  # noqa: E402

MT_API = "/api/mantenimiento"
MT_ESTADO_HTTP = {"PERMISO": 403, "NO_EXISTE": 404, "VALIDACION": 422}


def _mt_requiere(request: Request, panel: str, accion: str):
    return _requiere_accion(request, mt.MODULO, panel, accion)


def _mt_autor(perfil):
    return str(perfil.get("nombre_apellido") or perfil.get("usuario") or "").strip() or "usuario"


def _mt_ejecutar(operacion, escritura=True):
    conn = get_sqlite_connection()
    try:
        if escritura:
            conn.execute("BEGIN IMMEDIATE")
        resultado = operacion(conn)
        if escritura:
            conn.commit()
        return resultado
    except mt.MtError as exc:
        conn.rollback()
        return JSONResponse({"detail": exc.mensaje, "codigo": exc.codigo}, status_code=MT_ESTADO_HTTP.get(exc.codigo, 400))
    except HTTPException:
        conn.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        return JSONResponse({"detail": f"La operación viola una regla de integridad: {exc}", "codigo": "INTEGRIDAD"}, status_code=409)
    except sqlite3.Error as exc:
        conn.rollback()
        return JSONResponse({"detail": f"Error de base de datos: {exc}", "codigo": "BASE"}, status_code=500)
    except (KeyError, TypeError, ValueError) as exc:
        conn.rollback()
        return JSONResponse({"detail": f"Datos incompletos o inválidos ({exc})", "codigo": "DATOS"}, status_code=400)
    finally:
        conn.close()


import threading  # noqa: E402  (avisos por email en segundo plano)

# --- avisos por email (en segundo plano: un SMTP lento o caído no frena la app) ---
def _mt_destinatarios(conn, panel: str, accion: str):
    """Usuarios activos con la acción (p. ej. novedades.aprobar) + responsables del módulo Mantenimiento."""
    destinatarios = {}
    for f in conn.execute(
            """SELECT nombre_apellido, correo, acciones_json FROM usuarios
               WHERE upper(COALESCE(estado, 'ACTIVO')) = 'ACTIVO' AND COALESCE(bloqueado, 0) = 0
                 AND trim(COALESCE(correo, '')) <> ''"""):
        acciones = parse_json_dict(f["acciones_json"], default={}) or {}
        if accion in (((acciones.get(mt.MODULO) or {}).get(panel)) or []):
            destinatarios[f["correo"].strip().casefold()] = {"correo": f["correo"].strip(), "nombre_apellido": f["nombre_apellido"]}
    for r in _obtener_destinatarios_responsables(conn, mt.MODULO):
        destinatarios.setdefault(r["correo"].strip().casefold(), r)
    return list(destinatarios.values())


def _mt_avisar(codigo: str, panel: str, accion: str, variables: dict):
    def tarea():
        asunto, destinatarios, smtp_host, smtp_port = "", [], "", 0
        try:
            with get_sqlite_connection() as conn:
                lista = _mt_destinatarios(conn, panel, accion)
            smtp_usuario, smtp_password, smtp_host, smtp_port, remitente = _smtp_config()
            destinatarios = _deduplicar_emails(d.get("correo", "") for d in lista)
            if not (smtp_usuario and smtp_password and remitente and destinatarios):
                return
            render = _renderizar_email_template(codigo, variables)
            asunto = render["asunto"]
            mensaje = _crear_mensaje_email(asunto, remitente, destinatarios, [], render["cuerpo"], render["formato"])
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=20) as servidor:
                servidor.login(smtp_usuario, smtp_password)
                servidor.send_message(mensaje)
        except Exception:
            _registrar_error_email(codigo, variables.get("novedad_id") or variables.get("numero"), asunto, destinatarios,
                                   smtp_host, smtp_port, "_mt_avisar")
    threading.Thread(target=tarea, daemon=True).start()


def _mt_fecha_aviso(marca: str) -> str:
    return f"{marca[8:10]}/{marca[5:7]}/{marca[:4]} {marca[11:16]}"


def _mt_avisar_reporte(resultado):
    """Un reporte de un solo ítem avisa como novedad suelta; con varios, un único mail con la lista agrupada por equipo."""
    if not isinstance(resultado, dict):
        return resultado
    novedades = resultado["novedades"]
    if not novedades:
        return resultado
    if len(novedades) == 1:
        _mt_avisar_novedad(novedades[0])
        return resultado
    por_equipo = {}
    for n in novedades:
        por_equipo.setdefault(n.get("objetivo") or n["ci"], []).append(n)
    detalle = "\n".join(
        f"{equipo}\n" + "\n".join(f"  · {n['descripcion']}{' (URGENTE)' if n['prioridad'] == 'URGENTE' else ''}" for n in lista)
        for equipo, lista in por_equipo.items())
    primera = novedades[0]
    _mt_avisar("mt_reporte_novedades", "novedades", "aprobar", {
        "reporte_id": resultado["reporte_id"], "cantidad": len(novedades), "equipos": len(por_equipo),
        "urgentes": sum(1 for n in novedades if n["prioridad"] == "URGENTE"), "detalle": detalle,
        "reportada_por": primera["reportada_por"], "origen": "App" if primera.get("origen") == "APP" else "Web",
        "fecha": _mt_fecha_aviso(primera["creada_en"]),
    })
    return resultado


def _mt_avisar_novedad(resultado):
    if isinstance(resultado, dict):
        _mt_avisar("mt_novedad", "novedades", "aprobar", {
            "novedad_id": resultado["id"], "objetivo": resultado.get("objetivo") or "", "descripcion": resultado["descripcion"],
            "prioridad": resultado["prioridad"], "reportada_por": resultado["reportada_por"],
            "origen": "App" if resultado.get("origen") == "APP" else "Web",
            "fecha": f"{resultado['creada_en'][8:10]}/{resultado['creada_en'][5:7]}/{resultado['creada_en'][:4]} {resultado['creada_en'][11:16]}",
        })
    return resultado


# --- fotos de novedades y OT: archivo en DATA_DIR/Doc_Mantenimiento, registro en mt_fotos ---
MT_FOTOS_DIR = os.path.join(DATA_DIR, "Doc_Mantenimiento")
MT_FOTO_MAX_BYTES = 5 * 1024 * 1024  # la app la manda comprimida (≤ ~600 KB); la web puede subir el original


def _mt_foto_ruta(archivo: str) -> str:
    base = os.path.realpath(MT_FOTOS_DIR)
    ruta = os.path.realpath(os.path.join(base, archivo))
    if os.path.commonpath([base, ruta]) != base:
        raise HTTPException(status_code=400, detail="Ruta de foto inválida.")
    return ruta


async def _mt_subir_foto(request: Request, autor: str, legajo=None, novedad_id=None, ot_id=None, legajo_mecanico=None):
    formulario = await request.form()
    archivo = formulario.get("foto")
    if archivo is None or not hasattr(archivo, "read"):
        raise HTTPException(status_code=400, detail="Falta la foto.")
    contenido = await archivo.read(MT_FOTO_MAX_BYTES + 1)
    if len(contenido) > MT_FOTO_MAX_BYTES:
        raise HTTPException(status_code=400, detail="La foto es demasiado grande (máximo 5 MB).")
    if contenido.startswith(b"\xff\xd8\xff"):
        tipo, extension = "image/jpeg", ".jpg"
    elif contenido.startswith(b"\x89PNG\r\n\x1a\n"):
        tipo, extension = "image/png", ".png"
    else:
        raise HTTPException(status_code=400, detail="La foto tiene que ser JPG o PNG.")
    escrito = []

    def op(conn):
        campo, valor = mt.validar_destino_foto(conn, novedad_id=novedad_id, ot_id=ot_id, legajo_mecanico=legajo_mecanico)
        ahora = datetime.now()
        relativo = os.path.join(f"{ahora:%Y}", f"{ahora:%m}", f"{'nov' if campo == 'novedad_id' else 'ot'}{valor}_{secrets.token_hex(6)}{extension}")
        ruta = _mt_foto_ruta(relativo)
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        with open(ruta, "wb") as f:
            f.write(contenido)
        escrito.append(ruta)
        foto_id = mt.registrar_foto(conn, campo, valor, relativo, len(contenido), tipo, autor, legajo)
        return {"id": foto_id, "fotos": mt.fotos(conn, **{campo: valor})}
    resultado = _mt_ejecutar(op)
    if not isinstance(resultado, dict):
        for ruta in escrito:
            try:
                os.remove(ruta)
            except OSError:
                pass
    return resultado


def _mt_foto_respuesta(foto_id: int):
    conn = get_sqlite_connection()
    try:
        fila = mt.foto(conn, foto_id)
    except mt.MtError as exc:
        raise HTTPException(status_code=404, detail=exc.mensaje)
    finally:
        conn.close()
    ruta = _mt_foto_ruta(fila["archivo"])
    if not os.path.exists(ruta):
        raise HTTPException(status_code=404, detail="No se encontró el archivo de la foto.")
    return FileResponse(ruta, media_type=fila["tipo"], headers={"Cache-Control": "private, max-age=3600"})


def _mt_informe_pdf(datos, archivos):
    """Informe integral multipágina: texto ajustado, logo, tablas y fotos optimizadas."""
    from io import BytesIO
    from xml.sax.saxutils import escape
    from PIL import Image as PILImage
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Image as FlowImage, KeepTogether
    import smg_pdf

    salida = BytesIO()
    margen = smg_pdf.MARGEN
    normal, small, titulo, seccion, etiqueta = smg_pdf.NORMAL, smg_pdf.SMALL, smg_pdf.TITULO, smg_pdf.SECCION, smg_pdf.ETIQUETA
    p, tabla, valor = smg_pdf.parrafo, smg_pdf.tabla, smg_pdf.numero
    encabezado_pagina = smg_pdf.encabezado_pagina(f"INFORME DE OT {datos.get('numero', '')}", f"SMG · {datos.get('numero', '')}",
                                                  MEMBRETE_LOGO_PATH)
    doc = smg_pdf.documento(salida, f"Informe de Orden de Trabajo {datos.get('numero', '')}")
    story = [Paragraph(f"INFORME DE ORDEN DE TRABAJO {escape(str(datos.get('numero', '')))}", titulo)]
    story.append(Paragraph("Datos generales", seccion))
    general = [
        [p("Equipo / CI", etiqueta), p(datos.get("ci") or datos.get("objetivo")), p("Tipo", etiqueta), p(datos.get("tipo"))],
        [p("Título", etiqueta), p(datos.get("titulo")), p("Estado", etiqueta), p(datos.get("estado"))],
        [p("Prioridad", etiqueta), p(datos.get("prioridad")), p("Centro de costo", etiqueta), p(datos.get("centro_costo_id"))],
        [p("Creada", etiqueta), p(f"{datos.get('creada_en') or '—'} · {datos.get('creada_por') or '—'}"), p("Actualizada", etiqueta), p(datos.get("actualizada_en"))],
        [p("Finalizada", etiqueta), p(f"{datos.get('finalizada_en') or '—'} · {datos.get('finalizada_por') or '—'}"), p("Días abierta", etiqueta), p(datos.get("dias"))],
        [p("Descripción", etiqueta), p(datos.get("descripcion")), p("Objetivo", etiqueta), p(datos.get("objetivo"))],
    ]
    story.append(tabla(general, [25*mm, 56*mm, 25*mm, 56*mm], encabezado=False))
    if datos.get("estado_equipo_final"):
        story.append(p(f"Estado final del equipo: {datos['estado_equipo_final']}", small))

    story.append(Paragraph("Personal asignado", seccion))
    mecanicos = [[p("Legajo", etiqueta), p("Nombre", etiqueta)]]
    mecanicos.extend([[p(m.get("legajo"), small), p(m.get("nombre"), small)] for m in datos.get("mecanicos", [])])
    story.append(tabla(mecanicos, [35*mm, 127*mm]))

    if datos.get("novedad"):
        n = datos["novedad"]
        story.append(Paragraph("Novedad de origen", seccion))
        novedad_rows = [[p("Novedad", etiqueta), p(f"#{n.get('id')} · {n.get('descripcion')}")],
                        [p("Reportada", etiqueta), p(f"{n.get('creada_en') or '—'} · {n.get('reportada_por') or '—'} · {n.get('origen') or '—'}")],
                        [p("Resolución", etiqueta), p(n.get("resolucion"))]]
        story.append(tabla(novedad_rows, [32*mm, 130*mm], encabezado=False))
        if n.get("confirmaciones_detalle"):
            story.append(Paragraph("Confirmaciones de la novedad", seccion))
            conf = [[p("Fecha", etiqueta), p("Persona / legajo", etiqueta), p("Comentario", etiqueta)]]
            conf.extend([[p(c.get("creada_en"), small), p(f"{c.get('autor') or ''} · {c.get('legajo') or ''}", small), p(c.get("comentario"), small)]
                         for c in n["confirmaciones_detalle"]])
            story.append(tabla(conf, [36*mm, 48*mm, 78*mm]))

    story.append(Paragraph("Trabajo y observaciones", seccion))
    eventos = [[p("Fecha", etiqueta), p("Evento / operador", etiqueta), p("Detalle / observación", etiqueta)]]
    eventos.extend([[p(e.get("creado_en"), small), p(f"{e.get('tipo') or ''} · {e.get('autor') or ''} · {e.get('legajo') or ''}", small), p(e.get("texto"), small)]
                    for e in reversed(datos.get("eventos", []))])
    story.append(tabla(eventos, [34*mm, 51*mm, 77*mm]))

    if datos.get("tareas_estado") or datos.get("tareas"):
        story.append(Paragraph("Tareas de la OT", seccion))
        tareas = [[p("Estado", etiqueta), p("Tarea", etiqueta), p("Completada por / fecha", etiqueta)]]
        estados = datos.get("tareas_estado") or []
        for i, t in enumerate(estados):
            tareas.append([p("Hecha" if t.get("hecha") else "Pendiente", small), p(t.get("texto"), small),
                           p(f"{t.get('hecha_por') or ''} · {t.get('hecha_en') or ''}" if t.get("hecha") else "—", small)])
        if not estados:
            tareas.extend([[p("Planificada", small), p(t, small), p("—", small)] for t in datos.get("tareas", [])])
        story.append(tabla(tareas, [27*mm, 85*mm, 50*mm]))
    if datos.get("tipo") == "PREVENTIVA":
        story.append(Paragraph("Lecturas del mantenimiento preventivo", seccion))
        story.append(tabla([[p("Horómetro", etiqueta), p(valor(datos.get("lectura_hs"), 1) + " h" if datos.get("lectura_hs") is not None else "—"),
                             p("Kilometraje", etiqueta), p(valor(datos.get("lectura_km"), 1) + " km" if datos.get("lectura_km") is not None else "—")]],
                           [29*mm, 52*mm, 29*mm, 52*mm], encabezado=False))

    story.append(Paragraph("Repuestos", seccion))
    repuestos = [[p(x, etiqueta) for x in ("Origen", "Código", "Descripción / referencia", "Cant.", "Unidad", "Costo unit.", "Cargó / fecha", "Remito")]]
    for r in datos.get("repuestos", []):
        remito = " · ".join(str(x) for x in (r.get("remito_numero"), r.get("remito_estado")) if x)
        repuestos.append([p(r.get("origen"), small), p(r.get("codigo"), small),
                          p(f"{r.get('descripcion') or ''} · {r.get('referencia') or ''}", small),
                          p(valor(r.get("cantidad"), 2), small), p(r.get("unidad"), small),
                          p(valor(r.get("costo_unitario")), small), p(f"{r.get('cargado_por') or ''} · {r.get('cargado_en') or ''}", small), p(remito, small)])
    story.append(tabla(repuestos, [19*mm, 18*mm, 38*mm, 13*mm, 14*mm, 20*mm, 27*mm, 19*mm]))
    moneda = (datos.get("config") or {}).get("moneda", "")
    story.append(Spacer(1, 4))
    story.append(p(f"Totales · Mano de obra: {moneda} {valor(datos.get('costo_mano_obra'))} · Repuestos: {moneda} {valor(datos.get('costo_repuestos'))} · Total: {moneda} {valor(datos.get('costo_total'))} · Horas: {valor(datos.get('horas'))} h", small))

    story.append(Paragraph("Registro de tiempos por operador", seccion))
    tiempos = [[p("Operador", etiqueta), p("Legajo", etiqueta), p("Inicio", etiqueta), p("Fin", etiqueta), p("Horas", etiqueta)]]
    for t in datos.get("tiempos", []):
        horas = valor((t.get("minutos") or 0) / 60)
        tiempos.append([p(t.get("nombre"), small), p(t.get("legajo"), small), p(t.get("inicio"), small), p(t.get("fin") or "En curso"), p(horas, small)])
    story.append(tabla(tiempos, [39*mm, 22*mm, 39*mm, 39*mm, 19*mm]))

    if datos.get("control_tarja"):
        story.append(Paragraph("Control contra Tarja", seccion))
        control = [[p(x, etiqueta) for x in ("Fecha", "Operador", "Horas OT", "Horas Tarja", "Centro / código", "Resultado")]]
        for c in datos["control_tarja"]:
            control.append([p(c.get("fecha"), small), p(f"{c.get('nombre')} · {c.get('legajo')}", small),
                            p(valor(c.get("horas_cronometro")), small), p(valor(c.get("horas_tarja")) if c.get("horas_tarja") is not None else "—", small),
                            p(c.get("tarja"), small), p(c.get("alerta") or "OK", small)])
        story.append(tabla(control, [23*mm, 39*mm, 22*mm, 22*mm, 47*mm, 22*mm]))

    story.append(Paragraph("Registro fotográfico", seccion))
    if not archivos:
        story.append(p("Esta OT no tenía fotos adjuntas."))
    for indice, (_nombre, contenido, subida_por, subida_en) in enumerate(archivos, 1):
        original = PILImage.open(BytesIO(contenido)).convert("RGB")
        original.thumbnail((1500, 1500), PILImage.Resampling.LANCZOS)
        comprimida = BytesIO()
        original.save(comprimida, format="JPEG", quality=72, optimize=True)
        comprimida.seek(0)
        foto = FlowImage(comprimida)
        max_w, max_h = A4[0] - 2 * margen, A4[1] - 55 * mm
        escala = min(max_w / foto.imageWidth, max_h / foto.imageHeight, 1)
        foto.drawWidth *= escala
        foto.drawHeight *= escala
        story.append(KeepTogether([p(f"Foto {indice} · {subida_en} · {subida_por}", etiqueta), Spacer(1, 3), foto, Spacer(1, 7)]))

    doc.build(story, onFirstPage=encabezado_pagina, onLaterPages=encabezado_pagina)
    return salida.getvalue()


def _mt_asegurar_informe(ot_id):
    """Guarda el PDF primero; solo entonces elimina fotos y registros originales."""
    conn = get_sqlite_connection()
    try:
        orden = conn.execute("SELECT * FROM mt_ordenes WHERE id = ?", (int(ot_id),)).fetchone()
        if not orden:
            raise HTTPException(status_code=404, detail="La OT no existe.")
        if orden["estado"] != "FINALIZADA":
            raise HTTPException(status_code=409, detail="El informe se genera al finalizar la OT.")
        if orden["informe_archivo"]:
            return orden["informe_archivo"]
        datos = mt.detalle_orden(conn, ot_id)
        if datos.get("ci"):
            estado = conn.execute("SELECT estado FROM mt_equipos WHERE UPPER(TRIM(ci)) = UPPER(TRIM(?))", (datos["ci"],)).fetchone()
            datos["estado_equipo_final"] = estado["estado"] if estado else None
        filas = conn.execute(
            "SELECT id, archivo, subida_por, subida_en FROM mt_fotos WHERE ot_id = ? OR novedad_id = ? ORDER BY subida_en, id",
            (ot_id, orden["novedad_id"] or -1),
        ).fetchall()
    finally:
        conn.close()
    fuentes = []
    for foto in filas:
        ruta = _mt_foto_ruta(foto["archivo"])
        if not os.path.isfile(ruta):
            raise HTTPException(status_code=409, detail="Falta una foto adjunta; no se borró ningún original.")
        with open(ruta, "rb") as archivo:
            fuentes.append((foto["id"], foto["archivo"], archivo.read(), foto["subida_por"], foto["subida_en"]))
    pdf = _mt_informe_pdf(datos, [(f[1], f[2], f[3], f[4]) for f in fuentes])
    relativo = os.path.join("informes", f"{orden['numero'].replace('/', '-')}.pdf")
    destino = _mt_foto_ruta(relativo)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    temporal = destino + ".tmp"
    with open(temporal, "wb") as archivo:
        archivo.write(pdf)
    os.replace(temporal, destino)
    try:
        conn = get_sqlite_connection()
        conn.execute("BEGIN IMMEDIATE")
        actual = conn.execute("SELECT informe_archivo FROM mt_ordenes WHERE id = ?", (ot_id,)).fetchone()
        if actual["informe_archivo"]:
            relativo = actual["informe_archivo"]
        else:
            conn.execute("UPDATE mt_ordenes SET informe_archivo = ?, informe_generado_en = ? WHERE id = ?",
                         (relativo, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ot_id))
            if fuentes:
                conn.executemany("DELETE FROM mt_fotos WHERE id = ?", [(f[0],) for f in fuentes])
        conn.commit()
        conn.close()
    except Exception:
        try:
            conn.rollback(); conn.close()
        except Exception:
            pass
        raise
    for foto in fuentes:
        try:
            os.remove(_mt_foto_ruta(foto[1]))
        except FileNotFoundError:
            pass
    return relativo


def _mt_informe_respuesta(ot_id):
    conn = get_sqlite_connection()
    try:
        fila = conn.execute("SELECT estado, informe_archivo, numero FROM mt_ordenes WHERE id = ?", (ot_id,)).fetchone()
    finally:
        conn.close()
    if not fila:
        raise HTTPException(status_code=404, detail="La OT no existe.")
    if fila["estado"] == "FINALIZADA" and not fila["informe_archivo"]:
        _mt_asegurar_informe(ot_id)
        conn = get_sqlite_connection()
        try:
            fila = conn.execute("SELECT estado, informe_archivo, numero FROM mt_ordenes WHERE id = ?", (ot_id,)).fetchone()
        finally:
            conn.close()
    if not fila["informe_archivo"]:
        raise HTTPException(status_code=404, detail="Esta OT todavía no tiene informe.")
    ruta = _mt_foto_ruta(fila["informe_archivo"])
    if not os.path.isfile(ruta):
        raise HTTPException(status_code=404, detail="No se encontró el informe de esta OT.")
    return FileResponse(ruta, media_type="application/pdf", filename=f"{fila['numero']}.pdf")


@app.get(MT_API + "/fotos/{foto_id}")
def mt_foto(request: Request, foto_id: int):
    _requiere_modulo(request, mt.MODULO)
    return _mt_foto_respuesta(foto_id)


@app.get(MT_API + "/ordenes/{ot_id}/informe")
def mt_orden_informe(request: Request, ot_id: int):
    _mt_requiere(request, "ordenes", "consultar")
    return _mt_informe_respuesta(ot_id)


@app.post(MT_API + "/novedades/{novedad_id}/fotos")
async def mt_novedad_foto(request: Request, novedad_id: int):
    perfil = _mt_requiere(request, "novedades", "cargar")
    return await _mt_subir_foto(request, _mt_autor(perfil), novedad_id=novedad_id)


@app.post(MT_API + "/ordenes/{ot_id}/fotos")
async def mt_orden_foto(request: Request, ot_id: int):
    perfil = _mt_requiere(request, "ordenes", "gestionar")
    return await _mt_subir_foto(request, _mt_autor(perfil), ot_id=ot_id)


@app.get(MT_API + "/opciones")
def mt_opciones(request: Request):
    _requiere_modulo(request, mt.MODULO)
    return _mt_ejecutar(mt.opciones, escritura=False)


@app.get(MT_API + "/resumen")
def mt_resumen(request: Request):
    _requiere_modulo(request, mt.MODULO)
    _mt_revisar_preventivo()  # los vencimientos por días avanzan solos: se revisan al abrir Mantenimiento
    return _mt_ejecutar(mt.resumen, escritura=False)


# --- novedades ---
@app.get(MT_API + "/novedades")
def mt_novedades(request: Request, estado: str = "ABIERTA", ci: str = "", centro_costo_id: int = 0, tipo: str = ""):
    _mt_requiere(request, "novedades", "consultar")
    return _mt_ejecutar(lambda conn: mt.listar_novedades(conn, estado.upper(), ci, centro_costo_id or None, tipo.upper()), escritura=False)


@app.get(MT_API + "/novedades/parecidas")
def mt_novedades_parecidas(request: Request, ci: str = "", descripcion: str = ""):
    """Aviso (no bloquea) de novedades parecidas del mismo equipo mientras se escribe un ítem."""
    _mt_requiere(request, "novedades", "cargar")
    return _mt_ejecutar(lambda conn: mt.novedades_parecidas(conn, ci, descripcion), escritura=False)


@app.post(MT_API + "/novedades/reporte")
async def mt_novedades_reporte(request: Request):
    """Varias novedades juntas (uno o más equipos, varios ítems por equipo)."""
    perfil = _mt_requiere(request, "novedades", "cargar")
    datos = await _am_json(request)
    return _mt_avisar_reporte(_mt_ejecutar(lambda conn: mt.crear_reporte(conn, datos.get("items"), _mt_autor(perfil), origen="WEB",
                                                                         confirmar=datos.get("confirmar"))))


@app.get(MT_API + "/novedades/posibles-multiples")
def mt_novedades_posibles_multiples(request: Request):
    """Solo lectura: pendientes cuyo texto trae 3 o más fallas (las que convendría dividir)."""
    _mt_requiere(request, "novedades", "aprobar")
    return _mt_ejecutar(mt.listar_posibles_multiples, escritura=False)


@app.get(MT_API + "/novedades/{novedad_id}")
def mt_novedad(request: Request, novedad_id: int):
    _mt_requiere(request, "novedades", "consultar")
    return _mt_ejecutar(lambda conn: mt.detalle_novedad(conn, novedad_id), escritura=False)


@app.post(MT_API + "/novedades")
async def mt_novedad_crear(request: Request):
    perfil = _mt_requiere(request, "novedades", "cargar")
    datos = await _am_json(request)
    return _mt_avisar_novedad(_mt_ejecutar(lambda conn: mt.crear_novedad(conn, datos, _mt_autor(perfil), origen="WEB")))


@app.post(MT_API + "/novedades/{novedad_id}/confirmar")
async def mt_novedad_confirmar(request: Request, novedad_id: int):
    perfil = _mt_requiere(request, "novedades", "cargar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mt.confirmar_novedad(conn, novedad_id, _mt_autor(perfil), comentario=datos.get("comentario", "")))


@app.post(MT_API + "/novedades/{novedad_id}/dividir")
async def mt_novedad_dividir(request: Request, novedad_id: int):
    """Separa una novedad con varias fallas (supervisor / aprobador). La original queda cerrada como «Dividida»."""
    perfil = _mt_requiere(request, "novedades", "aprobar")
    datos = await _am_json(request)
    escritos = []

    def copiar_foto(archivo, nueva_id):
        # cada novedad nueva tiene su copia: el informe de la OT borra los archivos de las fotos que usa
        origen = _mt_foto_ruta(archivo)
        if not os.path.isfile(origen):
            return archivo
        marca = datetime.now()
        relativo = os.path.join(f"{marca:%Y}", f"{marca:%m}", f"nov{nueva_id}_{secrets.token_hex(6)}{os.path.splitext(archivo)[1] or '.jpg'}")
        destino = _mt_foto_ruta(relativo)
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        shutil.copyfile(origen, destino)
        escritos.append(destino)
        return relativo

    resultado = _mt_ejecutar(lambda conn: mt.dividir_novedad(conn, novedad_id, datos.get("items"), _mt_autor(perfil), copiar_foto))
    if not isinstance(resultado, dict):
        for ruta in escritos:
            try:
                os.remove(ruta)
            except OSError:
                pass
    return resultado


@app.post(MT_API + "/novedades/{novedad_id}/resolver")
async def mt_novedad_resolver(request: Request, novedad_id: int):
    perfil = _mt_requiere(request, "novedades", "aprobar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mt.resolver_novedad(conn, novedad_id, datos, _mt_autor(perfil)))


# --- órdenes de trabajo ---
@app.get(MT_API + "/ordenes")
def mt_ordenes(request: Request, estado: str = "ACTIVAS", ci: str = "", legajo: str = ""):
    _mt_requiere(request, "ordenes", "consultar")
    return _mt_ejecutar(lambda conn: mt.listar_ordenes(conn, estado.upper(), ci, legajo), escritura=False)


@app.get(MT_API + "/ordenes/{ot_id}")
def mt_orden(request: Request, ot_id: int):
    _mt_requiere(request, "ordenes", "consultar")
    return _mt_ejecutar(lambda conn: mt.detalle_orden(conn, ot_id), escritura=False)


@app.post(MT_API + "/ordenes")
async def mt_orden_crear(request: Request):
    perfil = _mt_requiere(request, "ordenes", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mt.crear_orden(conn, datos, _mt_autor(perfil)))


@app.put(MT_API + "/ordenes/{ot_id}/mecanicos")
async def mt_orden_mecanicos(request: Request, ot_id: int):
    perfil = _mt_requiere(request, "ordenes", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mt.asignar_mecanicos(conn, ot_id, datos.get("mecanicos"), _mt_autor(perfil)))


@app.post(MT_API + "/ordenes/{ot_id}/comentario")
async def mt_orden_comentario(request: Request, ot_id: int):
    perfil = _mt_requiere(request, "ordenes", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mt.comentar_orden(conn, ot_id, datos.get("texto"), _mt_autor(perfil)))


@app.post(MT_API + "/ordenes/{ot_id}/anular")
async def mt_orden_anular(request: Request, ot_id: int):
    perfil = _mt_requiere(request, "ordenes", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mt.anular_orden(conn, ot_id, datos.get("motivo"), _mt_autor(perfil)))


@app.post(MT_API + "/ordenes/{ot_id}/finalizar")
async def mt_orden_finalizar(request: Request, ot_id: int):
    perfil = _mt_requiere(request, "ordenes", "finalizar")
    datos = await _am_json(request)
    resultado = _mt_ejecutar(lambda conn: mt.finalizar_orden(conn, ot_id, datos, _mt_autor(perfil)))
    if isinstance(resultado, dict) and resultado.get("estado") == "FINALIZADA":
        _mt_asegurar_informe(ot_id)
        return _mt_ejecutar(lambda conn: mt.detalle_orden(conn, ot_id), escritura=False)
    return resultado


@app.post(MT_API + "/ordenes/{ot_id}/devolver")
async def mt_orden_devolver(request: Request, ot_id: int):
    perfil = _mt_requiere(request, "ordenes", "finalizar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mt.devolver_orden(conn, ot_id, datos.get("observacion"), _mt_autor(perfil)))


# --- equipos ---
@app.get(MT_API + "/equipos")
def mt_equipos(request: Request):
    _mt_requiere(request, "equipos", "consultar")
    return _mt_ejecutar(mt.listar_equipos, escritura=False)


@app.get(MT_API + "/equipos/{ci}")
def mt_equipo(request: Request, ci: str):
    _mt_requiere(request, "equipos", "consultar")
    return _mt_ejecutar(lambda conn: mt.historial_equipo(conn, ci), escritura=False)


@app.put(MT_API + "/equipos/{ci}/estado")
async def mt_equipo_estado(request: Request, ci: str):
    perfil = _mt_requiere(request, "equipos", "cambiar_estado")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mt.cambiar_estado_equipo(conn, ci, datos.get("estado"), _mt_autor(perfil), datos.get("motivo")))


@app.put(MT_API + "/equipos/{ci}/ubicacion")
async def mt_equipo_ubicacion(request: Request, ci: str):
    perfil = _mt_requiere(request, "equipos", "cambiar_estado")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mt.cambiar_ubicacion(conn, ci, datos.get("centro_costo_id"), _mt_autor(perfil), datos.get("motivo")))


# --- configuración ---
@app.put(MT_API + "/config")
async def mt_config(request: Request):
    perfil = _mt_requiere(request, "configuracion", "configurar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mt.guardar_config(conn, datos, _mt_autor(perfil)))


# --- preventivo (planes por horas / km / días), repuestos de la OT y lecturas a revisar ---
import mantenimiento_preventivo as mpv  # noqa: E402


@app.get(MT_API + "/preventivo")
def mt_preventivo(request: Request, ci: str = ""):
    _mt_requiere(request, "preventivo", "consultar")
    return _mt_ejecutar(lambda conn: mpv.estado(conn, ci), escritura=False)


@app.get(MT_API + "/preventivo/planes")
def mt_preventivo_planes(request: Request):
    _mt_requiere(request, "preventivo", "consultar")
    return _mt_ejecutar(mpv.planes, escritura=False)


@app.post(MT_API + "/preventivo/planes")
async def mt_preventivo_plan_crear(request: Request):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mpv.guardar_plan(conn, datos, _mt_autor(perfil)))


@app.put(MT_API + "/preventivo/planes/{plan_id}")
async def mt_preventivo_plan_modificar(request: Request, plan_id: int):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mpv.guardar_plan(conn, datos, _mt_autor(perfil), plan_id))


@app.post(MT_API + "/preventivo/planes/{plan_id}/equipos")
async def mt_preventivo_asignar(request: Request, plan_id: int):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mpv.asignar_equipos(conn, plan_id, datos, _mt_autor(perfil)))


@app.get(MT_API + "/preventivo/asignaciones/{asignacion_id}")
def mt_preventivo_asignacion(request: Request, asignacion_id: int):
    _mt_requiere(request, "preventivo", "consultar")
    return _mt_ejecutar(lambda conn: mpv.detalle_asignacion(conn, asignacion_id), escritura=False)


@app.delete(MT_API + "/preventivo/asignaciones/{asignacion_id}")
def mt_preventivo_quitar(request: Request, asignacion_id: int):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    return _mt_ejecutar(lambda conn: mpv.quitar_equipo(conn, asignacion_id, _mt_autor(perfil)))


@app.post(MT_API + "/preventivo/asignaciones/{asignacion_id}/realizado")
async def mt_preventivo_realizado(request: Request, asignacion_id: int):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mpv.registrar_realizado(conn, asignacion_id, datos, _mt_autor(perfil)))


@app.post(MT_API + "/preventivo/asignaciones/{asignacion_id}/ot")
async def mt_preventivo_ot(request: Request, asignacion_id: int):
    _mt_requiere(request, "preventivo", "consultar")
    perfil = _mt_requiere(request, "ordenes", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mpv.crear_ot(conn, asignacion_id, datos, _mt_autor(perfil)))


@app.get(MT_API + "/preventivo/lecturas")
def mt_preventivo_lecturas(request: Request, todas: bool = False, ci: str = ""):
    _mt_requiere(request, "preventivo", "consultar")
    return _mt_ejecutar(lambda conn: mpv.lecturas_observadas(conn, not todas, ci), escritura=False)


@app.post(MT_API + "/preventivo/lecturas/{obs_id}/revisada")
async def mt_preventivo_lectura_revisada(request: Request, obs_id: int):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mpv.revisar_observada(conn, obs_id, datos.get("nota"), _mt_autor(perfil)))


# --- preventivo › proyección: ritmo diario, insumos por plan / variantes por equipo, proyección y su PDF ---
import mantenimiento_proyeccion as mproy  # noqa: E402


@app.get(MT_API + "/preventivo/ritmo")
def mt_proy_ritmos(request: Request):
    _mt_requiere(request, "preventivo", "consultar")
    return _mt_ejecutar(mproy.ritmos, escritura=False)


@app.put(MT_API + "/preventivo/ritmo/{ci}")
async def mt_proy_ritmo_guardar(request: Request, ci: str):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mproy.guardar_ritmo(conn, ci, datos, _mt_autor(perfil)))


@app.get(MT_API + "/preventivo/proyeccion")
def mt_proy_proyeccion(request: Request, cis: str = "", dias: int = 90, base: str = "manual"):
    _mt_requiere(request, "preventivo", "consultar")
    return _mt_ejecutar(lambda conn: mproy.proyeccion(conn, cis, dias, base), escritura=False)


@app.get(MT_API + "/preventivo/proyeccion/informe")
def mt_proy_informe(request: Request, cis: str = "", dias: int = 90, base: str = "manual"):
    perfil = _mt_requiere(request, "preventivo", "consultar")
    autor = _mt_autor(perfil)

    def generar(conn):
        datos = mproy.proyeccion(conn, cis, dias, base)
        numero = mproy.registrar_informe(conn, {"cis": cis, "dias": dias, "base": base}, autor)
        return datos, numero
    r = _mt_ejecutar(generar)
    if isinstance(r, JSONResponse):
        return r
    datos, numero = r
    datos["emitido_por"] = autor
    pdf = mproy.informe_pdf(datos, numero, MEMBRETE_LOGO_PATH)
    from urllib.parse import quote
    nombre = f"{numero} PROYECCIÓN DE MANTENIMIENTO PREVENTIVO.PDF"
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f"inline; filename=\"{numero}.pdf\"; filename*=UTF-8''{quote(nombre)}",
        "X-Informe-Nombre": quote(nombre), "Access-Control-Expose-Headers": "X-Informe-Nombre"})


@app.get(MT_API + "/preventivo/insumos")
def mt_proy_editor_insumos(request: Request):
    _mt_requiere(request, "preventivo", "consultar")
    return _mt_ejecutar(mproy.editor_insumos, escritura=False)


@app.get(MT_API + "/preventivo/productos")
def mt_proy_productos(request: Request, q: str = ""):
    _mt_requiere(request, "preventivo", "consultar")
    return _mt_ejecutar(lambda conn: mproy.buscar_productos(conn, q), escritura=False)


@app.get(MT_API + "/preventivo/planes/{plan_id}/insumos")
def mt_proy_plan_insumos(request: Request, plan_id: int):
    _mt_requiere(request, "preventivo", "consultar")
    return _mt_ejecutar(lambda conn: mproy.lineas_plan(conn, plan_id), escritura=False)


@app.post(MT_API + "/preventivo/planes/{plan_id}/insumos")
async def mt_proy_plan_insumo_crear(request: Request, plan_id: int):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mproy.guardar_linea_plan(conn, plan_id, datos, _mt_autor(perfil)))


@app.put(MT_API + "/preventivo/planes/{plan_id}/insumos/{linea_id}")
async def mt_proy_plan_insumo_modificar(request: Request, plan_id: int, linea_id: int):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mproy.guardar_linea_plan(conn, plan_id, datos, _mt_autor(perfil), linea_id))


@app.delete(MT_API + "/preventivo/planes/{plan_id}/insumos/{linea_id}")
def mt_proy_plan_insumo_borrar(request: Request, plan_id: int, linea_id: int):
    _mt_requiere(request, "preventivo", "gestionar")
    return _mt_ejecutar(lambda conn: mproy.borrar_linea_plan(conn, plan_id, linea_id))


@app.get(MT_API + "/preventivo/planes/{plan_id}/equipos/{ci}/insumos")
def mt_proy_variantes(request: Request, plan_id: int, ci: str):
    _mt_requiere(request, "preventivo", "consultar")
    return _mt_ejecutar(lambda conn: mproy.variantes(conn, plan_id, ci), escritura=False)


@app.post(MT_API + "/preventivo/planes/{plan_id}/equipos/{ci}/insumos")
async def mt_proy_variante_crear(request: Request, plan_id: int, ci: str):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mproy.guardar_variante(conn, plan_id, ci, datos, _mt_autor(perfil)))


@app.put(MT_API + "/preventivo/planes/{plan_id}/equipos/{ci}/insumos/{var_id}")
async def mt_proy_variante_modificar(request: Request, plan_id: int, ci: str, var_id: int):
    perfil = _mt_requiere(request, "preventivo", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mproy.guardar_variante(conn, plan_id, datos.get("ci") or ci, datos, _mt_autor(perfil), var_id))


@app.delete(MT_API + "/preventivo/planes/{plan_id}/equipos/{ci}/insumos/{var_id}")
def mt_proy_variante_borrar(request: Request, plan_id: int, ci: str, var_id: int):
    _mt_requiere(request, "preventivo", "gestionar")
    return _mt_ejecutar(lambda conn: mproy.borrar_variante(conn, plan_id, ci, var_id))


def _mt_revisar_preventivo(ci=""):
    """Mail a quienes gestionan el preventivo cuando un equipo pasa a Próximo o Vencido. Nunca corta la operación."""
    try:
        nuevos = _mt_ejecutar(lambda conn: mpv.marcar_avisos(conn, ci))
    except Exception:
        return
    if isinstance(nuevos, list) and nuevos:
        _mt_avisar("mt_preventivo", "preventivo", "gestionar", {
            "cantidad": len(nuevos), "vencidos": sum(1 for r in nuevos if r["estado"] == "VENCIDO"),
            "proximos": sum(1 for r in nuevos if r["estado"] == "PROXIMO"), "detalle": mpv.texto_aviso(nuevos)})


@app.post(MT_API + "/ordenes/{ot_id}/repuestos/almacen")
async def mt_orden_pedir_almacen(request: Request, ot_id: int):
    """Pide el repuesto a Almacén: remito de entrega PENDIENTE (reserva stock; se descuenta cuando Almacén lo autoriza)."""
    perfil = _mt_requiere(request, "ordenes", "gestionar")
    datos = await _am_json(request)
    pedido = _mt_ejecutar(lambda conn: mpv.preparar_pedido_almacen(conn, ot_id, datos), escritura=False)
    if not isinstance(pedido, dict):
        return pedido
    remito = crear_remito_entrega(AlmacenREPayload(**pedido))
    if remito.get("error"):
        return JSONResponse({"detail": remito["error"], "codigo": "ALMACEN"}, status_code=422)
    return _mt_ejecutar(lambda conn: mpv.registrar_pedido_almacen(conn, ot_id, remito["id"], remito["numero"], datos, _mt_autor(perfil)))


@app.put(MT_API + "/ordenes/{ot_id}/tareas/{orden}")
async def mt_orden_tarea(request: Request, ot_id: int, orden: int):
    perfil = _mt_requiere(request, "ordenes", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mpv.marcar_tarea(conn, ot_id, orden, datos.get("hecha"), _mt_autor(perfil)))


@app.post("/operador/api/mt/ordenes/{ot_id}/tareas/{orden}")
async def op_mt_orden_tarea(request: Request, ot_id: int, orden: int, payload: dict = Body(default={})):
    o = _op_operador(request)
    return _mt_ejecutar(lambda conn: mpv.marcar_tarea(conn, ot_id, orden, (payload or {}).get("hecha"), o["nombre"], legajo=o["legajo"]))


# --- indicadores (etapa 3) ---
import mantenimiento_indicadores as mind  # noqa: E402


@app.get(MT_API + "/indicadores")
def mt_indicadores(request: Request, desde: str = "", hasta: str = ""):
    _mt_requiere(request, "indicadores", "consultar")
    return _mt_ejecutar(lambda conn: mind.indicadores(conn, desde, hasta), escritura=False)


@app.get(MT_API + "/ordenes/{ot_id}/repuestos/sugerencias")
def mt_orden_repuestos_sugerencias(request: Request, ot_id: int, q: str = ""):
    _mt_requiere(request, "ordenes", "gestionar")
    return _mt_ejecutar(lambda conn: mpv.sugerencias_repuestos(conn, ot_id, q), escritura=False)


@app.post(MT_API + "/ordenes/{ot_id}/repuestos")
async def mt_orden_repuesto_agregar(request: Request, ot_id: int):
    perfil = _mt_requiere(request, "ordenes", "gestionar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mpv.agregar_repuesto(conn, ot_id, datos, _mt_autor(perfil)))


@app.delete(MT_API + "/ordenes/{ot_id}/repuestos/{repuesto_id}")
def mt_orden_repuesto_quitar(request: Request, ot_id: int, repuesto_id: int):
    perfil = _mt_requiere(request, "ordenes", "gestionar")
    return _mt_ejecutar(lambda conn: mpv.quitar_repuesto(conn, ot_id, repuesto_id, _mt_autor(perfil)))


# --- app de operadores y mecánicos (sesión por PIN) ---
@app.get("/operador/api/mt/yo")
def op_mt_yo(request: Request):
    op = _op_operador(request)
    return _mt_ejecutar(lambda conn: {"es_mecanico": mt.es_mecanico(conn, op["legajo"])}, escritura=False)


@app.get("/operador/api/mt/novedades")
def op_mt_novedades(request: Request, ci: str = ""):
    """Novedades pendientes del equipo, para confirmar en lugar de repetir; incluye el estado del equipo."""
    _op_operador(request)

    def op(conn):
        if ci:
            return {"equipo": mt.estado_equipo(conn, ci),
                    "novedades": [mt.para_app(n) for n in mt.listar_novedades(conn, "PENDIENTES", ci=ci)]}
        return {"equipo": None, "novedades": []}
    return _mt_ejecutar(op, escritura=False)


@app.get("/operador/api/mt/mis-novedades")
def op_mt_mis_novedades(request: Request):
    o = _op_operador(request)

    def op(conn):
        filas = conn.execute(
            """SELECT * FROM mt_novedades WHERE legajo_reporta = ?
               OR id IN (SELECT novedad_id FROM mt_novedad_confirmaciones WHERE legajo = ?)
               ORDER BY CASE estado WHEN 'CERRADA' THEN 1 ELSE 0 END, id DESC LIMIT 50""",
            (o["legajo"], o["legajo"])).fetchall()
        return [mt.para_app(mt._novedad_dict(conn, f)) for f in filas]
    return _mt_ejecutar(op, escritura=False)


@app.get("/operador/api/mt/novedades/parecidas")
def op_mt_novedades_parecidas(request: Request, ci: str = "", descripcion: str = ""):
    _op_operador(request)
    return _mt_ejecutar(lambda conn: mt.novedades_parecidas(conn, ci, descripcion), escritura=False)


@app.post("/operador/api/mt/novedades/reporte")
async def op_mt_novedades_reporte(request: Request, payload: dict = Body(...)):
    o = _op_operador(request)
    return _mt_avisar_reporte(_mt_ejecutar(lambda conn: mt.crear_reporte(conn, (payload or {}).get("items"), o["nombre"],
                                                                         legajo=o["legajo"], origen="APP",
                                                                         confirmar=(payload or {}).get("confirmar"))))


@app.post("/operador/api/mt/novedades")
async def op_mt_novedad_crear(request: Request, payload: dict = Body(...)):
    o = _op_operador(request)
    return _mt_avisar_novedad(_mt_ejecutar(lambda conn: mt.crear_novedad(conn, payload, o["nombre"], legajo=o["legajo"], origen="APP")))


@app.post("/operador/api/mt/novedades/{novedad_id}/confirmar")
async def op_mt_novedad_confirmar(request: Request, novedad_id: int, payload: dict = Body(default={})):
    o = _op_operador(request)
    return _mt_ejecutar(lambda conn: mt.para_app(mt.confirmar_novedad(conn, novedad_id, o["nombre"], legajo=o["legajo"],
                                                                      comentario=(payload or {}).get("comentario", ""))))


@app.get("/operador/api/mt/ordenes")
def op_mt_ordenes(request: Request):
    o = _op_operador(request)
    return _mt_ejecutar(lambda conn: mt.ordenes_del_mecanico(conn, o["legajo"]), escritura=False)


@app.get("/operador/api/mt/historial")
def op_mt_historial(request: Request):
    """OT del mecánico finalizadas o anuladas en los últimos 90 días (se abren en solo lectura)."""
    o = _op_operador(request)
    return _mt_ejecutar(lambda conn: mt.historial_del_mecanico(conn, o["legajo"]), escritura=False)


@app.get("/operador/api/mt/ordenes/{ot_id}")
def op_mt_orden(request: Request, ot_id: int):
    o = _op_operador(request)

    def op(conn):
        if not conn.execute("SELECT 1 FROM mt_ot_mecanicos WHERE ot_id = ? AND legajo = ?", (ot_id, o["legajo"])).fetchone():
            raise mt.MtError("PERMISO", "Esta OT no está asignada a vos.")
        return mt.orden_para_mecanico(conn, ot_id, o["legajo"])
    return _mt_ejecutar(op, escritura=False)


@app.get("/operador/api/mt/ordenes/{ot_id}/informe")
def op_mt_orden_informe(request: Request, ot_id: int):
    """El informe (con horas y repuestos) no se abre desde la app: queda solo en el escritorio de Mantenimiento."""
    _op_operador(request)
    raise HTTPException(status_code=403, detail="El informe de la OT no está disponible en la aplicación.")


@app.get("/operador/api/mt/fotos/{foto_id}")
def op_mt_foto(request: Request, foto_id: int):
    _op_operador(request)
    return _mt_foto_respuesta(foto_id)


@app.post("/operador/api/mt/novedades/{novedad_id}/fotos")
async def op_mt_novedad_foto(request: Request, novedad_id: int):
    o = _op_operador(request)
    return await _mt_subir_foto(request, o["nombre"], legajo=o["legajo"], novedad_id=novedad_id)


# Va antes de la ruta genérica /ordenes/{ot_id}/{accion}: FastAPI usa la primera que coincide.
@app.post("/operador/api/mt/ordenes/{ot_id}/fotos")
async def op_mt_orden_foto(request: Request, ot_id: int):
    o = _op_operador(request)
    return await _mt_subir_foto(request, o["nombre"], legajo=o["legajo"], ot_id=ot_id, legajo_mecanico=o["legajo"])

@app.post("/operador/api/mt/ordenes/{ot_id}/{accion}")
async def op_mt_orden_accion(request: Request, ot_id: int, accion: str, payload: dict = Body(default={})):
    o = _op_operador(request)
    texto = (payload or {}).get("texto", "")
    r = _mt_ejecutar(lambda conn: mt.accion_mecanico(conn, ot_id, o["legajo"], o["nombre"], accion, texto))
    if accion == "final" and isinstance(r, dict):
        _mt_avisar("mt_ot_revision", "ordenes", "finalizar", {
            "numero": r["numero"], "objetivo": r.get("objetivo") or "", "titulo": r["titulo"], "mecanico": o["nombre"],
            "correccion": texto, "horas": f"{r.get('horas', 0):.2f}".replace(".", ","),
        })
    return r


# ============================================================================
# Mantenimiento › Check list (etapa 2): plantilla en tres capas, tipos de equipo y carga desde la web.
# Lógica en mantenimiento_checklist.py. Fotos de las respuestas en Doc_Mantenimiento (las de ítems en Malo se suman a la novedad).
# ============================================================================
import mantenimiento_checklist as mck  # noqa: E402


def _mt_tipo_imagen(contenido: bytes):
    if contenido.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if contenido.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    return None, None


def _mt_requiere_config_o_checklist(request: Request):
    perfil = _requiere_modulo(request, mt.MODULO)
    if perfil.get("es_desarrollador"):
        return perfil
    acciones = ((perfil.get("acciones") or {}).get(mt.MODULO) or {})
    if "configurar" in (acciones.get("configuracion") or []) or (acciones.get("checklist") or []):
        return perfil
    raise HTTPException(status_code=403, detail="No tiene habilitada esta acción")


@app.get(MT_API + "/checklist")
def mt_checklists(request: Request, ci: str = "", resultado: str = ""):
    _mt_requiere(request, "checklist", "consultar")
    return _mt_ejecutar(lambda conn: mck.listar(conn, ci, resultado.upper()), escritura=False)


@app.get(MT_API + "/checklist/armar/{ci}")
def mt_checklist_armar(request: Request, ci: str):
    _mt_requiere(request, "checklist", "realizar")
    return _mt_ejecutar(lambda conn: mck.armar(conn, ci), escritura=False)


@app.get(MT_API + "/checklist/respuestas/{respuesta_id}/foto")
def mt_checklist_foto(request: Request, respuesta_id: int):
    _mt_requiere(request, "checklist", "consultar")
    conn = get_sqlite_connection()
    try:
        fila = mck.foto_respuesta(conn, respuesta_id)
    except mt.MtError as exc:
        raise HTTPException(status_code=404, detail=exc.mensaje)
    finally:
        conn.close()
    ruta = _mt_foto_ruta(fila["foto_archivo"])
    if not os.path.exists(ruta):
        raise HTTPException(status_code=404, detail="No se encontró el archivo de la foto.")
    return FileResponse(ruta, media_type=fila["foto_tipo"] or "image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@app.get(MT_API + "/checklist/{checklist_id}")
def mt_checklist(request: Request, checklist_id: int):
    _mt_requiere(request, "checklist", "consultar")
    return _mt_ejecutar(lambda conn: mck.detalle(conn, checklist_id), escritura=False)


@app.post(MT_API + "/checklist")
async def mt_checklist_guardar(request: Request):
    """multipart: «datos» (JSON con ci, horometro, km, operador, observaciones y respuestas) + «foto__<clave>» por ítem."""
    perfil = _mt_requiere(request, "checklist", "realizar")
    formulario = await request.form()
    try:
        datos = json.loads(formulario.get("datos") or "{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Los datos del check list no son válidos.")
    if not isinstance(datos, dict):
        raise HTTPException(status_code=400, detail="Los datos del check list no son válidos.")
    escritos, fotos = [], {}
    try:
        for campo, archivo in formulario.multi_items():
            if not campo.startswith("foto__") or not hasattr(archivo, "read"):
                continue
            contenido = await archivo.read(MT_FOTO_MAX_BYTES + 1)
            if not contenido:
                continue
            if len(contenido) > MT_FOTO_MAX_BYTES:
                raise HTTPException(status_code=400, detail="Una de las fotos es demasiado grande (máximo 5 MB).")
            tipo, extension = _mt_tipo_imagen(contenido)
            if not tipo:
                raise HTTPException(status_code=400, detail="Las fotos tienen que ser JPG o PNG.")
            ahora = datetime.now()
            relativo = os.path.join(f"{ahora:%Y}", f"{ahora:%m}", f"ck_{secrets.token_hex(8)}{extension}")
            ruta = _mt_foto_ruta(relativo)
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            with open(ruta, "wb") as f:
                f.write(contenido)
            escritos.append(ruta)
            fotos[campo[len("foto__"):]] = (relativo, tipo)
        resultado = _mt_ejecutar(lambda conn: mck.guardar(conn, datos.get("ci"), datos, fotos, _mt_autor(perfil)))
    except Exception:
        resultado = None
        raise
    finally:
        if not isinstance(resultado, dict):
            for ruta in escritos:
                try:
                    os.remove(ruta)
                except OSError:
                    pass
    if not isinstance(resultado, dict):
        return resultado
    for nueva in resultado.pop("novedades_nuevas", []):
        _mt_avisar_novedad(nueva)
    return resultado


@app.get(MT_API + "/plantilla")
def mt_plantilla(request: Request):
    _mt_requiere_config_o_checklist(request)
    return _mt_ejecutar(mck.plantilla, escritura=False)


@app.post(MT_API + "/plantilla/items")
async def mt_plantilla_item_crear(request: Request):
    _mt_requiere(request, "configuracion", "configurar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mck.guardar_item(conn, datos))


@app.put(MT_API + "/plantilla/items/{item_id}")
async def mt_plantilla_item(request: Request, item_id: int):
    _mt_requiere(request, "configuracion", "configurar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mck.guardar_item(conn, datos, item_id))


@app.post(MT_API + "/plantilla/modulos")
async def mt_plantilla_modulo_crear(request: Request):
    _mt_requiere(request, "configuracion", "configurar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mck.guardar_modulo(conn, datos))


@app.put(MT_API + "/plantilla/modulos/{modulo_id}")
async def mt_plantilla_modulo(request: Request, modulo_id: int):
    _mt_requiere(request, "configuracion", "configurar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mck.guardar_modulo(conn, datos, modulo_id))


# --- Tipos de equipo: catálogo estándar de vehiculos.tipo (Logística › Vehículos) ---------------------------------
# El catálogo define además qué módulos lleva el check list de Mantenimiento. Consultar: panel Vehículos.
# Tipo, neumáticos y módulos de un vehículo: acción «editar». Catálogo (crear / modificar tipos): acción «tipos_equipo».
@app.get("/api/vehiculos/tipos-equipo")
def vehiculos_tipos_equipo(request: Request):
    _requiere_panel(request, "logistica", "vehiculos")
    return _mt_ejecutar(mck.catalogo, escritura=False)


@app.put("/api/vehiculos/tipos-equipo/equipos/{ci}")
async def vehiculos_tipo_de_equipo(request: Request, ci: str):
    perfil = _requiere_accion(request, "logistica", "vehiculos", "editar")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mck.asignar_tipo(conn, ci, datos, _mt_autor(perfil)))


@app.post("/api/vehiculos/tipos-equipo/estandarizar")
def vehiculos_tipos_estandarizar(request: Request):
    _requiere_accion(request, "logistica", "vehiculos", "editar")
    return _mt_ejecutar(mck.estandarizar_propuestos)


@app.post("/api/vehiculos/tipos-equipo/tipos")
async def vehiculos_tipo_crear(request: Request):
    _requiere_accion(request, "logistica", "vehiculos", "tipos_equipo")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mck.guardar_tipo(conn, datos))


@app.put("/api/vehiculos/tipos-equipo/tipos/{tipo_id}")
async def vehiculos_tipo_modificar(request: Request, tipo_id: int):
    _requiere_accion(request, "logistica", "vehiculos", "tipos_equipo")
    datos = await _am_json(request)
    return _mt_ejecutar(lambda conn: mck.guardar_tipo(conn, datos, tipo_id))


# ============================================================================
# Dashboard ejecutivo: indicadores de todos los módulos en una sola pantalla (solo lectura).
# Lógica en dashboard_ejecutivo.py; pantalla en dashboard_ejecutivo.html. Lo ve quien tiene el módulo dashboard_ejecutivo.
# ============================================================================
import dashboard_ejecutivo as dej  # noqa: E402

DASHBOARD_EJECUTIVO_PATH = os.path.join(BASE_DIR, "dashboard_ejecutivo.html")


@app.get("/dashboard_ejecutivo", response_class=HTMLResponse)
def dashboard_ejecutivo_view(request: Request):
    try:
        _requiere_modulo(request, dej.MODULO)
    except HTTPException:
        return RedirectResponse("/", status_code=302)
    return _leer_html(DASHBOARD_EJECUTIVO_PATH)


@app.get("/api/ejecutivo/resumen")
def dashboard_ejecutivo_resumen(request: Request, desde: str = "", hasta: str = ""):
    _requiere_modulo(request, dej.MODULO)
    conn = get_sqlite_connection()
    try:
        return dej.resumen(conn, desde or None, hasta or None)
    except dej.EjecutivoError as exc:
        return JSONResponse({"detail": exc.mensaje}, status_code=422)
    except sqlite3.Error as exc:
        return JSONResponse({"detail": f"Error de base de datos: {exc}"}, status_code=500)
    finally:
        conn.close()
