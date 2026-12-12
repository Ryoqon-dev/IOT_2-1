"""Project_F의 ROI, OpenCV, GUI, 시리얼 통신, AI 모델 기능을 구현한 모듈."""

import argparse
import json
import logging
import os
import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from concurrent.futures import Future

import cv2
import numpy as np
import serial
from PIL import Image, ImageOps
from serial.tools import list_ports

from project_f_common import (
    ALLOW_INTEGRATED_CAMERA,
    BASE_DIR,
    DEFAULT_CAMERA_INDEXES,
    ENABLE_SERIAL,
    ENABLE_SERIAL_CONSOLE,
    FIRMWARE_EQUIPMENT_COUNT,
    LED_EQUIPMENT_COUNT,
    LED_HEARTBEAT_SECONDS,
    PREFERRED_CAMERA_NAME,
    ROI_MAX_COUNT,
    SERIAL_BAUD,
    SERIAL_PORT,
    SERIAL_PREFERRED_PORT,
    SERIAL_RECONNECT_DELAY,
)
from project_f_exercise_guides import BIKE_VIDEO, WALK_VIDEO, refresh_exercise_guides
from project_f_state import EquipmentState

try:
    from pygrabber.dshow_graph import FilterGraph
except ImportError:
    FilterGraph = None


def get_directshow_camera_devices():
    """Windows DirectShow에서 인식한 카메라 장치 이름 목록을 가져오는 함수."""
    if FilterGraph is None:
        return []
    from comtypes import COMError

    try:
        graph = FilterGraph()
        return graph.get_input_devices()
    except (COMError, OSError) as exc:
        print(f"[경고] DirectShow 카메라 목록을 읽지 못했습니다: {exc}")
        return []


def is_integrated_camera_name(device_name):
    """장치 이름이 노트북 내장 카메라 계열인지 판별함."""
    lowered_name = device_name.lower()
    integrated_keywords = ("integrated", "windows studio", "ir camera")
    return any(keyword in lowered_name for keyword in integrated_keywords)


def find_preferred_camera_indexes(devices):
    """설정된 카메라 이름 또는 USB 키워드에 맞는 카메라 index 후보를 찾는 함수."""
    preferred_text = PREFERRED_CAMERA_NAME.lower()
    preferred_indexes = [
        index
        for index, device_name in enumerate(devices)
        if preferred_text and preferred_text in device_name.lower()
    ]

    if preferred_indexes:
        return preferred_indexes

    return [
        index
        for index, device_name in enumerate(devices)
        if "usb" in device_name.lower() and not is_integrated_camera_name(device_name)
    ]


def parse_camera_indexes(devices):
    """환경변수와 장치 목록을 바탕으로 실제 시도할 카메라 index 순서를 만드는 함수."""
    raw_indexes = os.environ.get("USB_CAMERA_INDEXES") or os.environ.get("USB_CAMERA_INDEX")
    if not raw_indexes:
        preferred = find_preferred_camera_indexes(devices)
        if ALLOW_INTEGRATED_CAMERA:
            fallback = range(len(devices)) if devices else DEFAULT_CAMERA_INDEXES
            return tuple(dict.fromkeys([*preferred, *fallback]))
        return tuple(preferred)

    camera_indexes = []
    for candidate in raw_indexes.split(","):
        try:
            camera_index = int(candidate)
        except ValueError:
            camera_index = -1
        if camera_index < 0:
            print(f"[경고] 잘못된 카메라 index 값은 건너뜁니다: {candidate!r}")
        elif camera_index not in camera_indexes:
            camera_indexes.append(camera_index)

    return tuple(camera_indexes)


CAMERA_READ_ATTEMPTS = 10
CAMERA_READ_DELAY = 0.1


def get_serial_ports():
    """현재 Windows에서 사용 가능한 시리얼/블루투스 COM 포트 목록을 반환하는 함수."""
    return list(list_ports.comports())


def get_serial_port_candidates():
    """설정값과 감지 결과를 합쳐 중복 없는 시리얼 포트 후보 목록을 만드는 함수."""
    if SERIAL_PORT.upper() != "AUTO":
        return [SERIAL_PORT]

    ports = get_serial_ports()
    candidates = []

    def add_candidate(port_name):
        """중복을 피하면서 후보 포트 이름을 목록에 추가함."""
        if port_name and port_name not in candidates:
            candidates.append(port_name)

    add_candidate(SERIAL_PREFERRED_PORT)

    keywords = (
        "arduino",
        "bluetooth",
        "hc-05",
        "hc-06",
        "usb-serial",
        "usb serial",
        "ch340",
        "cp210",
        "serial",
    )
    for port_info in ports:
        searchable = f"{port_info.device} {port_info.description} {port_info.hwid}".lower()
        if any(keyword in searchable for keyword in keywords):
            add_candidate(port_info.device)

    for port_info in ports:
        add_candidate(port_info.device)

    return candidates


def get_windows_port_device_records():
    """PowerShell PnP 장치 목록에서 COM 포트 관련 Windows 장치 기록을 읽는 함수."""
    if os.name != "nt":
        return []

    command = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Get-PnpDevice -Class Ports -ErrorAction SilentlyContinue | "
        "Select-Object Status,FriendlyName,InstanceId | ConvertTo-Json -Compress"
    )
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[경고] Windows 포트 장치 목록을 읽지 못했습니다: {exc}")
        return []

    output = completed.stdout.strip()
    if not output:
        return []

    try:
        records = json.loads(output)
    except json.JSONDecodeError:
        return []

    if isinstance(records, dict):
        return [records]
    return records if isinstance(records, list) else []


def read_camera_frame(cap, attempts=CAMERA_READ_ATTEMPTS, delay=CAMERA_READ_DELAY):
    """카메라 프레임을 여러 번 재시도해 유효한 프레임 하나를 읽는 함수."""
    for attempt in range(attempts):
        ret, frame = cap.read()
        if ret and frame is not None and frame.size > 0:
            return frame
        if attempt + 1 < attempts:
            time.sleep(delay)

    return None


def open_camera():
    """설정된 카메라 후보를 순서대로 열어 실제 프레임을 읽을 수 있는 카메라를 반환하는 함수."""
    devices = get_directshow_camera_devices()
    camera_indexes = parse_camera_indexes(devices)
    if devices:
        for device_index, device_name in enumerate(devices):
            print(f"[정보] DirectShow 카메라 {device_index}: {device_name}")

    if not camera_indexes:
        print(f"[오류] '{PREFERRED_CAMERA_NAME}' USB 카메라를 찾지 못했습니다.")
        print("[안내] Windows 카메라 앱에서 보이는 이름과 맞추려면 PREFERRED_CAMERA_NAME 환경 변수를 설정하세요.")
        print("[안내] 임시로 내장 카메라도 허용하려면 ALLOW_INTEGRATED_CAMERA=1 로 실행하세요.")
        return None

    print(f"[정보] 카메라 시도 순서: {camera_indexes}")
    for camera_index in camera_indexes:
        device_name = devices[camera_index] if camera_index < len(devices) else ""
        if device_name and is_integrated_camera_name(device_name) and not ALLOW_INTEGRATED_CAMERA:
            print(f"[정보] 내장 카메라 후보는 건너뜁니다: index {camera_index} ({device_name})")
            continue

        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        cap = cv2.VideoCapture(camera_index, backend)
        if not cap.isOpened():
            print(f"[정보] 카메라 index {camera_index} ({device_name or 'unknown'}) 열기 실패")
            cap.release()
            continue

        frame = read_camera_frame(cap)
        if frame is not None:
            print(f"[정보] 카메라 연결 성공: index {camera_index} ({device_name or 'unknown'})")
            return cap

        print(f"[경고] 카메라 index {camera_index} ({device_name or 'unknown'})는 열렸지만 프레임을 받지 못했습니다.")
        cap.release()

    return None


def get_label_name(label_line):
    """labels.txt의 '0 Empty' 형식에서 실제 클래스 이름만 추출하는 함수."""
    parts = label_line.strip().split(maxsplit=1)
    if not parts:
        return ""
    return parts[1] if len(parts) == 2 else parts[0]


def find_label_index(labels, target_name):
    """라벨 목록에서 지정한 클래스 이름의 index를 찾는 함수."""
    target_name = target_name.lower()
    for index, label in enumerate(labels):
        if get_label_name(label).lower() == target_name:
            return index
    raise ValueError(f"labels.txt에 '{target_name}' 클래스가 없습니다.")


def load_class_names(label_path):
    """labels.txt 파일을 읽어 비어 있지 않은 클래스 라벨 목록을 만드는 함수."""
    with open(label_path, "r", encoding="utf-8") as label_file:
        labels = [line.strip() for line in label_file if line.strip()]
    if not labels:
        raise ValueError("labels.txt가 비어 있습니다.")
    return labels


def validate_model_and_labels(loaded_model, labels):
    """단일 이미지 입력과 라벨 수에 맞는 분류 출력인지 검사한다."""
    output_shape = loaded_model.output_shape
    if isinstance(output_shape, list) or len(output_shape) != 2 or output_shape[-1] != len(labels):
        raise ValueError(
            f"모델 출력({output_shape})은 labels.txt의 {len(labels)}개 클래스와 일치해야 합니다."
        )

    input_shape = loaded_model.input_shape
    if isinstance(input_shape, list) or tuple(input_shape[1:]) != (224, 224, 3):
        raise ValueError(f"모델 입력은 (None, 224, 224, 3) 형태여야 합니다 (현재: {input_shape}).")


def load_classifier():
    """레거시 Keras 모델과 라벨을 검증해서 함께 반환한다."""
    import h5py

    logging.getLogger("tensorflow").setLevel(logging.ERROR)
    from tf_keras.models import load_model

    # Python으로 파일을 열어 Windows의 한글 경로를 HDF5에 직접 넘기지 않는다.
    with (BASE_DIR / "keras_model.h5").open("rb") as source, h5py.File(source, "r") as model_file:
        model = load_model(model_file, compile=False)
    labels = load_class_names(BASE_DIR / "labels.txt")
    validate_model_and_labels(model, labels)
    return model, labels, find_label_index(labels, "Occupied")


def classify_roi(model, crop):
    """BGR 프레임 영역을 Teachable Machine 형식으로 변환하고 해당 영역을 분류한다."""
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    resized = ImageOps.fit(Image.fromarray(rgb), (224, 224), Image.Resampling.LANCZOS)
    normalized = np.asarray(resized, dtype=np.float32) / 127.5 - 1.0
    probabilities = model(normalized[np.newaxis, ...], training=False).numpy()[0]
    if not np.isfinite(probabilities).all():
        raise ValueError("모델이 유효하지 않은 확률을 반환했습니다.")
    return probabilities


def is_valid_state_string(value):
    """Arduino LED 상태 문자열이 0과 1로만 구성되어 있는지 확인함."""
    return bool(value) and all(ch in ("0", "1") for ch in value)


class BluetoothSerialBridge:
    """PC와 Arduino/HC-06 사이의 시리얼 연결, 수신, 명령 전송을 관리하는 클래스."""

    def __init__(self, port, baud, reconnect_delay):
        """시리얼 연결에 필요한 포트, 속도, 재연결 대기 시간을 저장함."""
        self.port = port
        self.baud = baud
        self.reconnect_delay = reconnect_delay
        self.serial = None
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.reader = None
        self.console = None
        self.last_state_command = None
        self.last_state_at = 0.0

    def _resolve_ports(self):
        """현재 설정에서 연결 시도할 시리얼 포트 후보 목록을 반환하는 함수."""
        if self.port and self.port.upper() != "AUTO":
            return [self.port]
        return get_serial_port_candidates()

    def start(self):
        """백그라운드 수신 스레드를 시작함."""
        self.reader = threading.Thread(target=self._reader_loop, daemon=True)
        self.reader.start()

    def start_console(self, on_exit=None):
        """터미널에서 사용자가 직접 시리얼 명령을 입력하는 콘솔 스레드를 시작함."""
        self.console = threading.Thread(
            target=self._input_loop,
            args=(on_exit,),
            daemon=True,
        )
        self.console.start()

    def open_serial(self):
        """감지된 포트로 시리얼 연결을 열고 마지막 상태 명령을 다시 전송함."""
        ports = self._resolve_ports()
        if not ports:
            print("[WARN] 연결 가능한 시리얼/블루투스 포트를 찾지 못했습니다. Arduino 연결 후 다시 시도합니다.")
            return False

        for port in ports:
            if self.stop_event.is_set():
                return False
            serial_port = None
            try:
                serial_port = serial.Serial(port, self.baud, timeout=1, write_timeout=1)
                # USB로 연결된 Arduino는 포트를 열 때 재시작할 수 있다.
                if self.stop_event.wait(2):
                    serial_port.close()
                    return False
                with self.lock:
                    if self.stop_event.is_set():
                        serial_port.close()
                        return False
                    if self.last_state_command and time.monotonic() - self.last_state_at < 2 * LED_HEARTBEAT_SECONDS:
                        self._write_command(serial_port, self.last_state_command)
                    self.serial = serial_port
                print(f"[INFO] Connected to {port} at {self.baud} baud")
                return True
            except (OSError, ValueError) as exc:
                print(f"[ERROR] Could not open {port}: {exc}")
                if serial_port is not None:
                    serial_port.close()
                if self.stop_event.is_set():
                    return False

        return False

    def _close_serial(self):
        """현재 열려 있는 시리얼 포트를 닫고 연결 상태를 비움."""
        serial_port = self.serial
        self.serial = None
        if serial_port:
            try:
                serial_port.close()
            except OSError as exc:
                print(f"[WARN] Serial close failed: {exc}")
            print("[INFO] Serial closed")

    def stop(self):
        """수신 루프를 멈추고 시리얼 포트를 닫음."""
        self.stop_event.set()
        if self.reader is not None and self.reader.is_alive():
            self.reader.join(timeout=2)
        with self.lock:
            self._close_serial()

    def _reader_loop(self):
        """시리얼 연결을 유지하며 Arduino에서 들어오는 메시지를 계속 읽는 함수."""
        while not self.stop_event.is_set():
            with self.lock:
                serial_port = self.serial

            if serial_port is None:
                if not self.open_serial():
                    self.stop_event.wait(self.reconnect_delay)
                continue

            try:
                line = serial_port.readline()
                if not line:
                    continue

                text = line.decode(errors="ignore").rstrip("\r\n")
                print(f"[RX] {text}")
            except (OSError, AttributeError) as exc:
                # Windows 읽기가 끝나기 전에 쓰기 실패로 포트가 닫힐 수 있다.
                with self.lock:
                    if self.serial is serial_port:
                        print(f"[ERROR] Serial exception: {exc}")
                        self._close_serial()
                self.stop_event.wait(self.reconnect_delay)

    @staticmethod
    def _write_command(serial_port, command, log=True):
        payload = f"{command}\n".encode("ascii")
        if serial_port.write(payload) != len(payload):
            raise serial.SerialTimeoutException("Incomplete serial write")
        if log:
            print(f"[TX] {command}")

    def send_command(self, command, remember_state=False):
        """단일 시리얼 명령을 전송하고, 필요하면 재연결 후 보낼 상태로 기억함."""
        if command is None:
            return

        with self.lock:
            if self.stop_event.is_set():
                return
            log = not remember_state or command != self.last_state_command
            if remember_state:
                self.last_state_command = command
                self.last_state_at = time.monotonic()
            serial_port = self.serial

            if serial_port and serial_port.is_open:
                try:
                    self._write_command(serial_port, command, log=log)
                    return
                except OSError as exc:
                    print(f"[ERROR] Failed to send: {exc}")
                    self._close_serial()

        if log:
            print("[WARN] Not connected. Will send the current state once connected." if remember_state else "[WARN] Not connected. Cannot send.")

    def send_states(self, statuses):
        """확정 상태를 전송하고 확인 중이거나 선택되지 않은 LED는 끈다."""
        codes = {0: "0", 1: "1", None: "-"}
        state_text = "".join(codes[status] for status in statuses[:LED_EQUIPMENT_COUNT])
        self.send_command(f"M:{state_text.ljust(FIRMWARE_EQUIPMENT_COUNT, '-')}", remember_state=True)

    def send_user_command(self, user_input):
        """사용자 입력 명령을 검증된 Arduino 명령으로 바꿔 전송함."""
        command = self._normalize_command(user_input)
        if command:
            self.send_command(command)

    def _normalize_command(self, user_input):
        """여러 입력 형식을 Arduino 명령 프로토콜 형식으로 정규화함."""
        user = user_input.strip()
        if not user:
            return None

        lower_user = user.lower()
        upper_user = user.upper()

        if lower_user == "help":
            self.print_help()
            return None

        if len(user) == 1 and user in ("0", "1", "a", "c"):
            return user

        if upper_user.startswith("S:"):
            payload = user[2:]
            if len(payload) <= FIRMWARE_EQUIPMENT_COUNT and is_valid_state_string(payload):
                return f"S:{payload}"
            print(f"[WARN] S: accepts 1–{FIRMWARE_EQUIPMENT_COUNT} binary digits. Example: S:1010")
            return None

        if upper_user.startswith("ALL:"):
            value = user[4:]
            if value in ("0", "1"):
                return f"ALL:{value}"
            print("[WARN] ALL: must be followed by 0 or 1. Example: ALL:1")
            return None

        if ":" in user:
            left, right = upper_user.split(":", 1)
            prefix = "E" if left.startswith("E") else ""
            index = left.removeprefix("E")
            if index and index.isascii() and index.isdecimal() and right in ("0", "1"):
                index = index.lstrip("0") or "0"
                if len(index) == 1 and int(index) < FIRMWARE_EQUIPMENT_COUNT:
                    return f"{prefix}{index}:{right}"
            print(f"[WARN] Expected a device index from 0 to {FIRMWARE_EQUIPMENT_COUNT - 1} and a bit. Example: E0:1")
            return None

        if len(user) <= FIRMWARE_EQUIPMENT_COUNT and is_valid_state_string(user):
            return f"S:{user}"

        print("[WARN] Unknown command format. Type 'help' for usage.")
        return None

    def _input_loop(self, on_exit):
        """콘솔 입력을 반복해서 받아 시리얼 명령으로 전달하는 함수."""
        self.print_help()
        while not self.stop_event.is_set():
            try:
                user = input("Enter serial command (help / quit): ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n[INFO] Serial console stopped.")
                if on_exit:
                    on_exit()
                return

            if user.lower() in ("exit", "quit"):
                print("[INFO] Exit requested from serial console.")
                if on_exit:
                    on_exit()
                return

            self.send_user_command(user)

    @staticmethod
    def print_help():
        """터미널 사용자가 입력할 수 있는 시리얼 명령 예시를 출력함."""
        print(
            f"""
Serial commands:
  0 / 1 / a / c
  1010 or S:1010  (ROI 1~{LED_EQUIPMENT_COUNT}, 0=Green/Empty, 1=Red/Occupied)
  ALL:1 or ALL:0
  E0:1 or E1:0
  2:1 or 3:0
  help
  exit or quit
"""
        )


class GymDashboard:
    """Tkinter 창에 각 운동기구의 AI 감지 상태와 확정 대기 시간을 표시하는 클래스."""

    def __init__(self, equipment_count, bike_index=None, guide_lookup=None):
        """대시보드 창과 캔버스를 만들고 운동기구 표시 영역을 초기화함."""
        self.root = tk.Tk()
        self.root.title("Project F · Gym AI Dashboard")
        self.root.configure(bg="#0f172a")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.is_open = True
        self.bike_index = bike_index
        self.bike_status = None
        self.guide_lookup = guide_lookup
        self.guide_videos = {False: BIKE_VIDEO, True: WALK_VIDEO}

        rows = (equipment_count + 2) // 3
        height = 154 + rows * 117 + (65 if bike_index is not None else 0)
        self.canvas = tk.Canvas(
            self.root,
            width=720,
            height=height,
            scrollregion=(0, 0, 720, height),
            bg="#0f172a",
            highlightthickness=0,
        )
        if height > self.root.winfo_screenheight() - 100:
            self.canvas.configure(height=self.root.winfo_screenheight() - 100)
            scrollbar = tk.Scrollbar(self.root, orient="vertical", command=self.canvas.yview)
            scrollbar.pack(side="right", fill="y")
            self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(fill="both", expand=True)
        self.root.resizable(False, False)

        self.status_items = []
        self.status_text_items = []
        self.detail_items = []
        self.timer_items = []
        self._draw_equipment_cards(equipment_count)
        if bike_index is not None:
            self._draw_exercise_guide(height - 72)

    def _draw_equipment_cards(self, equipment_count):
        """운동 기구마다 상태, 점유 확률, 확정 대기 시간을 표시한다."""
        self.canvas.create_text(
            32, 37, text="기구 사용 현황", anchor="w", fill="#f8fafc",
            font=("Malgun Gothic", 22, "bold"),
        )
        self.canvas.create_text(
            32, 82, text=f"카메라 영역 {equipment_count}개  ·  LED 연동 최대 {LED_EQUIPMENT_COUNT}개",
            anchor="w", fill="#94a3b8", font=("Malgun Gothic", 10),
        )
        self.canvas.create_line(32, 108, 688, 108, fill="#334155")
        for idx in range(equipment_count):
            row, column = divmod(idx, 3)
            x = 32 + column * 222
            y = 130 + row * 117
            self.canvas.create_rectangle(
                x, y, x + 212, y + 106, fill="#1e293b", outline="#334155",
            )
            self.status_items.append(self.canvas.create_oval(
                x + 16, y + 18, x + 26, y + 28, fill="#94a3b8", outline="",
            ))
            self.status_text_items.append(self.canvas.create_text(
                x + 34, y + 24, text="확인 중", anchor="w", fill="#94a3b8",
                font=("Malgun Gothic", 10, "bold"),
            ))
            device_type = "LED" if idx < LED_EQUIPMENT_COUNT else "화면"
            self.canvas.create_text(
                x + 194, y + 24, text=device_type, anchor="e", fill="#94a3b8",
                font=("Malgun Gothic", 9),
            )
            self.canvas.create_text(
                x + 16, y + 52,
                text="실내 자전거" if idx == self.bike_index else f"기구 {idx + 1}",
                anchor="w", fill="#f8fafc",
                font=("Malgun Gothic", 13, "bold"),
            )
            self.detail_items.append(self.canvas.create_text(
                x + 16, y + 76, text="점유 확률 —", anchor="w", fill="#cbd5e1",
                font=("Malgun Gothic", 9),
            ))
            self.timer_items.append(self.canvas.create_text(
                x + 194, y + 92, text="", anchor="e", fill="#fbbf24",
                font=("Malgun Gothic", 9, "bold"),
            ))

    def _draw_exercise_guide(self, y):
        self.canvas.create_rectangle(32, y, 688, y + 52, fill="#172749", outline="#334155")
        self.guide_caption = self.canvas.create_text(
            48, y + 26, anchor="w", fill="#dbeafe", font=("Malgun Gothic", 10),
        )
        self.guide_button = tk.Button(
            self.canvas, command=self._open_exercise_video, width=14,
            bg="#dbeafe", fg="#172749", activebackground="#bfdbfe",
            font=("Malgun Gothic", 10, "bold"), relief="flat", cursor="hand2",
        )
        self.canvas.create_window(671, y + 26, window=self.guide_button, anchor="e")
        self._update_exercise_guide()

    def _update_exercise_guide(self):
        if self.bike_status is None:
            self.canvas.itemconfig(self.guide_caption, text="국민체력100 · 실내 자전거 상태 확인 중")
            self.guide_button.configure(text="확인 중", state="disabled")
            return

        occupied = self.bike_status == 1
        video = self.guide_videos[occupied]
        self.canvas.itemconfig(self.guide_caption, text=f"국민체력100 · {video.title}")
        self.guide_button.configure(text="대체 운동 보기" if occupied else "사용법 보기", state="normal")

    def _open_exercise_video(self):
        if self.bike_status is None:
            return
        video = self.guide_videos[self.bike_status == 1]
        if not webbrowser.open(video.url):
            print(f"[안내] 브라우저를 열지 못했습니다. 영상 링크 {video.url}")

    def update_equipment(
        self,
        idx,
        confirmed_status,
        occupied_prob,
        transition_label=None,
        elapsed_seconds=0.0,
        confirm_seconds=0.0,
    ):
        """특정 ROI의 확정 상태, AI 확률, 전환 타이머를 대시보드에 반영함."""
        if idx >= len(self.status_items):
            return

        fill, status_text = {None: ("#94a3b8", "확인 중"), 0: ("#4ade80", "사용 가능"), 1: ("#f87171", "사용 중")}[confirmed_status]
        timer_text = ""

        if transition_label and elapsed_seconds > 0:
            timer_text = f"확정 대기 {elapsed_seconds:.1f}/{confirm_seconds:.0f}초"

        self.canvas.itemconfig(self.status_items[idx], fill=fill)
        self.canvas.itemconfig(self.status_text_items[idx], text=status_text, fill=fill)
        self.canvas.itemconfig(
            self.detail_items[idx],
            text=f"점유 확률 {int(occupied_prob * 100)}%" if occupied_prob is not None else "점유 확률 —",
        )
        self.canvas.itemconfig(self.timer_items[idx], text=timer_text)
        if idx == self.bike_index and confirmed_status != self.bike_status:
            self.bike_status = confirmed_status
            self._update_exercise_guide()

    def pump(self):
        """Tkinter 이벤트를 한 번 처리하고 창이 살아 있는지 반환하는 함수."""
        if not self.is_open:
            return False

        try:
            if self.guide_lookup is not None and self.guide_lookup.done():
                self.guide_videos = self.guide_lookup.result()
                self.guide_lookup = None
            self.root.update_idletasks()
            self.root.update()
            return self.is_open
        except tk.TclError:
            self.is_open = False
            return False

    def close(self):
        """대시보드 창을 닫고 이후 업데이트가 중단되도록 표시함."""
        if not self.is_open:
            return

        self.is_open = False
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def run_startup_check():
    """모델을 불러와 한 번 추론하고 감지된 장치와 설정을 출력한다."""
    print("[정보] 실행 환경을 점검합니다.")
    model, labels, occupied_index = load_classifier()
    sample = np.zeros((224, 224, 3), dtype=np.uint8)
    classify_roi(model, sample)

    print(f"[정보] 모델 입력/출력: {model.input_shape} -> {model.output_shape}")
    print(f"[정보] 라벨 목록: {labels}")
    print(f"[정보] 샘플 추론 성공 · Occupied 클래스 index: {occupied_index}")
    print(f"[정보] ROI 최대 {ROI_MAX_COUNT}개 · LED 연동 최대 {LED_EQUIPMENT_COUNT}개")

    devices = get_directshow_camera_devices()
    print(f"[정보] 카메라 시도 순서: {parse_camera_indexes(devices)}")
    for index, name in enumerate(devices):
        print(f"[정보] DirectShow 카메라 {index}: {name}")

    print(f"[정보] 시리얼 사용 여부: {ENABLE_SERIAL}, 설정 포트: {SERIAL_PORT}, baud: {SERIAL_BAUD}")
    for port in get_serial_ports():
        print(f"[정보] 감지된 시리얼 포트: {port.device} | {port.description}")
    print(f"[정보] 시리얼 연결 후보 순서: {get_serial_port_candidates()}")
    return 0


def run_camera_check():
    """카메라가 유효한 프레임을 제공하는지 확인한다."""
    cap = open_camera()
    if cap is None:
        print("[오류] 사용 가능한 카메라를 열 수 없습니다.")
        return 1
    cap.release()
    print("[정보] 카메라 프레임 확인 완료")
    return 0


def run_serial_check():
    """시리얼 후보 목록을 출력하고 포트가 열리는지 확인한다."""
    print("[정보] 블루투스/아두이노 시리얼 연결을 점검합니다.")
    for port in get_serial_ports():
        print(f"[정보] 현재 사용 가능한 포트: {port.device} | {port.description}")

    for record in get_windows_port_device_records():
        print(f"[정보] Windows 포트 기록: {record.get('Status')} | {record.get('FriendlyName')}")

    for candidate in get_serial_port_candidates():
        try:
            with serial.Serial(candidate, SERIAL_BAUD, timeout=1):
                print(f"[정보] 포트 열기 성공: {candidate} @ {SERIAL_BAUD}")
            return 0
        except (OSError, ValueError) as exc:
            print(f"[오류] 연결 테스트 실패: {candidate} @ {SERIAL_BAUD} | {exc}")

    print("[안내] Arduino USB 연결 또는 HC-06 페어링과 송신(Outgoing) COM 포트를 확인하세요.")
    return 1


def run_led_test():
    """LED 패턴을 전송한다. 명령 전송 후 실제 점등은 육안으로 확인한다."""
    patterns = ("1000", "0100", "0010", "0001", "1010", "0101", "0000")
    for port in get_serial_port_candidates():
        try:
            connection = serial.Serial(port, SERIAL_BAUD, timeout=0.2, write_timeout=1)
        except (OSError, ValueError) as exc:
            print(f"[오류] 포트를 열 수 없습니다: {port} @ {SERIAL_BAUD} | {exc}")
            continue

        try:
            with connection:
                time.sleep(2)
                for pattern in patterns:
                    BluetoothSerialBridge._write_command(connection, f"S:{pattern}")
                    deadline = time.monotonic() + 0.5
                    while time.monotonic() < deadline:
                        line = connection.readline()
                        if line:
                            print(f"[RX-TEST] {line.decode(errors='replace').rstrip()}")
                    time.sleep(0.4)
        except OSError as exc:
            print(f"[오류] LED 테스트 실패: {port} @ {SERIAL_BAUD} | {exc}")
            return 1

        print("[정보] LED 테스트 명령 전송 완료. 각 LED의 점등을 확인하세요.")
        return 0

    print("[오류] 테스트할 시리얼 포트를 열 수 없습니다.")
    return 1


def select_rois(cap):
    """영상에서 운동 기구가 있는 사각형을 최대 설정 개수만큼 선택한다."""
    window = "Select ROI (Space/Enter to save, c to finish)"
    print(f"[안내] 기구 영역을 순서대로 드래그하세요. 최대 {ROI_MAX_COUNT}개까지 선택할 수 있습니다.")
    print("[안내] Space 또는 Enter로 저장합니다. 영역을 저장한 뒤 c를 누르면 선택을 마칩니다.")
    print(f"[안내] 처음 최대 {LED_EQUIPMENT_COUNT}개는 Arduino LED와 대응합니다.")
    rois = []
    try:
        for _ in range(ROI_MAX_COUNT):
            frame = read_camera_frame(cap)
            if frame is None:
                raise RuntimeError("ROI를 선택하는 중 카메라 프레임을 읽을 수 없습니다.")

            roi = cv2.selectROI(window, frame, showCrosshair=False, fromCenter=False)
            if roi[2] <= 0 or roi[3] <= 0:
                break
            rois.append(roi)
            print(f"[정보] 기구 {len(rois)}번 영역 설정 완료: {roi}")
    finally:
        try:
            cv2.destroyWindow(window)
        except cv2.error:
            pass

    return rois


def monitor_frames(cap, rois, classifier, dashboard, serial_bridge, stop_event):
    """실시간 분류와 연속 감지 시간에 따른 상태 변경을 화면과 LED에 반영한다."""
    model, labels, occupied_index = classifier
    equipment = [EquipmentState() for _ in rois]
    prediction_errors = [False] * len(rois)
    last_led_statuses = None
    last_led_sent_at = 0.0
    window = "Gym AI Real-time Monitoring"
    print("[정보] 모니터링을 시작합니다. 창을 닫거나 영상 창에서 q를 누르면 종료됩니다.")

    while dashboard.pump() and not stop_event.is_set():
        frame = read_camera_frame(cap, attempts=3, delay=0.02)
        if frame is None:
            raise RuntimeError("모니터링 중 카메라 프레임을 읽을 수 없습니다.")
        display_frame = frame.copy()

        for idx, (x, y, w, h) in enumerate(rois):
            tracker = equipment[idx]
            try:
                probabilities = classify_roi(model, frame[y:y + h, x:x + w])
            except (ValueError, cv2.error) as exc:
                tracker.reset()
                dashboard.update_equipment(idx, None, None)
                if not prediction_errors[idx]:
                    print(f"[경고] 기구 {idx + 1} 영역 처리 실패: {exc}")
                    prediction_errors[idx] = True
                cv2.rectangle(display_frame, (x, y), (x + w, y + h), (148, 163, 184), 1)
                continue

            prediction_errors[idx] = False
            occupied_prob = float(probabilities[occupied_index])
            previous = tracker.confirmed
            transition_label, elapsed, required = tracker.observe(occupied_prob, time.monotonic())
            confirmed = tracker.confirmed
            status, color = {None: ("Checking", (148, 163, 184)), 0: ("Empty", (0, 255, 0)), 1: ("Occupied", (0, 0, 255))}[confirmed]
            if confirmed != previous:
                print(f"Gym_{idx + 1} Status {confirmed} ({status})")
            dashboard.update_equipment(idx, confirmed, occupied_prob, transition_label, elapsed, required)
            timer = f" | {transition_label} {elapsed:.1f}/{required:.0f}s" if transition_label else ""
            text = f"Gym_{idx + 1}: {status} | AI Occ {int(occupied_prob * 100)}%{timer}"
            best = int(np.argmax(probabilities))
            raw_text = f"Raw: {get_label_name(labels[best])} {int(probabilities[best] * 100)}%"
            cv2.rectangle(display_frame, (x, y), (x + w, y + h), color, 2)
            cv2.putText(display_frame, text, (x, max(y - 10, 20)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
            cv2.putText(display_frame, raw_text, (x, y + h + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)

        led_statuses = [tracker.confirmed for tracker in equipment[:LED_EQUIPMENT_COUNT]]
        now = time.monotonic()
        if serial_bridge is not None and (led_statuses != last_led_statuses or now - last_led_sent_at >= LED_HEARTBEAT_SECONDS):
            serial_bridge.send_states(led_statuses)
            last_led_statuses = led_statuses
            last_led_sent_at = now

        cv2.imshow(window, display_frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
        try:
            if cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                break
        except cv2.error:
            break


def run_ai_monitor(bike_roi=None):
    """모델과 장치를 준비하고, 종료 경로에 관계없이 자원을 정리한다."""
    print("[정보] AI 모델을 불러오는 중입니다.")
    classifier = load_classifier()
    cap = open_camera()
    if cap is None:
        print("[오류] 카메라를 열 수 없습니다. 연결과 카메라 index를 확인하세요.")
        return 1

    dashboard = None
    serial_bridge = None
    try:
        rois = select_rois(cap)
        if not rois:
            print("[정보] 선택한 영역이 없어 종료합니다.")
            return 0

        bike_index = None
        guide_lookup = None
        if bike_roi is not None:
            if bike_roi <= len(rois):
                bike_index = bike_roi - 1
                service_key = os.environ.get("KSPO_SERVICE_KEY", "").strip()
                if service_key:
                    guide_lookup = Future()
                    threading.Thread(
                        target=lambda: guide_lookup.set_result(refresh_exercise_guides(service_key)),
                        daemon=True,
                    ).start()
            else:
                print(f"[안내] 선택한 영역에 ROI {bike_roi}번이 없어 운동 영상 안내를 건너뜁니다.")
        dashboard = GymDashboard(len(rois), bike_index, guide_lookup)
        stop_event = threading.Event()
        if ENABLE_SERIAL:
            serial_bridge = BluetoothSerialBridge(SERIAL_PORT, SERIAL_BAUD, SERIAL_RECONNECT_DELAY)
            serial_bridge.start()
            if ENABLE_SERIAL_CONSOLE:
                serial_bridge.start_console(on_exit=stop_event.set)

        monitor_frames(cap, rois, classifier, dashboard, serial_bridge, stop_event)
        return 0
    finally:
        if serial_bridge is not None:
            serial_bridge.send_states([])
            serial_bridge.stop()
        if dashboard is not None:
            dashboard.close()
        cap.release()
        cv2.destroyAllWindows()


def main(argv=None):
    """명령행 옵션을 해석해 점검 모드 또는 실시간 모니터링을 실행한다."""
    parser = argparse.ArgumentParser(description="Project F 스마트 헬스장 기구 모니터")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="모델·라벨·샘플 추론 및 장치 목록 점검")
    modes.add_argument("--camera-check", action="store_true", help="카메라 연결과 프레임 수신 점검")
    modes.add_argument("--serial-check", action="store_true", help="COM 포트 목록과 포트 열기 점검")
    modes.add_argument("--led-test", action="store_true", help="Arduino에 LED 점등 패턴 전송")
    modes.add_argument("--exercise-guide", metavar="ROI", type=int, help="지정한 실내 자전거 ROI에 운동 영상 안내 추가")
    args = parser.parse_args(argv)
    if args.exercise_guide is not None and not 1 <= args.exercise_guide <= ROI_MAX_COUNT:
        parser.error(f"--exercise-guide의 ROI 번호는 1~{ROI_MAX_COUNT}여야 합니다.")
    try:
        if args.check:
            return run_startup_check()
        if args.camera_check:
            return run_camera_check()
        if args.serial_check:
            return run_serial_check()
        if args.led_test:
            return run_led_test()
        return run_ai_monitor(bike_roi=args.exercise_guide)
    except (OSError, RuntimeError, cv2.error, tk.TclError) as exc:
        print(f"[오류] {exc}")
        return 1
