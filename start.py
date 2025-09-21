#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sd_wallpaper_gui.py  — Modernized dark-themed UI (full script)

Notes:
 - Functionality preserved from original script.
 - UI reorganized: left control column, center prompt/SD settings, right LM Studio area.
 - Bottom area: logs (expandable) and config (collapsible).
 - Uses a sleek dark stylesheet, rounded panels, icons from QStyle (no external assets).
 - Keep same requirements: Python 3.10+, pip install PyQt5 requests pillow
"""

import os
import sys
import json
import base64
import uuid
import random
import threading
import time
import subprocess
from datetime import datetime
from pathlib import Path
from io import BytesIO

import requests
from PIL import Image

from PyQt5 import QtCore, QtGui, QtWidgets

# ------------------------------
# Config / defaults (unchanged)
# ------------------------------
DEFAULT_WEBUI_URL = "http://127.0.0.1:7860"
DEFAULT_API_TXT2IMG = "/sdapi/v1/txt2img"
DEFAULT_OUTPUT_DIR = os.path.expanduser(os.path.join("~", "Pictures", "generated_wallpapers"))
DEFAULT_GENERATE_INTERVAL_MIN = 5  # minutes
DEFAULT_WIDTH = 1920
DEFAULT_HEIGHT = 1080
DEFAULT_STEPS = 28
DEFAULT_CFG = 7.0
DEFAULT_SAMPLER = "Euler a"

# LM Studio defaults
DEFAULT_LMS_URL = "http://127.0.0.1:1234"             # /v1/*
DEFAULT_LMS_MODEL = ""                                 # fill after fetching models
DEFAULT_LMS_TEMP = 0.7
DEFAULT_LMS_MAXTOK = 200
DEFAULT_LMS_SYSTEM = "You are a prompt writer. Return only a single Stable Diffusion prompt for a dark, minimal desktop wallpaper."

# Config defaults
DEFAULT_CONFIG_PATH = os.path.expanduser("~/.sd_wallpaper_gui_config.json")
CONFIG_PATH_SENTINEL = os.path.expanduser("~/.sd_wallpaper_gui_config_path")

# ------------------------------
# Simple prompt generator data (unchanged)
# ------------------------------
ADJECTIVES = [
    "moody", "ethereal", "nocturnal", "brooding", "enigmatic", "surreal",
    "mysterious", "velvety", "gloomy", "neon-tinged", "shadowed", "liminal"
]
COLORS = [
    "deep indigo", "teal highlights", "emerald accents", "crimson streaks",
    "electric purple", "sapphire glow", "amber rim light", "copper highlights"
]
SUBJECTS = [
    "lonely tower", "abstract geometry", "futuristic skyline", "foggy forest",
    "ancient cathedral silhouette", "minimal mountain ridge", "lone figure", "bioluminescent reef"
]
STYLES = [
    "digital painting", "cinematic photograph", "matte painting", "high-detailed concept art",
    "low-poly stylized", "photorealistic + cinematic lighting", "studio lighting photograph"
]
LIGHTING = [
    "dramatic rim light", "soft moonlight", "subtle volumetric fog", "low-key lighting",
    "neon rim lights", "soft backlight", "crescent-lit shadows"
]
COMPOSITION = [
    "space for desktop icons", "minimal centered composition", "asymmetric negative space",
    "wide panoramic composition", "rule-of-thirds composition"
]
FOCUSES = [
    "ultra-detailed textures", "soft gradients", "subtle film grain", "fine detail in shadows",
    "bokeh highlights", "gossamer mist"
]

DARK_THEME_PREFIX = "Dark theme, low-key lighting, moody, minimal UI clutter, negative space for icons,"
NEGATIVE_PROMPT_DEFAULT = "text, watermark, signature, lowres, deformed, ugly, bad anatomy"

PROMPT_SRC_BUILTIN = "Built-in"
PROMPT_SRC_HTTP = "HTTP API"
PROMPT_SRC_LMS = "LM Studio"

# ------------------------------
# Utility helpers (unchanged)
# ------------------------------
def random_choice_from_list(lst):
    return random.choice(lst) if lst else ""

def generate_builtin_prompt():
    adj = random_choice_from_list(ADJECTIVES)
    col = random_choice_from_list(COLORS)
    subj = random_choice_from_list(SUBJECTS)
    style = random_choice_from_list(STYLES)
    light = random_choice_from_list(LIGHTING)
    comp = random_choice_from_list(COMPOSITION)
    focus = random_choice_from_list(FOCUSES)

    components = [
        DARK_THEME_PREFIX,
        f"{adj}, {col}, {light}",
        f"subject: {subj}",
        f"style: {style}",
        comp,
        focus,
        "ultra HD, 16:9, cinematic, highly detailed"
    ]
    prompt = ", ".join([c for c in components if c])
    return prompt

def safe_filename(prefix="wallpaper", ext=".png"):
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{ts}_{uuid.uuid4().hex[:6]}{ext}"

def save_b64_image_to_file(b64data, outpath):
    if isinstance(b64data, str) and b64data.startswith("data:"):
        b64data = b64data.split(",", 1)[1]
    image_bytes = base64.b64decode(b64data)
    im = Image.open(BytesIO(image_bytes)).convert("RGBA")
    im.save(outpath, format="PNG")
    return outpath

# ------------------------------
# Worker signals (unchanged)
# ------------------------------
class WorkerSignals(QtCore.QObject):
    finished = QtCore.pyqtSignal(object)
    error = QtCore.pyqtSignal(str)
    progress = QtCore.pyqtSignal(str)

# ------------------------------
# SD WebUI generation worker (unchanged)
# ------------------------------
class APIGenerateWorker(QtCore.QRunnable):
    def __init__(self, api_url, payload, outdir, filename_prefix="wallpaper"):
        super().__init__()
        self.signals = WorkerSignals()
        self.api_url = api_url
        self.payload = payload
        self.outdir = outdir
        self.filename_prefix = filename_prefix

    def run(self):
        try:
            self.signals.progress.emit("Posting to SD API...")
            r = requests.post(self.api_url, json=self.payload, timeout=600)
            r.raise_for_status()
            j = r.json()
            imgs = j.get("images", []) if isinstance(j, dict) else []
            if not imgs:
                self.signals.error.emit("No images returned, response: " + str(j))
                self.signals.finished.emit({"success": False, "error": "no images returned", "prompt": self.payload.get("prompt")})
                return
            outname = safe_filename(prefix=self.filename_prefix)
            outpath = os.path.join(self.outdir, outname)
            save_b64_image_to_file(imgs[0], outpath)
            self.signals.progress.emit(f"Saved image to {outpath}")
            self.signals.finished.emit({"success": True, "path": outpath, "prompt": self.payload.get("prompt")})
        except Exception as e:
            self.signals.error.emit(str(e))
            self.signals.finished.emit({"success": False, "error": str(e), "prompt": self.payload.get("prompt")})

# ------------------------------
# Process reader thread (unchanged)
# ------------------------------
class ServerProcessReader(QtCore.QThread):
    line = QtCore.pyqtSignal(str)
    finished = QtCore.pyqtSignal(int)

    def __init__(self, popen):
        super().__init__(parent=None)
        self.p = popen
        self._running = True

    def run(self):
        try:
            while self._running:
                line = self.p.stdout.readline()
                if not line:
                    break
                text = line.decode(errors="replace").rstrip()
                self.line.emit(text)
            rc = self.p.poll()
            if rc is None:
                rc = self.p.wait()
            self.finished.emit(rc)
        except Exception as e:
            self.line.emit(f"[server reader error] {e}")
            self.finished.emit(-1)

    def stop(self):
        self._running = False

# ------------------------------
# Generic process manager (unchanged)
# ------------------------------
class ServerManager(QtCore.QObject):
    stdout_line = QtCore.pyqtSignal(str)
    started = QtCore.pyqtSignal()
    stopped = QtCore.pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self.proc = None
        self.reader = None

    def is_running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, start_cmd, working_dir=None, env=None, shell=True):
        if self.is_running():
            self.stdout_line.emit("[Server already running]")
            return
        try:
            args = start_cmd if isinstance(start_cmd, (str, bytes)) else list(start_cmd)
            self.proc = subprocess.Popen(
                args,
                cwd=working_dir,
                shell=shell,  # Windows .bat/.exe friendly
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=(env or os.environ.copy()),
            )
        except Exception as e:
            self.stdout_line.emit(f"[Failed to start process] {e}")
            self.proc = None
            return
        self.reader = ServerProcessReader(self.proc)
        self.reader.line.connect(self.stdout_line.emit)
        self.reader.finished.connect(self._on_process_finished)
        self.reader.start()
        self.started.emit()
        self.stdout_line.emit("[Server started]")

    def stop(self):
        if not self.is_running():
            self.stdout_line.emit("[Server not running]")
            return
        try:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        except Exception as e:
            self.stdout_line.emit(f"[Error stopping server] {e}")
        finally:
            if self.reader:
                self.reader.stop()
            rc = self.proc.poll()
            self.stopped.emit(rc if rc is not None else -1)
            self.proc = None

    def _on_process_finished(self, rc):
        self.stdout_line.emit(f"[Server exited with code {rc}]")
        self.proc = None
        self.stopped.emit(rc)

# ------------------------------
# Config manager (unchanged)
# ------------------------------
class ConfigManager:
    def __init__(self, path: str = DEFAULT_CONFIG_PATH):
        self.path = path

    def load(self) -> dict:
        try:
            if os.path.isfile(self.path):
                with open(self.path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def save(self, data: dict):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            raise RuntimeError(f"Failed to save config: {e}")

# ------------------------------
# LM Studio Manager (unchanged)
# ------------------------------
class LMStudioManager(QtCore.QObject):
    stdout_line = QtCore.pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.proc_mgr = ServerManager()
        self.proc_mgr.stdout_line.connect(self.stdout_line.emit)

    def start(self, cmd: str, cwd: str = None):
        if not cmd:
            self.stdout_line.emit("[LMStudio] No start command configured.")
            return
        self.stdout_line.emit(f"[LMStudio] Starting with command: {cmd}")
        self.proc_mgr.start(cmd, working_dir=cwd, shell=True)

    def stop(self):
        self.stdout_line.emit("[LMStudio] Stopping...")
        self.proc_mgr.stop()

    def is_running(self) -> bool:
        return self.proc_mgr.is_running()

    def wait_for_ready(self, base_url: str, timeout: int = 120) -> bool:
        url = base_url.rstrip("/") + "/v1/models"
        start = time.time()
        self.stdout_line.emit("[LMStudio] Waiting for API to become ready...")
        while time.time() - start < timeout:
            try:
                r = requests.get(url, timeout=3)
                if r.status_code == 200:
                    self.stdout_line.emit("[LMStudio] API ready.")
                    return True
            except Exception:
                pass
            time.sleep(1.5)
        self.stdout_line.emit("[LMStudio] Timed out waiting for API.")
        return False

    def list_models(self, base_url: str) -> list:
        try:
            r = requests.get(base_url.rstrip("/") + "/v1/models", timeout=10)
            r.raise_for_status()
            j = r.json()
            data = j.get("data", []) if isinstance(j, dict) else []
            models = []
            for item in data:
                mid = item.get("id") or item.get("name") or ""
                if mid:
                    models.append(mid)
            return models
        except Exception as e:
            self.stdout_line.emit(f"[LMStudio] list_models error: {e}")
            return []

    def chat_prompt(self, base_url: str, model: str, system: str, temperature: float, max_tokens: int, width: int, height: int) -> str:
        url = base_url.rstrip("/") + "/v1/chat/completions"
        sys_msg = system or DEFAULT_LMS_SYSTEM
        user_msg = (
            "Write a single Stable Diffusion prompt for a dark, minimal desktop wallpaper.\n"
            f"Target resolution {width}x{height}. Include style, lighting, composition, and subject. "
            "Return only the prompt text; no markdown, no quotes, no extra commentary."
        )
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": user_msg},
            ],
            "temperature": float(temperature),
            "max_tokens": int(max_tokens),
            "stream": False
        }
        try:
            r = requests.post(url, json=payload, timeout=60)
            r.raise_for_status()
            j = r.json()
            choices = j.get("choices", [])
            if choices and "message" in choices[0]:
                content = choices[0]["message"].get("content", "").strip()
                return content or ""
            return ""
        except Exception as e:
            self.stdout_line.emit(f"[LMStudio] chat_prompt error: {e}")
            return ""

# ------------------------------
# Dark stylesheet + helpers
# ------------------------------
DARK_STYLESHEET = """
/* Overall app */
QWidget {
    background: qlineargradient(spread:pad, x1:0, y1:0, x2:1, y2:1, stop:0 #0f1113, stop:1 #141516);
    color: #E6E6E6;
    font-family: "Segoe UI", "Helvetica Neue", Arial;
    font-size: 11px;
}

/* Panels */
QFrame#panel {
    background: rgba(255,255,255,0.03);
    border-radius: 10px;
    border: 1px solid rgba(255,255,255,0.03);
}

/* Group titles */
QLabel.title {
    font-weight: 700;
    color: #FFFFFF;
    font-size: 12px;
}

/* Buttons */
QPushButton {
    background: qlineargradient(spread:pad, x1:0,y1:0,x2:0,y2:1, stop:0 rgba(255,255,255,0.03), stop:1 rgba(255,255,255,0.01));
    border: 1px solid rgba(255,255,255,0.06);
    padding: 6px 10px;
    border-radius: 8px;
}
QPushButton:hover { border: 1px solid rgba(255,255,255,0.12); transform: none; }
QPushButton:pressed { background: rgba(255,255,255,0.02); }

/* Emphasize primary actions */
QPushButton#primary {
    background: qlineargradient(spread:pad, x1:0,y1:0,x2:0,y2:1, stop:0 #2a6cff, stop:1 #1c4be6);
    color: white;
    border: none;
}
QPushButton#primary:hover { filter: brightness(1.06); }

/* Line edits & combo */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: rgba(0,0,0,0.25);
    border: 1px solid rgba(255,255,255,0.06);
    padding: 6px;
    border-radius: 6px;
}
QComboBox { padding-right: 20px; }

/* PlainTextEdit / Log */
QPlainTextEdit {
    background: rgba(0,0,0,0.35);
    border-radius: 8px;
    border: 1px solid rgba(255,255,255,0.04);
    padding: 8px;
    font-family: "Consolas", "Courier New", monospace;
    font-size: 11px;
}

/* Small metadata label */
QLabel.meta {
    color: rgba(230,230,230,0.6);
    font-size: 10px;
}

/* Splitter handle */
QSplitter::handle {
    background: transparent;
}

/* Tool buttons (icon-only) */
QToolButton {
    background: transparent;
    border: none;
    padding: 4px;
}
"""

def apply_dark_theme(app: QtWidgets.QApplication):
    app.setStyleSheet(DARK_STYLESHEET)
    # Optional: set application font hint to be slightly larger and modern
    f = app.font()
    f.setPointSize(10)
    app.setFont(f)

# ------------------------------
# Main window (reorganized + styled)
# ------------------------------
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SD Wallpaper Controller + LM Studio")
        self.resize(1240, 820)
        # Thread pool
        self.threadpool = QtCore.QThreadPool()

        # Managers
        self.sd_server = ServerManager()
        self.sd_server.stdout_line.connect(lambda s: self.append_log("[SD] " + s))
        self.sd_server.started.connect(lambda: self.append_log("[SD][Signal] server started"))
        self.sd_server.stopped.connect(lambda rc: self.append_log(f"[SD][Signal] server stopped (rc={rc})"))

        self.lms_mgr = LMStudioManager()
        self.lms_mgr.stdout_line.connect(lambda s: self.append_log(s))

        # timers
        self._check_timer_sd = QtCore.QTimer()
        self._check_timer_sd.setInterval(10_000)
        self._check_timer_sd.timeout.connect(self.check_sd_connection)

        self._check_timer_lms = QtCore.QTimer()
        self._check_timer_lms.setInterval(10_000)
        self._check_timer_lms.timeout.connect(self.check_lms_connection)

        self._autogen_timer = QtCore.QTimer()
        self._autogen_timer.timeout.connect(self.on_generate_now)

        # central widget is a splitter (left controls / right main)
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        main_layout = QtWidgets.QHBoxLayout(central)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # LEFT COLUMN: Status + Quick controls
        left_col = QtWidgets.QFrame()
        left_col.setObjectName("panel")
        left_layout = QtWidgets.QVBoxLayout(left_col)
        left_layout.setContentsMargins(12, 12, 12, 12)
        left_layout.setSpacing(12)

        # Title / app meta
        title_label = QtWidgets.QLabel("SD Wallpaper Controller")
        title_label.setObjectName("title_label")
        title_label.setProperty("class", "title")
        title_label.setStyleSheet("font-size:16px; font-weight:800; color: #FFFFFF;")
        left_layout.addWidget(title_label)
        subtitle = QtWidgets.QLabel("Dark wallpaper automation • WebUI + LM Studio")
        subtitle.setProperty("class", "meta")
        left_layout.addWidget(subtitle)

        # Status panel
        status_frame = QtWidgets.QFrame()
        status_frame.setObjectName("panel")
        sf_layout = QtWidgets.QVBoxLayout(status_frame)
        sf_layout.setContentsMargins(10, 8, 10, 8)
        sf_layout.setSpacing(8)
        sf_title = QtWidgets.QLabel("Service Status")
        sf_title.setProperty("class", "title")
        sf_layout.addWidget(sf_title)
        # SD status row
        sd_row = QtWidgets.QHBoxLayout()
        self.sd_indicator = QtWidgets.QLabel()
        self.sd_indicator.setFixedSize(14, 14)
        self._paint_indicator(self.sd_indicator, False)
        self.lbl_sd_status = QtWidgets.QLabel("SD: Not connected")
        self.lbl_sd_status.setProperty("class", "meta")
        sd_row.addWidget(self.sd_indicator)
        sd_row.addSpacing(6)
        sd_row.addWidget(self.lbl_sd_status)
        sd_row.addStretch()
        self.btn_sd_check = QtWidgets.QToolButton()
        self.btn_sd_check.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_BrowserReload))
        self.btn_sd_check.setToolTip("Check SD WebUI")
        self.btn_sd_check.clicked.connect(self.check_sd_connection)
        sd_row.addWidget(self.btn_sd_check)
        sf_layout.addLayout(sd_row)
        # LMStudio status row
        lms_row = QtWidgets.QHBoxLayout()
        self.lms_indicator = QtWidgets.QLabel()
        self.lms_indicator.setFixedSize(14, 14)
        self._paint_indicator(self.lms_indicator, False)
        self.lbl_lms_status = QtWidgets.QLabel("LM Studio: Not connected")
        self.lbl_lms_status.setProperty("class", "meta")
        lms_row.addWidget(self.lms_indicator)
        lms_row.addSpacing(6)
        lms_row.addWidget(self.lbl_lms_status)
        lms_row.addStretch()
        self.btn_lms_check = QtWidgets.QToolButton()
        self.btn_lms_check.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_BrowserReload))
        self.btn_lms_check.setToolTip("Check LM Studio")
        self.btn_lms_check.clicked.connect(self.check_lms_connection)
        lms_row.addWidget(self.btn_lms_check)
        sf_layout.addLayout(lms_row)
        left_layout.addWidget(status_frame)

        # Quick generate controls
        quick_frame = QtWidgets.QFrame()
        quick_frame.setObjectName("panel")
        qf_layout = QtWidgets.QVBoxLayout(quick_frame)
        qf_layout.setContentsMargins(10, 8, 10, 8)
        qf_layout.setSpacing(8)
        qf_title = QtWidgets.QLabel("Quick Generate")
        qf_title.setProperty("class", "title")
        qf_layout.addWidget(qf_title)
        # Output folder row
        of_row = QtWidgets.QHBoxLayout()
        self.input_outdir = QtWidgets.QLineEdit(DEFAULT_OUTPUT_DIR)
        of_row.addWidget(self.input_outdir)
        btn_browse_out = QtWidgets.QToolButton()
        btn_browse_out.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_DirOpenIcon))
        btn_browse_out.setToolTip("Browse output folder")
        btn_browse_out.clicked.connect(self.on_browse_output)
        of_row.addWidget(btn_browse_out)
        qf_layout.addLayout(of_row)
        # Interval + autogen
        interval_row = QtWidgets.QHBoxLayout()
        self.spin_interval = QtWidgets.QSpinBox()
        self.spin_interval.setRange(1, 1440)
        self.spin_interval.setValue(DEFAULT_GENERATE_INTERVAL_MIN)
        self.spin_interval.setToolTip("Interval in minutes")
        interval_row.addWidget(QtWidgets.QLabel("Interval (min)"))
        interval_row.addWidget(self.spin_interval)
        self.chk_autogen = QtWidgets.QCheckBox("Auto-generate")
        self.chk_autogen.stateChanged.connect(self.on_toggle_autogen)
        interval_row.addWidget(self.chk_autogen)
        qf_layout.addLayout(interval_row)
        # Generate button
        gen_row = QtWidgets.QHBoxLayout()
        self.btn_generate_now = QtWidgets.QPushButton("Generate Now")
        self.btn_generate_now.setObjectName("primary")
        self.btn_generate_now.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_MediaPlay))
        self.btn_generate_now.clicked.connect(self.on_generate_now)
        gen_row.addWidget(self.btn_generate_now)
        gen_row.addStretch()
        qf_layout.addLayout(gen_row)
        left_layout.addWidget(quick_frame)

        # SD server control group (compact)
        sd_ctrl_frame = QtWidgets.QFrame()
        sd_ctrl_frame.setObjectName("panel")
        sd_ctrl_layout = QtWidgets.QVBoxLayout(sd_ctrl_frame)
        sd_ctrl_layout.setContentsMargins(10, 10, 10, 10)
        sd_ctrl_layout.setSpacing(8)
        sd_ctrl_title = QtWidgets.QLabel("Stable Diffusion WebUI Controls")
        sd_ctrl_title.setProperty("class", "title")
        sd_ctrl_layout.addWidget(sd_ctrl_title)
        # URL
        sd_row2 = QtWidgets.QHBoxLayout()
        sd_row2.addWidget(QtWidgets.QLabel("WebUI URL"))
        self.input_api_url = QtWidgets.QLineEdit(DEFAULT_WEBUI_URL)
        sd_row2.addWidget(self.input_api_url)
        sd_ctrl_layout.addLayout(sd_row2)
        # Root and start/stop buttons
        sd_row3 = QtWidgets.QHBoxLayout()
        self.input_webui_root = QtWidgets.QLineEdit()
        self.input_webui_root.setPlaceholderText(r"C:\sd\stable-diffusion-webui  (folder with webui-user.bat or launch.py)")
        sd_row3.addWidget(self.input_webui_root)
        btn_browse_webui = QtWidgets.QToolButton()
        btn_browse_webui.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_DirOpenIcon))
        btn_browse_webui.clicked.connect(self.on_browse_webui_root)
        sd_row3.addWidget(btn_browse_webui)
        sd_ctrl_layout.addLayout(sd_row3)
        sd_row4 = QtWidgets.QHBoxLayout()
        self.btn_start_server = QtWidgets.QPushButton("Start WebUI")
        self.btn_start_server.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_MediaPlay))
        self.btn_start_server.clicked.connect(self.on_start_server)
        self.btn_stop_server = QtWidgets.QPushButton("Stop WebUI")
        self.btn_stop_server.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_MediaStop))
        self.btn_stop_server.clicked.connect(self.on_stop_server)
        sd_row4.addWidget(self.btn_start_server)
        sd_row4.addWidget(self.btn_stop_server)
        sd_ctrl_layout.addLayout(sd_row4)
        left_layout.addWidget(sd_ctrl_frame)

        left_layout.addStretch()

        # Bottom quick info (last)
        self.lbl_last = QtWidgets.QLabel("Last: none")
        self.lbl_last.setProperty("class", "meta")
        left_layout.addWidget(self.lbl_last)

        # RIGHT / MAIN: Splitter with center and right panels
        main_splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        main_splitter.setHandleWidth(1)

        # CENTER: Prompt & SD API options (large)
        center_panel = QtWidgets.QFrame()
        center_panel.setObjectName("panel")
        center_layout = QtWidgets.QVBoxLayout(center_panel)
        center_layout.setContentsMargins(12, 12, 12, 12)
        center_layout.setSpacing(10)

        center_title = QtWidgets.QLabel("Prompt & SD Generation Settings")
        center_title.setProperty("class", "title")
        center_layout.addWidget(center_title)

        # Use a grid for the sd params
        p_layout_widget = QtWidgets.QWidget()
        p_layout = QtWidgets.QGridLayout(p_layout_widget)
        p_layout.setHorizontalSpacing(12)
        p_layout.setVerticalSpacing(8)
        p_layout.setContentsMargins(0, 0, 0, 0)

        p_layout.addWidget(QtWidgets.QLabel("Prompt source:"), 0, 0)
        self.combo_prompt_src = QtWidgets.QComboBox()
        self.combo_prompt_src.addItems([PROMPT_SRC_BUILTIN, PROMPT_SRC_HTTP, PROMPT_SRC_LMS])
        self.combo_prompt_src.currentTextChanged.connect(self._on_prompt_src_changed)
        p_layout.addWidget(self.combo_prompt_src, 0, 1)

        p_layout.addWidget(QtWidgets.QLabel("Negative prompt:"), 1, 0)
        self.input_negative = QtWidgets.QLineEdit(NEGATIVE_PROMPT_DEFAULT)
        p_layout.addWidget(self.input_negative, 1, 1, 1, 3)

        p_layout.addWidget(QtWidgets.QLabel("Width:"), 2, 0)
        self.spin_width = QtWidgets.QSpinBox()
        self.spin_width.setRange(64, 4096)
        self.spin_width.setValue(DEFAULT_WIDTH)
        p_layout.addWidget(self.spin_width, 2, 1)

        p_layout.addWidget(QtWidgets.QLabel("Height:"), 2, 2)
        self.spin_height = QtWidgets.QSpinBox()
        self.spin_height.setRange(64, 4096)
        self.spin_height.setValue(DEFAULT_HEIGHT)
        p_layout.addWidget(self.spin_height, 2, 3)

        p_layout.addWidget(QtWidgets.QLabel("Steps:"), 3, 0)
        self.spin_steps = QtWidgets.QSpinBox()
        self.spin_steps.setRange(1, 150)
        self.spin_steps.setValue(DEFAULT_STEPS)
        p_layout.addWidget(self.spin_steps, 3, 1)

        p_layout.addWidget(QtWidgets.QLabel("CFG Scale:"), 3, 2)
        self.spin_cfg = QtWidgets.QDoubleSpinBox()
        self.spin_cfg.setRange(1.0, 30.0)
        self.spin_cfg.setDecimals(1)
        self.spin_cfg.setValue(DEFAULT_CFG)
        p_layout.addWidget(self.spin_cfg, 3, 3)

        p_layout.addWidget(QtWidgets.QLabel("Sampler:"), 4, 0)
        self.input_sampler = QtWidgets.QComboBox()
        self.input_sampler.addItems([DEFAULT_SAMPLER, "DPM++ 2M Karras", "PLMS", "Euler", "Euler a"])
        self.input_sampler.setCurrentText(DEFAULT_SAMPLER)
        p_layout.addWidget(self.input_sampler, 4, 1)

        p_layout.addWidget(QtWidgets.QLabel("External prompt API (HTTP):"), 5, 0)
        self.input_prompt_api = QtWidgets.QLineEdit()
        self.input_prompt_api.setPlaceholderText("http://127.0.0.1:8080/generate_prompt  (POST -> returns JSON {'prompt': '...'} or plain text)")
        p_layout.addWidget(self.input_prompt_api, 5, 1, 1, 3)

        # add the grid to center layout
        center_layout.addWidget(p_layout_widget)

        # Prompt preview & quick controls
        preview_frame = QtWidgets.QFrame()
        preview_frame.setObjectName("panel")
        pf_layout = QtWidgets.QVBoxLayout(preview_frame)
        pf_layout.setContentsMargins(8, 8, 8, 8)
        pf_layout.setSpacing(6)
        pf_title = QtWidgets.QLabel("Prompt Preview")
        pf_title.setProperty("class", "title")
        pf_layout.addWidget(pf_title)
        self.prompt_preview = QtWidgets.QPlainTextEdit()
        self.prompt_preview.setReadOnly(True)
        self.prompt_preview.setMaximumBlockCount(12)
        pf_layout.addWidget(self.prompt_preview)
        # preview buttons
        preview_btn_row = QtWidgets.QHBoxLayout()
        self.btn_gen_preview = QtWidgets.QPushButton("Refresh Prompt")
        self.btn_gen_preview.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_BrowserReload))
        self.btn_gen_preview.clicked.connect(self._refresh_prompt_preview)
        preview_btn_row.addWidget(self.btn_gen_preview)
        preview_btn_row.addStretch()
        # generate sample + clipboard
        self.btn_copy_prompt = QtWidgets.QPushButton("Copy Prompt")
        self.btn_copy_prompt.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_DialogSaveButton))
        self.btn_copy_prompt.clicked.connect(self._copy_prompt_to_clipboard)
        preview_btn_row.addWidget(self.btn_copy_prompt)
        pf_layout.addLayout(preview_btn_row)
        center_layout.addWidget(preview_frame)

        # Add center to splitter
        main_splitter.addWidget(center_panel)

        # RIGHT: LM Studio + Config (vertical)
        right_panel = QtWidgets.QFrame()
        right_panel.setObjectName("panel")
        right_layout = QtWidgets.QVBoxLayout(right_panel)
        right_layout.setContentsMargins(12, 12, 12, 12)
        right_layout.setSpacing(10)

        right_title = QtWidgets.QLabel("LM Studio")
        right_title.setProperty("class", "title")
        right_layout.addWidget(right_title)

        # LM Studio controls (compact)
        lms_ctrl = QtWidgets.QFrame()
        lms_ctrl.setObjectName("panel")
        lms_grid = QtWidgets.QGridLayout(lms_ctrl)
        lms_grid.setContentsMargins(8, 8, 8, 8)
        lms_grid.setHorizontalSpacing(8)
        lms_grid.setVerticalSpacing(6)

        self.chk_enable_lms = QtWidgets.QCheckBox("Enable LM Studio for prompt generation")
        lms_grid.addWidget(self.chk_enable_lms, 0, 0, 1, 4)

        lms_grid.addWidget(QtWidgets.QLabel("LM Studio URL:"), 1, 0)
        self.input_lms_url = QtWidgets.QLineEdit(DEFAULT_LMS_URL)
        lms_grid.addWidget(self.input_lms_url, 1, 1, 1, 3)

        lms_grid.addWidget(QtWidgets.QLabel("Start Command:"), 2, 0)
        self.input_lms_cmd = QtWidgets.QLineEdit()
        self.input_lms_cmd.setPlaceholderText(r'Example: "C:\Program Files\LM Studio\LM Studio.exe" --server --port 1234')
        lms_grid.addWidget(self.input_lms_cmd, 2, 1, 1, 2)
        self.btn_browse_lms = QtWidgets.QToolButton()
        self.btn_browse_lms.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_DirOpenIcon))
        self.btn_browse_lms.clicked.connect(self.on_browse_lms_exe)
        lms_grid.addWidget(self.btn_browse_lms, 2, 3)

        self.btn_lms_start = QtWidgets.QPushButton("Start LM Studio")
        self.btn_lms_start.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_MediaPlay))
        self.btn_lms_start.clicked.connect(self.on_lms_start)
        self.btn_lms_stop = QtWidgets.QPushButton("Stop LM Studio")
        self.btn_lms_stop.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_MediaStop))
        self.btn_lms_stop.clicked.connect(self.on_lms_stop)
        lms_grid.addWidget(self.btn_lms_start, 3, 2)
        lms_grid.addWidget(self.btn_lms_stop, 3, 3)

        lms_grid.addWidget(QtWidgets.QLabel("Model:"), 4, 0)
        self.input_lms_model = QtWidgets.QComboBox()
        self.input_lms_model.setEditable(True)
        lms_grid.addWidget(self.input_lms_model, 4, 1, 1, 2)
        self.btn_lms_models = QtWidgets.QPushButton("Fetch Models")
        self.btn_lms_models.clicked.connect(self.on_lms_fetch_models)
        lms_grid.addWidget(self.btn_lms_models, 4, 3)

        lms_grid.addWidget(QtWidgets.QLabel("Temperature:"), 5, 0)
        self.spin_lms_temp = QtWidgets.QDoubleSpinBox()
        self.spin_lms_temp.setDecimals(2)
        self.spin_lms_temp.setRange(0.0, 2.0)
        self.spin_lms_temp.setValue(DEFAULT_LMS_TEMP)
        lms_grid.addWidget(self.spin_lms_temp, 5, 1)

        lms_grid.addWidget(QtWidgets.QLabel("Max Tokens:"), 5, 2)
        self.spin_lms_maxtok = QtWidgets.QSpinBox()
        self.spin_lms_maxtok.setRange(16, 4096)
        self.spin_lms_maxtok.setValue(DEFAULT_LMS_MAXTOK)
        lms_grid.addWidget(self.spin_lms_maxtok, 5, 3)

        lms_grid.addWidget(QtWidgets.QLabel("System Prompt:"), 6, 0)
        self.input_lms_system = QtWidgets.QLineEdit(DEFAULT_LMS_SYSTEM)
        lms_grid.addWidget(self.input_lms_system, 6, 1, 1, 3)

        right_layout.addWidget(lms_ctrl)

        # Config area (collapsible)
        cfg_frame = QtWidgets.QFrame()
        cfg_frame.setObjectName("panel")
        cfg_layout = QtWidgets.QGridLayout(cfg_frame)
        cfg_layout.setContentsMargins(8, 8, 8, 8)
        cfg_layout.setHorizontalSpacing(8)
        cfg_layout.setVerticalSpacing(6)

        cfg_layout.addWidget(QtWidgets.QLabel("Config file:"), 0, 0)
        self.input_cfg_path = QtWidgets.QLineEdit(DEFAULT_CONFIG_PATH)
        cfg_layout.addWidget(self.input_cfg_path, 0, 1, 1, 2)
        self.btn_cfg_browse = QtWidgets.QToolButton()
        self.btn_cfg_browse.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_DialogOpenButton))
        self.btn_cfg_browse.clicked.connect(self.on_browse_config)
        cfg_layout.addWidget(self.btn_cfg_browse, 0, 3)

        self.btn_cfg_load = QtWidgets.QPushButton("Load Config")
        self.btn_cfg_save = QtWidgets.QPushButton("Save Config")
        self.btn_cfg_load.clicked.connect(self.on_load_config_clicked)
        self.btn_cfg_save.clicked.connect(self.on_save_config_clicked)
        cfg_layout.addWidget(self.btn_cfg_load, 1, 2)
        cfg_layout.addWidget(self.btn_cfg_save, 1, 3)

        right_layout.addWidget(cfg_frame)

        right_layout.addStretch()

        # LOGS: bottom area across whole width (put into a vertical splitter so user can resize)
        bottom_splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        bottom_splitter.setHandleWidth(6)
        # top of bottom_splitter is the main_splitter with panels
        top_holder = QtWidgets.QWidget()
        top_holder_layout = QtWidgets.QHBoxLayout(top_holder)
        top_holder_layout.setContentsMargins(0, 0, 0, 0)
        top_holder_layout.addWidget(main_splitter)
        bottom_splitter.addWidget(top_holder)

        # Logs panel
        logs_frame = QtWidgets.QFrame()
        logs_frame.setObjectName("panel")
        logs_layout = QtWidgets.QVBoxLayout(logs_frame)
        logs_layout.setContentsMargins(10, 10, 10, 10)
        logs_layout.setSpacing(8)
        logs_title = QtWidgets.QLabel("Activity Log")
        logs_title.setProperty("class", "title")
        logs_layout.addWidget(logs_title)
        self.log_area = QtWidgets.QPlainTextEdit()
        self.log_area.setReadOnly(True)
        self.log_area.setMaximumBlockCount(4000)
        self.log_area.setMinimumHeight(160)
        logs_layout.addWidget(self.log_area)
        # bottom controls for log: clear, export
        log_btn_row = QtWidgets.QHBoxLayout()
        self.btn_clear_log = QtWidgets.QPushButton("Clear Log")
        self.btn_clear_log.clicked.connect(lambda: self.log_area.clear())
        self.btn_export_log = QtWidgets.QPushButton("Export Log")
        self.btn_export_log.clicked.connect(self._export_log_to_file)
        log_btn_row.addWidget(self.btn_clear_log)
        log_btn_row.addWidget(self.btn_export_log)
        log_btn_row.addStretch()
        logs_layout.addLayout(log_btn_row)
        bottom_splitter.addWidget(logs_frame)

        # Add the left_col and right panel into the main split layout
        # left and right panel are inside main_splitter (we had center already added)
        main_splitter.insertWidget(0, left_col)
        main_splitter.addWidget(right_panel)

        # Set initial sizes
        main_splitter.setStretchFactor(0, 0)
        main_splitter.setStretchFactor(1, 1)
        main_splitter.setStretchFactor(2, 0)
        main_splitter.setSizes([300, 640, 300])

        # add bottom_splitter to the main layout
        main_layout.addWidget(bottom_splitter)

        # Keep references for some widgets that were in original layout names
        # (makes sure rest of code keeps working)
        # self.input_outdir already set
        # self.spin_interval already set
        # self.chk_autogen already set
        # self.btn_generate_now already set
        # self.input_api_url already set
        # self.input_webui_root already set
        # self.btn_start_server, btn_stop_server set
        # self.chk_enable_lms, input_lms_url, input_lms_cmd, btn_lms_start, btn_lms_stop, input_lms_model, btn_lms_models, spin_lms_temp, spin_lms_maxtok, input_lms_system set
        # prompt widgets:
        # self.combo_prompt_src, self.input_negative, self.spin_width, self.spin_height, self.spin_steps, self.spin_cfg, self.input_sampler, self.input_prompt_api
        # config: self.input_cfg_path, btn_cfg_load, btn_cfg_save set
        # logs: self.log_area set
        # prompt preview: self.prompt_preview

        # intervals / timers link (preserve behavior)
        self.spin_interval.valueChanged.connect(lambda v: self._autogen_timer.setInterval(max(1, v) * 60 * 1000))

        # initial indicators
        self._paint_indicator(self.sd_indicator, False)
        self._paint_indicator(self.lms_indicator, False)

        # load last-used config path if present, then auto-load config
        self._auto_load_config_on_start()

        # initial connection checks (non-blocking)
        QtCore.QTimer.singleShot(300, self.check_sd_connection)
        QtCore.QTimer.singleShot(600, self.check_lms_connection)

        # small timer to refresh prompt preview on start
        QtCore.QTimer.singleShot(200, self._refresh_prompt_preview)

    # ------------- Basic UI helpers (unchanged behavior) -------------
    def closeEvent(self, event: QtGui.QCloseEvent):
        try:
            self._save_config_to(self.input_cfg_path.text().strip() or DEFAULT_CONFIG_PATH, silent=True)
        except Exception as e:
            self.append_log(f"[Config] Auto-save on close failed: {e}")
        event.accept()

    def append_log(self, text):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_area.appendPlainText(f"[{ts}] {text}")

    def _paint_indicator(self, widget_label: QtWidgets.QLabel, ok: bool):
        # draw a smooth circular indicator (small)
        size = widget_label.size()
        if size.width() <= 0:
            # set default size if not yet shown
            size = QtCore.QSize(14, 14)
        pix = QtGui.QPixmap(size)
        pix.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pix)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        color = QtGui.QColor("#42f57b" if ok else "#ff6b6b")
        pen = QtGui.QPen(QtGui.QColor(0, 0, 0, 120), 0)
        p.setPen(pen)
        p.setBrush(QtGui.QBrush(color))
        rect = QtCore.QRect(1, 1, size.width()-2, size.height()-2)
        p.drawEllipse(rect)
        p.end()
        widget_label.setPixmap(pix)

    def _set_sd_status(self, ok: bool):
        self._paint_indicator(self.sd_indicator, ok)
        self.lbl_sd_status.setText("SD: Connected" if ok else "SD: Not connected")

    def _set_lms_status(self, ok: bool):
        self._paint_indicator(self.lms_indicator, ok)
        self.lbl_lms_status.setText("LM Studio: Connected" if ok else "LM Studio: Not connected")

    # ------------- Browsers (unchanged) -------------
    def on_browse_output(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Choose output folder", self.input_outdir.text() or str(Path.home()))
        if d:
            self.input_outdir.setText(d)

    def on_browse_webui_root(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Choose SD WebUI root", self.input_webui_root.text() or str(Path.home()))
        if d:
            self.input_webui_root.setText(d)

    def on_browse_lms_exe(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose LM Studio executable", str(Path.home()))
        if f:
            text = f
            if " --" not in text:
                text += " --server --port 1234"
            self.input_lms_cmd.setText(text)

    def on_browse_config(self):
        f, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Choose config file", self.input_cfg_path.text() or DEFAULT_CONFIG_PATH, "JSON (*.json)")
        if f:
            self.input_cfg_path.setText(f)

    # ------------- Config save/load (unchanged) -------------
    def _collect_config(self) -> dict:
        return {
            "webui": {
                "url": self.input_api_url.text().strip(),
                "root": self.input_webui_root.text().strip(),
            },
            "output": {
                "dir": self.input_outdir.text().strip(),
                "interval_min": self.spin_interval.value(),
                "autogen": self.chk_autogen.isChecked()
            },
            "sd_params": {
                "width": self.spin_width.value(),
                "height": self.spin_height.value(),
                "steps": self.spin_steps.value(),
                "cfg": float(self.spin_cfg.value()),
                "sampler": self.input_sampler.currentText(),
                "negative": self.input_negative.text(),
            },
            "prompt": {
                "source": self.combo_prompt_src.currentText(),
                "http_api": self.input_prompt_api.text().strip(),
            },
            "lmstudio": {
                "enabled": self.chk_enable_lms.isChecked(),
                "url": self.input_lms_url.text().strip(),
                "start_cmd": self.input_lms_cmd.text().strip(),
                "model": self.input_lms_model.currentText().strip(),
                "temperature": float(self.spin_lms_temp.value()),
                "max_tokens": int(self.spin_lms_maxtok.value()),
                "system": self.input_lms_system.text(),
            }
        }

    def _apply_config(self, cfg: dict):
        webui = cfg.get("webui", {})
        self.input_api_url.setText(webui.get("url", DEFAULT_WEBUI_URL))
        self.input_webui_root.setText(webui.get("root", ""))

        output = cfg.get("output", {})
        self.input_outdir.setText(output.get("dir", DEFAULT_OUTPUT_DIR))
        self.spin_interval.setValue(int(output.get("interval_min", DEFAULT_GENERATE_INTERVAL_MIN)))
        self.chk_autogen.setChecked(bool(output.get("autogen", False)))

        sd = cfg.get("sd_params", {})
        self.spin_width.setValue(int(sd.get("width", DEFAULT_WIDTH)))
        self.spin_height.setValue(int(sd.get("height", DEFAULT_HEIGHT)))
        self.spin_steps.setValue(int(sd.get("steps", DEFAULT_STEPS)))
        self.spin_cfg.setValue(float(sd.get("cfg", DEFAULT_CFG)))
        sampler = sd.get("sampler", DEFAULT_SAMPLER)
        if sampler not in [self.input_sampler.itemText(i) for i in range(self.input_sampler.count())]:
            self.input_sampler.addItem(sampler)
        self.input_sampler.setCurrentText(sampler)
        self.input_negative.setText(sd.get("negative", NEGATIVE_PROMPT_DEFAULT))

        pr = cfg.get("prompt", {})
        src = pr.get("source", PROMPT_SRC_BUILTIN)
        if src not in [PROMPT_SRC_BUILTIN, PROMPT_SRC_HTTP, PROMPT_SRC_LMS]:
            src = PROMPT_SRC_BUILTIN
        self.combo_prompt_src.setCurrentText(src)
        self.input_prompt_api.setText(pr.get("http_api", ""))

        lms = cfg.get("lmstudio", {})
        self.chk_enable_lms.setChecked(bool(lms.get("enabled", False)))
        self.input_lms_url.setText(lms.get("url", DEFAULT_LMS_URL))
        self.input_lms_cmd.setText(lms.get("start_cmd", ""))
        model = lms.get("model", DEFAULT_LMS_MODEL)
        if model and model not in [self.input_lms_model.itemText(i) for i in range(self.input_lms_model.count())]:
            self.input_lms_model.addItem(model)
        self.input_lms_model.setCurrentText(model)
        self.spin_lms_temp.setValue(float(lms.get("temperature", DEFAULT_LMS_TEMP)))
        self.spin_lms_maxtok.setValue(int(lms.get("max_tokens", DEFAULT_LMS_MAXTOK)))
        self.input_lms_system.setText(lms.get("system", DEFAULT_LMS_SYSTEM))

        self._autogen_timer.setInterval(max(1, self.spin_interval.value()) * 60 * 1000)

    def _save_config_to(self, path: str, silent=False):
        data = self._collect_config()
        cm = ConfigManager(path)
        cm.save(data)
        try:
            with open(CONFIG_PATH_SENTINEL, "w", encoding="utf-8") as f:
                f.write(path)
        except Exception:
            pass
        if not silent:
            self.append_log(f"[Config] Saved to {path}")

    def _load_config_from(self, path: str):
        cm = ConfigManager(path)
        data = cm.load()
        if data:
            self._apply_config(data)
            self.append_log(f"[Config] Loaded from {path}")
        else:
            self.append_log(f"[Config] No config loaded (missing or invalid): {path}")

    def _auto_load_config_on_start(self):
        try:
            if os.path.isfile(CONFIG_PATH_SENTINEL):
                p = Path(CONFIG_PATH_SENTINEL).read_text(encoding="utf-8").strip()
                if p:
                    self.input_cfg_path.setText(p)
                    self._load_config_from(p)
                    return
        except Exception:
            pass
        self.input_cfg_path.setText(DEFAULT_CONFIG_PATH)
        if os.path.isfile(DEFAULT_CONFIG_PATH):
            self._load_config_from(DEFAULT_CONFIG_PATH)

    def on_save_config_clicked(self):
        path = self.input_cfg_path.text().strip() or DEFAULT_CONFIG_PATH
        try:
            self._save_config_to(path)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Save Config", f"Failed to save config:\n{e}")

    def on_load_config_clicked(self):
        path = self.input_cfg_path.text().strip() or DEFAULT_CONFIG_PATH
        self._load_config_from(path)

    # ------------- Prompt source toggle -------------
    def _on_prompt_src_changed(self, text: str):
        self.append_log(f"[Prompt] Source changed to: {text}")

    # ------------- SD server controls (unchanged logic) -------------
    def on_start_server(self):
        webui_root = self.input_webui_root.text().strip()
        if not webui_root:
            QtWidgets.QMessageBox.warning(self, "Start WebUI", "Set the WebUI root folder (contains webui-user.bat or launch.py) first.")
            return
        bat_path = os.path.join(webui_root, "webui-user.bat")
        launch_py = os.path.join(webui_root, "launch.py")
        cwd = webui_root

        if os.path.isfile(launch_py):
            python_exe = os.path.join(webui_root, "venv", "Scripts", "python.exe")
            if os.path.isfile(python_exe):
                cmd = f"\"{python_exe}\" launch.py --api --skip-torch-cuda-test"
            else:
                cmd = "python launch.py --api --skip-torch-cuda-test"
            self.append_log(f"[SD] Starting webui using launch.py: {cmd} (cwd={cwd})")
        elif os.path.isfile(bat_path):
            cmd = f"\"{bat_path}\""
            self.append_log(f"[SD] Starting webui using batch file: {bat_path}")
        else:
            QtWidgets.QMessageBox.warning(self, "Start WebUI", f"Cannot find webui-user.bat or launch.py in {webui_root}")
            return

        self.sd_server.start(cmd, working_dir=cwd, shell=True)
        self._check_timer_sd.start()
        threading.Thread(target=self._wait_for_sd_ready, daemon=True).start()

    def on_stop_server(self):
        self.append_log("[SD] Stopping webui...")
        self.sd_server.stop()
        self._check_timer_sd.stop()

    def _wait_for_sd_ready(self, timeout=180):
        base = self.input_api_url.text().strip() or DEFAULT_WEBUI_URL
        docs_url = base.rstrip("/") + "/docs"
        start = time.time()
        self.append_log("[SD] Waiting for WebUI API to become ready...")
        ok = False
        while time.time() - start < timeout:
            try:
                r = requests.get(docs_url, timeout=3)
                if r.status_code == 200:
                    ok = True
                    break
            except Exception:
                pass
            time.sleep(1.5)
        self._set_sd_status(ok)
        self.append_log("[SD] API is ready." if ok else "[SD] Timed out waiting for API.")

    def check_sd_connection(self):
        def _check():
            base = self.input_api_url.text().strip() or DEFAULT_WEBUI_URL
            try:
                r = requests.get(base, timeout=3)
                ok = r.status_code in (200, 403, 404)
            except Exception:
                ok = False
            QtCore.QMetaObject.invokeMethod(self, "_on_sd_check_result", QtCore.Qt.QueuedConnection, QtCore.Q_ARG(bool, ok))
        threading.Thread(target=_check, daemon=True).start()

    @QtCore.pyqtSlot(bool)
    def _on_sd_check_result(self, ok):
        self._set_sd_status(ok)
        self.append_log("[SD] Connection: " + ("OK" if ok else "FAIL"))

    # ------------- LM Studio controls (unchanged logic) -------------
    def on_lms_start(self):
        cmd = self.input_lms_cmd.text().strip()
        if not cmd:
            QtWidgets.QMessageBox.warning(self, "Start LM Studio", "Set a Start Command first (path to LM Studio.exe with --server --port).")
            return
        self.lms_mgr.start(cmd)
        self._check_timer_lms.start()
        threading.Thread(target=self._wait_for_lms_ready, daemon=True).start()

    def on_lms_stop(self):
        self.lms_mgr.stop()
        self._check_timer_lms.stop()

    def _wait_for_lms_ready(self):
        base = self.input_lms_url.text().strip() or DEFAULT_LMS_URL
        ok = self.lms_mgr.wait_for_ready(base, timeout=120)
        self._set_lms_status(ok)

    def check_lms_connection(self):
        def _check():
            base = self.input_lms_url.text().strip() or DEFAULT_LMS_URL
            try:
                r = requests.get(base.rstrip("/") + "/v1/models", timeout=3)
                ok = r.status_code == 200
            except Exception:
                ok = False
            QtCore.QMetaObject.invokeMethod(self, "_on_lms_check_result", QtCore.Qt.QueuedConnection, QtCore.Q_ARG(bool, ok))
        threading.Thread(target=_check, daemon=True).start()

    @QtCore.pyqtSlot(bool)
    def _on_lms_check_result(self, ok):
        self._set_lms_status(ok)
        self.append_log("[LMStudio] Connection: " + ("OK" if ok else "FAIL"))

    def on_lms_fetch_models(self):
        base = self.input_lms_url.text().strip() or DEFAULT_LMS_URL
        models = self.lms_mgr.list_models(base)
        if models:
            self.input_lms_model.clear()
            self.input_lms_model.addItems(models)
            self.append_log(f"[LMStudio] Models: {len(models)} found")
        else:
            self.append_log("[LMStudio] No models found (or request failed).")
            QtWidgets.QMessageBox.information(self, "LM Studio", "No models found. If the server just started, try again after a few seconds.")

    # ------------- Autogen toggle (unchanged) -------------
    def on_toggle_autogen(self, state):
        enabled = (state == QtCore.Qt.Checked)
        if enabled:
            interval = max(1, self.spin_interval.value())
            self._autogen_timer.setInterval(interval * 60 * 1000)
            self._autogen_timer.start()
            self.append_log(f"[Autogen] Enabled; interval {interval} minutes")
        else:
            self._autogen_timer.stop()
            self.append_log("[Autogen] Disabled")

    # ------------- Prompt resolution (unchanged) -------------
    def resolve_prompt(self) -> (str, str):
        src = self.combo_prompt_src.currentText()
        negative = self.input_negative.text()
        if src == PROMPT_SRC_BUILTIN:
            return generate_builtin_prompt(), negative
        elif src == PROMPT_SRC_HTTP:
            api_url = self.input_prompt_api.text().strip()
            if api_url:
                try:
                    payload = {"seed": str(uuid.uuid4()), "note": "dark theme wallpaper generator", "width": self.spin_width.value(), "height": self.spin_height.value()}
                    r = requests.post(api_url, json=payload, timeout=15)
                    r.raise_for_status()
                    try:
                        j = r.json()
                        for key in ("prompt", "result", "text"):
                            if key in j and isinstance(j[key], str):
                                return j[key], negative
                        if isinstance(j, str) and j.strip():
                            return j.strip(), negative
                    except Exception:
                        txt = r.text.strip()
                        if txt:
                            return txt, negative
                except Exception as e:
                    self.append_log(f"[HTTP Prompt] Error: {e} - falling back to builtin")
            return generate_builtin_prompt(), negative
        elif src == PROMPT_SRC_LMS:
            if not self.chk_enable_lms.isChecked():
                self.append_log("[LMStudio] Not enabled; falling back to builtin.")
                return generate_builtin_prompt(), negative

            base = self.input_lms_url.text().strip() or DEFAULT_LMS_URL
            model = (self.input_lms_model.currentText() or DEFAULT_LMS_MODEL).strip()
            temp = float(self.spin_lms_temp.value())
            max_tokens = int(self.spin_lms_maxtok.value())
            system = self.input_lms_system.text().strip() or DEFAULT_LMS_SYSTEM

            try:
                rr = requests.get(base.rstrip("/") + "/v1/models", timeout=3)
                ok = (rr.status_code == 200)
            except Exception:
                ok = False

            if not ok:
                cmd = self.input_lms_cmd.text().strip()
                if not self.lms_mgr.is_running() and cmd:
                    self.lms_mgr.start(cmd)
                if not self.lms_mgr.wait_for_ready(base, timeout=120):
                    self.append_log("[LMStudio] Server not ready; falling back to builtin prompt.")
                    return generate_builtin_prompt(), negative

            if not model:
                models = self.lms_mgr.list_models(base)
                if models:
                    model = models[0]
                    if model not in [self.input_lms_model.itemText(i) for i in range(self.input_lms_model.count())]:
                        self.input_lms_model.addItem(model)
                    self.input_lms_model.setCurrentText(model)
                    self.append_log(f"[LMStudio] Using model: {model}")
                else:
                    self.append_log("[LMStudio] No model available; falling back to builtin.")
                    return generate_builtin_prompt(), negative

            prompt = self.lms_mgr.chat_prompt(
                base_url=base,
                model=model,
                system=system,
                temperature=temp,
                max_tokens=max_tokens,
                width=int(self.spin_width.value()),
                height=int(self.spin_height.value())
            )
            if prompt:
                return prompt, negative
            else:
                self.append_log("[LMStudio] Empty prompt from chat; falling back to builtin.")
                return generate_builtin_prompt(), negative
        else:
            return generate_builtin_prompt(), negative

    # ------------- Generation (unchanged) -------------
    def on_generate_now(self):
        api_base = self.input_api_url.text().strip() or DEFAULT_WEBUI_URL
        api_url = api_base.rstrip("/") + DEFAULT_API_TXT2IMG
        outdir = self.input_outdir.text() or DEFAULT_OUTPUT_DIR
        os.makedirs(outdir, exist_ok=True)

        prompt, negative = self.resolve_prompt()
        payload = {
            "prompt": prompt,
            "negative_prompt": negative,
            "width": int(self.spin_width.value()),
            "height": int(self.spin_height.value()),
            "steps": int(self.spin_steps.value()),
            "cfg_scale": float(self.spin_cfg.value()),
            "sampler_name": str(self.input_sampler.currentText()),
            "seed": -1,
            "n_iter": 1
        }
        self.append_log("Generating with prompt: " + (prompt[:200] + ("..." if len(prompt) > 200 else "")))
        worker = APIGenerateWorker(api_url, payload, outdir, filename_prefix="wallpaper")
        worker.signals.progress.connect(self.append_log)
        worker.signals.error.connect(lambda e: self.append_log("[GEN ERROR] " + e))
        worker.signals.finished.connect(self.on_generation_finished)
        self.threadpool.start(worker)

    @QtCore.pyqtSlot(object)
    def on_generation_finished(self, result):
        if result.get("success"):
            path = result.get("path")
            self.append_log(f"Generation OK: {path}")
            self.lbl_last.setText("Last: " + os.path.basename(path))
        else:
            self.append_log("[Generation failed] " + str(result.get("error", "<unknown>")))
            self.lbl_last.setText("Last: failed")

    # ------------- Extra UI helpers -------------
    def _refresh_prompt_preview(self):
        p, _ = self.resolve_prompt()
        self.prompt_preview.setPlainText(p)

    def _copy_prompt_to_clipboard(self):
        p, _ = self.resolve_prompt()
        cb = QtWidgets.QApplication.clipboard()
        cb.setText(p)
        self.append_log("[Prompt] Copied to clipboard")

    def _export_log_to_file(self):
        f, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export Log", str(Path.home() / "sd_wallpaper_log.txt"), "Text files (*.txt);;All files (*)")
        if f:
            try:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(self.log_area.toPlainText())
                self.append_log(f"[Log] Exported to {f}")
            except Exception as e:
                QtWidgets.QMessageBox.critical(self, "Export Log", f"Failed to export log:\n{e}")

# ------------------------------
# Entrypoint (apply dark theme)
# ------------------------------
def main():
    app = QtWidgets.QApplication(sys.argv)
    apply_dark_theme(app)
    w = MainWindow()
    w.show()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
