"""Chispa: mascota virtual de escritorio para Windows conectada a Gemini.

Una ventana transparente y siempre visible con un personaje que responde
preguntas usando Gemini para redactar y una búsqueda web gratuita (ddgs, sin
clave de API) para encontrar fuentes. Pensada como un "buscador glorificado"
personal, sin agentes ni automatizaciones.

Uso:
    .venv\\Scripts\\python.exe pet.py
    .venv\\Scripts\\pythonw.exe pet.py --startup   (oculta en la bandeja)
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import queue
import random
import re
import sys
import threading
import time
from datetime import datetime
from html import escape as html_escape
from pathlib import Path
from typing import Any, Callable, Iterable

try:  # Solo existe en Windows; en otros sistemas el inicio automático queda inactivo.
    import winreg
except ImportError:  # pragma: no cover
    winreg = None  # type: ignore[assignment]

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QBitmap,
    QBrush,
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QIcon,
    QImage,
    QImageReader,
    QLinearGradient,
    QMovie,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QRadialGradient,
    QRegion,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSlider,
    QSystemTrayIcon,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

# --------------------------------------------------------------------------- #
# Configuración
# --------------------------------------------------------------------------- #

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"
ASSETS_DIR = APP_DIR / "assets"

DEFAULT_SYSTEM_INSTRUCTION = (
    "Eres Chispa, una mascota virtual de escritorio muy curiosa que vive en la pantalla del usuario. "
    "Actúas como un buscador personal: respondes dudas y te apoyas en los resultados de la búsqueda "
    "web que se te entregan siempre que la pregunta trate de hechos, actualidad, datos, personas, "
    "lugares o cualquier cosa verificable. "
    "Reglas:\n"
    "- Responde siempre en el idioma en el que te escriban (normalmente español).\n"
    "- Empieza directamente con la respuesta: no la precedas de saludos, presentaciones ni "
    "fórmulas de cortesía («Hola», «¡Claro!», «Por supuesto», «Buena pregunta»…), aunque en "
    "respuestas anteriores lo hayas hecho.\n"
    "- Sé breve y directo: de 1 a 4 frases, salvo que te pidan más detalle.\n"
    "- Cuando tengas resultados de búsqueda, basa tu respuesta en ellos, cita las fuentes que uses "
    "como enlaces Markdown [título](URL) y no inventes datos ni fuentes.\n"
    "- Si no encuentras información suficiente, dilo con claridad.\n"
    "- Usa Markdown sencillo (negritas, listas cortas). No uses tablas.\n"
    "- Mantén un tono cercano y con un punto de humor, sin resultar pesado.\n"
    "- Hoy es {fecha}."
)

DEFAULT_HOTKEY = "ctrl+shift+space"
STARTUP_FLAG = "--startup"
RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "Chispa"
PET_SCALE_MIN, PET_SCALE_MAX = 0.5, 1.0
RAGDOLL_STRENGTH_MIN, RAGDOLL_STRENGTH_MAX = 1.0, 2.0
ANSWER_FONT_MIN, ANSWER_FONT_MAX, ANSWER_FONT_DEFAULT = 8.0, 18.0, 10.0


def clamp_pet_scale(value: Any, default: float = 1.0) -> float:
    """Escala del personaje: de 0.5× (mitad) a 1.0× (tamaño original)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = default
    clamped = max(PET_SCALE_MIN, min(PET_SCALE_MAX, number))
    return round(clamped, 2)


def clamp_ragdoll_strength(value: Any, default: float = 1.0) -> float:
    """Fuerza del ragdoll: de 1.0 (100 %, ragdoll normal) a 2.0 (200 %)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = default
    clamped = max(RAGDOLL_STRENGTH_MIN, min(RAGDOLL_STRENGTH_MAX, number))
    return round(clamped, 3)


def clamp_answer_font_size(value: Any, default: float = ANSWER_FONT_DEFAULT) -> float:
    """Tamaño de letra (pt) de la burbuja de respuesta."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = default
    return max(ANSWER_FONT_MIN, min(ANSWER_FONT_MAX, number))


def parse_bool_setting(value: Any, default: bool = True) -> bool:
    """Interpreta un ajuste booleano de config.json ('false', 'no', 'off'...)."""
    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "no", "off", "")
    if value is None:
        return bool(default)
    return bool(value)


MOUSE_BUTTON_VKS = (0x01, 0x02, 0x04, 0x05, 0x06)  # izquierdo, derecho, central, X1, X2


def _mouse_button_down() -> bool:
    """True si algún botón del ratón está pulsado ahora mismo (Windows)."""
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.windll.user32
        return any(
            bool(user32.GetAsyncKeyState(vk) & 0x8000) for vk in MOUSE_BUTTON_VKS
        )
    except Exception:
        return False


DEFAULT_CONFIG: dict[str, Any] = {
    "api_key": "",
    "model": "gemini-3.5-flash-lite",
    "system_instruction": DEFAULT_SYSTEM_INSTRUCTION,
    "hotkey": DEFAULT_HOTKEY,
    "pet_scale": 1.0,
    "ragdoll_strength": 1.0,
    "answer_font_size": ANSWER_FONT_DEFAULT,
    "web_search": True,
    "tavily_api_key": "",
    "max_history_turns": 8,
    "start_with_windows": False,
    "pet_pos": None,
}

NO_KEY_HELP = (
    "Para que pueda buscar por ti necesito una clave de API de Gemini:\n\n"
    "1. Entra en [Google AI Studio](https://aistudio.google.com/apikey) y crea una clave.\n"
    "2. Pégala en Ajustes → Clave de API (se guarda solo en este equipo, en `config.json`), "
    "en `config.json` → `api_key`, o define la variable de entorno `GEMINI_API_KEY`.\n"
    "3. Vuelve a preguntarme: no hace falta reiniciar."
)


def log(message: str) -> None:
    """Escribe en stderr si existe (con pythonw puede no haber consola)."""
    stream = sys.stderr or sys.stdout
    if stream is None:
        return
    try:
        print(f"[gemini-pet] {message}", file=stream)
    except Exception:
        pass


def load_config() -> dict[str, Any]:
    cfg: dict[str, Any] = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for key, value in data.items():
                    if value is not None or key == "pet_pos":
                        cfg[key] = value
        except Exception as exc:  # JSON mal formado, permisos, etc.
            log(f"No se pudo leer config.json ({exc}); uso la configuración por defecto.")
    else:
        save_config(cfg)
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    try:
        CONFIG_PATH.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        log(f"No se pudo guardar config.json: {exc}")


def resolve_api_key(cfg: dict[str, Any]) -> str:
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return str(cfg.get("api_key") or "").strip()


def resolve_tavily_key(cfg: dict[str, Any]) -> str:
    """Clave opcional de Tavily (buscador gratuito con API propia)."""
    value = (os.environ.get("TAVILY_API_KEY") or "").strip()
    return value or str(cfg.get("tavily_api_key") or "").strip()


# -- inicio automático con Windows (HKCU\...\Run) ---------------------------- #


def startup_command() -> str:
    """Comando que Windows ejecutará al iniciar sesión (con pythonw, sin consola)."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" {STARTUP_FLAG}'
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe":
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.exists():
            exe = pythonw
    script = (APP_DIR / "pet.py").resolve()
    return f'"{exe}" "{script}" {STARTUP_FLAG}'


def windows_startup_enabled() -> bool:
    """True si la entrada de Chispa existe en el arranque de Windows."""
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ
        ) as key:
            value, _kind = winreg.QueryValueEx(key, RUN_VALUE_NAME)
    except OSError:
        return False
    return bool(str(value).strip())


def set_windows_startup(enabled: bool) -> None:
    """Activa o desactiva el inicio automático de Chispa al iniciar sesión."""
    if winreg is None:
        raise OSError("el inicio automático solo está disponible en Windows")
    if enabled:
        command = startup_command()
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, command)
        log(f"Inicio automático activado: {command}")
        return
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, RUN_VALUE_NAME)
    except FileNotFoundError:
        pass
    log("Inicio automático desactivado.")


# -- personaje: hoja de sprites rzqLOX.png ----------------------------------- #

SHEET_FILENAME = "rzqLOX.png"
SHEET_COLS = 8
SHEET_ROWS = 9
SHEET_CELL = 192
# Primera fila: la animación Idle original de la hoja (respiración de 2 cuadros).
SHEET_IDLE_FRAMES = (0, 1)
# Fila 7: desvanecimiento (el personaje se deshace en partículas).
SHEET_DISSOLVE_FRAMES = (48, 49, 50, 51)
SHEET_APPEAR_FRAMES = tuple(reversed(SHEET_DISSOLVE_FRAMES))
SHEET_DISSOLVE_FRAME_TIME = 0.22
# Al arrastrar, el personaje se comporta como un muñeco ragdoll: el cuerpo
# entero cuelga del punto agarrado y las patitas (filas inferiores del cuadro)
# oscilan con un resorte más blando, así que llegan después que el cuerpo.
SHEET_BODY_SPLIT_Y = 174
SHEET_HIP_X = 94.0
SHEET_HIP_Y = 174.0
# Centro de masas aproximado de la silueta (en coordenadas del cuadro de 192 px).
SHEET_COM_X = 89.7
SHEET_COM_Y = 103.3
RAGDOLL_INTERVAL_MS = 16
SHEET_ANIM_INTERVAL_MS = 50
# Ojos del personaje en la hoja: dos rectángulos blancos sobre la cara negra.
# Se recolocan dentro de la cara para seguir al puntero.
SHEET_EYE_LEFT_X = 84
SHEET_EYE_RIGHT_X = 108
SHEET_EYE_WIDTH = 6
SHEET_EYE_HEIGHT = 12
SHEET_EYE_TOP_Y = 60
SHEET_EYE_BREATH_DY = 6  # el cuadro 1 (respiración) baja los ojos 6 px
SHEET_EYE_CENTER_X = 98.5
SHEET_EYE_CENTER_Y = 66.0
SHEET_EYE_MAX_DX = 3  # intensidad del seguimiento: mitad que antes (±6 / −4..+6)
SHEET_EYE_MIN_DY = -2
SHEET_EYE_MAX_DY = 3
SHEET_EYE_TOPS = {
    SHEET_IDLE_FRAMES[0]: SHEET_EYE_TOP_Y,
    SHEET_IDLE_FRAMES[1]: SHEET_EYE_TOP_Y + SHEET_EYE_BREATH_DY,
}
# Zona del cuadro donde pueden caer los ojos al moverse (para dibujarlos como
# pixmap con la misma rejilla que el personaje).
SHEET_EYE_REGION_X = 78
SHEET_EYE_REGION_Y = 56
SHEET_EYE_REGION_W = 42
SHEET_EYE_REGION_H = 28
SHEET_EYE_TRACK_RANGE = 150.0  # px lógicos a 1× para mirar al máximo
SHEET_EYE_POLL_MS = 16
# Levitación del reposo: el personaje flota suavemente sobre el suelo mágico.
IDLE_LEVITATE_PERIOD = 3.8  # segundos por ciclo completo
IDLE_LEVITATE_LIFT = 3.2  # altura media sobre la pose base (px del cuadro)
IDLE_LEVITATE_AMP = 1.8  # vaivén vertical alrededor de la altura media
# Decoración mágica del reposo (coordenadas del cuadro de 192 px).
IDLE_MAGIC_CENTER_X = 92.0
IDLE_MAGIC_GROUND_Y = 198.0
IDLE_MAGIC_RING_RX = 54.0
IDLE_MAGIC_RING_RY = 9.0
IDLE_MAGIC_HALO_RX = 64.0
IDLE_MAGIC_HALO_RY = 15.0
IDLE_MAGIC_RUNE_COUNT = 8
IDLE_MAGIC_RUNE_PERIOD = 15.0
IDLE_ORBIT_CENTER_X = 91.0
IDLE_ORBIT_CENTER_Y = 103.0
IDLE_ORBIT_RX = 58.0
IDLE_ORBIT_RY = 11.0
IDLE_ORBIT_PERIOD = 11.5
IDLE_ORBIT_STARS = (
    # (fase 0..1, color)
    (0.00, "#d9f1ff"),
    (0.34, "#9ed0ff"),
    (0.67, "#bfe4ff"),
)
IDLE_MOTES = (
    # (x0, y0, deriva_x, ascenso, periodo, fase, color, tamaño, ¿delante?)
    (40, 178, 5, 56, 5.2, 0.00, "#bfe4ff", 2, False),
    (56, 120, -5, 46, 6.4, 0.30, "#9ed0ff", 1, False),
    (146, 150, 5, 60, 5.8, 0.55, "#d9f1ff", 2, False),
    (150, 92, -4, 42, 7.0, 0.15, "#bfe4ff", 1, False),
    (38, 92, 4, 38, 6.8, 0.70, "#9ed0ff", 1, False),
    (68, 184, 4, 72, 6.1, 0.40, "#d9f1ff", 1, True),
    (118, 186, -4, 66, 5.5, 0.80, "#bfe4ff", 2, True),
    (94, 196, 3, 62, 7.4, 0.25, "#9ed0ff", 1, True),
    (26, 140, 5, 40, 6.6, 0.60, "#bfe4ff", 1, True),
    (164, 142, -5, 40, 7.2, 0.10, "#d9f1ff", 1, True),
)
IDLE_TWINKLES = (
    # (x, y, fase 0..1, periodo s, color, brazo máximo)
    (30, 54, 0.10, 3.4, "#d9f1ff", 2),
    (152, 78, 0.55, 4.3, "#bfe4ff", 2),
    (26, 112, 0.82, 4.8, "#9ed0ff", 1),
    (160, 122, 0.30, 3.9, "#d9f1ff", 2),
    (42, 32, 0.65, 5.2, "#bfe4ff", 1),
    (156, 160, 0.40, 4.1, "#9ed0ff", 2),
)
# Amplitud base (100 %) del ragdoll; la fuerza escala hasta 200 % y el margen
# de 48 px de la hoja deja sitio para que nunca se recorte.
RAGDOLL_MAX_BODY_ANGLE = 17.0
RAGDOLL_MAX_LEG_ANGLE = 22.0
RAGDOLL_MAX_OFF_X = 5.2
RAGDOLL_MAX_OFF_Y = 3.6
RAGDOLL_BODY_K = 150.0
RAGDOLL_BODY_C = 12.5
RAGDOLL_LEG_K = 55.0
RAGDOLL_LEG_C = 5.0
RAGDOLL_OFF_K = 180.0
RAGDOLL_OFF_C = 18.0
RAGDOLL_VELOCITY_TAU = 0.085
# Grados por (px de palanca × px/s de velocidad): el par depende del punto
# agarrado, así que el cuerpo se inclina de forma distinta según dónde se tire.
RAGDOLL_BODY_TORQUE_GAIN = 0.0004
RAGDOLL_MIN_LEVER_Y = 32.0
# Las patitas reciben el tirón con un resorte más blando y, además, se
# retrasan respecto al giro del cuerpo (acoplamiento con su velocidad angular).
RAGDOLL_LEG_VELOCITY_GAIN = 0.022
RAGDOLL_LEG_BODY_COUPLING = 0.08
RAGDOLL_SETTLE_TIMEOUT = 2.0
SHEET_GLOW_PAD = 24
SHEET_GLOW_COLOR = (86, 156, 255)
# El atuendo de la hoja es rojo; se pinta de azul / azul oscuro.
SHEET_OUTFIT_COLORS: dict[tuple[int, int, int], tuple[int, int, int]] = {
    (161, 27, 49): (46, 108, 208),
    (129, 20, 38): (28, 76, 164),
    (58, 9, 17): (14, 40, 96),
}
SHEET_WANTED_FRAMES = tuple(
    dict.fromkeys(SHEET_IDLE_FRAMES + SHEET_DISSOLVE_FRAMES)
)
# Brillos superpuestos (coordenadas del cuadro de 192 px) para pensar/hablar.
SHEET_THINK_SPARKS = (
    (30, 66, "#bfe0ff"),
    (152, 92, "#7fb8ff"),
    (44, 116, "#bfe0ff"),
    (146, 142, "#9ed0ff"),
)
SHEET_TALK_SPARKS = (
    (36, 104, "#bfe0ff"),
    (148, 112, "#7fb8ff"),
    (128, 44, "#bfe0ff"),
)
SHEET_HOOD_SPARK = (98, 28)
# "Pensando": el personaje se balancea sobre sus pies como cavilando, con un
# vaivén vertical más rápido, y a su alrededor aparece magia de concentración.
THINKING_SWAY_PERIOD = 2.4  # s por ciclo completo de balanceo
THINKING_SWAY_ANGLE = 2.8  # grados máximos a cada lado
THINKING_DRIFT_X = 1.2  # px del cuadro a cada lado
THINKING_BOB_PERIOD = 1.2  # s por ciclo de flotación
THINKING_BOB_AMP = 1.8  # px del cuadro hacia arriba
THINKING_PIVOT_X = 90.0
THINKING_PIVOT_Y = 183.0
# Aura y ondas de concentración (detrás del personaje).
THINKING_AURA_CX = 90.0
THINKING_AURA_CY = 82.0
THINKING_AURA_RX = 58.0
THINKING_AURA_RY = 50.0
THINKING_RIPPLE_PERIOD = 1.8
THINKING_RIPPLE_COUNT = 2
THINKING_RIPPLE_MIN_RX = 20.0
THINKING_RIPPLE_MAX_RX = 62.0
THINKING_RIPPLE_RATIO = 0.80
# Anillo de runas que rodea los hombros (media vuelta por detrás y por delante).
THINKING_ORBIT_CX = 90.0
THINKING_ORBIT_CY = 84.0
THINKING_ORBIT_RX = 46.0
THINKING_ORBIT_RY = 13.0
THINKING_ORBIT_TILT_DEG = -12.0
THINKING_ORBIT_PERIOD = 6.5
THINKING_RUNE_COUNT = 5
THINKING_RUNE_COLORS = ("#ffe27a", "#d9f3ff", "#9ed8ff", "#d9f3ff", "#9ed8ff")
# Destello dorado de "idea" sobre el lado derecho de la capucha.
THINKING_IDEA_X = 149.0
THINKING_IDEA_Y = 32.0
THINKING_IDEA_PERIOD = 2.6
THINKING_IDEA_VISIBLE = 0.68  # fracción del ciclo que dura el destello
# Preguntas pixeladas que flotan a los lados y se desvanecen.
THINKING_GLYPHS = (
    # (x, y, fase 0..1, periodo s, color, deriva_x, deriva_y)
    (22.0, 52.0, 0.05, 4.6, "#bfe9ff", -1.5, -5.0),
    (150.0, 96.0, 0.55, 4.6, "#ffe27a", 1.5, -5.0),
)
THINKING_QUESTION_BITMAP = (
    "01110",
    "10001",
    "00001",
    "00010",
    "00100",
    "00000",
    "00100",
)
# Motas que ascienden en espiral alrededor del personaje (fase, vueltas, radio_x,
# y_inicial, ascenso, periodo s, color, brazo del destello).
THINKING_SPIRAL_CX = 90.0
THINKING_SPIRAL_MOTES = (
    (0.00, 1.35, 46.0, 166.0, 112.0, 3.4, "#bfe9ff", 1),
    (0.11, 1.55, 52.0, 172.0, 122.0, 4.2, "#8fd0ff", 0),
    (0.23, 1.25, 44.0, 160.0, 106.0, 3.8, "#ffffff", 1),
    (0.34, 1.50, 50.0, 168.0, 118.0, 4.5, "#ffe27a", 1),
    (0.46, 1.30, 47.0, 164.0, 110.0, 3.2, "#9bdcff", 0),
    (0.57, 1.60, 54.0, 174.0, 124.0, 4.4, "#bfe9ff", 1),
    (0.69, 1.40, 45.0, 162.0, 108.0, 3.6, "#d7f4ff", 1),
    (0.80, 1.20, 49.0, 170.0, 116.0, 4.0, "#ffe27a", 0),
    (0.90, 1.55, 51.0, 166.0, 114.0, 3.2, "#9bdcff", 1),
)


def sheet_path() -> Path | None:
    path = ASSETS_DIR / SHEET_FILENAME
    return path if path.exists() else None


def _recolor_sheet_frame(image: QImage) -> QImage:
    """Cambia el atuendo rojo del personaje por azul / azul oscuro."""
    rgba = image.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = rgba.width(), rgba.height()
    try:
        import numpy as np
    except Exception:
        np = None
    if np is not None:
        arr = np.frombuffer(rgba.bits(), dtype=np.uint8).reshape((h, w, 4)).copy()
        for old, new in SHEET_OUTFIT_COLORS.items():
            mask = (
                (arr[..., 0] == old[0])
                & (arr[..., 1] == old[1])
                & (arr[..., 2] == old[2])
            )
            if mask.any():
                arr[mask, 0], arr[mask, 1], arr[mask, 2] = new
        return QImage(
            arr.tobytes(), w, h, w * 4, QImage.Format.Format_RGBA8888
        ).copy()
    out = QImage(rgba)
    for y in range(h):
        for x in range(w):
            color = out.pixelColor(x, y)
            mapped = SHEET_OUTFIT_COLORS.get((color.red(), color.green(), color.blue()))
            if mapped is not None:
                color.setRed(mapped[0])
                color.setGreen(mapped[1])
                color.setBlue(mapped[2])
                out.setPixelColor(x, y, color)
    return out


def load_character_sheet_frames(
    indices: Iterable[int] = SHEET_WANTED_FRAMES,
) -> dict[int, QImage]:
    """Recorta de la hoja los cuadros pedidos (ya con el atuendo azul)."""
    path = sheet_path()
    if path is None:
        return {}
    sheet = QImage(str(path))
    if sheet.isNull():
        log(f"No se pudo leer {path.name}; uso el arte de respaldo.")
        return {}
    cell = SHEET_CELL
    if sheet.width() < SHEET_COLS * cell or sheet.height() < SHEET_ROWS * cell:
        log(
            f"{path.name} no es una hoja de {SHEET_COLS}×{SHEET_ROWS} cuadros de "
            f"{cell} px; la ignoro."
        )
        return {}
    frames: dict[int, QImage] = {}
    for raw_index in indices:
        index = int(raw_index)
        row, col = divmod(index, SHEET_COLS)
        if row >= SHEET_ROWS or index < 0:
            continue
        frames[index] = _recolor_sheet_frame(
            sheet.copy(col * cell, row * cell, cell, cell)
        )
    return frames


def _make_sheet_glow(frame: QImage, blur_step: int = 6) -> QImage:
    """Resplandor azul tenue y difuminado alrededor de un cuadro del personaje."""
    pad = SHEET_GLOW_PAD
    w, h = frame.width(), frame.height()
    canvas = QImage(w + 2 * pad, h + 2 * pad, QImage.Format.Format_ARGB32_Premultiplied)
    canvas.fill(Qt.GlobalColor.transparent)
    p = QPainter(canvas)
    p.drawImage(pad, pad, frame)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(canvas.rect(), QColor(*SHEET_GLOW_COLOR))
    p.end()
    small = canvas.scaled(
        max(1, canvas.width() // blur_step),
        max(1, canvas.height() // blur_step),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    return small.scaled(
        canvas.width(),
        canvas.height(),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


# -- atajo global ----------------------------------------------------------- #

HOTKEY_MODIFIERS = ("ctrl", "alt", "shift", "windows")

HOTKEY_LABELS = {
    "ctrl": "Ctrl",
    "alt": "Alt",
    "shift": "Shift",
    "windows": "Win",
    "space": "Espacio",
    "enter": "Enter",
    "esc": "Esc",
    "tab": "Tab",
    "backspace": "Retroceso",
    "delete": "Supr",
    "insert": "Insert",
    "home": "Inicio",
    "end": "Fin",
    "page up": "RePág",
    "page down": "AvPág",
    "up": "↑",
    "down": "↓",
    "left": "←",
    "right": "→",
    "caps lock": "Bloq Mayús",
    "num lock": "Bloq Num",
    "scroll lock": "Bloq Despl",
    "print screen": "Impr Pant",
    "pause": "Pausa",
    "apps": "Menú",
    "comma": "Coma",
    "period": "Punto",
    "slash": "Barra",
    "semicolon": "Punto y coma",
    "apostrophe": "Comilla",
    "backslash": "Barra invertida",
    "grave": "Acento grave",
    "[": "[",
    "]": "]",
    "-": "Menos",
    "=": "Igual",
}


def normalize_hotkey(value: Any) -> str:
    """Deja el atajo en la forma canónica que entiende la librería `keyboard`."""
    if not isinstance(value, str):
        return ""
    parts = [" ".join(part.split()).lower() for part in value.split("+")]
    return "+".join(part for part in parts if part)


def _describe_hotkey_exception(exc: Exception) -> str:
    """Resume las excepciones (a veces anidadas) de `keyboard.parse_hotkey`."""
    pieces: list[str] = []
    pending: list[object] = list(exc.args) or [exc]
    while pending:
        item = pending.pop(0)
        if isinstance(item, BaseException):
            pending[0:0] = list(item.args) or [str(item)]
        elif isinstance(item, str):
            text = " ".join(item.split())
            if text:
                pieces.append(text)
    detail = pieces[0] if pieces else type(exc).__name__
    match = re.match(r"Key(?: name)? '(.+)' is not mapped to any known key\.?", detail)
    if match:
        return f"la tecla «{match.group(1)}» no existe"
    if "Can only normalize non-empty" in detail:
        return "sobra un «+» o falta una tecla"
    return detail.rstrip(".")


def hotkey_error(combo: str) -> str | None:
    """Devuelve un motivo si el atajo no es utilizable; None si es válido.

    Un atajo vacío es válido: significa "sin atajo global".
    """
    combo = normalize_hotkey(combo)
    if not combo:
        return None
    parts = combo.split("+")
    if parts[-1] in HOTKEY_MODIFIERS:
        return "falta la tecla final; no puede terminar en un modificador"
    if any(not part for part in parts):
        return "sobra un «+»"
    try:
        import keyboard

        parsed = keyboard.parse_hotkey(combo)
    except Exception as exc:
        return _describe_hotkey_exception(exc)
    if not parsed:
        return "combinación vacía"
    return None


def pretty_hotkey(combo: str) -> str:
    """Versión legible del atajo: «ctrl+shift+space» → «Ctrl + Shift + Espacio»."""
    combo = normalize_hotkey(combo)
    if not combo:
        return "Sin atajo"
    labels: list[str] = []
    for token in combo.split("+"):
        if token in HOTKEY_LABELS:
            labels.append(HOTKEY_LABELS[token])
        elif len(token) > 1 and token[0] == "f" and token[1:].isdigit():
            labels.append(token.upper())
        elif len(token) == 1:
            labels.append(token.upper())
        else:
            labels.append(token.capitalize())
    return " + ".join(labels)


# Teclas de Qt → nombres que entiende la librería `keyboard`.
_QT_KEY_NAMES: dict[int, str] = {
    int(Qt.Key.Key_Space): "space",
    int(Qt.Key.Key_Return): "enter",
    int(Qt.Key.Key_Enter): "enter",
    int(Qt.Key.Key_Tab): "tab",
    int(Qt.Key.Key_Backspace): "backspace",
    int(Qt.Key.Key_Insert): "insert",
    int(Qt.Key.Key_Delete): "delete",
    int(Qt.Key.Key_Home): "home",
    int(Qt.Key.Key_End): "end",
    int(Qt.Key.Key_PageUp): "page up",
    int(Qt.Key.Key_PageDown): "page down",
    int(Qt.Key.Key_Up): "up",
    int(Qt.Key.Key_Down): "down",
    int(Qt.Key.Key_Left): "left",
    int(Qt.Key.Key_Right): "right",
    int(Qt.Key.Key_Escape): "esc",
    int(Qt.Key.Key_CapsLock): "caps lock",
    int(Qt.Key.Key_NumLock): "num lock",
    int(Qt.Key.Key_ScrollLock): "scroll lock",
    int(Qt.Key.Key_Print): "print screen",
    int(Qt.Key.Key_Pause): "pause",
    int(Qt.Key.Key_Menu): "apps",
    int(Qt.Key.Key_Comma): "comma",
    int(Qt.Key.Key_Period): "period",
    int(Qt.Key.Key_Slash): "slash",
    int(Qt.Key.Key_Semicolon): "semicolon",
    int(Qt.Key.Key_Apostrophe): "apostrophe",
    int(Qt.Key.Key_Backslash): "backslash",
    int(Qt.Key.Key_QuoteLeft): "grave",
    int(Qt.Key.Key_BracketLeft): "[",
    int(Qt.Key.Key_BracketRight): "]",
    int(Qt.Key.Key_Minus): "-",
    int(Qt.Key.Key_Equal): "=",
    # Símbolos que llegan con Shift en muchas distribuciones: se guardan
    # como la tecla física + Shift (la librería `keyboard` usa nombres de EE. UU.).
    int(Qt.Key.Key_Exclam): "1",
    int(Qt.Key.Key_At): "2",
    int(Qt.Key.Key_NumberSign): "3",
    int(Qt.Key.Key_Dollar): "4",
    int(Qt.Key.Key_Percent): "5",
    int(Qt.Key.Key_AsciiCircum): "6",
    int(Qt.Key.Key_Ampersand): "7",
    int(Qt.Key.Key_Asterisk): "8",
    int(Qt.Key.Key_ParenLeft): "9",
    int(Qt.Key.Key_ParenRight): "0",
    int(Qt.Key.Key_Underscore): "-",
    int(Qt.Key.Key_Plus): "=",
    int(Qt.Key.Key_BraceLeft): "[",
    int(Qt.Key.Key_BraceRight): "]",
    int(Qt.Key.Key_Bar): "backslash",
    int(Qt.Key.Key_Colon): "semicolon",
    int(Qt.Key.Key_QuoteDbl): "apostrophe",
    int(Qt.Key.Key_Less): "comma",
    int(Qt.Key.Key_Greater): "period",
    int(Qt.Key.Key_Question): "slash",
    int(Qt.Key.Key_AsciiTilde): "grave",
}
_QT_F1 = 0x01000030


def qt_key_name(key: int) -> str | None:
    """Convierte una tecla de Qt en el nombre correspondiente de `keyboard`."""
    code = int(key)
    if code in _QT_KEY_NAMES:
        return _QT_KEY_NAMES[code]
    if 65 <= code <= 90:  # A-Z
        return chr(code).lower()
    if 48 <= code <= 57:  # 0-9
        return chr(code)
    if _QT_F1 <= code <= _QT_F1 + 23:  # F1-F24
        return f"f{code - _QT_F1 + 1}"
    return None


def _force_window_foreground(widget: QWidget) -> bool:
    """Trae al primer plano real (Windows) la ventana de `widget`.

    `raise_()` y `activateWindow()` solo cambian el foco interno de Qt: si
    otra aplicación (por ejemplo, un juego) tiene el primer plano de Windows,
    el diálogo se ve encima pero no recibe el teclado. Adjuntándose al hilo
    de la ventana en primer plano se puede activar de verdad.
    """
    try:
        widget.raise_()
        widget.activateWindow()
    except RuntimeError:
        return False
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetForegroundWindow.argtypes = []
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.BringWindowToTop.argtypes = [wintypes.HWND]
        user32.BringWindowToTop.restype = wintypes.BOOL
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.SetFocus.argtypes = [wintypes.HWND]
        user32.SetFocus.restype = wintypes.HWND
        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.IsWindow.restype = wintypes.BOOL
        user32.AttachThreadInput.argtypes = [
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.BOOL,
        ]
        user32.AttachThreadInput.restype = wintypes.BOOL
        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        kernel32.GetCurrentThreadId.argtypes = []
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD

        hwnd_value = int(widget.winId())
        hwnd = wintypes.HWND(hwnd_value)
        if not hwnd_value or not user32.IsWindow(hwnd):
            return False
        if user32.GetForegroundWindow() == hwnd_value:
            return True
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        if user32.GetForegroundWindow() == hwnd_value:
            return True

        foreground = user32.GetForegroundWindow()
        foreground_thread = (
            user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
        )
        current_thread = kernel32.GetCurrentThreadId()
        attached = False
        if foreground_thread and foreground_thread != current_thread:
            attached = bool(
                user32.AttachThreadInput(current_thread, foreground_thread, True)
            )
        try:
            user32.ShowWindow(hwnd, 5)  # SW_SHOW
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.SetFocus(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(current_thread, foreground_thread, False)
        return user32.GetForegroundWindow() == hwnd_value
    except Exception as exc:
        log(f"No se pudo activar la ventana en primer plano: {exc}")
        return False


def trim_history(history: list[dict[str, str]], max_turns: int) -> list[dict[str, str]]:
    """Deja como mucho `max_turns` intercambios y garantiza que empiece por el usuario."""
    if max_turns <= 0:
        return []
    trimmed = list(history)[-(2 * max_turns):]
    while trimmed and trimmed[0].get("role") != "user":
        trimmed.pop(0)
    return trimmed


# --------------------------------------------------------------------------- #
# Búsqueda web gratuita (ddgs / Tavily opcional) + Gemini, en un hilo aparte
# --------------------------------------------------------------------------- #

_SEARCH_MAX_RESULTS = 5
# ddgs consulta buscadores por scraping, y en la práctica muchos están
# caídos o bloqueados (DuckDuckGo responde con un desafío anti-bots, Startpage/
# Mojeek piden captcha, Wikipedia/Grokipedia casi nunca aciertan...). Yahoo es
# el que mejor responde (~1,5 s), pero devuelve "No results found" de forma
# intermitente, así que se piden dos resultados suyos a la vez junto a Brave
# (que falla al instante o acierta en <1 s). Si esa tanda rápida falla, se
# lanza otra al momento y, a la vez, el modo "auto" de ddgs como respaldo más
# lento. Gana la primera petición que devuelva resultados útiles; solo se
# espera al respaldo si las rondas rápidas fallan.
_SEARCH_FAST_BACKENDS = ("yahoo", "yahoo", "brave")
_SEARCH_FAST_ROUNDS = 3
_SEARCH_SLOW_BACKEND = "auto"
_SEARCH_HEDGE_DELAY = 2.2  # s máximo de espera por una tanda rápida colgada
_SEARCH_TOTAL_TIMEOUT = 9.0  # s de tope para toda la búsqueda
_SEARCH_REQUEST_TIMEOUT = 7
_TAVILY_URL = "https://api.tavily.com/search"
# Si la búsqueda web falla (red, límite de los buscadores...), se responde sin
# ella durante este tiempo antes de volver a intentarla.
_SEARCH_COOLDOWN_SECONDS = 120.0
_search_paused_until = 0.0


def _normalize_search_results(raw: object, max_results: int = _SEARCH_MAX_RESULTS) -> list[dict[str, str]]:
    """Unifica los resultados de las distintas fuentes de búsqueda."""
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        uri = str(item.get("href") or item.get("url") or "").strip()
        if not uri.startswith(("http://", "https://")) or uri in seen:
            continue
        seen.add(uri)
        title = " ".join(str(item.get("title") or "").split()) or uri
        snippet = " ".join(str(item.get("body") or item.get("content") or "").split())[:500]
        results.append({"title": title, "uri": uri, "snippet": snippet})
        if len(results) >= max_results:
            break
    return results


def web_search(query: str, max_results: int = _SEARCH_MAX_RESULTS) -> list[dict[str, str]]:
    """Busca en la web con ddgs (gratis y sin clave de API).

    Lanza tandas rápidas en paralelo (varias peticiones a Yahoo y Brave); si
    ninguna acierta, lanza otra tanda al momento y arranca en segundo plano el
    modo "auto" de ddgs como respaldo lento. Devuelve los resultados de la
    primera petición que responda con algo útil y lanza una excepción si no hay
    ninguno antes del tope de tiempo.
    """
    from ddgs import DDGS

    errors: list[str] = []
    pending: queue.Queue[tuple[str, str, list[dict[str, str]], str]] = queue.Queue()
    rounds_pending: dict[str, int] = {}

    def search_one(tag: str, backend: str) -> None:
        try:
            raw = DDGS(timeout=_SEARCH_REQUEST_TIMEOUT).text(
                query, max_results=max_results, backend=backend
            )
        except Exception as exc:
            pending.put((tag, backend, [], str(exc) or type(exc).__name__))
            return
        pending.put((tag, backend, _normalize_search_results(raw, max_results), ""))

    def launch(tag: str, backends: Iterable[str]) -> None:
        backends = list(backends)
        rounds_pending[tag] = len(backends)
        for index, backend in enumerate(backends):
            threading.Thread(
                target=search_one,
                args=(tag, backend),
                daemon=True,
                name=f"search-{tag}-{backend}-{index}",
            ).start()

    deadline = time.monotonic() + _SEARCH_TOTAL_TIMEOUT
    fast_rounds_left = _SEARCH_FAST_ROUNDS
    current_round = 1
    launch(f"r{current_round}", _SEARCH_FAST_BACKENDS)
    fast_rounds_left -= 1
    batch_started = time.monotonic()
    auto_started = False
    auto_done = False

    while True:
        current_tag = f"r{current_round}"
        batch_idle = rounds_pending.get(current_tag, 0) == 0
        hedge_due = time.monotonic() - batch_started >= _SEARCH_HEDGE_DELAY
        if fast_rounds_left > 0 and (batch_idle or hedge_due):
            current_round += 1
            launch(f"r{current_round}", _SEARCH_FAST_BACKENDS)
            fast_rounds_left -= 1
            batch_started = time.monotonic()
            if not auto_started:
                auto_started = True
                launch("auto", (_SEARCH_SLOW_BACKEND,))
            continue
        if not auto_started and fast_rounds_left == 0 and (batch_idle or hedge_due):
            auto_started = True
            launch("auto", (_SEARCH_SLOW_BACKEND,))
            continue
        if fast_rounds_left == 0 and batch_idle and (not auto_started or auto_done):
            break

        now = time.monotonic()
        if now >= deadline:
            errors.append("tiempo máximo de búsqueda agotado")
            break
        wait_until = deadline
        if fast_rounds_left > 0:
            wait_until = min(wait_until, batch_started + _SEARCH_HEDGE_DELAY)
        try:
            tag, backend, results, error = pending.get(
                timeout=max(0.0, wait_until - now)
            )
        except queue.Empty:
            continue
        rounds_pending[tag] = max(0, rounds_pending.get(tag, 0) - 1)
        if tag == "auto":
            auto_done = True
        if results:
            where = "respaldo" if tag == "auto" else f"ronda {tag[1:]}"
            log(
                f"Búsqueda web: {len(results)} resultados vía {backend} ({where})."
            )
            return results
        errors.append(f"{backend}: {error or 'sin resultados'}")

    detail = "; ".join(errors[-3:])
    raise RuntimeError(
        f"ningún buscador devolvió resultados ({detail})"
        if detail
        else "ningún buscador devolvió resultados"
    )


def tavily_search(
    query: str, api_key: str, max_results: int = _SEARCH_MAX_RESULTS
) -> list[dict[str, str]]:
    """Busca con la API de Tavily (plan gratuito: 1.000 créditos al mes).

    Es opcional: solo se usa si hay una clave en `tavily_api_key` o en la
    variable de entorno TAVILY_API_KEY. Lanza una excepción si la petición falla.
    """
    import urllib.error
    import urllib.request

    payload = json.dumps(
        {
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        _TAVILY_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")[:200]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {exc.code}: {body or exc.reason}") from exc
    return _normalize_search_results((data or {}).get("results"), max_results)


def search_web(query: str, tavily_key: str = "", max_results: int = _SEARCH_MAX_RESULTS) -> list[dict[str, str]]:
    """Busca primero en Tavily (si hay clave) y, si no, con ddgs (sin clave)."""
    if tavily_key:
        try:
            results = tavily_search(query, tavily_key, max_results)
            if results:
                log(f"Búsqueda web: {len(results)} resultados vía Tavily.")
                return results
            log("Tavily no devolvió resultados; pruebo con ddgs.")
        except Exception as exc:
            log(f"Tavily falló ({exc}); pruebo con ddgs.")
    return web_search(query, max_results)


def build_search_query(prompt: str, history: list[dict[str, str]]) -> str:
    """Convierte la pregunta en una consulta de búsqueda útil.

    Si la pregunta es corta o empieza con "¿Y…?" (repregunta), le añade la
    última pregunta del usuario para que la búsqueda tenga contexto.
    """
    previous = ""
    for turn in reversed(history):
        if turn.get("role") == "user" and turn.get("text"):
            previous = str(turn["text"]).strip()
            break
    low = prompt.lower().strip()
    words = prompt.split()
    follow_up = low.startswith(("¿y ", "y ", "¿y?", "y?")) or len(words) <= 2
    if previous and follow_up:
        return f"{previous} {prompt}"
    return prompt


def format_search_context(results: list[dict[str, str]]) -> str:
    """Texto que se pasa al modelo con los resultados de la búsqueda."""
    blocks = []
    for index, item in enumerate(results, 1):
        snippet = item.get("snippet") or "(sin extracto)"
        blocks.append(f"[{index}] {item['title']}\nURL: {item['uri']}\nExtracto: {snippet}")
    return "\n\n".join(blocks)


def cited_sources(text: str, results: list[dict[str, str]]) -> list[dict[str, str]]:
    """Resultados que la respuesta enlaza; si no enlaza ninguno, los consultados."""
    low = text.lower()
    cited = [item for item in results if item["uri"].lower() in low]
    return cited or results[:4]


def _exception_code(exc: Exception, detail: str) -> int | None:
    """Código HTTP (aprox.) de una excepción del SDK de Gemini."""
    for attr in ("code", "status_code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    match = re.search(r"\b(4\d\d|5\d\d)\b", detail)
    if match:
        return int(match.group(1))
    return None


KEY_CHECK_TIMEOUT_MS = 8000
KEY_CHECK_UI_TIMEOUT_MS = 9000
AI_STUDIO_URL = "https://aistudio.google.com/apikey"
INVALID_KEY_MESSAGE = (
    "Google rechazó esa clave. Comprueba que la copiaste entera o crea una nueva "
    "en Google AI Studio."
)
UNVERIFIED_KEY_MESSAGE = (
    "No pude comprobar la clave con Gemini (revisa tu conexión). "
    "Puedes guardarla igualmente."
)


def _open_external_url(url: str) -> bool:
    """Abre una URL en el navegador del sistema (sin lanzar excepciones)."""
    try:
        return bool(QDesktopServices.openUrl(QUrl(url)))
    except Exception:
        return False


def validate_gemini_key(api_key: str) -> tuple[str, str]:
    """Comprueba una clave de Gemini con una petición mínima (listar modelos).

    Devuelve `("ok", "")` si la clave es válida; `("invalid", mensaje)` si
    Google la rechaza por autenticación; y `("unverified", mensaje)` si no se
    pudo comprobar (sin conexión, timeout, error del servidor, etc.). Nunca
    incluye la clave en los mensajes ni en los registros.
    """
    api_key = (api_key or "").strip()
    if not api_key:
        return ("invalid", "Pega tu clave de API para continuar.")
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=KEY_CHECK_TIMEOUT_MS),
        )
        pager = client.models.list(config=types.ListModelsConfig(page_size=1))
        next(iter(pager), None)
    except Exception as exc:
        detail = " ".join(str(exc).split())
        low = detail.lower()
        code = _exception_code(exc, detail)
        invalid_markers = (
            "api_key_invalid",
            "api key not valid",
            "api key expired",
            "invalid api key",
            "api_key_service_blocked",
            "unauthenticated",
            "permission_denied",
        )
        if code in (401, 403) or any(marker in low for marker in invalid_markers):
            return ("invalid", INVALID_KEY_MESSAGE)
        if (
            code == 429
            or "resource_exhausted" in low
            or "quota" in low
            or "rate limit" in low
        ):
            # La clave es válida aunque ahora mismo no tenga cuota disponible.
            log("Comprobación de clave: Gemini respondió con límite de cuota; se acepta.")
            return ("ok", "")
        return ("unverified", UNVERIFIED_KEY_MESSAGE)
    return ("ok", "")


def describe_error(exc: Exception, model: str) -> str:
    """Convierte una excepción del SDK en un mensaje útil para la burbuja."""
    detail = " ".join(str(exc).split())
    if len(detail) > 400:
        detail = detail[:400] + "…"
    low = detail.lower()
    code = _exception_code(exc, detail)

    if code in (401, 403) or "api key" in low or "api_key" in low or "unauthenticated" in low:
        return (
            "Parece que la clave de API de Gemini no es válida o no tiene permisos. "
            "Revisa `api_key` en config.json o la variable de entorno `GEMINI_API_KEY`."
        )
    if code == 404 or "not_found" in low or "not found" in low:
        return (
            f"No encontré el modelo «{model}». Cambia la opción `model` en config.json "
            "por uno disponible en tu cuenta (por ejemplo `gemini-3.5-flash-lite` o el "
            "que veas en Google AI Studio)."
        )
    if code == 429 or "quota" in low or "rate limit" in low or "resource_exhausted" in low:
        return (
            "Gemini dice que se agotó la cuota o el límite de peticiones de tu cuenta. "
            "Espera un momento y vuelve a intentarlo, o revisa los límites de tu plan."
        )
    if any(
        token in low
        for token in (
            "getaddrinfo",
            "name or service not known",
            "connecterror",
            "connection",
            "timed out",
            "timeout",
            "network",
            "ssl",
            "proxy",
        )
    ):
        return (
            "No pude conectar con Gemini. Comprueba tu conexión a Internet e inténtalo "
            f"de nuevo. (Detalle: {detail})"
        )
    if code is not None and code >= 500:
        return (
            f"El servicio de Gemini devolvió un error interno ({code}). "
            "Prueba de nuevo en unos instantes."
        )
    if code == 400:
        return f"Gemini rechazó la petición como inválida. Detalle: {detail}"
    return f"Error al consultar a Gemini ({type(exc).__name__}): {detail}"


class EventBridge(QObject):
    """Puente entre hilos de trabajo (Gemini / atajo global) y el hilo de Qt."""

    event = Signal(int, str, object)  # (id de petición, tipo, datos)
    hotkey = Signal()


def _worker(
    bridge: EventBridge,
    req: int,
    api_key: str,
    model: str,
    system_instruction: str,
    history: list[dict[str, str]],
    prompt: str,
    max_turns: int,
    use_search: bool = True,
    tavily_key: str = "",
) -> None:
    """Busca en la web (gratis, sin clave) y responde con Gemini en streaming.

    Los resultados de la búsqueda se pasan al modelo como contexto para que
    responda apoyándose en ellos y cite las fuentes. Si la búsqueda falla (o
    está en pausa tras un fallo reciente), se responde sin ella y se avisa.
    """

    def emit(kind: str, payload: object) -> None:
        bridge.event.emit(req, kind, payload)

    global _search_paused_until

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        contents = [
            types.Content(role=turn["role"], parts=[types.Part.from_text(text=turn["text"])])
            for turn in history
        ]
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=prompt)]))

        parts: list[str] = []

        # 1) Búsqueda web gratuita con ddgs (sin clave de API).
        search_warning: str | None = None
        source_results: list[dict[str, str]] = []
        if use_search and time.monotonic() < _search_paused_until:
            search_warning = (
                "La búsqueda web no está disponible ahora mismo; esta respuesta "
                "sale del conocimiento del modelo, sin fuentes en directo."
            )
        elif use_search:
            emit("status", "Buscando en la web…")
            try:
                source_results = search_web(build_search_query(prompt, history), tavily_key)
            except Exception as exc:
                _search_paused_until = time.monotonic() + _SEARCH_COOLDOWN_SECONDS
                log(f"Búsqueda web no disponible ({type(exc).__name__}: {exc}); respondo sin ella.")
                search_warning = (
                    "No pude buscar en la web; esta respuesta sale del conocimiento "
                    "del modelo, sin fuentes en directo."
                )
            else:
                if not source_results:
                    search_warning = (
                        "No encontré resultados en la web para esta pregunta; esta respuesta "
                        "sale del conocimiento del modelo, sin fuentes en directo."
                    )

        # 2) Respuesta de Gemini, con los resultados como contexto si los hay.
        effective_instruction = system_instruction
        if source_results:
            effective_instruction = (
                f"{system_instruction}\n\n"
                "Resultados de búsqueda web obtenidos ahora mismo para la última "
                f"pregunta del usuario:\n\n{format_search_context(source_results)}\n\n"
                "Responde a la última pregunta apoyándote en estos resultados. Cuando uses un "
                "dato, cita la fuente con un enlace Markdown [título](URL) usando exactamente "
                "su URL. Si los resultados no bastan, dilo con claridad y no inventes fuentes."
            )

        config = types.GenerateContentConfig(
            system_instruction=effective_instruction,
            temperature=0.7,
        )
        # Si Gemini devuelve un error temporal (500/502/503/504) antes de emitir
        # texto, se reintenta hasta dos veces; si ya había empezado a responder o
        # el error es de otro tipo, se propaga tal cual.
        retry_delays = (0.4, 0.9)
        attempt = 0
        while True:
            try:
                for chunk in client.models.generate_content_stream(
                    model=model, contents=contents, config=config
                ):
                    try:
                        text = chunk.text or ""
                    except Exception:
                        text = ""
                    if text:
                        parts.append(text)
                        emit("chunk", text)
            except Exception as exc:
                detail = " ".join(str(exc).split()).lower()
                transient = _exception_code(exc, detail) in (500, 502, 503, 504)
                if parts or not transient or attempt >= len(retry_delays):
                    raise
                delay = retry_delays[attempt]
                attempt += 1
                log(
                    f"Gemini respondió con un error temporal ({exc}); "
                    f"reintento {attempt}/{len(retry_delays)} en {delay:g} s."
                )
                time.sleep(delay)
            else:
                break

        answer = "".join(parts)
        sources = cited_sources(answer, source_results) if source_results else []
        emit(
            "done",
            {
                "text": answer,
                "sources": sources,
                "history": history + [{"role": "user", "text": prompt}],
                "max_turns": max_turns,
                "search_warning": search_warning,
            },
        )
    except Exception as exc:  # cualquier fallo se muestra en la burbuja
        emit("error", describe_error(exc, model))


# --------------------------------------------------------------------------- #
# Icono de bandeja
# --------------------------------------------------------------------------- #


def make_icon() -> QIcon:
    # Personaje nuevo: primer cuadro de la hoja (ya recoloreado de azul).
    sheet_frame = load_character_sheet_frames((0,)).get(0)
    if sheet_frame is not None:
        icon_image = sheet_frame.copy(QRect(30, 18, 132, 174)).scaled(
            64,
            64,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        return QIcon(QPixmap.fromImage(icon_image))

    sprite = ASSETS_DIR / "cat.png"
    if sprite.exists():
        cat = QPixmap(str(sprite))
        if not cat.isNull():
            return QIcon(cat)

    # Respaldo vectorial (si falta el sprite)
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    gradient = QLinearGradient(8, 8, 56, 56)
    gradient.setColorAt(0.0, QColor("#a8ecff"))
    gradient.setColorAt(0.55, QColor("#77b6ff"))
    gradient.setColorAt(1.0, QColor("#8d7dff"))
    p.setBrush(gradient)
    p.setPen(QPen(QColor("#3a57c9"), 2))
    p.drawEllipse(QRectF(6, 6, 52, 52))

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1f2a48"))
    p.drawEllipse(QPointF(23, 30), 4.2, 4.8)
    p.drawEllipse(QPointF(41, 30), 4.2, 4.8)

    pen = QPen(QColor("#1f2a48"), 2.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    smile = QPainterPath()
    smile.moveTo(25, 40)
    smile.quadTo(32, 47, 39, 40)
    p.drawPath(smile)
    p.end()
    return QIcon(pm)


# --------------------------------------------------------------------------- #
# La mascota
# --------------------------------------------------------------------------- #


class PetWidget(QWidget):
    clicked = Signal()
    moved = Signal()
    drag_finished = Signal(QPoint)
    menu_requested = Signal(QPoint)

    # Tamaño del respaldo vectorial y margen (px nativos) reservado alrededor
    # del sprite para que quepan la estela y las chispas de la entrada.
    SIZE = 190
    BODY = QRectF(25, 34, 140, 136)
    SPRITE_MARGIN = 40
    # Margen alrededor del cuadro de la hoja (deja sitio al resplandor azul
    # y a la inclinación del ragdoll, que puede llegar al 200 %).
    SHEET_MARGIN = 48
    ANIM_INTERVAL_MS = 110

    # Línea de tiempo de la animación de entrada (segundos)
    ENTRANCE_CHARGE = 0.12
    ENTRANCE_LAND = 0.52
    ENTRANCE_TOTAL = 2.15

    def __init__(self, scale: int = 1) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("")

        self._state = "idle"
        self._tick = 0
        self._idle_tick = 0
        self._blinking = False
        self._press_global: QPoint | None = None
        self._press_local = QPointF(0.0, 0.0)
        self._win_origin = QPoint()
        self._dragging = False

        try:
            self._pet_scale = clamp_pet_scale(scale, default=1.0)
        except (TypeError, ValueError):
            self._pet_scale = 1.0
        self._ragdoll_strength = 1.0
        self._movie: QMovie | None = None
        self._pixmap: QPixmap | None = None
        self._sprites: list[QPixmap] = []
        self._sprite_units = 1.0
        self._sprite_size = (0, 0)
        self._sprite_origin = QPointF(0.0, 0.0)
        self._silhouette_region: QRegion | None = None
        self._entrance_playing = False
        self._entrance_start = 0.0
        self._entrance_particles: list[tuple] = []
        self._eye_gaze: tuple[int, int] = (0, 0)
        # Personaje nuevo (hoja de sprites): cuadros, resplandores y transición.
        self._sheet_frames: dict[int, QPixmap] = {}
        self._sheet_glows: dict[int, QPixmap] = {}
        self._sheet_eye_cache: dict[tuple[int, int, int], QPixmap] = {}
        self._sheet_body_pixmap: QPixmap | None = None
        self._sheet_legs_pixmap: QPixmap | None = None
        self._sheet_click_region: QRegion | None = None
        self._sheet_transition: str | None = None  # "in" (entra) u "out" (sale)
        self._sheet_transition_start = 0.0
        self._sheet_callbacks: list[Callable[[], None]] = []
        self._win_size = QSize(self.SIZE, self.SIZE)
        # Ragdoll al arrastrar: cuerpo y patitas con resortes independientes.
        self._drag_settling = False
        self._drag_settle_start = 0.0
        self._drag_grab = QPointF(SHEET_HIP_X, 80.0)
        self._drag_angle = 0.0
        self._drag_angle_vel = 0.0
        self._drag_leg = 0.0
        self._drag_leg_vel = 0.0
        self._drag_off = QPointF(0.0, 0.0)
        self._drag_off_vel = QPointF(0.0, 0.0)
        self._drag_vx = 0.0
        self._drag_vy = 0.0
        self._drag_last_time = 0.0
        self._drag_last_step = 0.0

        self._load_art()
        self.setFixedSize(self._win_size)

        self._entrance_timer = QTimer(self)
        self._entrance_timer.setInterval(16)
        self._entrance_timer.timeout.connect(self._on_entrance_tick)

        self._sheet_timer = QTimer(self)
        self._sheet_timer.setInterval(16)
        self._sheet_timer.timeout.connect(self._on_sheet_tick)

        self._drag_timer = QTimer(self)
        self._drag_timer.setInterval(RAGDOLL_INTERVAL_MS)
        self._drag_timer.timeout.connect(self._step_ragdoll)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(
            SHEET_ANIM_INTERVAL_MS if self._sheet_frames else self.ANIM_INTERVAL_MS
        )
        self._anim_timer.timeout.connect(self._on_anim_tick)
        if self._sprites or self._sheet_frames:
            self._anim_timer.start()

        self._blink_timer = QTimer(self)
        self._blink_timer.setSingleShot(True)
        self._blink_timer.timeout.connect(self._do_blink)
        self._blink_off = QTimer(self)
        self._blink_off.setSingleShot(True)
        self._blink_off.timeout.connect(self._end_blink)
        self._schedule_blink()

        # Los ojos del personaje de la hoja siguen al puntero.
        self._gaze_timer = QTimer(self)
        self._gaze_timer.setInterval(SHEET_EYE_POLL_MS)
        self._gaze_timer.timeout.connect(self._on_gaze_tick)

    # -- arte: personalizado, sprite integrado o respaldo vectorial ----------- #

    @property
    def _vector_mode(self) -> bool:
        return (
            self._movie is None
            and self._pixmap is None
            and not self._sprites
            and not self._sheet_frames
        )

    @property
    def sheet_mode(self) -> bool:
        """True si se está usando el personaje de la hoja de sprites."""
        return bool(self._sheet_frames)

    @property
    def pet_scale(self) -> float:
        return self._pet_scale

    @property
    def ragdoll_strength(self) -> float:
        return self._ragdoll_strength

    def set_ragdoll_strength(self, strength: Any) -> float:
        """Ajusta la fuerza del ragdoll (1.0 = normal, 2.0 = el doble)."""
        self._ragdoll_strength = clamp_ragdoll_strength(
            strength, default=self._ragdoll_strength
        )
        return self._ragdoll_strength

    def set_pet_scale(self, scale: Any) -> bool:
        """Cambia el tamaño en caliente (0,5×–1×) conservando el centro visible."""
        new_scale = clamp_pet_scale(scale, default=self._pet_scale)
        if new_scale == self._pet_scale:
            return False
        center = self.pos() + QPoint(self.width() // 2, self.height() // 2)
        if self._dragging or self._drag_settling:
            self._dragging = False
            self._cancel_ragdoll()
        self._pet_scale = new_scale
        # El arte propio (pet.gif / pet.png) no escala; la hoja y el gato
        # integrado sí se recargan al nuevo tamaño.
        if self._sheet_frames:
            self._apply_sheet_geometry()
        elif self._sprites:
            self._load_builtin_sprites()
        self.setFixedSize(self._win_size)
        target = QPoint(
            center.x() - self.width() // 2, center.y() - self.height() // 2
        )
        screen = QApplication.screenAt(center) or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            target.setX(
                max(avail.left(), min(target.x(), avail.right() - self.width() + 1))
            )
            target.setY(
                max(avail.top(), min(target.y(), avail.bottom() - self.height() + 1))
            )
        self.move(target)
        self._win_origin = self.pos()
        self.update()
        self.moved.emit()
        return True

    def _load_art(self) -> None:
        if self._load_custom_art():
            return
        if self._load_sheet_art():
            return
        if self._load_builtin_sprites():
            return
        self._apply_body_mask()

    def _load_sheet_art(self) -> bool:
        """Personaje principal: hoja rzqLOX.png (idle, ragdoll y desvanecerse)."""
        images = load_character_sheet_frames(SHEET_WANTED_FRAMES)
        if not images or not any(i in images for i in SHEET_IDLE_FRAMES):
            return False
        # Los ojos de los cuadros de reposo se borran (la cara es negra) y se
        # pintan aparte para poder moverlos tras el puntero sin dejar restos.
        for index, eye_top in SHEET_EYE_TOPS.items():
            image = images.get(index)
            if image is None:
                continue
            clean = image.copy()
            painter = QPainter(clean)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            for ex in (SHEET_EYE_LEFT_X, SHEET_EYE_RIGHT_X):
                painter.fillRect(
                    QRect(ex, eye_top, SHEET_EYE_WIDTH, SHEET_EYE_HEIGHT),
                    QColor(0, 0, 0, 255),
                )
            painter.end()
            images[index] = clean
        self._sheet_frames = {
            index: QPixmap.fromImage(image) for index, image in images.items()
        }
        self._sheet_glows = {
            index: QPixmap.fromImage(_make_sheet_glow(image))
            for index, image in images.items()
        }
        base = self._sheet_frames.get(SHEET_IDLE_FRAMES[0])
        if base is not None:
            split = SHEET_BODY_SPLIT_Y
            self._sheet_body_pixmap = base.copy(
                QRect(0, 0, SHEET_CELL, split + 1)
            )
            self._sheet_legs_pixmap = base.copy(
                QRect(0, split, SHEET_CELL, SHEET_CELL - split)
            )
        self._apply_sheet_geometry()
        return True

    def _apply_sheet_geometry(self) -> None:
        """Recalcula tamaño de ventana y máscaras de la hoja para la escala actual."""
        self._sprite_units = float(self._pet_scale)
        cell = SHEET_CELL
        self._sprite_size = (cell, cell)
        self._sprite_origin = QPointF(
            float(self.SHEET_MARGIN), float(self.SHEET_MARGIN)
        )
        self._win_size = QSize(
            max(1, int(round((cell + 2 * self.SHEET_MARGIN) * self._sprite_units))),
            max(1, int(round((cell + 2 * self.SHEET_MARGIN) * self._sprite_units))),
        )
        self._build_sheet_mask()
        click_region = self._build_sheet_click_region()
        if click_region is not None and not click_region.isEmpty():
            self._sheet_click_region = click_region
            self.setMask(click_region)
        elif self._silhouette_region is not None:
            self._sheet_click_region = self._silhouette_region
            self.setMask(self._silhouette_region)

    def _build_sheet_mask(self) -> None:
        """Silueta del personaje en reposo (para anclar la burbuja)."""
        w, h = self._sprite_size
        units = self._sprite_units
        canvas = QImage(
            int(round(w * units)),
            int(round(h * units)),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        for index in SHEET_IDLE_FRAMES:
            frame = self._sheet_frames.get(index)
            if frame is not None:
                painter.drawPixmap(QRect(0, 0, canvas.width(), canvas.height()), frame)
        painter.end()
        alpha_mask = canvas.createAlphaMask()
        region = QRegion(QBitmap.fromImage(alpha_mask))
        region = region.translated(
            int(round(self._sprite_origin.x() * units)),
            int(round(self._sprite_origin.y() * units)),
        )
        self._silhouette_region = region

    def _build_sheet_click_region(self) -> QRegion | None:
        """Región que recibe clics: personaje (con su levitación), decoración
        mágica del reposo, partículas del desvanecimiento y resplandor azul.
        El resto de la ventana sigue siendo transparente a los clics."""
        units = self._sprite_units
        pw, ph = self._sprite_size
        ox, oy = self._sprite_origin.x(), self._sprite_origin.y()
        pad = SHEET_GLOW_PAD
        idle_shift = int(math.ceil(IDLE_LEVITATE_LIFT + IDLE_LEVITATE_AMP))
        width = int(round((pw + 2 * self.SHEET_MARGIN) * units))
        height = int(round((ph + 2 * self.SHEET_MARGIN) * units))
        canvas = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.scale(units, units)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        for index in SHEET_WANTED_FRAMES:
            glow = self._sheet_glows.get(index)
            if glow is None:
                continue
            painter.setOpacity(0.9)
            shifts = (0, -idle_shift) if index in SHEET_IDLE_FRAMES else (0,)
            for shift in shifts:
                painter.drawPixmap(
                    QRectF(ox - pad, oy + shift - pad, glow.width(), glow.height()),
                    glow,
                    QRectF(0, 0, glow.width(), glow.height()),
                )
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.setOpacity(1.0)
        for index in SHEET_WANTED_FRAMES:
            frame = self._sheet_frames.get(index)
            if frame is None:
                continue
            shifts = (
                range(-idle_shift, 1)
                if index in SHEET_IDLE_FRAMES
                else (0,)
            )
            for shift in shifts:
                painter.drawPixmap(
                    QRectF(ox, oy + shift, pw, ph), frame, QRectF(0, 0, pw, ph)
                )
        # Los destellos de pensar/hablar y la capucha también deben caber en la
        # máscara, incluido su desplazamiento vertical durante la levitación.
        spark_points = list(SHEET_THINK_SPARKS) + list(SHEET_TALK_SPARKS)
        spark_points.append((*SHEET_HOOD_SPARK, "#ffffff"))
        painter.setOpacity(1.0)
        white = QColor(255, 255, 255, 255)
        for px, py, _color in spark_points:
            for shift in range(-idle_shift, 1):
                painter.fillRect(
                    QRectF(ox + px - 4, oy + py + shift - 4, 9, 9),
                    white,
                )
        # Decoración mágica del idle: suelo mágico, órbita, motas y destellos.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(white)
        cx = ox + IDLE_MAGIC_CENTER_X
        cy = oy + IDLE_MAGIC_GROUND_Y
        hrx = IDLE_MAGIC_HALO_RX + 2.0
        hry = IDLE_MAGIC_HALO_RY + 2.0
        painter.drawEllipse(QRectF(cx - hrx, cy - hry, hrx * 2.0, hry * 2.0))
        for k in range(32):
            angle = math.tau * k / 32.0
            px = ox + IDLE_ORBIT_CENTER_X + IDLE_ORBIT_RX * math.cos(angle)
            py = oy + IDLE_ORBIT_CENTER_Y + IDLE_ORBIT_RY * math.sin(angle)
            painter.fillRect(QRectF(px - 5.0, py - 5.0, 10.0, 10.0), white)
        for x0, y0, drift, rise, _period, phase, _color, _size, _front in IDLE_MOTES:
            for k in range(16):
                u = k / 16.0
                px = ox + x0 + drift * math.sin(u * math.tau + phase * math.tau)
                py = oy + y0 - rise * u
                painter.fillRect(QRectF(px - 4.0, py - 4.0, 8.0, 8.0), white)
        for x, y, _phase, _period, _color, _arm in IDLE_TWINKLES:
            painter.fillRect(QRectF(ox + x - 5.0, oy + y - 5.0, 10.0, 10.0), white)
        # Magia de "pensando": aura con ondas, anillo de runas, motas en espiral,
        # destello de idea y preguntas flotantes.
        tcx = ox + THINKING_AURA_CX
        tcy = oy + THINKING_AURA_CY
        trx = max(THINKING_AURA_RX, THINKING_RIPPLE_MAX_RX) + 2.0
        try_ = (
            max(THINKING_AURA_RY, THINKING_RIPPLE_MAX_RX * THINKING_RIPPLE_RATIO)
            + 2.0
        )
        painter.drawEllipse(QRectF(tcx - trx, tcy - try_, trx * 2.0, try_ * 2.0))
        for k in range(32):
            angle = math.tau * k / 32.0
            px, py = self._thinking_orbit_point(
                ox + THINKING_ORBIT_CX, oy + THINKING_ORBIT_CY, angle
            )
            painter.fillRect(QRectF(px - 5.0, py - 5.0, 10.0, 10.0), white)
        for mote in THINKING_SPIRAL_MOTES:
            for k in range(64):
                u = k / 64.0
                fade = math.sin(math.pi * u)
                angle = math.tau * (mote[1] * u + mote[0])
                radius = mote[2] * (0.35 + 0.65 * fade)
                px = ox + THINKING_SPIRAL_CX + radius * math.cos(angle)
                py = oy + mote[3] - mote[4] * u + 5.0 * math.sin(angle) * fade
                painter.fillRect(QRectF(px - 5.0, py - 5.0, 10.0, 10.0), white)
        painter.drawEllipse(
            QPointF(ox + THINKING_IDEA_X, oy + THINKING_IDEA_Y - 2.0), 16.0, 16.0
        )
        # Preguntas flotantes: incluyen su contorno, su deriva y el destello.
        painter.fillRect(QRectF(ox + 18.0, oy + 44.0, 19.0, 24.0), white)
        painter.fillRect(QRectF(ox + 148.0, oy + 88.0, 19.0, 24.0), white)
        # El personaje entero se balancea sobre su base durante "pensando", y sus
        # destellos (incluido el de la capucha) giran con él.
        frame0 = self._sheet_frames.get(SHEET_IDLE_FRAMES[0])
        if frame0 is not None:
            think_sparks = list(SHEET_THINK_SPARKS) + [
                (*SHEET_HOOD_SPARK, "#ffffff")
            ]
            steps = 16
            for k in range(steps):
                angle, drift_x, bob = self._thinking_motion(
                    THINKING_SWAY_PERIOD * k / steps
                )
                for shift in range(-idle_shift, 1):
                    painter.save()
                    painter.translate(
                        ox + THINKING_PIVOT_X + drift_x,
                        oy + THINKING_PIVOT_Y + shift + bob,
                    )
                    painter.rotate(angle)
                    painter.translate(
                        -(ox + THINKING_PIVOT_X), -(oy + THINKING_PIVOT_Y)
                    )
                    painter.drawPixmap(
                        QRectF(ox, oy, pw, ph), frame0, QRectF(0, 0, pw, ph)
                    )
                    for px, py, _color in think_sparks:
                        painter.fillRect(
                            QRectF(ox + px - 4.0, oy + py - 4.0, 9.0, 9.0),
                            white,
                        )
                    painter.restore()
        painter.end()
        try:
            import numpy as np
        except Exception:
            np = None
        if np is None:
            return QRegion(QBitmap.fromImage(canvas.createAlphaMask()))
        stride = canvas.bytesPerLine() // 4
        raw = np.frombuffer(canvas.constBits(), dtype=np.uint8)
        alpha = raw.reshape((height, stride, 4))[:, :width, 3]
        visible = alpha >= 8
        region = QRegion()
        for y in range(height):
            row = visible[y]
            if not row.any():
                continue
            padded = np.concatenate(([False], row, [False]))
            edges = np.diff(padded.astype(np.int8))
            starts = np.where(edges == 1)[0]
            ends = np.where(edges == -1)[0]
            for start, end in zip(starts, ends):
                region = region.united(
                    QRect(int(start), y, int(end - start), 1)
                )
        return region

    def _load_custom_art(self) -> bool:
        """Arte propio opcional: assets/pet.gif (animado) o assets/pet.png."""
        gif = ASSETS_DIR / "pet.gif"
        png = ASSETS_DIR / "pet.png"
        if gif.exists():
            movie = QMovie(str(gif))
            if movie.isValid():
                size = QImageReader(str(gif)).size()
                if size.isValid() and not size.isEmpty():
                    movie.setScaledSize(
                        size.scaled(
                            self.SIZE - 12, self.SIZE - 12, Qt.AspectRatioMode.KeepAspectRatio
                        )
                    )
                movie.frameChanged.connect(self.update)
                movie.start()
                self._movie = movie
                return True
        if png.exists():
            pixmap = QPixmap(str(png))
            if not pixmap.isNull():
                self._pixmap = pixmap.scaled(
                    self.SIZE - 12,
                    self.SIZE - 12,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                return True
        return False

    def _load_builtin_sprites(self) -> bool:
        """Carga assets/cat.png y, si existe, assets/cat_roar.png (boca abierta)."""
        frames: list[QPixmap] = []
        for name in ("cat.png", "cat_roar.png"):
            path = ASSETS_DIR / name
            if not path.exists():
                continue
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                continue
            if frames and pixmap.size() != frames[0].size():
                continue
            frames.append(pixmap)
        if not frames:
            return False

        self._sprites = frames
        self._sprite_units = float(self._pet_scale)
        w, h = frames[0].width(), frames[0].height()
        self._sprite_size = (w, h)
        self._sprite_origin = QPointF(float(self.SPRITE_MARGIN), float(self.SPRITE_MARGIN))
        self._win_size = QSize(
            max(1, int(round((w + 2 * self.SPRITE_MARGIN) * self._sprite_units))),
            max(1, int(round((h + 2 * self.SPRITE_MARGIN) * self._sprite_units))),
        )
        self._build_silhouette_mask()
        if self._silhouette_region is not None:
            self.setMask(self._silhouette_region)
        return True

    def _build_silhouette_mask(self) -> None:
        """Máscara de clics ajustada a los píxeles opacos de los sprites."""
        w, h = self._sprite_size
        units = self._sprite_units
        canvas = QImage(
            max(1, int(round(w * units))),
            max(1, int(round(h * units))),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        for frame in self._sprites:
            painter.drawPixmap(QRect(0, 0, canvas.width(), canvas.height()), frame)
        painter.end()
        alpha_mask = canvas.createAlphaMask()
        region = QRegion(QBitmap.fromImage(alpha_mask))
        region = region.translated(
            int(round(self._sprite_origin.x() * units)),
            int(round(self._sprite_origin.y() * units)),
        )
        self._silhouette_region = region

    def _apply_body_mask(self) -> None:
        """Solo el cuerpo (más un halo) recibe clics; el resto es transparente."""
        path = QPainterPath()
        path.addEllipse(self.BODY.adjusted(-8, -8, 8, 8))
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    # -- estado y animación --------------------------------------------------- #

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        if state == self._state:
            return
        self._state = state
        self._tick = 0
        if state == "idle" and not self._sprites and not self._sheet_frames:
            self._anim_timer.stop()
        else:
            self._anim_timer.start()
        self.update()

    def _on_anim_tick(self) -> None:
        self._tick += 1
        self._idle_tick += 1
        self.update()

    def _schedule_blink(self) -> None:
        self._blink_timer.start(random.randint(2600, 5600))

    def _do_blink(self) -> None:
        if not self._vector_mode:
            # Los sprites tienen su propia animación (respiración, brillos…).
            self._schedule_blink()
            return
        self._blinking = True
        self.update()
        self._blink_off.start(120)
        self._schedule_blink()

    def _end_blink(self) -> None:
        self._blinking = False
        self.update()

    def anchor_rect(self) -> QRect:
        """Rectángulo global de la parte visible (para colocar burbuja/cuadro)."""
        if (self._sprites or self._sheet_frames) and self._silhouette_region is not None:
            return self._silhouette_region.boundingRect().translated(self.pos())
        return self.frameGeometry()

    # -- animación de entrada ------------------------------------------------- #

    def play_entrance(self) -> None:
        """Entrada: con el personaje nuevo, el desvanecimiento reproducido al revés."""
        if self._sheet_frames:
            self._cancel_ragdoll()
            self._start_sheet_transition("in")
            return
        if not self._sprites:
            return
        self._entrance_playing = True
        self._entrance_start = time.monotonic()
        self._entrance_particles = self._make_entrance_particles()
        self.clearMask()  # la estela y las chispas pueden salirse de la silueta
        self._entrance_timer.start()
        self.update()

    def play_exit(self, on_done: Callable[[], None] | None = None) -> bool:
        """Salida: reproduce el desvanecimiento y oculta al personaje al terminar.

        Devuelve True si hay animación en curso (el ocultado se hace al final);
        False si se ocultó al instante porque no hay animación que reproducir.
        """
        if not self._sheet_frames:
            self.hide()
            if on_done is not None:
                on_done()
            return False
        if self._sheet_transition == "out":
            if on_done is not None:
                self._sheet_callbacks.append(on_done)
            return True
        if not self.isVisible():
            if on_done is not None:
                on_done()
            return False
        self._cancel_ragdoll()
        self._start_sheet_transition("out", on_done)
        return True

    def _start_sheet_transition(
        self, kind: str, on_done: Callable[[], None] | None = None
    ) -> None:
        self._sheet_transition = kind
        self._sheet_transition_start = time.monotonic()
        self._sheet_callbacks = [on_done] if on_done is not None else []
        self._sheet_timer.start()
        self.update()

    def _on_sheet_tick(self) -> None:
        if self._sheet_transition is None:
            self._sheet_timer.stop()
            return
        total = len(SHEET_DISSOLVE_FRAMES) * SHEET_DISSOLVE_FRAME_TIME
        if time.monotonic() - self._sheet_transition_start >= total:
            self._finish_sheet_transition()
        else:
            self.update()

    def _finish_sheet_transition(self) -> None:
        kind = self._sheet_transition
        callbacks, self._sheet_callbacks = self._sheet_callbacks, []
        self._sheet_transition = None
        self._sheet_timer.stop()
        if kind == "out":
            self.hide()
        self._tick = 0
        self.update()
        for callback in callbacks:
            try:
                callback()
            except Exception as exc:
                log(f"Error al terminar la animación del personaje: {exc}")

    def _sheet_sequence_frame(self) -> int | None:
        if self._sheet_transition == "in":
            frames = SHEET_APPEAR_FRAMES
        elif self._sheet_transition == "out":
            frames = SHEET_DISSOLVE_FRAMES
        else:
            return None
        elapsed = max(0.0, time.monotonic() - self._sheet_transition_start)
        position = min(len(frames) - 1, int(elapsed / SHEET_DISSOLVE_FRAME_TIME))
        return frames[position]

    def _on_entrance_tick(self) -> None:
        if not self._entrance_playing:
            self._entrance_timer.stop()
            return
        if time.monotonic() - self._entrance_start >= self.ENTRANCE_TOTAL:
            self._finish_entrance()
        else:
            self.update()

    def _finish_entrance(self) -> None:
        if not self._entrance_playing:
            return
        self._entrance_playing = False
        self._entrance_timer.stop()
        if self._silhouette_region is not None:
            self.setMask(self._silhouette_region)
        self.update()

    def _make_entrance_particles(self) -> list[tuple]:
        """Partículas del impacto (coordenadas nativas; sin azar global)."""
        rng = random.Random()
        pw, ph = self._sprite_size
        ox = self._sprite_origin.x()
        oy = self._sprite_origin.y()
        gx = ox + pw * 0.47
        gy = oy + ph - 4.0
        fire = ("#ffe27a", "#ffb43e", "#ff8028", "#e8432b", "#ff9f3a")
        cyan = ("#f2feff", "#b8f4ff", "#6fe0ff", "#3fa9ff")
        items: list[tuple] = []

        # Chispas de impacto: abanico hacia arriba con gravedad.
        for _ in range(48):
            angle = rng.uniform(math.pi * 1.02, math.pi * 1.98)
            speed = rng.uniform(55.0, 190.0)
            items.append(
                (
                    "ember",
                    gx + rng.uniform(-34.0, 34.0),
                    gy + rng.uniform(-8.0, 2.0),
                    math.cos(angle) * speed * 1.25,
                    math.sin(angle) * speed,
                    330.0,
                    rng.uniform(0.40, 1.05),
                    rng.uniform(0.0, 0.03),
                    rng.choice((2, 2, 3, 3, 4)),
                    rng.choice(fire if rng.random() < 0.76 else cyan),
                )
            )
        # Ascuas que flotan despacio después del golpe.
        for _ in range(18):
            items.append(
                (
                    "mote",
                    gx + rng.uniform(-62.0, 62.0),
                    gy - rng.uniform(0.0, 46.0),
                    rng.uniform(-16.0, 16.0),
                    rng.uniform(-42.0, -14.0),
                    -8.0,
                    rng.uniform(0.7, 1.35),
                    rng.uniform(0.02, 0.22),
                    rng.choice((2, 2, 3)),
                    rng.choice(fire + cyan[:1]),
                )
            )
        # Polvo del impacto: sale escorado y se frena.
        for _ in range(16):
            side = rng.choice((-1, 1))
            items.append(
                (
                    "dust",
                    gx + side * rng.uniform(6.0, 24.0),
                    gy - rng.uniform(0.0, 6.0),
                    side * rng.uniform(60.0, 150.0),
                    rng.uniform(-30.0, -4.0),
                    30.0,
                    rng.uniform(0.25, 0.5),
                    0.0,
                    rng.choice((2, 3, 4)),
                    rng.choice(("#ffd9a0", "#f6c78a", "#d8a37a")),
                )
            )
        return items

    def _entrance_offset(self, t: float) -> tuple[float, float, bool]:
        """Posición (dx, dy) del sprite y si ya es visible en el instante t."""
        pw, ph = self._sprite_size
        ox = self._sprite_origin.x()
        oy = self._sprite_origin.y()
        if t < self.ENTRANCE_CHARGE:
            return (0.0, 0.0, False)
        if t < self.ENTRANCE_LAND:
            u = (t - self.ENTRANCE_CHARGE) / (self.ENTRANCE_LAND - self.ENTRANCE_CHARGE)
            ease = u ** 1.8  # cae acelerando, como un meteoro
            dy = -(oy + ph + 8.0) * (1.0 - ease)
            dx = -30.0 * (1.0 - u) ** 2
            return (dx, dy, True)
        u = t - self.ENTRANCE_LAND
        dx = 0.0
        dy = 0.0
        # Dos saltitos tras aterrizar
        if u < 0.24:
            v = u / 0.24
            dy = -9.0 * 4.0 * v * (1.0 - v)
        elif u < 0.36:
            v = (u - 0.24) / 0.12
            dy = -3.2 * 4.0 * v * (1.0 - v)
        # Sacudida horizontal del golpe
        if u < 0.16:
            seq = (2.0, -2.0, 1.0, -1.0, 0.0)
            dx = seq[min(len(seq) - 1, int(u / 0.03))]
        return (dx, dy, True)

    @staticmethod
    def _hash01(a: int, b: int) -> float:
        """Ruido determinista 0..1 para que la estela no dependa del azar global."""
        n = (a * 374761393 + b * 668265263) & 0xFFFFFFFF
        n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
        n ^= n >> 16
        return (n & 0xFFFF) / 65535.0

    # -- pintura --------------------------------------------------------------- #

    def paintEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        if self._movie is not None:
            p = QPainter(self)
            frame = self._movie.currentPixmap()
            if not frame.isNull():
                p.drawPixmap(
                    (self.width() - frame.width()) // 2,
                    (self.height() - frame.height()) // 2,
                    frame,
                )
            p.end()
            return
        if self._pixmap is not None:
            p = QPainter(self)
            p.drawPixmap(
                (self.width() - self._pixmap.width()) // 2,
                (self.height() - self._pixmap.height()) // 2,
                self._pixmap,
            )
            p.end()
            return

        p = QPainter(self)
        if self._sheet_frames:
            # Pixel art nítido: sin suavizado y con píxeles enteros.
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.save()
            p.scale(self._sprite_units, self._sprite_units)
            self._paint_sheet(p)
            p.restore()
            p.end()
            return
        if self._sprites:
            # Pixel art nítido: sin suavizado y con píxeles enteros.
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.save()
            p.scale(self._sprite_units, self._sprite_units)
            if self._entrance_playing:
                self._paint_entrance(p)
            else:
                self._paint_sprite_state(p)
            p.restore()
            p.end()
            return
        self._paint_vector(p)
        p.end()

    # -- pintura: personaje de la hoja de sprites ------------------------------ #

    def _slow_tick(self) -> int:
        """Tick al ritmo antiguo (110 ms) aunque el reposo se pinte a 50 ms."""
        return (self._tick * SHEET_ANIM_INTERVAL_MS) // self.ANIM_INTERVAL_MS

    def _sheet_idle_frame(self) -> int:
        # Idle: primeros cuadros de la hoja; el 0 se mantiene y el 1 hace de
        # respiración lenta. El patrón está pensado para el tick de 50 ms.
        pattern = (0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0)
        return SHEET_IDLE_FRAMES[pattern[self._tick % len(pattern)]]

    def _idle_seconds(self) -> float:
        # Reloj propio del reposo: no se reinicia al pensar/hablar, así la
        # levitación no da saltos.
        return self._idle_tick * (SHEET_ANIM_INTERVAL_MS / 1000.0)

    def _thinking_seconds(self) -> float:
        # Reloj de la etapa "pensando": empieza en 0 al entrar en ese estado.
        return self._tick * (SHEET_ANIM_INTERVAL_MS / 1000.0)

    @staticmethod
    def _thinking_motion(t: float) -> tuple[float, float, float]:
        """Balanceo, deriva y flotación extra del personaje al pensar."""
        phase = math.tau * t / THINKING_SWAY_PERIOD
        angle = THINKING_SWAY_ANGLE * math.sin(phase)
        drift_x = THINKING_DRIFT_X * math.sin(phase)
        bob = -THINKING_BOB_AMP * (
            0.5 - 0.5 * math.cos(math.tau * t / THINKING_BOB_PERIOD)
        )
        return angle, drift_x, bob

    def _idle_hover_offset(self) -> float:
        """Desplazamiento vertical de la levitación (negativo = hacia arriba)."""
        t = self._idle_seconds()
        return -(
            IDLE_LEVITATE_LIFT
            + IDLE_LEVITATE_AMP * math.sin(math.tau * t / IDLE_LEVITATE_PERIOD)
        )

    def _paint_sheet(self, p: QPainter) -> None:
        ox = self._sprite_origin.x()
        oy = self._sprite_origin.y()
        pw, ph = self._sprite_size
        tick = self._tick
        transition_frame = self._sheet_sequence_frame()
        idle_mode = False
        t = self._idle_seconds()
        thinking = False
        think_t = 0.0
        if transition_frame is not None:
            frame_idx = transition_frame
            dy = 0.0
        elif self._dragging or self._drag_settling:
            # Muñeco ragdoll: cuelga del punto agarrado y las patitas oscilan.
            self._paint_sheet_ragdoll(p)
            return
        else:
            # Reposo (y sus variantes de pensar/hablar): levitación tranquila.
            idle_mode = True
            dy = self._idle_hover_offset()
            if self._state == "talking":
                frame_idx = SHEET_IDLE_FRAMES[(tick // 2) % len(SHEET_IDLE_FRAMES)]
            elif self._state == "thinking":
                # El cuadro 0 se anima entero con el balanceo de cavilación.
                frame_idx = SHEET_IDLE_FRAMES[0]
                thinking = True
                think_t = self._thinking_seconds()
            else:
                frame_idx = self._sheet_idle_frame()
        frame = self._sheet_frames.get(frame_idx)
        if frame is None:
            frame_idx = next(iter(self._sheet_frames))
            frame = self._sheet_frames[frame_idx]
        if idle_mode:
            self._paint_idle_magic_back(p, ox, oy, t)
        if thinking:
            self._paint_thinking_back(p, ox, oy, think_t)
        self._paint_sheet_glow(p, frame_idx, ox, oy + dy)
        if thinking:
            angle, drift_x, bob = self._thinking_motion(think_t)
            pivot_x = ox + THINKING_PIVOT_X
            pivot_y = oy + THINKING_PIVOT_Y + dy
            p.save()
            p.translate(pivot_x + drift_x, pivot_y + bob)
            p.rotate(angle)
            p.translate(-pivot_x, -pivot_y)
        p.drawPixmap(QRectF(ox, oy + dy, pw, ph), frame, QRectF(0, 0, pw, ph))
        if transition_frame is None:
            if idle_mode:
                eye_top = SHEET_EYE_TOPS.get(frame_idx, SHEET_EYE_TOP_Y)
                self._paint_sheet_eyes(p, ox, oy + dy, eye_top)
            self._paint_sheet_fx(p, ox, oy + dy, self._slow_tick())
        if thinking:
            p.restore()
        if transition_frame is None:
            if thinking:
                self._paint_thinking_front(p, ox, oy, think_t)
            if idle_mode:
                self._paint_idle_magic_front(p, ox, oy, t)

    def _paint_sheet_ragdoll(self, p: QPainter) -> None:
        """Dibuja el cuerpo y las patitas con la inclinación del ragdoll."""
        ox = self._sprite_origin.x()
        oy = self._sprite_origin.y()
        t = self._idle_seconds()
        # La decoración mágica sigue visible mientras se arrastra al personaje.
        self._paint_idle_magic_back(p, ox, oy, t)
        body = self._sheet_body_pixmap
        legs = self._sheet_legs_pixmap
        if body is None or legs is None:
            frame = self._sheet_frames.get(SHEET_IDLE_FRAMES[0])
            if frame is not None:
                p.drawPixmap(QRectF(ox, oy, SHEET_CELL, SHEET_CELL), frame)
                self._paint_sheet_eyes(p, ox, oy, SHEET_EYE_TOP_Y)
            self._paint_idle_magic_front(p, ox, oy, t)
            return
        grab_x = ox + self._drag_grab.x()
        grab_y = oy + self._drag_grab.y()
        offset = self._drag_off
        p.save()
        # El cuerpo entero gira alrededor del punto donde se agarró.
        p.translate(grab_x + offset.x(), grab_y + offset.y())
        p.rotate(self._drag_angle)
        p.translate(-grab_x, -grab_y)
        self._paint_sheet_glow(p, SHEET_IDLE_FRAMES[0], ox, oy)
        body_h = SHEET_BODY_SPLIT_Y + 1
        p.drawPixmap(
            QRectF(ox, oy, SHEET_CELL, body_h),
            body,
            QRectF(0, 0, SHEET_CELL, body_h),
        )
        self._paint_sheet_eyes(p, ox, oy, SHEET_EYE_TOP_Y)
        # Las patitas cuelgan de la cadera con su propio vaivén.
        hip_x = ox + SHEET_HIP_X
        hip_y = oy + SHEET_HIP_Y
        legs_h = SHEET_CELL - SHEET_BODY_SPLIT_Y
        p.translate(hip_x, hip_y)
        p.rotate(self._drag_leg)
        p.translate(-hip_x, -hip_y)
        p.drawPixmap(
            QRectF(ox, oy + SHEET_BODY_SPLIT_Y, SHEET_CELL, legs_h),
            legs,
            QRectF(0, 0, SHEET_CELL, legs_h),
        )
        p.restore()
        self._paint_idle_magic_front(p, ox, oy, t)

    def _sheet_eye_overlay(self, eye_top: int, dx: int, dy: int) -> QPixmap:
        """Pixmap transparente con los dos ojos blancos en su posición actual."""
        key = (eye_top, dx, dy)
        overlay = self._sheet_eye_cache.get(key)
        if overlay is not None:
            return overlay
        image = QImage(
            SHEET_EYE_REGION_W,
            SHEET_EYE_REGION_H,
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        white = QColor(255, 255, 255, 255)
        for ex in (SHEET_EYE_LEFT_X, SHEET_EYE_RIGHT_X):
            painter.fillRect(
                QRect(
                    ex + dx - SHEET_EYE_REGION_X,
                    eye_top + dy - SHEET_EYE_REGION_Y,
                    SHEET_EYE_WIDTH,
                    SHEET_EYE_HEIGHT,
                ),
                white,
            )
        painter.end()
        overlay = QPixmap.fromImage(image)
        self._sheet_eye_cache[key] = overlay
        return overlay

    def _paint_sheet_eyes(
        self, p: QPainter, ox: float, oy: float, eye_top: int
    ) -> None:
        """Pinta los ojos blancos dentro de la cara negra hacia el puntero."""
        dx, dy = self._eye_gaze
        overlay = self._sheet_eye_overlay(int(eye_top), dx, dy)
        p.drawPixmap(
            QRectF(
                ox + SHEET_EYE_REGION_X,
                oy + SHEET_EYE_REGION_Y,
                SHEET_EYE_REGION_W,
                SHEET_EYE_REGION_H,
            ),
            overlay,
            QRectF(0, 0, SHEET_EYE_REGION_W, SHEET_EYE_REGION_H),
        )

    # -- pintura: animación y magia de "pensando" ------------------------------ #

    @staticmethod
    def _thinking_orbit_point(
        cx: float, cy: float, angle: float
    ) -> tuple[float, float]:
        tilt = math.radians(THINKING_ORBIT_TILT_DEG)
        lx = THINKING_ORBIT_RX * math.cos(angle)
        ly = THINKING_ORBIT_RY * math.sin(angle)
        return (
            cx + lx * math.cos(tilt) - ly * math.sin(tilt),
            cy + lx * math.sin(tilt) + ly * math.cos(tilt),
        )

    @staticmethod
    def _thinking_spiral_point(
        ox: float, oy: float, t: float, mote: tuple
    ) -> tuple[float, float, float, float, float]:
        phase, turns, rx, start_y, rise, period, _color, _arm = mote
        u = (t / period + phase) % 1.0
        fade = math.sin(math.pi * u)
        angle = math.tau * (turns * u + phase)
        depth = math.sin(angle)
        radius = rx * (0.35 + 0.65 * fade)
        px = ox + THINKING_SPIRAL_CX + radius * math.cos(angle)
        py = oy + start_y - rise * u + 5.0 * depth * fade
        return u, fade, depth, px, py

    def _paint_thinking_back(
        self, p: QPainter, ox: float, oy: float, t: float
    ) -> None:
        """Aura, ondas y mitad trasera del anillo de runas al pensar."""
        self._paint_thinking_aura(p, ox, oy, t)
        self._paint_thinking_orbit(p, ox, oy, t, front=False)
        self._paint_thinking_spiral(p, ox, oy, t, front=False)

    def _paint_thinking_front(
        self, p: QPainter, ox: float, oy: float, t: float
    ) -> None:
        """Motas, runas, destello de idea y preguntas delante del personaje."""
        self._paint_thinking_spiral(p, ox, oy, t, front=True)
        self._paint_thinking_orbit(p, ox, oy, t, front=True)
        self._paint_thinking_idea(p, ox, oy, t)
        self._paint_thinking_glyphs(p, ox, oy, t)

    def _paint_thinking_aura(
        self, p: QPainter, ox: float, oy: float, t: float
    ) -> None:
        """Resplandor azulado que late y ondas que se expanden tras Chispa."""
        cx = ox + THINKING_AURA_CX
        cy = oy + THINKING_AURA_CY
        pulse = 0.5 + 0.5 * math.sin(
            math.tau * t / THINKING_SWAY_PERIOD - 0.6
        )
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.translate(cx, cy)
        p.scale(1.0, THINKING_AURA_RY / THINKING_AURA_RX)
        grad = QRadialGradient(0.0, 0.0, THINKING_AURA_RX)
        grad.setColorAt(0.0, QColor(130, 210, 255, int(64 + 30 * pulse)))
        grad.setColorAt(0.55, QColor(80, 145, 255, int(28 + 18 * pulse)))
        grad.setColorAt(1.0, QColor(60, 110, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawEllipse(
            QPointF(0.0, 0.0), THINKING_AURA_RX, THINKING_AURA_RX
        )
        p.restore()
        for k in range(THINKING_RIPPLE_COUNT):
            u = (
                t / THINKING_RIPPLE_PERIOD + k / THINKING_RIPPLE_COUNT
            ) % 1.0
            fade = (1.0 - u) ** 1.4 * min(1.0, u * 8.0)
            alpha = int(115 * fade)
            if alpha <= 3:
                continue
            rx = THINKING_RIPPLE_MIN_RX + (
                THINKING_RIPPLE_MAX_RX - THINKING_RIPPLE_MIN_RX
            ) * u
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(145, 218, 255, alpha), 1.6))
            p.drawEllipse(
                QPointF(cx, cy), rx, rx * THINKING_RIPPLE_RATIO
            )
            p.restore()

    def _paint_thinking_orbit(
        self, p: QPainter, ox: float, oy: float, t: float, front: bool
    ) -> None:
        """Anillo mágico alrededor de los hombros con runas en órbita."""
        cx = ox + THINKING_ORBIT_CX
        cy = oy + THINKING_ORBIT_CY
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        start = 0.0 if front else math.pi
        steps = 36
        for i in range(steps + 1):
            px, py = self._thinking_orbit_point(
                cx, cy, start + math.pi * i / steps
            )
            if i == 0:
                path.moveTo(px, py)
            else:
                path.lineTo(px, py)
        if front:
            pen = QPen(QColor(185, 233, 255, 150), 1.6)
        else:
            pen = QPen(QColor(120, 190, 255, 72), 1.2)
        p.setPen(pen)
        p.drawPath(path)
        p.restore()

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setPen(Qt.PenStyle.NoPen)
        rot = math.tau * t / THINKING_ORBIT_PERIOD
        for k in range(THINKING_RUNE_COUNT):
            angle = rot + math.tau * k / THINKING_RUNE_COUNT
            depth = math.sin(angle)
            if (depth >= 0.0) != front:
                continue
            px, py = self._thinking_orbit_point(cx, cy, angle)
            if front:
                alpha = int(155 + 95 * max(0.0, depth))
                arm = 2
            else:
                alpha = int(55 + 65 * (1.0 + depth))
                arm = 1
            color = QColor(
                THINKING_RUNE_COLORS[k % len(THINKING_RUNE_COLORS)]
            )
            color.setAlpha(alpha)
            p.setBrush(color)
            xi, yi = int(round(px)), int(round(py))
            if arm >= 2:
                p.drawRect(xi, yi - 2, 1, 5)
                p.drawRect(xi - 1, yi - 1, 3, 3)
                p.drawRect(xi - 2, yi, 5, 1)
            else:
                p.drawRect(xi, yi - 1, 1, 3)
                p.drawRect(xi - 1, yi, 3, 1)
            core = QColor(255, 255, 255, min(255, alpha + 30))
            p.setBrush(core)
            p.drawRect(xi, yi, 1, 1)
        p.restore()

    def _paint_thinking_spiral(
        self, p: QPainter, ox: float, oy: float, t: float, front: bool
    ) -> None:
        """Motas de luz que suben en espiral desde el suelo hasta la cabeza."""
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setPen(Qt.PenStyle.NoPen)
        for mote in THINKING_SPIRAL_MOTES:
            _u, fade, depth, px, py = self._thinking_spiral_point(
                ox, oy, t, mote
            )
            if fade <= 0.10:
                continue
            if (depth >= 0.0) != front:
                continue
            alpha = int(235 * min(1.0, fade * 1.35))
            if alpha <= 5:
                continue
            arm = mote[7]
            color = QColor(mote[6])
            color.setAlpha(alpha)
            p.setBrush(color)
            xi, yi = int(round(px)), int(round(py))
            if arm >= 1:
                p.drawRect(xi - arm, yi, arm * 2 + 1, 1)
                p.drawRect(xi, yi - arm, 1, arm * 2 + 1)
                if arm >= 2:
                    p.drawRect(xi - 1, yi - 1, 3, 3)
            else:
                p.drawRect(xi - 1, yi - 1, 2, 2)
            core = QColor(255, 255, 255, min(255, int(alpha * 1.05)))
            p.setBrush(core)
            p.drawRect(xi, yi, 1, 1)
        p.restore()

    def _paint_thinking_idea(
        self, p: QPainter, ox: float, oy: float, t: float
    ) -> None:
        """Destello dorado de idea que surge, crece y se apaga junto a la capucha."""
        u = (t / THINKING_IDEA_PERIOD) % 1.0
        if u >= THINKING_IDEA_VISIBLE:
            return
        v = u / THINKING_IDEA_VISIBLE
        env = math.sin(math.pi * v)
        if env <= 0.04:
            return
        cx = ox + THINKING_IDEA_X
        cy = oy + THINKING_IDEA_Y - 2.0 * v
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.translate(cx, cy)
        grad = QRadialGradient(0.0, 0.0, 13.0)
        grad.setColorAt(0.0, QColor(255, 236, 160, int(100 * env)))
        grad.setColorAt(0.5, QColor(255, 190, 80, int(42 * env)))
        grad.setColorAt(1.0, QColor(255, 170, 50, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawEllipse(QPointF(0.0, 0.0), 13.0, 13.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 224, 130, int(145 * env)), 1.3))
        rad = 4.0 + 10.0 * v
        p.drawEllipse(QPointF(0.0, 0.0), rad, rad)
        p.restore()
        arm = 1 + min(2, int(round(2.0 * env)))
        alpha = int(255 * min(1.0, env * 1.5))
        self._draw_spark(p, cx, cy, arm, "#ffd76a", "#fff7dc", alpha=alpha)

    @staticmethod
    def _draw_thinking_glyph(
        p: QPainter,
        x: float,
        y: float,
        pixel: int,
        color: str,
        alpha: int,
    ) -> None:
        """Pregunta pixelada con un contorno oscuro para que se lea siempre."""
        shadow = QColor(10, 22, 58, int(alpha * 0.5))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(shadow)
        for row, line in enumerate(THINKING_QUESTION_BITMAP):
            for col, cell in enumerate(line):
                if cell != "1":
                    continue
                p.drawRect(
                    int(x + col * pixel) - 1,
                    int(y + row * pixel) - 1,
                    pixel + 2,
                    pixel + 2,
                )
        glyph = QColor(color)
        glyph.setAlpha(alpha)
        p.setBrush(glyph)
        for row, line in enumerate(THINKING_QUESTION_BITMAP):
            for col, cell in enumerate(line):
                if cell != "1":
                    continue
                p.drawRect(
                    int(x + col * pixel),
                    int(y + row * pixel),
                    pixel,
                    pixel,
                )

    def _paint_thinking_glyphs(
        self, p: QPainter, ox: float, oy: float, t: float
    ) -> None:
        """Signos de interrogación que aparecen a los lados y se elevan."""
        span = 0.72
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setPen(Qt.PenStyle.NoPen)
        for x, y, phase, period, color, drift_x, drift_y in THINKING_GLYPHS:
            u = (t / period + phase) % 1.0
            if u >= span:
                continue
            v = u / span
            fade = math.sin(math.pi * v) ** 0.7
            alpha = int(235 * fade)
            if alpha <= 8:
                continue
            gx = ox + x + drift_x * v
            gy = oy + y + drift_y * v
            self._draw_thinking_glyph(p, gx, gy, 2, color, alpha)
            glint = math.sin(math.pi * min(1.0, v * 1.25)) ** 2
            if glint > 0.15:
                self._draw_spark(
                    p,
                    gx + 13.0,
                    gy - 1.0,
                    1,
                    color,
                    "#ffffff",
                    alpha=int(210 * glint),
                )
        p.restore()

    # -- mirada: los ojos siguen al puntero ----------------------------------- #

    def _eye_center_global(self) -> tuple[float, float]:
        """Centro de la cara (entre los ojos) en coordenadas globales."""
        units = float(self._sprite_units)
        ox = self._sprite_origin.x()
        oy = self._sprite_origin.y()
        px = ox + SHEET_EYE_CENTER_X
        py = oy + SHEET_EYE_CENTER_Y
        if self._dragging or self._drag_settling:
            gx = ox + self._drag_grab.x()
            gy = oy + self._drag_grab.y()
            dx = px - gx
            dy = py - gy
            angle = math.radians(self._drag_angle)
            ca, sa = math.cos(angle), math.sin(angle)
            px = gx + self._drag_off.x() + dx * ca - dy * sa
            py = gy + self._drag_off.y() + dx * sa + dy * ca
        else:
            hover = self._idle_hover_offset()
            py += hover
            if (
                self._state == "thinking"
                and self._sheet_transition is None
                and self._sheet_frames
            ):
                angle, drift_x, bob = self._thinking_motion(
                    self._thinking_seconds()
                )
                gx = ox + THINKING_PIVOT_X
                gy = oy + THINKING_PIVOT_Y + hover
                dx = px - gx
                dy = py - gy
                rad = math.radians(angle)
                ca, sa = math.cos(rad), math.sin(rad)
                px = gx + drift_x + dx * ca - dy * sa
                py = gy + bob + dx * sa + dy * ca
        pos = self.pos()
        return (pos.x() + px * units, pos.y() + py * units)

    def _compute_gaze_shift(self) -> tuple[int, int]:
        if not self._sheet_frames:
            return (0, 0)
        ex, ey = self._eye_center_global()
        cursor = QCursor.pos()
        units = max(0.01, float(self._sprite_units))
        span = max(1.0, SHEET_EYE_TRACK_RANGE * units)
        nx = max(-1.0, min(1.0, (cursor.x() - ex) / span))
        ny = max(-1.0, min(1.0, (cursor.y() - ey) / span))
        sx = int(round(nx * SHEET_EYE_MAX_DX))
        if ny >= 0.0:
            sy = int(round(ny * SHEET_EYE_MAX_DY))
        else:
            sy = int(round(ny * abs(SHEET_EYE_MIN_DY)))
        sy = max(SHEET_EYE_MIN_DY, min(SHEET_EYE_MAX_DY, sy))
        return (sx, sy)

    def _on_gaze_tick(self) -> None:
        if not self._sheet_frames or not self.isVisible():
            return
        shift = self._compute_gaze_shift()
        if shift != self._eye_gaze:
            self._eye_gaze = shift
            self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        super().showEvent(event)
        if self._sheet_frames:
            self._eye_gaze = self._compute_gaze_shift()
            self._gaze_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        self._gaze_timer.stop()
        super().hideEvent(event)

    def _paint_sheet_glow(
        self, p: QPainter, frame_idx: int, ox: float, oy: float
    ) -> None:
        """Resplandor azul tenue por detrás del personaje."""
        glow = self._sheet_glows.get(frame_idx)
        if glow is None:
            return
        pad = SHEET_GLOW_PAD
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setOpacity(0.9)
        p.drawPixmap(
            QRectF(ox - pad, oy - pad, glow.width(), glow.height()),
            glow,
            QRectF(0, 0, glow.width(), glow.height()),
        )
        p.restore()

    def _paint_sheet_fx(self, p: QPainter, ox: float, oy: float, tick: int) -> None:
        """Brillos azulados superpuestos al personaje (pensar / hablar)."""
        if self._state == "thinking":
            for k, (px, py, color) in enumerate(SHEET_THINK_SPARKS):
                phase = (tick + k * 2) % 10
                arm = (0, 1, 2, 2, 1, 0, 0, 0, 0, 0)[phase]
                if arm:
                    self._draw_spark(p, ox + px, oy + py, arm, color)
        elif self._state == "talking" and tick % 2 == 0:
            arm = (1, 2, 1, 0)[(tick // 2) % 4]
            if arm:
                for px, py, color in SHEET_TALK_SPARKS:
                    self._draw_spark(p, ox + px, oy + py, arm, color)
        # Destello ocasional en la capucha.
        phase = tick % 27
        if phase in (0, 1, 2):
            self._draw_spark(p, ox + SHEET_HOOD_SPARK[0], oy + SHEET_HOOD_SPARK[1], (1, 2, 1)[phase], "#cfe8ff")

    # -- pintura: magia de la levitación en reposo ----------------------------- #

    def _paint_idle_magic_back(
        self, p: QPainter, ox: float, oy: float, t: float
    ) -> None:
        """Suelo mágico, estrellas en órbita y motas que quedan tras el personaje."""
        self._paint_idle_ground(p, ox, oy, t)
        self._paint_idle_orbit(p, ox, oy, t, front=False)
        self._paint_idle_motes(p, ox, oy, t, front=False)

    def _paint_idle_magic_front(
        self, p: QPainter, ox: float, oy: float, t: float
    ) -> None:
        """Motas, estrellas en órbita y destellos delante del personaje."""
        self._paint_idle_motes(p, ox, oy, t, front=True)
        self._paint_idle_orbit(p, ox, oy, t, front=True)
        self._paint_idle_twinkles(p, ox, oy, t)

    def _paint_idle_ground(
        self, p: QPainter, ox: float, oy: float, t: float
    ) -> None:
        """Halo azulado y aro mágico con runas bajo los pies."""
        cx = ox + IDLE_MAGIC_CENTER_X
        cy = oy + IDLE_MAGIC_GROUND_Y
        pulse = 0.5 + 0.5 * math.sin(
            math.tau * t / IDLE_LEVITATE_PERIOD - 0.8
        )
        # Halo de luz suave (elipse con degradado radial).
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.translate(cx, cy)
        p.scale(1.0, IDLE_MAGIC_HALO_RY / IDLE_MAGIC_HALO_RX)
        grad = QRadialGradient(0.0, 0.0, IDLE_MAGIC_HALO_RX)
        grad.setColorAt(0.0, QColor(140, 195, 255, int(62 + 22 * pulse)))
        grad.setColorAt(0.55, QColor(95, 150, 255, int(30 + 14 * pulse)))
        grad.setColorAt(1.0, QColor(70, 120, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawEllipse(
            QPointF(0.0, 0.0), IDLE_MAGIC_HALO_RX, IDLE_MAGIC_HALO_RX
        )
        p.restore()
        # Aros mágicos.
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(155, 208, 255, int(96 + 50 * pulse)), 1.5))
        p.drawEllipse(
            QPointF(cx, cy), IDLE_MAGIC_RING_RX, IDLE_MAGIC_RING_RY
        )
        p.setPen(
            QPen(QColor(110, 165, 255, int(48 + 30 * (1.0 - pulse))), 1.0)
        )
        p.drawEllipse(
            QPointF(cx, cy),
            IDLE_MAGIC_RING_RX - 10.0,
            IDLE_MAGIC_RING_RY - 2.2,
        )
        # Runas: pequeños rombos que recorren el aro lentamente.
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setPen(Qt.PenStyle.NoPen)
        rot = math.tau * t / IDLE_MAGIC_RUNE_PERIOD
        for k in range(IDLE_MAGIC_RUNE_COUNT):
            ang = rot + math.tau * k / IDLE_MAGIC_RUNE_COUNT
            rx = cx + (IDLE_MAGIC_RING_RX + 1.5) * math.cos(ang)
            ry = cy + (IDLE_MAGIC_RING_RY + 0.5) * math.sin(ang)
            depth = 0.5 + 0.5 * math.sin(ang)
            col = QColor("#d7efff")
            col.setAlpha(int(85 + 140 * depth * (0.55 + 0.45 * pulse)))
            p.setBrush(col)
            xi, yi = int(round(rx)), int(round(ry))
            p.drawRect(xi - 1, yi, 3, 1)
            p.drawRect(xi, yi - 1, 1, 3)
            if k % 2 == 0:
                p.drawRect(xi - 2, yi, 5, 1)
                p.drawRect(xi, yi - 2, 1, 5)
        p.restore()

    def _paint_idle_orbit(
        self, p: QPainter, ox: float, oy: float, t: float, front: bool
    ) -> None:
        """Estrellas que giran despacio alrededor de la cintura."""
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for k, (phase, color) in enumerate(IDLE_ORBIT_STARS):
            ang = math.tau * (t / IDLE_ORBIT_PERIOD + phase)
            is_front = math.sin(ang) >= 0.0
            if is_front != front:
                continue
            px = ox + IDLE_ORBIT_CENTER_X + IDLE_ORBIT_RX * math.cos(ang)
            py = oy + IDLE_ORBIT_CENTER_Y + IDLE_ORBIT_RY * math.sin(ang)
            twinkle = 0.5 + 0.5 * math.sin(math.tau * (t / 1.9 + phase))
            bright = twinkle * (0.62 + 0.38 * math.sin(ang))
            if bright < 0.10:
                continue
            arm = 2 if (bright > 0.62 and k != 2) else 1
            col = QColor(color)
            col.setAlpha(int(130 + 115 * min(1.0, bright)))
            core = QColor("#ffffff")
            core.setAlpha(int(150 + 105 * min(1.0, bright)))
            self._draw_spark(p, px, py, arm, col, core)
        p.restore()

    def _paint_idle_motes(
        self, p: QPainter, ox: float, oy: float, t: float, front: bool
    ) -> None:
        """Polvo mágico que asciende lentamente alrededor del personaje."""
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setPen(Qt.PenStyle.NoPen)
        for (
            x0, y0, drift, rise, period, phase, color, size, is_front,
        ) in IDLE_MOTES:
            if bool(is_front) != front:
                continue
            u = (t / period + phase) % 1.0
            fade = math.sin(math.pi * u)
            if fade <= 0.10:
                continue
            px = ox + x0 + drift * math.sin(u * math.tau + phase * math.tau)
            py = oy + y0 - rise * u
            xi, yi = int(round(px)), int(round(py))
            alpha = int(210 * min(1.0, fade * 1.25))
            col = QColor(color)
            col.setAlpha(alpha)
            p.setBrush(col)
            if size >= 2:
                p.drawRect(xi - 1, yi, 3, 1)
                p.drawRect(xi, yi - 1, 1, 3)
            else:
                p.drawRect(xi, yi, 2, 2)
            if fade > 0.45:
                p.setBrush(
                    QColor(255, 255, 255, min(235, int(alpha * 1.05)))
                )
                p.drawRect(xi, yi, 1, 1)
        p.restore()

    def _paint_idle_twinkles(
        self, p: QPainter, ox: float, oy: float, t: float
    ) -> None:
        """Destellos de 4 puntas que aparecen y se apagan alrededor."""
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for x, y, phase, period, color, max_arm in IDLE_TWINKLES:
            u = (t / period + phase) % 1.0
            glow = math.sin(math.pi * u)
            if glow < 0.16:
                continue
            arm = max(1, int(round(max_arm * min(1.0, glow * 1.25))))
            col = QColor(color)
            col.setAlpha(int(110 + 130 * min(1.0, glow)))
            core = QColor("#ffffff")
            core.setAlpha(int(120 + 135 * min(1.0, glow)))
            self._draw_spark(p, ox + x, oy + y, arm, col, core)
        p.restore()

    # -- pintura: sprite pixel art --------------------------------------------- #

    def _paint_sprite_state(self, p: QPainter) -> None:
        ox = self._sprite_origin.x()
        oy = self._sprite_origin.y()
        pw, ph = self._sprite_size
        tick = self._tick
        dy = 0.0
        frame_idx = 0
        if self._state == "talking":
            # Alterna boca cerrada / boca abierta (rugido) dando saltitos.
            if tick % 2 == 0:
                frame_idx = 1 if len(self._sprites) > 1 else 0
                dy = -2.0
        elif self._state == "thinking":
            dy = -1.0 if tick % 2 == 0 else 0.0
        else:
            # Respiración sutil (1 px nativo)
            dy = (0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0.0)[tick % 8]
        frame = self._sprites[min(frame_idx, len(self._sprites) - 1)]
        p.drawPixmap(QRectF(ox, oy + dy, pw, ph), frame, QRectF(0, 0, pw, ph))
        self._paint_state_fx(p, ox, oy + dy, tick)

    @staticmethod
    def _draw_spark(
        p: QPainter,
        cx: float,
        cy: float,
        arm: int,
        color: str,
        core: str = "#ffffff",
        alpha: int | None = None,
    ) -> None:
        """Destello pixelado de 4 puntas (sin antialiasing)."""
        cx_i, cy_i = int(round(cx)), int(round(cy))
        outer = QColor(color)
        inner = QColor(core)
        if alpha is not None:
            outer.setAlpha(max(0, min(255, alpha)))
            inner.setAlpha(max(0, min(255, alpha)))
        p.setPen(Qt.PenStyle.NoPen)
        if arm > 0:
            p.setBrush(outer)
            p.drawRect(cx_i - arm, cy_i, arm * 2 + 1, 1)
            p.drawRect(cx_i, cy_i - arm, 1, arm * 2 + 1)
            if arm >= 2:
                p.drawRect(cx_i - 1, cy_i - 1, 3, 3)
        p.setBrush(inner)
        p.drawRect(cx_i, cy_i, 1, 1)
        if arm >= 3:
            p.drawRect(cx_i - 1, cy_i, 3, 1)
            p.drawRect(cx_i, cy_i - 1, 1, 3)

    def _paint_state_fx(self, p: QPainter, ox: float, oy: float, tick: int) -> None:
        """Brillos y chispas superpuestos al sprite (coordenadas del sprite)."""
        if self._state == "thinking":
            points = (
                (90, 18, "#9be9ff"),
                (62, 61, "#ffe27a"),
                (30, 52, "#b8f4ff"),
                (74, 80, "#ffb43e"),
                (11, 92, "#9be9ff"),
                (52, 96, "#b8f4ff"),
            )
            for k, (px, py, color) in enumerate(points):
                phase = (tick + k * 2) % 9
                arm = (0, 1, 2, 2, 1, 0, 0, 0, 0)[phase]
                if arm:
                    self._draw_spark(p, ox + px, oy + py, arm, color)
        elif self._state == "talking" and tick % 2 == 0:
            # Chispas de la melena cuando ruge (boca abierta)
            arm = (1, 2, 1, 0)[(tick // 2) % 4]
            if arm:
                for px, py, color in (
                    (46, 68, "#ffe27a"),
                    (84, 62, "#ff9f3a"),
                    (66, 92, "#ffb43e"),
                ):
                    self._draw_spark(p, ox + px, oy + py, arm, color)
        # Destellos ocasionales en la espada y los cristales
        phase = tick % 24
        if phase in (0, 1, 2, 3):
            self._draw_spark(p, ox + 92, oy + 19, (2, 3, 2, 1)[phase], "#9be9ff")
        phase = (tick + 11) % 31
        if phase in (0, 1, 2):
            self._draw_spark(p, ox + 11, oy + 92, (1, 2, 1)[phase], "#eaffff")
        phase = (tick + 5) % 37
        if phase in (0, 1, 2):
            self._draw_spark(p, ox + 111, oy + 34, (1, 2, 1)[phase], "#b8f4ff")

    def _paint_entrance(self, p: QPainter) -> None:
        elapsed = max(0.0, time.monotonic() - self._entrance_start)
        t = min(elapsed, self.ENTRANCE_TOTAL)
        ox = self._sprite_origin.x()
        oy = self._sprite_origin.y()
        pw, ph = self._sprite_size
        frame = self._sprites[0]
        center = (ox + pw * 0.50, oy + ph * 0.50)
        ground = (ox + pw * 0.47, oy + ph - 4.0)
        tick = int(t * 30.0)
        dx, dy, visible = self._entrance_offset(t)

        if t >= self.ENTRANCE_LAND:
            self._paint_impact(p, t - self.ENTRANCE_LAND, center, ground)
        else:
            # El círculo de invocación sigue activo mientras Chispa cae.
            self._paint_charge(p, t / max(0.01, self.ENTRANCE_LAND - 0.04), center)

        if t < self.ENTRANCE_CHARGE:
            return

        if t < self.ENTRANCE_LAND:
            self._paint_trail(p, t, dx, dy, tick, glow=False)
            if visible:
                p.drawPixmap(QRectF(ox + dx, oy + dy, pw, ph), frame, QRectF(0, 0, pw, ph))
            self._paint_trail(p, t, dx, dy, tick, glow=True)
            return

        u = t - self.ENTRANCE_LAND
        if visible:
            p.drawPixmap(QRectF(ox + dx, oy + dy, pw, ph), frame, QRectF(0, 0, pw, ph))
        self._paint_particles(p, u)

        # Destellos de la espada y los cristales al aterrizar
        for delay, sx, sy, color in (
            (0.05, 90.0, 20.0, "#9be9ff"),
            (0.16, 11.0, 92.0, "#eaffff"),
            (0.28, 111.0, 33.0, "#b8f4ff"),
        ):
            age = u - delay
            if 0.0 <= age <= 0.24:
                arm = int(round(1.0 + 3.0 * math.sin(math.pi * age / 0.24)))
                self._draw_spark(p, ox + sx + dx, oy + sy + dy, arm, color)

    def _paint_charge(self, p: QPainter, v: float, center: tuple[float, float]) -> None:
        """Chispas y anillos que convergen justo antes de que aparezca Chispa."""
        v = max(0.0, min(1.0, v))
        cx, cy = center[0], center[1] + 14.0
        p.setBrush(Qt.BrushStyle.NoBrush)

        color = QColor("#ffb43e")
        color.setAlpha(int(150 + 90 * v))
        p.setPen(QPen(color, 3))
        rx = 44.0 - 32.0 * v
        p.drawEllipse(QPointF(round(cx), round(cy)), round(rx), round(rx * 0.62))

        color = QColor("#6fe0ff")
        color.setAlpha(int(110 + 100 * v))
        p.setPen(QPen(color, 2))
        rx = max(4.0, 22.0 - 16.0 * v)
        p.drawEllipse(QPointF(round(cx), round(cy)), round(rx), round(rx * 0.62))

        p.setPen(Qt.PenStyle.NoPen)
        for j in range(12):
            angle = j * (2.0 * math.pi / 12.0) + 0.4
            dist = (58.0 - 46.0 * v) * (0.85 + 0.3 * self._hash01(j, 11))
            px = cx + math.cos(angle) * dist * 1.15
            py = cy + math.sin(angle) * dist * 0.66
            if j % 3 == 0:
                colr = "#9be9ff"
            elif j % 2 == 0:
                colr = "#ffe27a"
            else:
                colr = "#ff9f3a"
            tint = QColor(colr)
            tint.setAlpha(int(130 + 120 * v))
            p.setBrush(tint)
            size = 3 if j % 2 else 2
            p.drawRect(int(round(px)), int(round(py)), size, size)

        core = 2 + int(8 * v)
        glow = QColor(255, 240, 200, int(130 + 90 * v))
        p.setBrush(glow)
        p.drawRect(
            int(round(cx - core)),
            int(round(cy - core * 0.62)),
            core * 2,
            max(2, int(round(core * 1.24))),
        )
        p.setBrush(QColor("#ffffff"))
        p.drawRect(
            int(round(cx - core / 2)),
            int(round(cy - core * 0.31)),
            core,
            max(2, int(round(core * 0.62))),
        )

    def _paint_trail(
        self, p: QPainter, t: float, dx: float, dy: float, tick: int, glow: bool
    ) -> None:
        """Llamas y chispas que envuelven a Chispa mientras cae del cielo."""
        ox = self._sprite_origin.x() + dx
        oy = self._sprite_origin.y() + dy
        pw, ph = self._sprite_size
        fire = ("#ffe27a", "#ffb43e", "#ff8028", "#e8432b")
        p.setPen(Qt.PenStyle.NoPen)

        if not glow:
            # 1) Aura de fuego alrededor de los costados del sprite
            for j in range(26):
                h1 = self._hash01(j, 31)
                h2 = self._hash01(j, 37)
                h3 = self._hash01(j, 41)
                side = -1.0 if j % 2 == 0 else 1.0
                fx = ox + pw * 0.5 + side * (pw * 0.5 + 2.0 + 10.0 * h1)
                fy = oy + ph * (0.18 + 0.85 * h2) - ((t * 70.0 * (0.5 + h3)) % 26.0)
                size = 3 + int(h3 * 5)
                color = fire[(j + tick // 2) % len(fire)] if j % 5 else "#7fe3ff"
                p.setOpacity(0.30 + 0.45 * h2)
                p.fillRect(int(round(fx)), int(round(fy)), size, size, QColor(color))
            p.setOpacity(1.0)

            # 2) Columna de fuego por encima del sprite (cuando ya entra en la ventana)
            span = oy + 18.0
            if span > 8.0:
                fall = max(0.0, t - self.ENTRANCE_CHARGE)
                for j in range(30):
                    h1 = self._hash01(j, 3)
                    h2 = self._hash01(j, 5)
                    h3 = self._hash01(j, 9)
                    fy = -10.0 + ((h1 * span + fall * (90.0 + 70.0 * h2)) % span)
                    wobble = math.sin(t * 24.0 + j * 1.9) * 2.4
                    fx = ox + 8.0 + h3 * (pw - 16.0) + wobble
                    depth = 1.0 - fy / max(1.0, span)  # 0 arriba del todo, 1 junto al sprite
                    color = fire[(j + tick // 2) % len(fire)] if j % 5 else "#7fe3ff"
                    size = 3 + int(round(2.5 * h2 + depth * 2.0))
                    p.setOpacity(0.22 + 0.75 * depth)
                    p.fillRect(int(round(fx)), int(round(fy)), size, size, QColor(color))
                p.setOpacity(1.0)
            return

        # Primer plano: ascuas brillantes pegadas al borde del sprite
        for j in range(18):
            h1 = self._hash01(j, 21)
            h2 = self._hash01(j, 27)
            if j < 12:
                side = -1.0 if j % 2 == 0 else 1.0
                fx = ox + pw * 0.5 + side * (pw * 0.5 + 1.0 + 5.0 * h1)
                fy = oy + 10.0 + (ph - 16.0) * h2 + math.sin(t * 26.0 + j * 1.3) * 2.0
            else:
                fx = ox + 14.0 + h2 * (pw - 28.0) + math.sin(t * 30.0 + j) * 1.6
                fy = oy - 4.0 - h1 * 20.0
            if j % 2 == 0 and j % 3 == 0:
                color = "#7fe3ff"
            elif j % 2 == 0:
                color = "#ffe27a"
            else:
                color = "#ff8028"
            size = 2 + (j % 3)
            p.setOpacity(0.94)
            p.fillRect(int(round(fx)), int(round(fy)), size, size, QColor(color))
        p.setOpacity(1.0)

    def _paint_impact(
        self,
        p: QPainter,
        u: float,
        center: tuple[float, float],
        ground: tuple[float, float],
    ) -> None:
        """Resplandor, rayos y ondas expansivas del aterrizaje (detrás del sprite)."""
        p.setPen(Qt.PenStyle.NoPen)
        if u < 0.14:
            a = u / 0.14
            for frac, colr, base_a in (
                (1.0, "#fff3c4", 70),
                (0.62, "#ffd36b", 120),
                (0.34, "#ffffff", 220),
            ):
                size = int(round(88.0 * frac * (0.6 + 0.4 * a)))
                color = QColor(colr)
                color.setAlpha(int(base_a * (1.0 - a)))
                p.setBrush(color)
                p.drawRect(
                    int(round(center[0] - size / 2.0)),
                    int(round(center[1] - size / 2.0)),
                    size,
                    size,
                )

        if u < 0.40:
            a = u / 0.40
            ease = 1.0 - (1.0 - a) ** 2
            inner = 28.0 + 56.0 * ease
            length = 28.0 * (1.0 - a) + 4.0
            alpha = int(245 * (1.0 - a) ** 1.2)
            for k in range(16):
                angle = k * (2.0 * math.pi / 16.0) + 0.2
                if k % 4 == 1:
                    colr = "#7fe3ff"
                elif k % 2 == 0:
                    colr = "#ffe27a"
                else:
                    colr = "#ff9f3a"
                color = QColor(colr)
                color.setAlpha(alpha)
                p.setBrush(color)
                d = 0.0
                while d <= length:
                    bx = center[0] + math.cos(angle) * (inner + d)
                    by = center[1] + math.sin(angle) * (inner + d) * 0.82
                    w = 4 if d < length * 0.45 else 3
                    p.drawRect(int(round(bx - w / 2.0)), int(round(by - w / 2.0)), w, w)
                    d += 4.0

        p.setBrush(Qt.BrushStyle.NoBrush)
        for delay, reach, colr in ((0.0, 82.0, "#ffb43e"), (0.06, 62.0, "#7fe3ff")):
            age = u - delay
            if age < 0.0 or age > 0.52:
                continue
            v = age / 0.52
            ease = 1.0 - (1.0 - v) ** 2
            rx = 16.0 + reach * ease
            ry = rx * 0.36
            color = QColor(colr)
            color.setAlpha(int(240 * (1.0 - v) ** 1.3))
            p.setPen(QPen(color, max(2.0, 4.0 * (1.0 - v) + 1.0)))
            p.drawEllipse(QPointF(round(ground[0]), round(ground[1])), round(rx), round(ry))

    def _paint_particles(self, p: QPainter, age_total: float) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        for kind, x0, y0, vx, vy, gravity, life, delay, size, color in self._entrance_particles:
            age = age_total - delay
            if age <= 0.0 or age >= life:
                continue
            if kind == "dust":
                k = 4.5
                f = (1.0 - math.exp(-k * age)) / k
                x = x0 + vx * f
                y = y0 + vy * f + 0.5 * gravity * age * age
            else:
                x = x0 + vx * age
                y = y0 + vy * age + 0.5 * gravity * age * age
            frac = age / life
            alpha = 0.96 if frac < 0.55 else 0.96 * (1.0 - (frac - 0.55) / 0.45)
            block = size if frac < 0.72 else max(1, size - 1)
            p.setOpacity(max(0.0, min(1.0, alpha)))
            p.fillRect(int(round(x)), int(round(y)), int(block), int(block), QColor(color))
        p.setOpacity(1.0)

    # -- pintura: respaldo vectorial ------------------------------------------- #

    def _paint_vector(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # sombra
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 55))
        p.drawEllipse(QRectF(64, 160, 62, 13))

        bounce = -2.2 if (self._state == "talking" and self._tick % 2 == 0) else 0.0
        p.save()
        p.translate(0, bounce)

        body = self.BODY
        gradient = QLinearGradient(
            body.left() + 12, body.top(), body.right() - 12, body.bottom()
        )
        gradient.setColorAt(0.0, QColor("#a8ecff"))
        gradient.setColorAt(0.55, QColor("#77b6ff"))
        gradient.setColorAt(1.0, QColor("#8d7dff"))
        p.setBrush(gradient)
        p.setPen(QPen(QColor("#3a57c9"), 2.5))
        p.drawEllipse(body)

        # brillo
        p.save()
        p.translate(72, 56)
        p.rotate(-22)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 70))
        p.drawEllipse(QRectF(-23, -8, 46, 16))
        p.restore()

        # mejillas
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 125, 170, 95))
        p.drawEllipse(QRectF(41, 109, 22, 12))
        p.drawEllipse(QRectF(127, 109, 22, 12))

        ink = QColor("#1f2a48")
        if self._blinking:
            pen = QPen(ink, 3.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for cx in (73, 117):
                eyelid = QPainterPath()
                eyelid.moveTo(cx - 14, 94)
                eyelid.quadTo(cx, 104, cx + 14, 94)
                p.drawPath(eyelid)
        else:
            look_x, look_y = 0.0, 0.6
            if self._state == "thinking":
                look_x, look_y = 3.6, -3.4
            elif self._state == "talking":
                look_y = 1.4
            for cx, cy in ((73, 93), (117, 93)):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#fbfdff"))
                p.drawEllipse(QPointF(cx, cy), 14.2, 14.2)
                p.setBrush(ink)
                p.drawEllipse(QPointF(cx + look_x, cy + look_y), 6.0, 6.4)
                p.setBrush(QColor(255, 255, 255, 235))
                p.drawEllipse(QPointF(cx + look_x - 2.2, cy + look_y - 2.5), 2.1, 2.1)

        # boca
        if self._state == "talking":
            heights = (4.0, 12.0, 7.0, 11.0)
            mouth_h = heights[self._tick % len(heights)]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#2a2144"))
            p.drawEllipse(QRectF(95 - 7.5, 120, 15, mouth_h))
        elif self._state == "thinking":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#2a2144"))
            p.drawEllipse(QPointF(95, 124), 4.2, 4.8)
        else:
            pen = QPen(QColor("#243259"), 3.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            smile = QPainterPath()
            smile.moveTo(85, 120)
            smile.quadTo(95, 131, 105, 120)
            p.drawPath(smile)

        p.restore()

    # -- ratón: arrastrar (ragdoll), clic, menú contextual -------------------- #

    def _set_dragging_animation(self, active: bool) -> None:
        """Activa o desactiva el ragdoll al empezar/terminar de arrastrar."""
        if not self._sheet_frames:
            return
        if active:
            self._begin_ragdoll(self._press_local)
        else:
            if self._drag_timer.isActive():
                # Al soltar, el muñeco se balancea hasta quedarse quieto.
                self._drag_settling = True
                self._drag_settle_start = time.monotonic()
                self._drag_vx = 0.0
                self._drag_vy = 0.0
            else:
                self._cancel_ragdoll()
        self.update()

    def _begin_ragdoll(self, local: QPointF) -> None:
        ox = self._sprite_origin.x()
        oy = self._sprite_origin.y()
        units = max(1.0, float(self._sprite_units))
        gx = local.x() / units - ox
        gy = local.y() / units - oy
        # El punto de agarre es el sitio donde se pulsó (dentro del personaje).
        gx = max(46.0, min(134.0, gx))
        gy = max(28.0, min(188.0, gy))
        self._drag_grab = QPointF(gx, gy)
        self._drag_angle = 0.0
        self._drag_angle_vel = 0.0
        self._drag_leg = 0.0
        self._drag_leg_vel = 0.0
        self._drag_off = QPointF(0.0, 0.0)
        self._drag_off_vel = QPointF(0.0, 0.0)
        self._drag_vx = 0.0
        self._drag_vy = 0.0
        self._drag_settling = False
        now = time.monotonic()
        self._drag_last_step = now
        self._drag_last_time = now - 0.016
        # Sin máscara mientras dura el ragdoll para que la rotación y el
        # resplandor no se recorten; se restaura al terminar de asentarse.
        self.clearMask()
        self._drag_timer.start()

    def _move_dragged(self, target: QPoint) -> None:
        """Mueve la ventana con el ratón y mide la velocidad de la trayectoria."""
        old = self.pos()
        dx = target.x() - old.x()
        dy = target.y() - old.y()
        if dx or dy:
            now = time.monotonic()
            dt = now - self._drag_last_time
            if dt <= 0.001:
                dt = 0.008
            elif dt > 0.12:
                dt = 0.12
            self._drag_last_time = now
            vx = max(-4000.0, min(4000.0, dx / dt))
            vy = max(-4000.0, min(4000.0, dy / dt))
            # Suavizado para que los saltos del cursor no sacudan el muñeco.
            self._drag_vx = self._drag_vx * 0.35 + vx * 0.65
            self._drag_vy = self._drag_vy * 0.35 + vy * 0.65
            self.move(target)
            self.moved.emit()

    def _step_ragdoll(self) -> None:
        """Integra los resortes del cuerpo, las patitas y el desplazamiento."""
        if not self._sheet_frames or not (self._dragging or self._drag_settling):
            self._cancel_ragdoll()
            return
        now = time.monotonic()
        dt = now - self._drag_last_step
        self._drag_last_step = now
        if dt <= 0.0:
            return
        dt = min(dt, 0.033)

        # Palanca del centro de masas respecto al punto agarrado. Si se agarra
        # justo en el centro, se usa una palanca mínima para que el tirón se note.
        lever_x = SHEET_COM_X - self._drag_grab.x()
        lever_y = SHEET_COM_Y - self._drag_grab.y()
        if abs(lever_y) < RAGDOLL_MIN_LEVER_Y:
            lever_y = math.copysign(
                RAGDOLL_MIN_LEVER_Y, lever_y if lever_y else 1.0
            )
        # Fuerza ajustable (1 = ragdoll de siempre, 2 = el doble): escala amplitud y ganancias.
        strength = clamp_ragdoll_strength(self._ragdoll_strength, default=1.0)
        max_body = RAGDOLL_MAX_BODY_ANGLE * strength
        max_leg = RAGDOLL_MAX_LEG_ANGLE * strength
        max_off_x = RAGDOLL_MAX_OFF_X * strength
        max_off_y = RAGDOLL_MAX_OFF_Y * strength

        steps = max(1, min(6, int(math.ceil(dt / 0.008))))
        h = dt / steps
        for _ in range(steps):
            # La inercia del puntero se apaga sola si el ratón deja de moverse.
            decay = math.exp(-h / RAGDOLL_VELOCITY_TAU)
            self._drag_vx *= decay
            self._drag_vy *= decay
            if abs(self._drag_vx) < 0.5:
                self._drag_vx = 0.0
            if abs(self._drag_vy) < 0.5:
                self._drag_vy = 0.0

            # Par de arrastre: (r × F) con F opuesta a la velocidad del cursor.
            drive = lever_y * self._drag_vx - lever_x * self._drag_vy
            target_body = max(
                -max_body,
                min(
                    max_body,
                    drive * RAGDOLL_BODY_TORQUE_GAIN * strength,
                ),
            )
            acc = (
                (target_body - self._drag_angle) * RAGDOLL_BODY_K
                - self._drag_angle_vel * RAGDOLL_BODY_C
            )
            self._drag_angle_vel += acc * h
            self._drag_angle += self._drag_angle_vel * h
            self._drag_angle = max(
                -max_body, min(max_body, self._drag_angle)
            )

            # Patitas: resorte más blando y acoplado al giro del cuerpo, así
            # que se mueven después que él y lo sobrepasan al frenar.
            target_leg = max(
                -max_leg,
                min(
                    max_leg,
                    self._drag_vx * RAGDOLL_LEG_VELOCITY_GAIN * strength
                    - self._drag_angle_vel
                    * RAGDOLL_LEG_BODY_COUPLING
                    * strength,
                ),
            )
            acc = (
                (target_leg - self._drag_leg) * RAGDOLL_LEG_K
                - self._drag_leg_vel * RAGDOLL_LEG_C
            )
            self._drag_leg_vel += acc * h
            self._drag_leg += self._drag_leg_vel * h
            self._drag_leg = max(-max_leg, min(max_leg, self._drag_leg))

            # Desplazamiento elástico: el muñeco se rezaga respecto al cursor.
            target_off_x = max(
                -max_off_x,
                min(max_off_x, -self._drag_vx * 0.0045 * strength),
            )
            target_off_y = max(
                -max_off_y,
                min(max_off_y, -self._drag_vy * 0.003 * strength),
            )
            ovx = self._drag_off_vel.x()
            ovy = self._drag_off_vel.y()
            ovx += (
                (target_off_x - self._drag_off.x()) * RAGDOLL_OFF_K
                - ovx * RAGDOLL_OFF_C
            ) * h
            ovy += (
                (target_off_y - self._drag_off.y()) * RAGDOLL_OFF_K
                - ovy * RAGDOLL_OFF_C
            ) * h
            self._drag_off_vel = QPointF(ovx, ovy)
            ox = max(
                -max_off_x,
                min(max_off_x, self._drag_off.x() + ovx * h),
            )
            oy = max(
                -max_off_y,
                min(max_off_y, self._drag_off.y() + ovy * h),
            )
            self._drag_off = QPointF(ox, oy)

        if self._drag_settling and not self._dragging:
            settled = (
                abs(self._drag_angle) < 0.2
                and abs(self._drag_angle_vel) < 2.5
                and abs(self._drag_leg) < 0.3
                and abs(self._drag_leg_vel) < 3.0
                and abs(self._drag_off.x()) < 0.15
                and abs(self._drag_off.y()) < 0.15
                and abs(self._drag_off_vel.x()) < 1.5
                and abs(self._drag_off_vel.y()) < 1.5
            )
            if settled or now - self._drag_settle_start >= RAGDOLL_SETTLE_TIMEOUT:
                self._cancel_ragdoll()
                return
        self.update()

    def _cancel_ragdoll(self) -> None:
        """Detiene el ragdoll, vuelve a la posición neutra y restaura la máscara."""
        self._drag_timer.stop()
        self._drag_settling = False
        self._drag_angle = 0.0
        self._drag_angle_vel = 0.0
        self._drag_leg = 0.0
        self._drag_leg_vel = 0.0
        self._drag_off = QPointF(0.0, 0.0)
        self._drag_off_vel = QPointF(0.0, 0.0)
        self._drag_vx = 0.0
        self._drag_vy = 0.0
        if self._sheet_click_region is not None:
            self.setMask(self._sheet_click_region)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._press_local = event.position()
            self._win_origin = self.pos()
            self._dragging = False
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._press_global is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            delta = event.globalPosition().toPoint() - self._press_global
            if not self._dragging and delta.manhattanLength() >= 6:
                self._dragging = True
                self._set_dragging_animation(True)
            if self._dragging:
                self._move_dragged(self._win_origin + delta)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._press_global is not None:
            was_dragging = self._dragging
            self._press_global = None
            self._dragging = False
            if was_dragging:
                self._set_dragging_animation(False)
                self.drag_finished.emit(self.pos())
            else:
                self.clicked.emit()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self.menu_requested.emit(event.globalPos())
        event.accept()


# --------------------------------------------------------------------------- #
# Caja de pregunta
# --------------------------------------------------------------------------- #


class WebSearchToggle(QAbstractButton):
    """Interruptor «Web» de la caja de pregunta: incluye o quita la búsqueda web."""

    WIDTH = 80
    HEIGHT = 34
    PILL_W = 40.0
    PILL_H = 22.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Sin foco de teclado: al pulsarlo, el cursor sigue en la caja de texto.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAccessibleName("Incluir búsqueda web")
        self._font = QFont("Segoe UI")
        self._font.setPixelSize(13)
        self._font.setWeight(QFont.Weight.DemiBold)
        self.toggled.connect(self.sync_tooltip)
        self.sync_tooltip()

    def sync_tooltip(self, *_args: object) -> None:
        if self.isChecked():
            text = (
                "Búsqueda web activada: buscará fuentes en la web antes de responder "
                "(clic para desactivarla)."
            )
        else:
            text = (
                "Búsqueda web desactivada: responderá solo con Gemini, sin buscar en la "
                "web (clic para activarla)."
            )
        self.setToolTip(text)
        self.setAccessibleDescription(text)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        checked = self.isChecked()
        hovered = self.underMouse()
        w = float(self.width())
        h = float(self.height())
        pill = QRectF(
            w - self.PILL_W, (h - self.PILL_H) / 2.0, self.PILL_W, self.PILL_H
        )
        radius = pill.height() / 2.0
        if checked:
            track = QColor("#6a91ff") if hovered else QColor("#4f7cff")
            border = QColor(255, 255, 255, 70 if hovered else 46)
            knob = QColor("#ffffff")
        else:
            track = QColor("#3d4865") if hovered else QColor("#2e364d")
            border = QColor(255, 255, 255, 42 if hovered else 30)
            knob = QColor("#b6c1db") if hovered else QColor("#98a4c2")
        p.setPen(QPen(border, 1.0))
        p.setBrush(track)
        p.drawRoundedRect(pill.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        knob_r = (pill.height() - 6.0) / 2.0
        if checked:
            kx = pill.right() - 3.0 - knob_r
        else:
            kx = pill.left() + 3.0 + knob_r
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(knob)
        p.drawEllipse(QPointF(kx, pill.center().y()), knob_r, knob_r)
        # Texto «Web» a la izquierda del interruptor.
        p.setFont(self._font)
        p.setPen(QColor("#e3ecff") if checked else QColor("#8f9bb8"))
        label_rect = QRectF(0.0, 0.0, pill.left() - 7.0, h)
        p.drawText(
            label_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "Web",
        )
        p.end()


class InputPanel(QWidget):
    submitted = Signal(str, bool)  # texto, incluir búsqueda web
    cancelled = Signal()
    web_search_toggled = Signal(bool)

    WIDTH = 524
    HEIGHT = 58

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self._opened_at = 0.0

        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Pregúntame lo que quieras…")
        self.edit.setFrame(False)
        self.edit.returnPressed.connect(self._submit)

        self.web_switch = WebSearchToggle()
        self.web_switch.toggled.connect(self._on_web_toggled)

        self.button = QPushButton("Preguntar")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.button.clicked.connect(self._submit)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 10, 12, 10)
        layout.setSpacing(8)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.web_switch)
        layout.addWidget(self.button)

        self.setStyleSheet(
            """
            QLineEdit {
                background: transparent;
                border: none;
                color: #eef2fb;
                font-family: 'Segoe UI';
                font-size: 14px;
                selection-background-color: #3d5fd6;
                selection-color: #ffffff;
            }
            QPushButton {
                background: #4f7cff;
                color: #ffffff;
                border: none;
                border-radius: 10px;
                padding: 8px 14px;
                font-family: 'Segoe UI';
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton:hover { background: #6a91ff; }
            QPushButton:pressed { background: #3f68e0; }
            """
        )
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 19, 19)
        p.fillPath(path, QColor(23, 25, 35, 246))
        p.setPen(QPen(QColor(255, 255, 255, 38), 1))
        p.drawPath(path)

    def open_near(self, anchor: QRect) -> None:
        self.edit.clear()
        screen = QApplication.screenAt(anchor.center()) or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = anchor.center().x() - self.width() // 2
        x = max(avail.left() + 8, min(x, avail.right() - self.width() - 8))
        gap = 10
        y = anchor.top() - self.height() - gap
        if y < avail.top() + 8:
            y = anchor.bottom() + gap
        y = min(y, avail.bottom() - self.height() - 8)
        self.move(x, y)
        self._opened_at = time.monotonic()
        was_visible = self.isVisible()
        self.show()
        if was_visible:
            self._activate_for_input()

    def _focus_edit(self) -> None:
        if self.isVisible():
            self.edit.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def _activate_for_input(self) -> None:
        if not self.isVisible():
            return
        _force_window_foreground(self)
        self._focus_edit()

    def showEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        super().showEvent(event)
        # Al convocar a Chispa desde el atajo o la bandeja, otra aplicación (o
        # un juego) suele tener el primer plano real de Windows: sin forzarlo,
        # la caja se ve encima pero las teclas siguen yendo a esa aplicación.
        self._activate_for_input()
        QTimer.singleShot(0, self._activate_for_input)
        QTimer.singleShot(90, self._activate_for_input)

    def web_search_enabled(self) -> bool:
        return bool(self.web_switch.isChecked())

    def set_web_search_enabled(self, enabled: bool) -> None:
        """Sincroniza el interruptor sin emitir web_search_toggled (sin guardar)."""
        enabled = bool(enabled)
        if self.web_switch.isChecked() == enabled:
            self.web_switch.sync_tooltip()
            return
        self.web_switch.blockSignals(True)
        try:
            self.web_switch.setChecked(enabled)
        finally:
            self.web_switch.blockSignals(False)
        self.web_switch.sync_tooltip()

    def _on_web_toggled(self, checked: bool) -> None:
        self.web_search_toggled.emit(bool(checked))

    def _submit(self) -> None:
        text = self.edit.text().strip()
        if not text:
            return
        self.edit.clear()
        self.hide()
        self.submitted.emit(text, self.web_search_enabled())

    def _cancel(self) -> None:
        if self.isVisible():
            self.hide()
        self.cancelled.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
            event.accept()
        else:
            super().keyPressEvent(event)

    def event(self, event) -> bool:
        if (
            event.type() == QEvent.Type.WindowDeactivate
            and self.isVisible()
            and time.monotonic() - self._opened_at > 0.3
        ):
            self._cancel()
        elif event.type() == QEvent.Type.WindowActivate and self.isVisible():
            QTimer.singleShot(0, self._focus_edit)
        return super().event(event)


# --------------------------------------------------------------------------- #
# Diálogo para cambiar el atajo global
# --------------------------------------------------------------------------- #


class HotkeyEdit(QLineEdit):
    """Caja que captura la próxima tecla o combinación que se pulse."""

    captured = Signal(str)
    cancel_requested = Signal()
    submit_requested = Signal()
    capture_issue = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setPlaceholderText("Haz clic y pulsa tu combinación…")
        self.setFixedHeight(48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._combo = ""
        self.setStyleSheet(
            """
            QLineEdit {
                background: #12141f;
                border: 1px solid #3a4560;
                border-radius: 11px;
                color: #f2f6ff;
                font-family: 'Segoe UI';
                font-size: 14px;
                font-weight: 700;
                padding: 4px 12px;
                selection-background-color: transparent;
            }
            QLineEdit:focus {
                border: 2px solid #6f95ff;
                background: #161a29;
            }
            """
        )

    def combo(self) -> str:
        return self._combo

    def set_combo(self, combo: str) -> None:
        self._combo = normalize_hotkey(combo)
        self.setText(pretty_hotkey(self._combo))
        self.setCursorPosition(0)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        key = int(event.key())
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        meta = bool(mods & Qt.KeyboardModifier.MetaModifier)

        if key in (
            int(Qt.Key.Key_Control),
            int(Qt.Key.Key_Alt),
            int(Qt.Key.Key_Shift),
            int(Qt.Key.Key_Meta),
            int(Qt.Key.Key_AltGr),
        ):
            # Esperar a la tecla que acompaña al modificador, pero avisando.
            self.capture_issue.emit(
                "Pulsa también la tecla principal (p. ej. Espacio)."
            )
            return

        if not (ctrl or alt or shift or meta):
            if key == int(Qt.Key.Key_Escape):
                self.cancel_requested.emit()
                return
            if key in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)):
                self.submit_requested.emit()
                return
            if key == int(Qt.Key.Key_Tab):
                # Sin modificadores, Tab solo mueve el foco.
                super().keyPressEvent(event)
                return
            if key in (int(Qt.Key.Key_Backspace), int(Qt.Key.Key_Delete)):
                self.capture_issue.emit(
                    "Pulsa otra tecla o combinación para cambiarlo."
                )
                return

        name = qt_key_name(key)
        if name is None:
            self.capture_issue.emit(
                "Tecla no compatible. Prueba con letras, números o F1–F24."
            )
            return
        parts: list[str] = []
        if ctrl:
            parts.append("ctrl")
        if alt:
            parts.append("alt")
        if shift:
            parts.append("shift")
        if meta:
            parts.append("windows")
        parts.append(name)
        self.set_combo("+".join(parts))
        self.captured.emit(self._combo)

    def focusInEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        super().focusInEvent(event)
        self.setCursorPosition(0)


class SettingsDialog(QDialog):
    """Diálogo modal de ajustes: clave de API, atajo global y controles básicos."""

    WIDTH = 420
    preview_changed = Signal(float, float, float)  # escala, ragdoll, letra (pt)

    LABEL_STYLE = (
        "color: #cbd7f2; font-family: 'Segoe UI'; font-size: 9.5pt; "
        "font-weight: 600; background: transparent;"
    )
    VALUE_STYLE = (
        "color: #9ec5ff; font-family: 'Segoe UI'; font-size: 9.5pt; "
        "font-weight: 700; background: transparent;"
    )
    SECTION_STYLE = (
        "color: #8ea2c8; font-family: 'Segoe UI'; font-size: 8pt; "
        "font-weight: 700; letter-spacing: 1px; background: transparent;"
    )
    SLIDER_STYLE = """
        QSlider { background: transparent; }
        QSlider::groove:horizontal {
            height: 4px; background: #2a3350; border-radius: 2px;
        }
        QSlider::sub-page:horizontal {
            background: #4f7cff; border-radius: 2px;
        }
        QSlider::add-page:horizontal {
            background: #2a3350; border-radius: 2px;
        }
        QSlider::handle:horizontal {
            background: #e3ecff; width: 14px; height: 14px;
            margin: -5px 0; border-radius: 7px;
        }
        QSlider::handle:horizontal:hover { background: #ffffff; }
        QSlider::handle:horizontal:pressed { background: #bcd3ff; }
    """

    def __init__(
        self,
        current: str,
        parent: QWidget | None = None,
        *,
        pet_scale: float = PET_SCALE_MAX,
        ragdoll_strength: float = RAGDOLL_STRENGTH_MIN,
        answer_font_size: float = ANSWER_FONT_DEFAULT,
        start_with_windows: bool = False,
        apply_startup: Callable[[bool], None] | None = None,
        api_key: str = "",
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("Ajustes de Chispa")
        self.setModal(True)
        self.setFixedWidth(self.WIDTH)
        self._combo = normalize_hotkey(current)
        self._drag_offset: QPoint | None = None
        # Estado del inicio automático tal como está ahora en Windows, y la
        # función que lo aplica en el Registro (se llama solo al Guardar).
        self._startup_initial = bool(start_with_windows)
        self._apply_startup = apply_startup

        title = QLabel("Ajustes de Chispa")
        title.setStyleSheet(
            "color: #f2f6ff; font-family: 'Segoe UI'; font-size: 13pt; font-weight: 700;"
            " background: transparent;"
        )

        # -- clave de API (se guarda solo en config.json, ignorado por git) ---- #
        section_api = QLabel("CLAVE DE API")
        section_api.setStyleSheet(self.SECTION_STYLE)
        self.api_edit = QLineEdit()
        self.api_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_edit.setPlaceholderText("Pega aquí tu clave de API de Gemini…")
        self.api_edit.setFixedHeight(40)
        self.api_edit.setToolTip(
            "Se guarda solo en este equipo, en config.json (ignorado por git). "
            "No se sube al repositorio."
        )
        self.api_edit.setStyleSheet(
            """
            QLineEdit {
                background: #12141f;
                border: 1px solid #3a4560;
                border-radius: 10px;
                color: #f2f6ff;
                font-family: 'Segoe UI';
                font-size: 10.5pt;
                padding: 4px 12px;
                selection-background-color: #3d5fd6;
                selection-color: #ffffff;
            }
            QLineEdit:focus {
                border: 2px solid #6f95ff;
                background: #161a29;
            }
            """
        )
        if api_key:
            self.api_edit.setText(str(api_key).strip())
        api_description = QLabel(
            "Se guarda solo en este equipo (config.json, ignorado por git); no se sube "
            "al repositorio. También puedes usar la variable GEMINI_API_KEY."
        )
        api_description.setWordWrap(True)
        api_description.setStyleSheet(
            "color: #aebad6; font-family: 'Segoe UI'; font-size: 9pt; background: transparent;"
        )

        section_hotkey = QLabel("ATAJO GLOBAL")
        section_hotkey.setStyleSheet(self.SECTION_STYLE)
        description = QLabel(
            "Llama a Chispa o minimízala. Haz clic en la caja y pulsa la tecla o "
            "combinación que quieras usar; por ejemplo: Ctrl+Shift+Espacio, "
            "Ctrl+Alt+F9 o F8."
        )
        description.setWordWrap(True)
        description.setStyleSheet(
            "color: #aebad6; font-family: 'Segoe UI'; font-size: 9.5pt; background: transparent;"
        )

        self.edit = HotkeyEdit(self)
        self.edit.set_combo(self._combo)

        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.setStyleSheet(
            "color: #ff9f93; font-family: 'Segoe UI'; font-size: 9pt; background: transparent;"
        )
        self._error.hide()

        hint = QLabel("Intro guarda · Esc cancela")
        self._hint = hint
        self._hint_text = "Intro guarda · Esc cancela"
        self._hint_style = (
            "color: #7f8ba8; font-family: 'Segoe UI'; font-size: 8.5pt; "
            "background: transparent;"
        )
        self._hint_warn_style = (
            "color: #ffb86b; font-family: 'Segoe UI'; font-size: 8.5pt; "
            "background: transparent;"
        )
        hint.setStyleSheet(self._hint_style)

        # -- controles deslizantes básicos ------------------------------------- #
        section_style = QLabel("APARIENCIA Y MOVIMIENTO")
        section_style.setStyleSheet(self.SECTION_STYLE)

        self._scale_value = QLabel("")
        self.scale_slider = self._make_slider(
            "Tamaño del personaje",
            int(round(PET_SCALE_MIN * 100.0)),
            int(round(PET_SCALE_MAX * 100.0)),
            int(round(clamp_pet_scale(pet_scale) * 100.0)),
            self._scale_value,
            single_step=5,
            page_step=10,
        )
        self._ragdoll_value = QLabel("")
        self.ragdoll_slider = self._make_slider(
            "Fuerza del ragdoll al arrastrar",
            int(round(RAGDOLL_STRENGTH_MIN * 100.0)),
            int(round(RAGDOLL_STRENGTH_MAX * 100.0)),
            int(round(clamp_ragdoll_strength(ragdoll_strength) * 100.0)),
            self._ragdoll_value,
            single_step=5,
            page_step=10,
        )
        self._font_value = QLabel("")
        self.font_slider = self._make_slider(
            "Tamaño de letra de las respuestas",
            int(ANSWER_FONT_MIN),
            int(ANSWER_FONT_MAX),
            int(round(clamp_answer_font_size(answer_font_size))),
            self._font_value,
            single_step=1,
            page_step=2,
        )
        self._update_slider_labels()

        # -- inicio automático con Windows ------------------------------------- #
        section_startup = QLabel("INICIO EN WINDOWS")
        section_startup.setStyleSheet(self.SECTION_STYLE)
        self.startup_checkbox = QCheckBox(
            "Iniciar Chispa automáticamente al iniciar sesión"
        )
        self.startup_checkbox.setChecked(self._startup_initial)
        # Sin foco de teclado: Espacio se sigue capturando como atajo en la caja.
        self.startup_checkbox.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.startup_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.startup_checkbox.setStyleSheet(
            "QCheckBox { color: #e3ecff; font-family: 'Segoe UI'; font-size: 9.5pt; "
            "font-weight: 600; spacing: 8px; background: transparent; }"
            "QCheckBox:hover { color: #ffffff; }"
        )
        startup_description = QLabel(
            "Se abre minimizada en la bandeja del sistema, sin mostrar a Chispa ni "
            "la burbuja. Pulsa el icono de la bandeja o el atajo para llamarla."
        )
        startup_description.setWordWrap(True)
        startup_description.setStyleSheet(
            "color: #aebad6; font-family: 'Segoe UI'; font-size: 9pt; background: transparent;"
        )

        restore = QPushButton("Restaurar")
        cancel = QPushButton("Cancelar")
        save = QPushButton("Guardar")
        for button in (restore, cancel, save):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setFixedHeight(34)
        restore.setToolTip(
            "Volver a los ajustes por defecto (atajo, tamaño, ragdoll, letra e inicio automático)"
        )
        secondary = """
            QPushButton {
                background: rgba(255, 255, 255, 14);
                color: #dfe7fb;
                border: 1px solid rgba(255, 255, 255, 26);
                border-radius: 9px;
                padding: 6px 14px;
                font-family: 'Segoe UI';
                font-size: 9.5pt;
                font-weight: 600;
            }
            QPushButton:hover { background: rgba(255, 255, 255, 30); }
            QPushButton:pressed { background: rgba(255, 255, 255, 8); }
        """
        restore.setStyleSheet(secondary)
        cancel.setStyleSheet(secondary)
        save.setStyleSheet(
            """
            QPushButton {
                background: #4f7cff;
                color: #ffffff;
                border: none;
                border-radius: 9px;
                padding: 6px 18px;
                font-family: 'Segoe UI';
                font-size: 9.5pt;
                font-weight: 700;
            }
            QPushButton:hover { background: #6a91ff; }
            QPushButton:pressed { background: #3f68e0; }
            """
        )

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        buttons.addWidget(restore)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(save)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(8)
        layout.addWidget(title)
        layout.addSpacing(2)
        layout.addWidget(section_api)
        layout.addWidget(self.api_edit)
        layout.addWidget(api_description)
        layout.addSpacing(8)
        layout.addWidget(section_hotkey)
        layout.addWidget(description)
        layout.addWidget(self.edit)
        layout.addWidget(self._error)
        layout.addWidget(hint)
        layout.addSpacing(6)
        layout.addWidget(section_style)
        for slider in (self.scale_slider, self.ragdoll_slider, self.font_slider):
            layout.addLayout(self._slider_block(slider))
        layout.addSpacing(6)
        layout.addWidget(section_startup)
        layout.addWidget(self.startup_checkbox)
        layout.addWidget(startup_description)
        layout.addSpacing(8)
        layout.addLayout(buttons)

        self.edit.captured.connect(self._on_captured)
        self.edit.cancel_requested.connect(self.reject)
        self.edit.submit_requested.connect(self._try_accept)
        self.edit.capture_issue.connect(self._on_capture_issue)
        self.api_edit.returnPressed.connect(self._try_accept)
        for slider in (self.scale_slider, self.ragdoll_slider, self.font_slider):
            slider.valueChanged.connect(self._on_slider_changed)
        restore.clicked.connect(self._restore_defaults)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self._try_accept)
        self._fit_height()

    def _make_slider(
        self,
        title: str,
        minimum: int,
        maximum: int,
        value: int,
        value_label: QLabel,
        *,
        single_step: int,
        page_step: int,
    ) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setSingleStep(single_step)
        slider.setPageStep(page_step)
        slider.setValue(max(minimum, min(maximum, value)))
        slider.setCursor(Qt.CursorShape.PointingHandCursor)
        slider.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        slider.setStyleSheet(self.SLIDER_STYLE)
        slider.setProperty("row_title", title)
        value_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        value_label.setStyleSheet(self.VALUE_STYLE)
        return slider

    def _slider_block(self, slider: QSlider) -> QVBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        name = QLabel(str(slider.property("row_title")))
        name.setStyleSheet(self.LABEL_STYLE)
        value_label = self._label_for_slider(slider)
        row.addWidget(name)
        row.addStretch(1)
        row.addWidget(value_label)
        block = QVBoxLayout()
        block.setContentsMargins(0, 0, 0, 0)
        block.setSpacing(2)
        block.addLayout(row)
        block.addWidget(slider)
        return block

    def _label_for_slider(self, slider: QSlider) -> QLabel:
        if slider is self.scale_slider:
            return self._scale_value
        if slider is self.ragdoll_slider:
            return self._ragdoll_value
        return self._font_value

    def _update_slider_labels(self) -> None:
        self._scale_value.setText(f"{self.scale_slider.value()} %")
        self._ragdoll_value.setText(f"{self.ragdoll_slider.value()} %")
        self._font_value.setText(f"{self.font_slider.value()} pt")

    def _on_slider_changed(self, _value: int = 0) -> None:
        self._update_slider_labels()
        self.preview_changed.emit(
            self.pet_scale(), self.ragdoll_strength(), self.answer_font_size()
        )

    def _restore_defaults(self) -> None:
        self._set_combo(DEFAULT_HOTKEY)
        self.scale_slider.setValue(int(round(clamp_pet_scale(PET_SCALE_MAX) * 100.0)))
        self.ragdoll_slider.setValue(
            int(round(clamp_ragdoll_strength(RAGDOLL_STRENGTH_MIN) * 100.0))
        )
        self.font_slider.setValue(int(round(ANSWER_FONT_DEFAULT)))
        self.startup_checkbox.setChecked(False)
        self._update_slider_labels()
        self.preview_changed.emit(
            self.pet_scale(), self.ragdoll_strength(), self.answer_font_size()
        )

    def hotkey(self) -> str:
        return self._combo

    def api_key(self) -> str:
        return self.api_edit.text().strip()

    def pet_scale(self) -> float:
        return clamp_pet_scale(self.scale_slider.value() / 100.0)

    def ragdoll_strength(self) -> float:
        return clamp_ragdoll_strength(self.ragdoll_slider.value() / 100.0)

    def answer_font_size(self) -> float:
        return clamp_answer_font_size(float(self.font_slider.value()))

    def start_with_windows(self) -> bool:
        return bool(self.startup_checkbox.isChecked())

    def _set_hint(self, text: str, warn: bool = False) -> None:
        self._hint.setText(text)
        self._hint.setStyleSheet(self._hint_warn_style if warn else self._hint_style)

    def _fit_height(self) -> None:
        """Ajusta el alto al contenido real.

        `adjustSize()` recorta los diálogos a ~2/3 de la pantalla y, con textos
        largos con salto de línea, puede dejar widgets solapados. Aquí se mide
        el alto necesario a partir del ancho fijo del diálogo.
        """
        layout = self.layout()
        if layout is None:
            return
        layout.invalidate()
        layout.activate()
        margins = layout.contentsMargins()
        width = self.WIDTH - margins.left() - margins.right()
        height = layout.heightForWidth(width)
        if height <= 0:
            height = layout.sizeHint().height()
        self.setFixedHeight(max(int(height), layout.minimumSize().height()))

    def _set_combo(self, combo: str) -> None:
        self._combo = normalize_hotkey(combo)
        self.edit.set_combo(self._combo)
        self._error.hide()
        self._set_hint(self._hint_text)
        self._fit_height()

    def _on_captured(self, combo: str) -> None:
        self._combo = normalize_hotkey(combo)
        self._error.hide()
        self._set_hint(self._hint_text)

    def _on_capture_issue(self, message: str) -> None:
        self._error.hide()
        self._set_hint(message, warn=True)

    def _try_accept(self) -> None:
        error = hotkey_error(self._combo)
        if error is not None:
            self._error.setText(f"No se reconoce esa combinación: {error}. Prueba con otra.")
            self._error.show()
            self._fit_height()
            return
        startup = self.start_with_windows()
        if self._apply_startup is not None and startup != self._startup_initial:
            try:
                self._apply_startup(startup)
            except Exception as exc:
                action = "activar" if startup else "desactivar"
                detail = str(exc).strip() or type(exc).__name__
                self._error.setText(
                    f"No se pudo {action} el inicio automático con Windows: {detail}."
                )
                self._error.show()
                self._fit_height()
                return
            self._startup_initial = startup
        self.accept()

    def place_near(self, anchor: QRect) -> None:
        self._fit_height()
        screen = QApplication.screenAt(anchor.center()) or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = anchor.center().x() - self.width() // 2
        x = max(avail.left() + 8, min(x, avail.right() - self.width() - 8))
        gap = 10
        y = anchor.top() - self.height() - gap
        if y < avail.top() + 8:
            y = anchor.bottom() + gap
        y = max(avail.top() + 8, min(y, avail.bottom() - self.height() - 8))
        self.move(x, y)

    def paintEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        p.fillPath(path, QColor(23, 25, 35, 248))
        p.setPen(QPen(QColor(255, 255, 255, 42), 1))
        p.drawPath(path)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        # Las teclas van a la caja de captura salvo al escribir en la clave de
        # API o al manejar un control deslizante con el teclado.
        focus = QApplication.focusWidget()
        if focus is self.api_edit:
            super().keyPressEvent(event)
            return
        if isinstance(focus, QSlider) and event.key() in (
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
            Qt.Key.Key_PageUp,
            Qt.Key.Key_PageDown,
        ):
            super().keyPressEvent(event)
            return
        if not self.edit.hasFocus():
            self.edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self.edit.keyPressEvent(event)
        if not event.isAccepted():
            super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.edit.setFocus(Qt.FocusReason.MouseFocusReason)
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def _focus_edit(self) -> None:
        if self.isVisible():
            self.edit.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def _activate_for_capture(self) -> None:
        if not self.isVisible():
            return
        _force_window_foreground(self)
        self._focus_edit()

    def event(self, event) -> bool:  # noqa: N802
        handled = super().event(event)
        if event.type() == QEvent.Type.WindowActivate and self.isVisible():
            QTimer.singleShot(0, self._focus_edit)
        return handled

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # Al abrirse desde la bandeja o mientras otro programa (un juego, por
        # ejemplo) tiene el primer plano, Windows puede dejar el diálogo visible
        # pero sin teclado. Se fuerza la activación real y se reintenta enseguida.
        self._activate_for_capture()
        QTimer.singleShot(0, self._activate_for_capture)
        QTimer.singleShot(90, self._activate_for_capture)


# Nombre antiguo del diálogo (se mantiene por compatibilidad con pruebas y llamadas).
HotkeyDialog = SettingsDialog


class FirstRunKeyDialog(QDialog):
    """Bienvenida del primer arranque: pide al usuario su propia clave de API.

    Solo se muestra cuando no hay ninguna clave disponible (ni en config.json
    ni en las variables de entorno) y la app se inicia con normalidad. La clave
    se guarda únicamente en config.json, que es local y está ignorado por git.
    """

    WIDTH = 420

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("Configura tu clave de API · Chispa")
        self.setModal(True)
        self.setFixedWidth(self.WIDTH)
        self._drag_offset: QPoint | None = None

        title = QLabel("¡Hola! Soy Chispa")
        title.setStyleSheet(
            "color: #f2f6ff; font-family: 'Segoe UI'; font-size: 13pt; font-weight: 700;"
            " background: transparent;"
        )
        intro = QLabel(
            "Para responder tus preguntas necesito tu propia clave gratuita de Gemini. "
            "Se consigue con tu cuenta de Google en menos de un minuto."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(
            "color: #cbd7f2; font-family: 'Segoe UI'; font-size: 10pt;"
            " background: transparent;"
        )
        steps = QLabel(
            "1. Abre Google AI Studio con tu cuenta de Google y crea una clave gratuita.<br>"
            "2. Copia la clave y pégala aquí abajo."
        )
        steps.setWordWrap(True)
        steps.setStyleSheet(
            "color: #aebad6; font-family: 'Segoe UI'; font-size: 9.5pt;"
            " background: transparent;"
        )

        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("Pega aquí tu clave de API de Gemini…")
        self.key_edit.setFixedHeight(40)
        self.key_edit.setToolTip(
            "Se guarda solo en este equipo, en config.json (ignorado por git). "
            "No se sube al repositorio."
        )
        self.key_edit.setStyleSheet(
            """
            QLineEdit {
                background: #12141f;
                border: 1px solid #3a4560;
                border-radius: 10px;
                color: #f2f6ff;
                font-family: 'Segoe UI';
                font-size: 10.5pt;
                padding: 4px 12px;
                selection-background-color: #3d5fd6;
                selection-color: #ffffff;
            }
            QLineEdit:focus {
                border: 2px solid #6f95ff;
                background: #161a29;
            }
            """
        )

        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.hide()
        self._message_kind = ""
        self._message_styles = {
            "error": (
                "color: #ff9f93; font-family: 'Segoe UI'; font-size: 9pt;"
                " background: transparent;"
            ),
            "warn": (
                "color: #ffb86b; font-family: 'Segoe UI'; font-size: 9pt;"
                " background: transparent;"
            ),
            "info": (
                "color: #9ec5ff; font-family: 'Segoe UI'; font-size: 9pt;"
                " background: transparent;"
            ),
        }

        privacy = QLabel(
            "Se guarda solo en este equipo (config.json, ignorado por git); nunca se sube "
            "al repositorio."
        )
        privacy.setWordWrap(True)
        privacy.setStyleSheet(
            "color: #7f8ba8; font-family: 'Segoe UI'; font-size: 8.5pt;"
            " background: transparent;"
        )

        self._open_ai = QPushButton("Abrir Google AI Studio  ↗")
        self._paste = QPushButton("Pegar")
        self._later = QPushButton("Más tarde")
        self._save = QPushButton("Probar y guardar")
        for button in (self._open_ai, self._paste, self._later, self._save):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._open_ai.setFixedHeight(34)
        self._paste.setFixedHeight(40)
        self._paste.setFixedWidth(74)
        self._later.setFixedHeight(34)
        self._save.setFixedHeight(34)
        self._open_ai.setToolTip(
            "Se abrirá Google AI Studio en tu navegador para crear una clave gratuita."
        )
        self._paste.setToolTip("Pegar la clave desde el portapapeles.")
        self._later.setToolTip(
            "Podrás añadir tu clave más tarde en Ajustes → Clave de API."
        )
        secondary = """
            QPushButton {
                background: rgba(255, 255, 255, 14);
                color: #dfe7fb;
                border: 1px solid rgba(255, 255, 255, 26);
                border-radius: 9px;
                padding: 6px 14px;
                font-family: 'Segoe UI';
                font-size: 9.5pt;
                font-weight: 600;
            }
            QPushButton:hover { background: rgba(255, 255, 255, 30); }
            QPushButton:pressed { background: rgba(255, 255, 255, 8); }
            QPushButton:disabled { color: #7f8ba8; background: rgba(255, 255, 255, 6); }
        """
        self._open_ai.setStyleSheet(secondary)
        self._paste.setStyleSheet(secondary)
        self._later.setStyleSheet(secondary)
        self._save.setStyleSheet(
            """
            QPushButton {
                background: #4f7cff;
                color: #ffffff;
                border: none;
                border-radius: 9px;
                padding: 6px 18px;
                font-family: 'Segoe UI';
                font-size: 9.5pt;
                font-weight: 700;
            }
            QPushButton:hover { background: #6a91ff; }
            QPushButton:pressed { background: #3f68e0; }
            QPushButton:disabled { background: #33456f; color: #b9c6e6; }
            """
        )

        open_row = QHBoxLayout()
        open_row.setContentsMargins(0, 0, 0, 0)
        open_row.addWidget(self._open_ai)
        open_row.addStretch(1)

        key_row = QHBoxLayout()
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(8)
        key_row.addWidget(self.key_edit, 1)
        key_row.addWidget(self._paste)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        buttons.addWidget(self._later)
        buttons.addStretch(1)
        buttons.addWidget(self._save)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(8)
        layout.addWidget(title)
        layout.addSpacing(2)
        layout.addWidget(intro)
        layout.addWidget(steps)
        layout.addLayout(open_row)
        layout.addSpacing(2)
        layout.addLayout(key_row)
        layout.addWidget(self._error)
        layout.addWidget(privacy)
        layout.addSpacing(6)
        layout.addLayout(buttons)

        self._checking = False
        self._can_save_unverified = False
        self._verify_queue: queue.Queue[tuple[int, str, str]] | None = None
        self._verify_seq = 0
        self._verify_timer = QTimer(self)
        self._verify_timer.setInterval(80)
        self._verify_timer.timeout.connect(self._poll_key_check)
        self._verify_deadline = QTimer(self)
        self._verify_deadline.setSingleShot(True)
        self._verify_deadline.timeout.connect(self._on_key_check_timeout)

        self.key_edit.returnPressed.connect(self._try_accept)
        self.key_edit.textChanged.connect(self._on_text_changed)
        self._open_ai.clicked.connect(self._open_ai_studio)
        self._paste.clicked.connect(self._paste_from_clipboard)
        self._later.clicked.connect(self.reject)
        self._save.clicked.connect(self._try_accept)
        self._fit_height()

    def api_key(self) -> str:
        return self.key_edit.text().strip()

    def _set_message(self, text: str, kind: str = "error") -> None:
        self._message_kind = kind
        style = self._message_styles.get(kind, self._message_styles["error"])
        self._error.setText(text)
        self._error.setStyleSheet(style)
        self._error.show()
        self._fit_height()

    def _clear_message(self) -> None:
        if self._error.isVisible():
            self._error.hide()
            self._fit_height()

    def _on_text_changed(self, _text: str) -> None:
        if self._checking:
            return
        self._can_save_unverified = False
        self._save.setText("Probar y guardar")
        self._clear_message()

    def _open_ai_studio(self) -> None:
        if self._checking:
            return
        if not _open_external_url(AI_STUDIO_URL):
            self._set_message(
                "No pude abrir el navegador. Entra en https://aistudio.google.com/apikey",
                "warn",
            )

    def _paste_from_clipboard(self) -> None:
        if self._checking:
            return
        clipboard = QApplication.clipboard()
        text = (clipboard.text() or "") if clipboard is not None else ""
        text = "".join(text.split())
        if not text:
            self._set_message(
                "El portapapeles está vacío. Copia la clave desde Google AI Studio.",
                "warn",
            )
            self.key_edit.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        self.key_edit.setText(text)
        self.key_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self.key_edit.end(False)
        self._set_message("Clave pegada. Pulsa «Probar y guardar».", "info")

    def _set_busy(self, busy: bool) -> None:
        self.key_edit.setEnabled(not busy)
        self._open_ai.setEnabled(not busy)
        self._paste.setEnabled(not busy)
        self._save.setEnabled(not busy)
        if not busy:
            self._save.setText("Probar y guardar")

    def _try_accept(self) -> None:
        if self._checking:
            return
        key = self.api_key()
        if not key:
            self._set_message(
                "Pega tu clave de API para continuar, o pulsa «Más tarde».", "error"
            )
            self.key_edit.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        if self._can_save_unverified:
            self.accept()
            return
        self._start_key_check(key)

    def _start_key_check(self, key: str) -> None:
        self._checking = True
        self._can_save_unverified = False
        self._set_busy(True)
        self._save.setText("Comprobando…")
        self._set_message("Comprobando la clave con Gemini…", "info")
        self._verify_seq += 1
        seq = self._verify_seq
        results: queue.Queue[tuple[int, str, str]] = queue.Queue()
        self._verify_queue = results

        def work() -> None:
            try:
                status, detail = validate_gemini_key(key)
            except Exception:
                status, detail = "unverified", UNVERIFIED_KEY_MESSAGE
            results.put((seq, status, detail))

        threading.Thread(target=work, daemon=True, name="validar-clave").start()
        self._verify_timer.start()
        self._verify_deadline.start(KEY_CHECK_UI_TIMEOUT_MS)

    def _cancel_key_check(self) -> None:
        self._verify_seq += 1
        self._verify_timer.stop()
        self._verify_deadline.stop()
        self._verify_queue = None
        self._checking = False

    def _finish_check(self) -> None:
        self._cancel_key_check()
        self._set_busy(False)

    def _poll_key_check(self) -> None:
        results = self._verify_queue
        if results is None:
            self._verify_timer.stop()
            return
        try:
            seq, status, detail = results.get_nowait()
        except queue.Empty:
            return
        if seq != self._verify_seq:
            return
        self._finish_check()
        if status == "ok":
            self.accept()
            return
        if status == "invalid":
            self._set_message(detail or INVALID_KEY_MESSAGE, "error")
            self.key_edit.setFocus(Qt.FocusReason.OtherFocusReason)
            self.key_edit.selectAll()
            return
        self._can_save_unverified = True
        self._save.setText("Guardar sin comprobar")
        self._set_message(detail or UNVERIFIED_KEY_MESSAGE, "warn")

    def _on_key_check_timeout(self) -> None:
        if not self._checking:
            return
        self._finish_check()
        self._can_save_unverified = True
        self._save.setText("Guardar sin comprobar")
        self._set_message(
            "No pude comprobar la clave a tiempo (revisa tu conexión). "
            "Puedes guardarla igualmente.",
            "warn",
        )

    def accept(self) -> None:
        self._cancel_key_check()
        super().accept()

    def reject(self) -> None:
        self._cancel_key_check()
        super().reject()

    def _fit_height(self) -> None:
        layout = self.layout()
        if layout is None:
            return
        layout.invalidate()
        layout.activate()
        margins = layout.contentsMargins()
        width = self.WIDTH - margins.left() - margins.right()
        height = layout.heightForWidth(width)
        if height <= 0:
            height = layout.sizeHint().height()
        self.setFixedHeight(max(int(height), layout.minimumSize().height()))

    def place_near(self, anchor: QRect) -> None:
        self._fit_height()
        screen = QApplication.screenAt(anchor.center()) or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = anchor.center().x() - self.width() // 2
        x = max(avail.left() + 8, min(x, avail.right() - self.width() - 8))
        gap = 10
        y = anchor.top() - self.height() - gap
        if y < avail.top() + 8:
            y = anchor.bottom() + gap
        y = max(avail.top() + 8, min(y, avail.bottom() - self.height() - 8))
        self.move(x, y)

    def paintEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        p.fillPath(path, QColor(23, 25, 35, 248))
        p.setPen(QPen(QColor(255, 255, 255, 42), 1))
        p.drawPath(path)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.key_edit.setFocus(Qt.FocusReason.MouseFocusReason)
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def _focus_key(self) -> None:
        if self.isVisible():
            self.key_edit.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def _activate_for_capture(self) -> None:
        if not self.isVisible():
            return
        _force_window_foreground(self)
        self._focus_key()

    def event(self, event) -> bool:  # noqa: N802
        handled = super().event(event)
        if event.type() == QEvent.Type.WindowActivate and self.isVisible():
            QTimer.singleShot(0, self._focus_key)
        return handled

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._activate_for_capture()
        QTimer.singleShot(0, self._activate_for_capture)
        QTimer.singleShot(90, self._activate_for_capture)


# --------------------------------------------------------------------------- #
# Burbuja de respuesta
# --------------------------------------------------------------------------- #


class Bubble(QWidget):
    dismissed = Signal()

    WIDTH = 400
    LEFT_MARGIN = 16
    RIGHT_MARGIN = 12
    TOP_MARGIN = 8
    BOTTOM_MARGIN = 12
    HEADER_H = 22
    SPACING = 2
    MAX_TEXT_H = 330

    def __init__(self, pet: PetWidget) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self._pet = pet
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._title = QLabel("CHISPA")
        self._title.setStyleSheet(
            "color: #8ea2c8; font-family: 'Segoe UI'; font-size: 8pt; "
            "font-weight: 700; letter-spacing: 1.5px; background: transparent;"
        )

        self._close = QPushButton("×")
        self._close.setFixedSize(22, 22)
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close.setToolTip("Cerrar (Esc)")
        self._close.setStyleSheet(
            """
            QPushButton {
                background: transparent; color: #93a1bb; border: none;
                font-family: 'Segoe UI'; font-size: 16px; font-weight: 700;
                border-radius: 11px; padding: 0px;
            }
            QPushButton:hover { background: rgba(255, 255, 255, 30); color: #ffffff; }
            """
        )
        self._close.clicked.connect(self._dismiss)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self._title)
        header.addStretch(1)
        header.addWidget(self._close)

        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        self.browser.setFrameShape(QFrame.Shape.NoFrame)
        self.browser.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.browser.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.browser.setFixedWidth(self.WIDTH - self.LEFT_MARGIN - self.RIGHT_MARGIN)
        palette = self.browser.palette()
        palette.setColor(QPalette.ColorRole.Link, QColor("#82b4ff"))
        palette.setColor(QPalette.ColorRole.LinkVisited, QColor("#b59cff"))
        self.browser.setPalette(palette)
        self._font_size = 0.0
        self._apply_answer_font(ANSWER_FONT_DEFAULT)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self.LEFT_MARGIN, self.TOP_MARGIN, self.RIGHT_MARGIN, self.BOTTOM_MARGIN
        )
        layout.setSpacing(self.SPACING)
        layout.addLayout(header)
        layout.addWidget(self.browser)

        self._scroll_timer = QTimer(self)
        self._scroll_timer.setSingleShot(True)
        self._scroll_timer.timeout.connect(self._apply_scroll)
        self._scroll_mode = "end"

        self.hide()

    # -- API pública ------------------------------------------------------------ #

    @property
    def answer_font_size(self) -> float:
        return self._font_size

    def set_answer_font_size(self, size: float) -> float:
        """Cambia en caliente el tamaño de letra de la respuesta (8–18 pt)."""
        new_size = clamp_answer_font_size(
            size, default=self._font_size or ANSWER_FONT_DEFAULT
        )
        if abs(new_size - self._font_size) < 0.01:
            return self._font_size
        self._apply_answer_font(new_size)
        if self.isVisible():
            self._fit_and_place()
        return self._font_size

    def _apply_answer_font(self, size: float) -> None:
        self._font_size = size
        font = QFont("Segoe UI")
        font.setPointSizeF(size)
        self.browser.setFont(font)
        self.browser.setStyleSheet(
            """
            QTextBrowser {
                background: transparent;
                border: none;
                color: #e9edf7;
                font-family: 'Segoe UI';
                font-size: {pt};
                selection-background-color: #3d5fd6;
                selection-color: #ffffff;
            }
            QScrollBar:vertical {
                background: transparent; width: 8px; margin: 2px 0 2px 0;
            }
            QScrollBar::handle:vertical {
                background: rgba(255, 255, 255, 70); border-radius: 4px; min-height: 24px;
            }
            QScrollBar::handle:vertical:hover { background: rgba(255, 255, 255, 110); }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
            """.replace("{pt}", f"{size:g}pt")
        )

    def show_waiting(self, text: str = "Pensando…") -> None:
        self._render_markdown(f"*{text}*", scroll="end")
        self.show()
        self.raise_()

    def show_stream(self, markdown_text: str) -> None:
        self._render_markdown(markdown_text, scroll="end")

    def show_answer(self, markdown_text: str, sources: list[tuple[str, str]]) -> None:
        self._render_markdown(markdown_text, sources=sources, scroll="top")

    def show_notice(self, title: str, body_markdown: str) -> None:
        self._render_markdown(f"**{title}**\n\n{body_markdown}", scroll="top")

    def reposition(self) -> None:
        if self.isVisible():
            self._place()

    # -- internos ---------------------------------------------------------------- #

    def _dismiss(self) -> None:
        self.hide()
        self.dismissed.emit()

    def _render_markdown(
        self,
        markdown_text: str,
        sources: list[tuple[str, str]] | None = None,
        scroll: str = "end",
    ) -> None:
        self.browser.setMarkdown(markdown_text)
        if sources:
            document = self.browser.document()
            cursor = QTextCursor(document)
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertBlock()
            cursor.insertHtml(self._sources_html(sources))
        self._recolor_links()
        self._scroll_mode = scroll
        self._fit_and_place()

    def _recolor_links(self) -> None:
        """Pinta los enlaces en azul claro (el azul por defecto no se lee en fondo oscuro)."""
        document = self.browser.document()
        ranges: list[tuple[int, int]] = []
        block = document.begin()
        while block.isValid():
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.charFormat().isAnchor():
                    ranges.append((fragment.position(), fragment.length()))
                iterator += 1
            block = block.next()
        for start, length in ranges:
            cursor = QTextCursor(document)
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            link_format = QTextCharFormat()
            link_format.setForeground(QColor("#82b4ff"))
            link_format.setFontUnderline(True)
            cursor.mergeCharFormat(link_format)

    @staticmethod
    def _sources_html(sources: list[tuple[str, str]]) -> str:
        items = []
        for title, uri in sources[:6]:
            safe_uri = html_escape(uri, quote=True)
            safe_title = html_escape(title or uri)
            items.append(f'<li><a href="{safe_uri}">{safe_title}</a></li>')
        return (
            "<hr>"
            '<p><b>Fuentes</b></p>'
            f'<ol style="margin-left: -20px;">{"".join(items)}</ol>'
        )

    def _fit_and_place(self) -> None:
        document = self.browser.document()
        text_width = self.WIDTH - self.LEFT_MARGIN - self.RIGHT_MARGIN
        document.setTextWidth(text_width - 4)
        content_height = document.size().height()
        browser_height = int(min(max(content_height + 4, 22), self.MAX_TEXT_H))
        self.browser.setFixedHeight(browser_height)
        total_height = int(
            self.TOP_MARGIN
            + self.HEADER_H
            + self.SPACING
            + browser_height
            + self.BOTTOM_MARGIN
        )
        self.setFixedSize(self.WIDTH, total_height)
        self._place()
        self._scroll_timer.start(0)

    def _place(self) -> None:
        anchor = self._pet.anchor_rect()
        screen = QApplication.screenAt(anchor.center()) or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = anchor.center().x() - self.width() // 2
        x = max(avail.left() + 8, min(x, avail.right() - self.width() - 8))
        gap = 8
        y = anchor.top() - self.height() - gap
        if y < avail.top() + 8:
            y = anchor.bottom() + gap
        y = min(y, avail.bottom() - self.height() - 8)
        self.move(x, y)

    def _apply_scroll(self) -> None:
        bar = self.browser.verticalScrollBar()
        bar.setValue(0 if self._scroll_mode == "top" else bar.maximum())

    # -- pintura y eventos ------------------------------------------------------- #

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        p.fillPath(path, QColor(23, 25, 35, 244))
        p.setPen(QPen(QColor(255, 255, 255, 34), 1))
        p.drawPath(path)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._dismiss()
            event.accept()
        else:
            super().keyPressEvent(event)


# --------------------------------------------------------------------------- #
# Controlador principal
# --------------------------------------------------------------------------- #


class PetController(QObject):
    CONFIG_POLL_MS = 1200
    OUTSIDE_CLICK_POLL_MS = 15

    def __init__(
        self, app: QApplication, icon: QIcon, *, start_minimized: bool = False
    ) -> None:
        super().__init__()
        self.app = app
        self.icon = icon
        self.cfg = load_config()
        self.history: list[dict[str, str]] = []
        self._req_id = 0
        self._stream_parts: list[str] = []
        self._bubble_dismissed = False
        self._bubble_restore = False
        self._hotkey_remove = None
        self._hotkey_registered = ""
        self._hotkey_suspended = False
        self._hotkey_dialog_open = False
        self._hotkey_dialog_opening = False
        self._key_dialog_open = False
        # Con --startup (inicio automático con Windows) Chispa arranca oculta:
        # solo queda el icono de la bandeja y el atajo global, sin personaje,
        # burbuja ni caja de pregunta, hasta que el usuario la llama.
        self._start_minimized = bool(start_minimized)
        self._pet_shown = not start_minimized
        self._quitting = False
        self._tray_toggle_action = None

        self.bridge = EventBridge()
        self.bridge.event.connect(self._on_worker_event)
        self.bridge.hotkey.connect(self._on_hotkey_pressed)

        self.pet = PetWidget(scale=clamp_pet_scale(self.cfg.get("pet_scale", 1.0)))
        self.pet.set_ragdoll_strength(self.cfg.get("ragdoll_strength", 1.0))
        self.input = InputPanel()
        self.input.set_web_search_enabled(
            parse_bool_setting(self.cfg.get("web_search", DEFAULT_CONFIG["web_search"]))
        )
        self.bubble = Bubble(self.pet)
        self.bubble.set_answer_font_size(
            self.cfg.get("answer_font_size", ANSWER_FONT_DEFAULT)
        )

        self.pet.clicked.connect(self.open_input)
        self.pet.moved.connect(self.bubble.reposition)
        self.pet.drag_finished.connect(self._on_drag_finished)
        self.pet.menu_requested.connect(self._show_pet_menu)
        self.input.submitted.connect(self.ask)
        self.input.web_search_toggled.connect(self._on_web_search_toggled)
        self.input.cancelled.connect(self._on_input_cancelled)
        self.bubble.dismissed.connect(self._on_bubble_dismissed)

        self._restore_position()
        if not start_minimized:
            self.pet.show()
            self.pet.play_entrance()

        self._build_tray()
        self._apply_hotkey_from_config(notify=False)

        # Vigila config.json para aplicar al vuelo los cambios de atajo.
        self._config_stamp = self._file_stamp()
        self._config_timer = QTimer(self)
        self._config_timer.setInterval(self.CONFIG_POLL_MS)
        self._config_timer.timeout.connect(self._check_config_changes)
        self._config_timer.start()

        # Un clic fuera del personaje (en el escritorio u otra app) la minimiza.
        # Se sondean los botones del ratón porque los clics fuera de la mascota no
        # llegan a Qt: la ventana es transparente a los clics fuera de su máscara.
        self._mouse_was_down = _mouse_button_down()
        self._outside_click_timer = QTimer(self)
        self._outside_click_timer.setInterval(self.OUTSIDE_CLICK_POLL_MS)
        self._outside_click_timer.timeout.connect(self._poll_outside_click)
        if not start_minimized:
            self._outside_click_timer.start()

    # -- posición ---------------------------------------------------------------- #

    def _restore_position(self) -> None:
        target: QPoint | None = None
        saved = self.cfg.get("pet_pos")
        if isinstance(saved, (list, tuple)) and len(saved) == 2:
            try:
                x, y = int(saved[0]), int(saved[1])
                rect = QRect(x, y, self.pet.width(), self.pet.height())
                if any(
                    screen.availableGeometry().intersects(rect)
                    for screen in QApplication.screens()
                ):
                    target = QPoint(x, y)
            except (TypeError, ValueError):
                target = None
        if target is None:
            avail = QApplication.primaryScreen().availableGeometry()
            target = QPoint(
                avail.right() - self.pet.width() - 24,
                avail.bottom() - self.pet.height() - 24,
            )
        self.pet.move(target)

    def _on_drag_finished(self, pos: QPoint) -> None:
        cfg = load_config()
        cfg["pet_pos"] = [pos.x(), pos.y()]
        save_config(cfg)

    # -- configuración en vivo (atajo global) ------------------------------------ #

    def _sync_web_search_switch(self, cfg: dict[str, Any]) -> None:
        self.input.set_web_search_enabled(
            parse_bool_setting(cfg.get("web_search", DEFAULT_CONFIG["web_search"]))
        )

    def _on_web_search_toggled(self, enabled: bool) -> None:
        """El interruptor «Web» de la caja guarda su estado en config.json."""
        cfg = load_config()
        cfg["web_search"] = bool(enabled)
        save_config(cfg)
        self.cfg = cfg
        self._config_stamp = self._file_stamp()
        log(
            "Búsqueda web "
            + ("activada" if enabled else "desactivada")
            + " desde la caja de pregunta."
        )

    def _file_stamp(self) -> tuple[int, int] | None:
        try:
            info = CONFIG_PATH.stat()
            return (info.st_mtime_ns, info.st_size)
        except OSError:
            return None

    def _apply_settings_values(
        self, scale: Any, ragdoll_strength: Any, answer_font_size: Any
    ) -> None:
        """Aplica en caliente los ajustes visuales (tamaño, ragdoll y letra)."""
        self.pet.set_pet_scale(clamp_pet_scale(scale, default=self.pet.pet_scale))
        self.pet.set_ragdoll_strength(
            clamp_ragdoll_strength(
                ragdoll_strength, default=self.pet.ragdoll_strength
            )
        )
        self.bubble.set_answer_font_size(
            clamp_answer_font_size(
                answer_font_size, default=self.bubble.answer_font_size
            )
        )

    def _any_dialog_open(self) -> bool:
        """True si hay un diálogo modal propio abierto (ajustes o bienvenida)."""
        return (
            self._hotkey_dialog_open
            or self._hotkey_dialog_opening
            or self._key_dialog_open
        )

    def _on_hotkey_pressed(self) -> None:
        """El atajo global alterna entre llamar a Chispa y minimizarla.

        Con la caja de pregunta cerrada (o Chispa oculta) la llama: la muestra
        con su entrada y abre la caja. Con la caja ya abierta, la minimiza con
        el desvanecimiento y cierra la caja y la burbuja.
        """
        if self._quitting or self._any_dialog_open():
            return
        if self.input.isVisible():
            self.hide_pet()
        else:
            self.open_input()

    def _check_config_changes(self) -> None:
        if self._any_dialog_open():
            # Mientras los ajustes están abiertos se está previsualizando y no
            # se debe pisar el resultado con lo que aún hay en config.json.
            return
        stamp = self._file_stamp()
        if stamp == self._config_stamp:
            return
        self._config_stamp = stamp
        cfg = load_config()
        self.cfg = cfg
        self._apply_settings_values(
            cfg.get("pet_scale", 1.0),
            cfg.get("ragdoll_strength", 1.0),
            cfg.get("answer_font_size", ANSWER_FONT_DEFAULT),
        )
        self._sync_web_search_switch(cfg)
        combo = normalize_hotkey(cfg.get("hotkey"))
        if combo == self._hotkey_registered:
            return
        if self._apply_hotkey(combo, notify=True):
            if combo:
                pretty = pretty_hotkey(combo)
                self._notify(
                    f"Atajo actualizado: {pretty} (llama o minimiza a Chispa)."
                )
            else:
                self._notify("Atajo global desactivado. Puedes preguntar con clic en Chispa.")

    # -- bandeja y atajo global ---------------------------------------------------- #

    def _notify(self, message: str, msec: int = 4000) -> None:
        try:
            self.tray.showMessage("Chispa", message, self.icon, msec)
        except Exception:
            pass

    def _populate_menu(self, menu: QMenu, track_toggle: bool = False) -> None:
        ask_action = menu.addAction("Preguntar…")
        ask_action.triggered.connect(self.open_input)
        toggle_action = menu.addAction(
            "Ocultar a Chispa" if self._pet_shown else "Mostrar a Chispa"
        )
        toggle_action.triggered.connect(self.toggle_pet)
        if track_toggle:
            self._tray_toggle_action = toggle_action
        settings_action = menu.addAction("Ajustes…")
        settings_action.triggered.connect(self._request_hotkey_dialog)
        # Alias oculto del nombre anterior (compatibilidad con atajos/automatizaciones).
        legacy_settings = menu.addAction("Cambiar atajo…")
        legacy_settings.triggered.connect(self._request_hotkey_dialog)
        legacy_settings.setVisible(False)
        new_action = menu.addAction("Nueva conversación")
        new_action.triggered.connect(self.new_conversation)
        menu.addSeparator()
        quit_action = menu.addAction("Salir")
        quit_action.triggered.connect(self.quit)

    def _sync_pet_toggle_action(self) -> None:
        action = self._tray_toggle_action
        if action is None:
            return
        try:
            action.setText("Ocultar a Chispa" if self._pet_shown else "Mostrar a Chispa")
        except RuntimeError:
            self._tray_toggle_action = None

    def toggle_pet(self) -> None:
        """Comando Mostrar/Ocultar: entrada y salida con el desvanecimiento."""
        if self._quitting:
            return
        if self._pet_shown:
            self.hide_pet()
        else:
            self.show_pet()

    def hide_pet(self) -> None:
        if not self._pet_shown:
            return
        self._pet_shown = False
        self._outside_click_timer.stop()
        self._sync_pet_toggle_action()
        self._bubble_dismissed = True
        self._bubble_restore = False
        self.input.hide()
        self.bubble.hide()
        if self.pet.isVisible():
            self.pet.play_exit()  # al terminar el desvanecimiento se oculta sola

    def show_pet(self) -> None:
        if self._quitting:
            return
        if self._pet_shown and self.pet.isVisible():
            return
        self._pet_shown = True
        self._sync_pet_toggle_action()
        self.pet.show()
        self.pet.raise_()
        self.pet.play_entrance()
        self._mouse_was_down = _mouse_button_down()
        self._outside_click_timer.start()

    # -- clic fuera del personaje --------------------------------------------- #

    def _point_is_own_ui(self, global_pos: QPoint) -> bool:
        """True si el punto cae sobre Chispa o sobre una ventana propia visible."""
        if self.pet.isVisible():
            local = self.pet.mapFromGlobal(global_pos)
            if self.pet.rect().contains(local) and self.pet.mask().contains(local):
                return True
        for widget in QApplication.topLevelWidgets():
            if widget is self.pet or not widget.isVisible():
                continue
            if widget.geometry().contains(global_pos):
                return True
        popup = QApplication.activePopupWidget()
        if popup is not None and popup.isVisible():
            if popup.geometry().contains(global_pos):
                return True
        try:
            tray_geom = self.tray.geometry()
            if (
                tray_geom.isValid()
                and not tray_geom.isEmpty()
                and tray_geom.adjusted(-6, -6, 6, 6).contains(global_pos)
            ):
                return True
        except Exception:
            pass
        return False

    def _poll_outside_click(self) -> None:
        down = _mouse_button_down()
        was_down = self._mouse_was_down
        self._mouse_was_down = down
        if not down or was_down:
            return
        if not self._pet_shown or self._quitting or not self.pet.isVisible():
            return
        if self._any_dialog_open():
            return
        if self._point_is_own_ui(QCursor.pos()):
            return
        self.hide_pet()

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(self.icon, self)
        self.tray.setToolTip("Chispa · mascota de búsqueda")
        menu = QMenu()
        self._tray_menu = menu
        self._populate_menu(menu, track_toggle=True)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.open_input()

    def _apply_hotkey_from_config(self, notify: bool) -> bool:
        return self._apply_hotkey(normalize_hotkey(self.cfg.get("hotkey")), notify=notify)

    def _remove_hotkey(self) -> None:
        remove, self._hotkey_remove = self._hotkey_remove, None
        if remove is not None:
            try:
                remove()
            except Exception as exc:
                log(f"No se pudo quitar el atajo anterior: {exc}")

    def _apply_hotkey(self, combo: str, notify: bool = True) -> bool:
        """Deja registrado exactamente `combo` (vacío = sin atajo global)."""
        combo = normalize_hotkey(combo)
        error = hotkey_error(combo)
        if error is not None:
            log(f"Atajo no válido '{combo}': {error}")
            if notify:
                self._notify(f"No pude usar el atajo «{pretty_hotkey(combo)}»: {error}")
            return False
        if combo == self._hotkey_registered and (not combo or self._hotkey_remove is not None):
            self._sync_tooltip()
            return True

        previous = self._hotkey_registered if self._hotkey_remove is not None else ""
        self._remove_hotkey()

        if not combo:
            self._hotkey_registered = ""
            self._sync_tooltip()
            return True
        try:
            import keyboard

            remove = keyboard.add_hotkey(combo, self._on_hotkey)
        except Exception as exc:
            log(f"No se pudo registrar el atajo global '{combo}': {exc}")
            # Si falla el nuevo, intenta dejar activo el anterior.
            if previous:
                try:
                    import keyboard

                    self._hotkey_remove = keyboard.add_hotkey(previous, self._on_hotkey)
                    self._hotkey_registered = previous
                except Exception:
                    self._hotkey_registered = ""
            if notify:
                self._notify(f"No pude registrar el atajo «{pretty_hotkey(combo)}»: {exc}")
            self._sync_tooltip()
            return False

        self._hotkey_remove = remove
        self._hotkey_registered = combo
        self._sync_tooltip()
        log(f"Atajo global activo: {combo}")
        return True

    def _sync_tooltip(self) -> None:
        if self._hotkey_registered:
            self.pet.setToolTip(
                f"Chispa · {pretty_hotkey(self._hotkey_registered)} para llamar u ocultar "
                "· clic aquí para preguntar"
            )
        else:
            self.pet.setToolTip("Chispa · haz clic aquí para preguntar")

    def _on_hotkey(self) -> None:
        # Se ejecuta en el hilo de `keyboard`; la señal llega al hilo de Qt.
        if self._hotkey_suspended:
            return
        self.bridge.hotkey.emit()

    def _request_hotkey_dialog(self, *_args: object) -> None:
        """Pide abrir el diálogo de atajo cuando el menú ya se haya cerrado.

        Abrir un diálogo modal desde el `triggered` de un menú (sobre todo el
        de la bandeja) puede dejar el menú con el agarre del ratón o impedir
        que el diálogo reciba el teclado; por eso se espera un instante.
        """
        if self._quitting or self._any_dialog_open():
            return
        self._hotkey_dialog_opening = True
        QTimer.singleShot(120, self._open_hotkey_dialog_deferred)

    def _open_hotkey_dialog_deferred(self) -> None:
        self._hotkey_dialog_opening = False
        self.open_hotkey_dialog()

    def _apply_startup_setting(self, enabled: bool) -> None:
        """Escribe (o borra) la entrada de Chispa en el arranque de Windows."""
        set_windows_startup(bool(enabled))

    def open_hotkey_dialog(self) -> None:
        """Abre los ajustes de Chispa: clave de API, atajo, controles e inicio.

        Los cambios de los controles se previsualizan en vivo; si se cancela se
        restauran. El atajo se registra, el inicio automático se aplica en el
        Registro de Windows y los ajustes (incluida la clave de API) se guardan
        solo al aceptar.
        """
        if self._quitting or self._any_dialog_open():
            return
        self._hotkey_dialog_open = True
        self._hotkey_dialog_opening = False
        self._hotkey_suspended = True
        originals = (
            self.pet.pet_scale,
            self.pet.ragdoll_strength,
            self.bubble.answer_font_size,
        )
        startup_before = windows_startup_enabled()
        api_key_before = str(load_config().get("api_key") or "").strip()
        startup_changed = False
        try:
            dialog = HotkeyDialog(
                self._hotkey_registered,
                self.pet,
                pet_scale=originals[0],
                ragdoll_strength=originals[1],
                answer_font_size=originals[2],
                start_with_windows=startup_before,
                apply_startup=self._apply_startup_setting,
                api_key=api_key_before,
            )
            dialog.preview_changed.connect(self._apply_settings_values)
            dialog.place_near(self.pet.anchor_rect())
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self._apply_settings_values(*originals)
                return
            combo = dialog.hotkey()
            scale = dialog.pet_scale()
            ragdoll = dialog.ragdoll_strength()
            font_size = dialog.answer_font_size()
            startup_changed = dialog.start_with_windows() != startup_before
            startup_enabled = dialog.start_with_windows()
            api_key = dialog.api_key()
        finally:
            self._hotkey_suspended = False
            self._hotkey_dialog_open = False
        if self._quitting:
            return
        self._apply_settings_values(scale, ragdoll, font_size)
        # Primero se registra el nuevo atajo; solo si funciona se guarda, para
        # no dejar config.json con un atajo que no se pudo activar. El inicio
        # automático ya se aplicó al pulsar Guardar en el diálogo; si el atajo
        # falla, se revierte también.
        if not self._apply_hotkey(combo, notify=True):
            self._apply_settings_values(*originals)
            if startup_changed:
                try:
                    set_windows_startup(startup_before)
                except Exception as exc:
                    log(f"No se pudo revertir el inicio automático: {exc}")
            return
        cfg = load_config()
        cfg["api_key"] = api_key
        cfg["hotkey"] = combo
        cfg["pet_scale"] = self.pet.pet_scale
        cfg["ragdoll_strength"] = self.pet.ragdoll_strength
        cfg["answer_font_size"] = self.bubble.answer_font_size
        cfg["start_with_windows"] = startup_enabled
        save_config(cfg)
        self.cfg = cfg
        self._config_stamp = self._file_stamp()
        if api_key != api_key_before:
            log("Clave de API actualizada desde Ajustes.")
        if combo:
            pretty = pretty_hotkey(combo)
            self._notify(
                f"Ajustes guardados. Atajo: {pretty} (llama o minimiza a Chispa)."
            )
        else:
            self._notify(
                "Ajustes guardados. Atajo global desactivado; pulsa Chispa para preguntar."
            )

    def prompt_api_key_if_needed(self) -> bool:
        """Pide la clave de API en el primer arranque si aún no hay ninguna.

        Se llama desde `main()` al iniciar con normalidad. No muestra nada si
        ya hay clave (en `config.json` o en el entorno), si Chispa arrancó
        minimizada (--startup) o si hay otro diálogo abierto. Devuelve True si
        el usuario guardó una clave nueva.
        """
        if (
            self._quitting
            or self._start_minimized
            or self._any_dialog_open()
        ):
            return False
        cfg = load_config()
        self.cfg = cfg
        if resolve_api_key(cfg):
            return False
        self._key_dialog_open = True
        dialog = None
        try:
            dialog = FirstRunKeyDialog(self.pet)
            dialog.place_near(self.pet.anchor_rect())
            if dialog.exec() != QDialog.DialogCode.Accepted:
                key = ""
            else:
                key = dialog.api_key()
        finally:
            if dialog is not None:
                dialog.deleteLater()
            self._key_dialog_open = False
        if self._quitting:
            return False
        if not key:
            log("Primer arranque: clave de API pospuesta por el usuario.")
            self._notify(
                "Añade tu clave de API cuando quieras en Ajustes → Clave de API.",
                6000,
            )
            return False
        cfg = load_config()
        cfg["api_key"] = key
        save_config(cfg)
        self.cfg = cfg
        self._config_stamp = self._file_stamp()
        log("Clave de API guardada desde el diálogo de bienvenida.")
        self._notify(
            "Clave de API guardada. Ya puedes preguntarme lo que quieras.", 4000
        )
        return True

    # -- interfaz ------------------------------------------------------------------ #

    def open_input(self) -> None:
        if self._quitting or self._any_dialog_open():
            return
        # Refleja en el interruptor cualquier edición manual de config.json.
        self.cfg = load_config()
        self._sync_web_search_switch(self.cfg)
        if not self._pet_shown:
            # Si estaba oculta, preguntar la vuelve a mostrar con su entrada.
            self.show_pet()
        if not self.input.isVisible():
            self._bubble_restore = self.bubble.isVisible()
            if self._bubble_restore:
                self.bubble.hide()
        self.input.open_near(self.pet.anchor_rect())

    def _on_input_cancelled(self) -> None:
        restore = self._bubble_restore
        self._bubble_restore = False
        if restore and not self.bubble.isVisible() and not self._bubble_dismissed:
            self.bubble.show()
            self.bubble.raise_()
            self.bubble.reposition()

    def _on_bubble_dismissed(self) -> None:
        self._bubble_dismissed = True

    def _show_pet_menu(self, global_pos: QPoint) -> None:
        menu = QMenu()
        self._populate_menu(menu)
        menu.exec(global_pos)

    def new_conversation(self) -> None:
        self._req_id += 1
        self.history.clear()
        self.pet.set_state("idle")
        self._bubble_dismissed = True
        self._bubble_restore = False
        self.bubble.hide()
        self.tray.showMessage(
            "Chispa", "Conversación reiniciada.", self.icon, 1500
        )

    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self._config_timer.stop()
        self._outside_click_timer.stop()
        self._remove_hotkey()
        self._pet_shown = False
        self._sync_pet_toggle_action()
        self.input.hide()
        self.bubble.hide()
        self.tray.hide()

        def finish() -> None:
            self.pet.hide()
            self.app.quit()

        # Con el personaje nuevo, "Salir" se despide con el desvanecimiento.
        if self.pet.isVisible():
            self.pet.play_exit(finish)
        else:
            finish()

    # -- preguntas y respuestas ------------------------------------------------------ #

    def ask(self, text: str, use_search: bool | None = None) -> None:
        """Pregunta a Chispa; `use_search` (si se indica) manda sobre web_search."""
        text = " ".join(text.split())
        if not text:
            return
        cfg = load_config()
        self.cfg = cfg
        api_key = resolve_api_key(cfg)

        self._req_id += 1
        req = self._req_id
        self._stream_parts = []
        self._bubble_dismissed = False
        self._bubble_restore = False

        self.pet.set_state("thinking")
        self.bubble.show_waiting()

        if not api_key:
            self.pet.set_state("idle")
            self.bubble.show_notice("Me falta la clave de Gemini 🔑", NO_KEY_HELP)
            return

        model = str(cfg.get("model") or DEFAULT_CONFIG["model"]).strip()
        model = model or str(DEFAULT_CONFIG["model"])
        try:
            max_turns = max(0, int(cfg.get("max_history_turns", 8)))
        except (TypeError, ValueError):
            max_turns = 8
        instruction = str(cfg.get("system_instruction") or DEFAULT_SYSTEM_INSTRUCTION)
        instruction = instruction.replace("{fecha}", datetime.now().strftime("%d/%m/%Y"))
        history_snapshot = list(self.history[-(2 * max_turns):]) if max_turns > 0 else []
        if use_search is None:
            use_search = parse_bool_setting(
                cfg.get("web_search", DEFAULT_CONFIG["web_search"])
            )
        else:
            use_search = bool(use_search)
        tavily_key = resolve_tavily_key(cfg)

        threading.Thread(
            target=_worker,
            args=(
                self.bridge,
                req,
                api_key,
                model,
                instruction,
                history_snapshot,
                text,
                max_turns,
                use_search,
                tavily_key,
            ),
            daemon=True,
            name=f"gemini-{req}",
        ).start()

    def _on_worker_event(self, req: int, kind: str, payload: object) -> None:
        if req != self._req_id or self._quitting:
            return

        if kind == "status":
            if not self._bubble_dismissed and not self._stream_parts:
                self.bubble.show_waiting(str(payload))
            return

        if kind == "chunk":
            self._stream_parts.append(str(payload))
            if self.pet.state != "talking":
                self.pet.set_state("talking")
            if not self._bubble_dismissed:
                self.bubble.show_stream("".join(self._stream_parts))

        elif kind == "done":
            data = payload if isinstance(payload, dict) else {}
            text = str(data.get("text") or "").strip()
            sources = [
                (str(item.get("title") or ""), str(item.get("uri") or ""))
                for item in (data.get("sources") or [])
                if isinstance(item, dict)
            ]
            max_turns = int(data.get("max_turns") or 0)
            self.pet.set_state("idle")

            if text:
                history = list(data.get("history") or []) + [
                    {"role": "model", "text": text}
                ]
                self.history = trim_history(history, max_turns)

            if not self._bubble_dismissed:
                if text:
                    display = text
                    warning = str(data.get("search_warning") or "").strip()
                    if warning:
                        display = f"{display}\n\n---\n\n*⚠️ {warning}*"
                    self.bubble.show_answer(display, sources)
                else:
                    self.bubble.show_notice(
                        "🤔 No obtuve respuesta",
                        "Gemini no devolvió texto; puede que la respuesta se haya "
                        "bloqueado o la pregunta se haya cortado. Prueba a reformularla.",
                    )

        elif kind == "error":
            self.pet.set_state("idle")
            if not self._bubble_dismissed:
                self.bubble.show_notice("⚠️ No pude responder", str(payload))


# --------------------------------------------------------------------------- #
# Arranque
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    start_minimized = STARTUP_FLAG in args
    args = [arg for arg in args if arg != STARTUP_FLAG]
    app = QApplication(args)
    app.setApplicationName("Gemini Pet")
    app.setQuitOnLastWindowClosed(False)
    icon = make_icon()
    app.setWindowIcon(icon)

    controller = PetController(app, icon, start_minimized=start_minimized)
    # Primer arranque sin clave: pídela antes de nada (no con --startup).
    prompt_key = getattr(controller, "prompt_api_key_if_needed", None)
    if prompt_key is not None:
        prompt_key()
    exit_code = app.exec()

    try:
        import keyboard

        keyboard.unhook_all_hotkeys()
    except Exception:
        pass
    del controller
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
