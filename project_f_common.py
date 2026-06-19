"""Project_F에서 공통으로 사용하는 라이브러리, 실행 환경, 상수를 모아둔 모듈."""

import os
import shutil
import sys
import subprocess
import logging
import contextlib
import json
from pathlib import Path

os.environ.setdefault("TF_USE_LEGACY_KERAS", "1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")


def ensure_project_venv(entry_file=None):
    """프로젝트 가상환경이 있으면 현재 스크립트를 해당 Python으로 다시 실행하는 함수."""
    project_dir = Path(__file__).resolve().parent
    venv_dir = project_dir / ".venv"
    venv_python = venv_dir / "Scripts" / "python.exe"

    if os.environ.get("PROJECT_F_NO_VENV_REEXEC") == "1":
        return

    if not venv_python.exists():
        return

    if Path(sys.executable).resolve() == venv_python.resolve():
        return

    script_arg = entry_file or (sys.argv[0] if sys.argv else None)
    if not script_arg:
        return

    script_path = Path(script_arg).resolve()
    if not script_path.exists():
        return

    os.environ["VIRTUAL_ENV"] = str(venv_dir)
    os.environ["PATH"] = str(venv_dir / "Scripts") + os.pathsep + os.environ.get("PATH", "")
    completed = subprocess.run([str(venv_python), str(script_path), *sys.argv[1:]], env=os.environ.copy())
    sys.exit(completed.returncode)


ensure_project_venv()

if os.name == "nt":
    os.system("chcp 65001 > nul")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import cv2
import numpy as np
import serial
import threading
import time
import tkinter as tk
from PIL import Image, ImageOps
from serial.tools import list_ports

try:
    from pygrabber.dshow_graph import FilterGraph
except Exception:
    FilterGraph = None

logging.getLogger("tensorflow").setLevel(logging.ERROR)
logging.getLogger("absl").setLevel(logging.ERROR)

with open(os.devnull, "w", encoding="utf-8") as devnull:
    with contextlib.redirect_stderr(devnull):
        from tf_keras.models import load_model

OCCUPIED_THRESHOLD = 0.90
OCCUPIED_CONFIRM_SECONDS = 10.0
EMPTY_CONFIRM_SECONDS = 10.0
ROI_MAX_COUNT = int(os.environ.get("ROI_MAX_COUNT", os.environ.get("ROI_COUNT", "6")))
LED_EQUIPMENT_COUNT = int(os.environ.get("LED_EQUIPMENT_COUNT", "4"))
SERIAL_PORT = os.environ.get("SERIAL_PORT", "AUTO")
SERIAL_PREFERRED_PORT = os.environ.get("SERIAL_PREFERRED_PORT", "COM4")
SERIAL_BAUD = int(os.environ.get("SERIAL_BAUD", "9600"))
SERIAL_RECONNECT_DELAY = 3.0
ENABLE_SERIAL = os.environ.get("ENABLE_SERIAL", "1") == "1"
ENABLE_SERIAL_CONSOLE = os.environ.get("ENABLE_SERIAL_CONSOLE", "0") == "1"
PREFERRED_CAMERA_NAME = os.environ.get("PREFERRED_CAMERA_NAME", "USB2.0 HD UVC WebCam")
ALLOW_INTEGRATED_CAMERA = os.environ.get("ALLOW_INTEGRATED_CAMERA", "0") == "1"
DEFAULT_CAMERA_INDEXES = (0, 1, 2, 3, 4, 5)
BASE_DIR = Path(__file__).resolve().parent
