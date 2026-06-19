"""Project_F의 ROI, OpenCV, GUI, 시리얼 통신, AI 모델 기능을 구현한 모듈."""

from project_f_common import *


def get_directshow_camera_devices():
    """Windows DirectShow에서 인식한 카메라 장치 이름 목록을 가져오는 함수."""
    if FilterGraph is None:
        return []
    try:
        graph = FilterGraph()
        return graph.get_input_devices()
    except Exception as exc:
        print(f"[경고] DirectShow 카메라 목록을 읽지 못했습니다: {exc}")
        return []


def get_camera_device_name(camera_index):
    """카메라 index에 해당하는 DirectShow 장치 이름을 반환하는 함수."""
    devices = get_directshow_camera_devices()
    if 0 <= camera_index < len(devices):
        return devices[camera_index]
    return ""


def is_integrated_camera_name(device_name):
    """장치 이름이 노트북 내장 카메라 계열인지 판별함."""
    lowered_name = device_name.lower()
    integrated_keywords = ("integrated", "windows studio", "ir camera")
    return any(keyword in lowered_name for keyword in integrated_keywords)


def find_preferred_camera_indexes():
    """설정된 카메라 이름 또는 USB 키워드에 맞는 카메라 index 후보를 찾는 함수."""
    devices = get_directshow_camera_devices()
    if not devices:
        return []

    preferred_text = PREFERRED_CAMERA_NAME.lower()
    preferred_indexes = [
        index
        for index, device_name in enumerate(devices)
        if preferred_text in device_name.lower()
    ]

    if preferred_indexes:
        return preferred_indexes

    usb_indexes = [
        index
        for index, device_name in enumerate(devices)
        if "usb" in device_name.lower() and "integrated" not in device_name.lower()
    ]
    return usb_indexes


def parse_camera_indexes():
    """환경변수와 장치 목록을 바탕으로 실제 시도할 카메라 index 순서를 만드는 함수."""
    raw_indexes = os.environ.get("USB_CAMERA_INDEXES")
    preferred_indexes = find_preferred_camera_indexes()

    if preferred_indexes:
        return tuple(preferred_indexes)

    if raw_indexes:
        candidates = raw_indexes.split(",")
    elif os.environ.get("USB_CAMERA_INDEX"):
        preferred_index = os.environ["USB_CAMERA_INDEX"]
        candidates = [preferred_index, *[str(index) for index in DEFAULT_CAMERA_INDEXES]]
    elif FilterGraph is not None:
        candidates = [str(index) for index in DEFAULT_CAMERA_INDEXES] if ALLOW_INTEGRATED_CAMERA else []
    else:
        candidates = [str(index) for index in DEFAULT_CAMERA_INDEXES] if ALLOW_INTEGRATED_CAMERA else []

    camera_indexes = []
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate:
            continue
        try:
            camera_index = int(candidate)
        except ValueError:
            print(f"[경고] 잘못된 카메라 index 값은 건너뜁니다: {candidate}")
            continue
        if camera_index not in camera_indexes:
            camera_indexes.append(camera_index)

    return tuple(camera_indexes or (DEFAULT_CAMERA_INDEXES if ALLOW_INTEGRATED_CAMERA else ()))


CAMERA_INDEXES = parse_camera_indexes()
CAMERA_READ_ATTEMPTS = 10
CAMERA_READ_DELAY = 0.1
BASE_DIR = Path(__file__).resolve().parent


def get_serial_ports():
    """현재 Windows에서 사용 가능한 시리얼/블루투스 COM 포트 목록을 반환하는 함수."""
    return list(list_ports.comports())


def get_serial_port_candidates():
    """설정값과 감지 결과를 합쳐 중복 없는 시리얼 포트 후보 목록을 만드는 함수."""
    ports = get_serial_ports()
    candidates = []

    def add_candidate(port_name):
        """중복을 피하면서 후보 포트 이름을 목록에 추가함."""
        if port_name and port_name not in candidates:
            candidates.append(port_name)

    if SERIAL_PORT.upper() != "AUTO":
        add_candidate(SERIAL_PORT)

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
        "Get-PnpDevice -Class Ports -ErrorAction SilentlyContinue | "
        "Select-Object Status,FriendlyName,InstanceId | ConvertTo-Json -Compress"
    )
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except Exception as exc:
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


def detect_serial_port():
    """우선 포트, Arduino/블루투스 키워드, 첫 번째 포트 순서로 사용할 COM 포트를 고르는 함수."""
    candidates = get_serial_port_candidates()
    return candidates[0] if candidates else None


def prepare_model_path(model_path):
    """한글 경로에서 H5 모델 로드가 실패하지 않도록 필요하면 ASCII 캐시 경로로 복사함."""
    model_path = Path(model_path).resolve()
    path_text = str(model_path)

    try:
        path_text.encode("ascii")
        return path_text
    except UnicodeEncodeError:
        pass

    cache_root = Path(os.environ.get("PROJECT_F_MODEL_CACHE", r"C:\Temp\Project_F_model_cache"))
    cache_root.mkdir(parents=True, exist_ok=True)
    cached_model_path = cache_root / model_path.name

    if (
        not cached_model_path.exists()
        or cached_model_path.stat().st_size != model_path.stat().st_size
        or cached_model_path.stat().st_mtime < model_path.stat().st_mtime
    ):
        shutil.copy2(model_path, cached_model_path)

    return str(cached_model_path)


def read_camera_frame(cap, attempts=CAMERA_READ_ATTEMPTS, delay=CAMERA_READ_DELAY):
    """카메라 프레임을 여러 번 재시도해 유효한 프레임 하나를 읽는 함수."""
    for _ in range(attempts):
        ret, frame = cap.read()
        if ret and frame is not None and frame.size > 0:
            return frame
        time.sleep(delay)

    return None


def open_camera(camera_indexes=CAMERA_INDEXES):
    """설정된 카메라 후보를 순서대로 열어 실제 프레임을 읽을 수 있는 카메라를 반환하는 함수."""
    devices = get_directshow_camera_devices()
    if devices:
        for device_index, device_name in enumerate(devices):
            print(f"[정보] DirectShow 카메라 {device_index}: {device_name}")

    if not camera_indexes:
        print(f"[오류] '{PREFERRED_CAMERA_NAME}' USB 카메라를 찾지 못했습니다.")
        print("[안내] Windows 카메라 앱에서 보이는 이름과 맞추려면 PREFERRED_CAMERA_NAME 환경 변수를 설정하세요.")
        print("[안내] 임시로 내장 카메라도 허용하려면 ALLOW_INTEGRATED_CAMERA=1 로 실행하세요.")
        return None

    print(f"[정보] 카메라 시도 순서: {camera_indexes} (장치 이름 기준 USB 카메라만 기본 허용)")
    for camera_index in camera_indexes:
        device_name = get_camera_device_name(camera_index)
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
        labels = [line.strip() for line in label_file.readlines() if line.strip()]
    if not labels:
        raise ValueError("labels.txt가 비어 있습니다.")
    return labels


def validate_model_and_labels(loaded_model, labels):
    """모델 출력 개수와 라벨 개수가 맞는지 확인하고 입력 크기 경고를 출력함."""
    output_shape = loaded_model.output_shape
    if isinstance(output_shape, list):
        output_shape = output_shape[0]

    output_count = output_shape[-1]
    if output_count != len(labels):
        raise ValueError(
            f"모델 출력 개수({output_count})와 labels.txt 라벨 개수({len(labels)})가 다릅니다."
        )

    input_shape = loaded_model.input_shape
    if isinstance(input_shape, list):
        input_shape = input_shape[0]

    if len(input_shape) == 4 and tuple(input_shape[1:]) != (224, 224, 3):
        print(f"[경고] 모델 입력 형태가 Teachable Machine 기본값 (None, 224, 224, 3)과 다릅니다: {input_shape}")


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

    def _resolve_port(self):
        """AUTO 설정이면 현재 연결된 장치에서 사용할 포트를 자동 감지함."""
        ports = self._resolve_ports()
        return ports[0] if ports else None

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
            try:
                serial_port = serial.Serial(port, self.baud, timeout=1)
                time.sleep(2)
                with self.lock:
                    self.serial = serial_port
                print(f"[INFO] Connected to {port} at {self.baud} baud")

                if self.last_state_command:
                    self.send_command(self.last_state_command, remember_state=False)
                return True
            except Exception as exc:
                print(f"[ERROR] Could not open {port}: {exc}")
                with self.lock:
                    self.serial = None

        return False

    def close_serial(self):
        """현재 열려 있는 시리얼 포트를 닫고 연결 상태를 비움."""
        with self.lock:
            serial_port = self.serial
            self.serial = None

        if serial_port:
            try:
                serial_port.close()
            except Exception:
                pass
            print("[INFO] Serial closed")

    def stop(self):
        """수신 루프를 멈추고 시리얼 포트를 닫음."""
        self.stop_event.set()
        self.close_serial()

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
            except serial.SerialException as exc:
                print(f"[ERROR] Serial exception: {exc}")
                self.close_serial()
                self.stop_event.wait(self.reconnect_delay)
            except Exception as exc:
                print(f"[ERROR] Reader thread exception: {exc}")
                self.stop_event.wait(0.5)

    def send_command(self, command, remember_state=False):
        """단일 시리얼 명령을 전송하고, 필요하면 재연결 후 보낼 상태로 기억함."""
        if command is None:
            return

        if remember_state:
            self.last_state_command = command

        payload = f"{command}\n".encode()
        send_failed = False
        with self.lock:
            serial_port = self.serial

            if serial_port and serial_port.is_open:
                try:
                    serial_port.write(payload)
                    print(f"[TX] {command}")
                    return
                except Exception as exc:
                    print(f"[ERROR] Failed to send: {exc}")
                    send_failed = True

        if send_failed:
            self.close_serial()
        print("[WARN] Not connected. Command will be sent after reconnect." if remember_state else "[WARN] Not connected. Cannot send.")
        if remember_state:
            return
        if not send_failed:
            self.close_serial()

    def send_states(self, statuses):
        """ROI 상태 배열을 Arduino가 이해하는 S:1010 형식으로 변환해 전송함."""
        led_statuses = list(statuses[:LED_EQUIPMENT_COUNT])
        if len(led_statuses) < LED_EQUIPMENT_COUNT:
            led_statuses.extend([0] * (LED_EQUIPMENT_COUNT - len(led_statuses)))
        state_text = "".join(str(int(status)) for status in led_statuses)
        self.send_command(f"S:{state_text}", remember_state=True)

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
            if is_valid_state_string(payload):
                return f"S:{payload}"
            print("[WARN] S: must be followed by only 0/1 values. Example: S:1010")
            return None

        if upper_user.startswith("ALL:"):
            value = user[4:]
            if value in ("0", "1"):
                return f"ALL:{value}"
            print("[WARN] ALL: must be followed by 0 or 1. Example: ALL:1")
            return None

        if upper_user.startswith("E") and ":" in user:
            left, right = user.split(":", 1)
            index_text = left[1:]
            if index_text.isdigit() and right in ("0", "1"):
                return f"E{int(index_text)}:{right}"
            print("[WARN] Expected E<index>:<0|1>. Example: E0:1")
            return None

        if ":" in user:
            left, right = user.split(":", 1)
            if left.isdigit() and right in ("0", "1"):
                return f"{int(left)}:{right}"
            print("[WARN] Expected index:value. Example: 2:1")
            return None

        if is_valid_state_string(user):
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

    def __init__(self, equipment_count):
        """대시보드 창과 캔버스를 만들고 운동기구 표시 영역을 초기화함."""
        self.root = tk.Tk()
        self.root.title("Gym AI Dashboard")
        self.root.geometry("720x460")
        self.root.configure(bg="#f3f5f7")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.is_open = True

        self.canvas = tk.Canvas(
            self.root,
            width=720,
            height=460,
            bg="#f3f5f7",
            highlightthickness=0,
        )
        self.canvas.pack(fill="both", expand=True)

        self.status_items = []
        self.detail_items = []
        self.timer_items = []
        self._draw_floor_plan(equipment_count)

    def _draw_floor_plan(self, equipment_count):
        """운동기구 개수에 맞춰 간단한 헬스장 평면도와 상태 표시 요소를 그림."""
        self.canvas.create_rectangle(36, 36, 684, 424, outline="#9aa4af", width=3)
        self.canvas.create_line(36, 118, 684, 118, fill="#c3cad2", width=2)
        self.canvas.create_text(
            58,
            76,
            text="Gym Floor",
            anchor="w",
            fill="#263238",
            font=("Arial", 18, "bold"),
        )

        if equipment_count <= 0:
            self.canvas.create_text(
                360,
                245,
                text="No ROI",
                fill="#64748b",
                font=("Arial", 18, "bold"),
            )
            return

        columns = min(3, equipment_count)
        rows = (equipment_count + columns - 1) // columns
        cell_width = 600 / columns
        cell_height = 270 / rows
        start_x = 70
        start_y = 145

        for idx in range(equipment_count):
            col = idx % columns
            row = idx // columns
            x = start_x + col * cell_width
            y = start_y + row * cell_height

            self.canvas.create_rectangle(
                x,
                y,
                x + 145,
                y + 84,
                fill="#ffffff",
                outline="#d5dbe3",
                width=2,
            )
            self.canvas.create_rectangle(
                x + 18,
                y + 24,
                x + 110,
                y + 58,
                fill="#e8edf2",
                outline="#b8c1cc",
                width=2,
            )
            status_item = self.canvas.create_oval(
                x + 104,
                y + 18,
                x + 132,
                y + 46,
                fill="#22c55e",
                outline="#15803d",
                width=2,
            )
            self.canvas.create_text(
                x + 18,
                y + 10,
                text=f"Gym_{idx + 1}",
                anchor="w",
                fill="#263238",
                font=("Arial", 11, "bold"),
            )
            detail_item = self.canvas.create_text(
                x + 18,
                y + 68,
                text="Empty | AI 0%",
                anchor="w",
                fill="#334155",
                font=("Arial", 10),
            )
            timer_item = self.canvas.create_text(
                x + 104,
                y + 68,
                text="",
                anchor="w",
                fill="#b45309",
                font=("Arial", 10, "bold"),
            )

            self.status_items.append(status_item)
            self.detail_items.append(detail_item)
            self.timer_items.append(timer_item)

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

        is_occupied = confirmed_status == 1
        fill = "#ef4444" if is_occupied else "#22c55e"
        outline = "#b91c1c" if is_occupied else "#15803d"
        status_text = "Occupied" if is_occupied else "Empty"
        timer_text = ""

        if transition_label and elapsed_seconds > 0:
            timer_text = f"{transition_label} {elapsed_seconds:.1f}/{confirm_seconds:.0f}s"

        self.canvas.itemconfig(self.status_items[idx], fill=fill, outline=outline)
        self.canvas.itemconfig(
            self.detail_items[idx],
            text=f"{status_text} | AI {int(occupied_prob * 100)}%",
        )
        self.canvas.itemconfig(self.timer_items[idx], text=timer_text)

    def pump(self):
        """Tkinter 이벤트를 한 번 처리하고 창이 살아 있는지 반환하는 함수."""
        if not self.is_open:
            return False

        try:
            self.root.update_idletasks()
            self.root.update()
            return True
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
    """모델, 라벨, 카메라 후보, 시리얼 후보가 정상인지 시작 전 점검하는 함수."""
    print("[정보] 실행 환경을 점검합니다.")
    with open(os.devnull, "w", encoding="utf-8") as devnull:
        with contextlib.redirect_stderr(devnull):
            check_model = load_model(prepare_model_path(BASE_DIR / "keras_model.h5"), compile=False)
    check_class_names = load_class_names(BASE_DIR / "labels.txt")
    validate_model_and_labels(check_model, check_class_names)
    check_occupied_index = find_label_index(check_class_names, "Occupied")
    serial_ports = get_serial_ports()
    print(f"[정보] 모델 입력/출력: {check_model.input_shape} -> {check_model.output_shape}")
    print(f"[정보] 라벨 목록: {check_class_names}")
    print(f"[정보] Occupied 클래스 index: {check_occupied_index}")
    print(f"[정보] ROI 최대 개수: {ROI_MAX_COUNT}")
    print(f"[정보] LED 제어 ROI: 1~{LED_EQUIPMENT_COUNT}번만 Arduino로 전송")
    print(f"[정보] 카메라 시도 순서: {CAMERA_INDEXES}")
    directshow_devices = get_directshow_camera_devices()
    if directshow_devices:
        for device_index, device_name in enumerate(directshow_devices):
            print(f"[정보] DirectShow 카메라 {device_index}: {device_name}")
    else:
        print("[경고] DirectShow 카메라 장치 이름 목록을 읽지 못했습니다.")
    print(f"[정보] 시리얼 사용 여부: {ENABLE_SERIAL}, 설정 포트: {SERIAL_PORT}, 우선 포트: {SERIAL_PREFERRED_PORT}, baud: {SERIAL_BAUD}")
    if serial_ports:
        for port_info in serial_ports:
            print(f"[정보] 감지된 시리얼 포트: {port_info.device} | {port_info.description}")
        print(f"[정보] 시리얼 연결 후보 순서: {get_serial_port_candidates()}")
    else:
        print("[경고] 현재 감지된 시리얼/블루투스 포트가 없습니다.")
    print("[정보] 실행 환경 점검 완료")


def run_camera_check():
    """카메라를 실제로 열고 프레임을 읽을 수 있는지 확인하는 함수."""
    print("[정보] 카메라 연결을 점검합니다.")
    cap = open_camera()
    if cap is None:
        print("[오류] 사용 가능한 카메라를 찾지 못했습니다.")
        sys.exit(1)

    frame = read_camera_frame(cap)
    if frame is None:
        print("[오류] 카메라는 열렸지만 프레임을 읽지 못했습니다.")
        cap.release()
        sys.exit(1)

    print(f"[정보] 카메라 프레임 확인 완료: shape={frame.shape}")
    cap.release()
    cv2.destroyAllWindows()
    print("[정보] 카메라 점검 완료")


def run_serial_check():
    """감지된 COM 포트와 Windows 포트 기록을 확인하고 연결 테스트를 수행하는 함수."""
    print("[정보] 블루투스/아두이노 시리얼 연결을 점검합니다.")
    present_ports = get_serial_ports()
    if present_ports:
        for port_info in present_ports:
            print(f"[정보] 현재 사용 가능한 포트: {port_info.device} | {port_info.description} | {port_info.hwid}")
    else:
        print("[경고] 현재 사용 가능한 COM 포트가 없습니다.")

    known_records = get_windows_port_device_records()
    if known_records:
        for record in known_records:
            print(
                "[정보] Windows 포트 장치 기록: "
                f"{record.get('Status')} | {record.get('FriendlyName')} | {record.get('InstanceId')}"
            )
    else:
        print("[정보] Windows 포트 장치 기록도 없습니다.")

    candidates = get_serial_port_candidates()
    for candidate in candidates:
        try:
            serial_port = serial.Serial(candidate, SERIAL_BAUD, timeout=1)
            serial_port.close()
            print(f"[정보] 연결 테스트 성공: {candidate} @ {SERIAL_BAUD}")
            return
        except Exception as exc:
            print(f"[오류] 연결 테스트 실패: {candidate} @ {SERIAL_BAUD} | {exc}")

    print("[안내] COM9 기록은 있어도 Status가 Unknown이면 현재 연결된 포트가 아닙니다.")
    print("[안내] HC-06 전원/페어링/Windows Bluetooth COM 포트 생성을 확인한 뒤 다시 실행하세요.")


def run_led_test():
    """Arduino LED에 여러 S: 패턴을 보내 실제 점등 테스트를 수행하는 함수."""
    print("[정보] Arduino LED 4세트 테스트를 시작합니다.")
    port = detect_serial_port()
    if not port:
        print("[오류] 테스트할 시리얼 포트를 찾지 못했습니다.")
        sys.exit(1)

    patterns = ["S:1000", "S:0100", "S:0010", "S:0001", "S:1010", "S:0101", "S:0000"]
    try:
        serial_port = serial.Serial(port, SERIAL_BAUD, timeout=0.2)
        time.sleep(2)
        for command in patterns:
            serial_port.write(f"{command}\n".encode("ascii"))
            print(f"[TX-TEST] {command}")

            deadline = time.monotonic() + 0.5
            while time.monotonic() < deadline:
                line = serial_port.readline()
                if line:
                    print(f"[RX-TEST] {line.decode(errors='ignore').rstrip()}")
            time.sleep(0.4)
        serial_port.close()
        print("[정보] LED 테스트 명령 전송 완료")
    except Exception as exc:
        print(f"[오류] LED 테스트 실패: {port} @ {SERIAL_BAUD} | {exc}")
        sys.exit(1)


def run_ai_monitor():
    """모델 로드, ROI 선택, 실시간 예측, GUI 표시, Arduino 전송을 실행하는 함수."""
    # ==========================================
    # [환경 세팅] AI 모델 및 라벨 로드
    # ==========================================
    print("[정보] AI 모델을 로딩 중입니다. 잠시만 기다려 주세요...")
    # model = load_model("keras_model.h5", compile=False)  # 일반적인 로드 방식
    # 윈도우 환경 및 구버전 텐서플로우 호환성을 위한 가장 안전한 모델 로드 방식 적용:
    with open(os.devnull, "w", encoding="utf-8") as devnull:
        with contextlib.redirect_stderr(devnull):
            model = load_model(prepare_model_path(BASE_DIR / "keras_model.h5"), compile=False)
    class_names = load_class_names(BASE_DIR / "labels.txt")
    validate_model_and_labels(model, class_names)
    occupied_class_index = find_label_index(class_names, "Occupied")
    print("[정보] AI 모델 및 라벨 로드 완료")
    print(f"[정보] 탐지 클래스 목록: {class_names}\n")

    # ==========================================
    # 1. 카메라 연결 (USB 웹캠 index 입력, 보통 0 또는 1)
    # ==========================================
    cap = open_camera()

    if cap is None:
        print("[오류] 카메라를 열 수 없습니다. 연결 상태와 카메라 index를 확인하세요.")
        sys.exit()

    print("--- [스마트 헬스장] ROI 설정 및 실시간 AI 탐지 프로세스 시작 ---")
    print(f"1. 마우스로 운동 기구 영역을 순서대로 드래그하세요. 최대 {ROI_MAX_COUNT}개까지 저장됩니다.")
    print("2. 드래그 후 'Space' 또는 'Enter'를 누르면 해당 영역이 저장됩니다.")
    print(f"3. ROI 1~{LED_EQUIPMENT_COUNT} 상태만 Arduino LED {LED_EQUIPMENT_COUNT}세트로 전송됩니다. Empty=초록, Occupied=빨강")
    print(f"4. ROI {LED_EQUIPMENT_COUNT + 1}~{ROI_MAX_COUNT}은 화면/AI 모니터링만 하고 LED에는 반영하지 않습니다.")

    rois = []  # 지정된 ROI 좌표 (x, y, w, h)들을 저장할 리스트

    # 다중 ROI 지정 루프
    while True:
        roi_frame = read_camera_frame(cap)
        if roi_frame is None:
            print("[오류] 카메라 프레임을 읽을 수 없습니다. 다른 프로그램이 카메라를 사용 중인지 확인하세요.")
            break

        rect = cv2.selectROI("Select ROI (Press Space/Enter to save, Esc to finish)", roi_frame, False)
        
        # rect 구조: (x, y, w, h)
        if rect[2] > 0 and rect[3] > 0:  # 크기가 0이 아닌 정상적인 사각형인 경우
            rois.append(rect)
            print(f"[정보] 기구 {len(rois)}번 설정 완료: {rect}")
        else:
            if rois:
                print(f"[정보] ROI 선택을 종료합니다. 현재 ROI 개수: {len(rois)}")
            else:
                print("[정보] ROI 선택이 취소되어 프로그램을 종료합니다.")
            break
            
        if len(rois) == ROI_MAX_COUNT:
            print(f"\n[정보] 최대 {ROI_MAX_COUNT}개의 운동 기구 영역 설정이 완료되었습니다.")
            print("바로 실시간 AI 감지를 시작합니다.\n")
            break

    try:
        cv2.destroyWindow("Select ROI (Press Space/Enter to save, Esc to finish)")
    except cv2.error:
        pass

    if not rois:
        print("ROI가 지정되지 않아 프로그램을 종료합니다.")
        cap.release()
        cv2.destroyAllWindows()
        sys.exit()

    occupied_start_times = [None] * len(rois)
    empty_start_times = [None] * len(rois)
    confirmed_statuses = [0] * len(rois)
    last_reported_statuses = confirmed_statuses.copy()
    last_sent_statuses = None
    roi_error_reported = [False] * len(rois)
    dashboard = GymDashboard(len(rois))
    app_stop_event = threading.Event()
    serial_bridge = None

    if ENABLE_SERIAL:
        serial_bridge = BluetoothSerialBridge(SERIAL_PORT, SERIAL_BAUD, SERIAL_RECONNECT_DELAY)
        serial_bridge.start()
        print(f"[정보] 블루투스/아두이노 시리얼 연결 모드: {SERIAL_PORT} (preferred={SERIAL_PREFERRED_PORT})")
    else:
        print("[정보] ENABLE_SERIAL=0 설정으로 블루투스/아두이노 시리얼 전송을 비활성화했습니다.")

    if ENABLE_SERIAL and ENABLE_SERIAL_CONSOLE and serial_bridge is not None:
        serial_bridge.start_console(on_exit=app_stop_event.set)


    # ==========================================
    # 2. 실시간 AI 예측 및 모니터링 루프
    # ==========================================
    print("[정보] 실시간 AI 모니터링을 시작합니다. 종료하려면 영상 창에서 'q'를 누르세요.")

    while dashboard.pump() and not app_stop_event.is_set():
        frame = read_camera_frame(cap, attempts=3, delay=0.02)
        if frame is None:
            print("[오류] 프레임을 가져올 수 없습니다.")
            break

        # 원본 복사본 (화면에 사각형 가이드와 예측 텍스트를 그리기 위함)
        display_frame = frame.copy()

        # 저장된 ROI들을 순회하며 크롭 후 AI 예측 실행
        for idx, (x, y, w, h) in enumerate(rois):
            # [핵심] 이미지 크롭 (넘파이 슬라이싱 [y:y+h, x:x+w])
            crop_img = frame[y:y+h, x:x+w]
            
            if crop_img.size == 0:
                continue

            try:
                # ------------------------------------------
                # [AI 전처리] Teachable Machine 규격에 맞추기 (224x224)
                # ------------------------------------------
                # OpenCV 부모 이미지를 PIL 이미지로 변환
                rgb_img = cv2.cvtColor(crop_img, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(rgb_img)
                
                # 이미지 크기를 224x224로 리사이즈 및 중앙 크롭
                size = (224, 224)
                pil_img = ImageOps.fit(pil_img, size, Image.Resampling.LANCZOS)
                
                # 이미지를 넘파이 배열로 변환 후 정규화 (-1 ~ 1 방식)
                img_array = np.asarray(pil_img)
                normalized_img_array = (img_array.astype(np.float32) / 127.5) - 1.0
                
                # AI 모델 입력 규격에 맞게 차원 확장 (1, 224, 224, 3)
                data = np.expand_dims(normalized_img_array, axis=0)

                # ------------------------------------------
                # [AI 예측] 모델에 넣어 결과 도출
                # ------------------------------------------
                prediction = model.predict(data, verbose=0)
                roi_error_reported[idx] = False
                prediction_values = prediction[0]
                index = int(np.argmax(prediction_values))
                class_name = class_names[index]
                confidence_score = float(prediction_values[index])
                occupied_prob = float(prediction_values[occupied_class_index])

                # labels.txt의 "0 Empty" 에서 숫자 뒤의 실제 글자만 추출
                raw_status = get_label_name(class_name)
                raw_percent = int(confidence_score * 100)
                occupied_percent = int(occupied_prob * 100)

                now = time.monotonic()
                is_ai_occupied = occupied_prob >= OCCUPIED_THRESHOLD
                transition_label = None
                transition_elapsed = 0.0
                transition_seconds = 0.0

                if confirmed_statuses[idx] == 0:
                    empty_start_times[idx] = None
                    if is_ai_occupied:
                        if occupied_start_times[idx] is None:
                            occupied_start_times[idx] = now
                        transition_elapsed = now - occupied_start_times[idx]
                        transition_seconds = OCCUPIED_CONFIRM_SECONDS
                        transition_label = "Occ"

                        if transition_elapsed >= OCCUPIED_CONFIRM_SECONDS:
                            confirmed_statuses[idx] = 1
                            occupied_start_times[idx] = None
                            transition_label = None
                            transition_elapsed = 0.0
                            transition_seconds = 0.0
                    else:
                        occupied_start_times[idx] = None
                else:
                    occupied_start_times[idx] = None
                    if is_ai_occupied:
                        empty_start_times[idx] = None
                    else:
                        if empty_start_times[idx] is None:
                            empty_start_times[idx] = now
                        transition_elapsed = now - empty_start_times[idx]
                        transition_seconds = EMPTY_CONFIRM_SECONDS
                        transition_label = "Empty"

                        if transition_elapsed >= EMPTY_CONFIRM_SECONDS:
                            confirmed_statuses[idx] = 0
                            empty_start_times[idx] = None
                            transition_label = None
                            transition_elapsed = 0.0
                            transition_seconds = 0.0

                confirmed_status = "Occupied" if confirmed_statuses[idx] == 1 else "Empty"
                dashboard.update_equipment(
                    idx,
                    confirmed_statuses[idx],
                    occupied_prob,
                    transition_label,
                    transition_elapsed,
                    transition_seconds,
                )

                if confirmed_statuses[idx] != last_reported_statuses[idx]:
                    print(f"Gym_{idx+1} Status {confirmed_statuses[idx]} ({confirmed_status})")
                    last_reported_statuses[idx] = confirmed_statuses[idx]

                # ------------------------------------------
                # [화면 표시] 분석 결과에 따른 시각화 효과
                # ------------------------------------------
                # 10초 필터링 후 Occupied가 확정되면 빨간색, 아니면 초록색
                if confirmed_status == "Occupied":
                    color = (0, 0, 255)    # BGR: 빨간색
                else:
                    color = (0, 255, 0)    # BGR: 초록색

                # 화면에 기구 구역 사각형 그리기
                cv2.rectangle(display_frame, (x, y), (x + w, y + h), color, 2)
                
                # 박스 상단에는 확정 상태와 Occupied 확률, 하단에는 원본 AI 예측을 표시
                timer_text = ""
                if transition_label and transition_elapsed > 0:
                    timer_text = f" {transition_label} {transition_elapsed:.1f}/{transition_seconds:.0f}s"

                text_y = max(y - 10, 20)
                text = f"Gym_{idx+1}: {confirmed_status} | AI Occ {occupied_percent}%{timer_text}"
                cv2.putText(display_frame, text, (x, text_y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

                raw_text = f"Raw: {raw_status} {raw_percent}%"
                cv2.putText(display_frame, raw_text, (x, y + h + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)

            except Exception as e:
                # 에러 발생 시 다운되지 않도록 예외 처리 후 기본 사각형 출력
                if not roi_error_reported[idx]:
                    print(f"[경고] Gym_{idx+1} ROI 처리 중 오류가 발생했습니다: {e}")
                    roi_error_reported[idx] = True
                cv2.rectangle(display_frame, (x, y), (x + w, y + h), (255, 0, 0), 1)

        led_statuses = confirmed_statuses[:LED_EQUIPMENT_COUNT]
        if serial_bridge is not None and led_statuses != last_sent_statuses:
            serial_bridge.send_states(confirmed_statuses)
            last_sent_statuses = led_statuses.copy()

        # 전체 모니터링 통합 화면 표시
        cv2.imshow("Gym AI Real-time Monitoring", display_frame)

        # 'q'를 누르면 프로그램 종료
        if cv2.waitKey(1) & 0xFF == ord('q'):
            print("\n[정보] 모니터링 프로그램을 안전하게 종료합니다.")
            app_stop_event.set()
            dashboard.close()
            break

    cap.release()
    dashboard.close()
    if serial_bridge is not None:
        serial_bridge.stop()
    cv2.destroyAllWindows()


def main(argv=None):
    """명령행 옵션을 해석해 점검 모드 또는 실시간 모니터링 모드를 실행하는 함수."""
    args = sys.argv[1:] if argv is None else list(argv)

    if "--check" in args:
        run_startup_check()
        return 0

    if "--camera-check" in args:
        run_camera_check()
        return 0

    if "--serial-check" in args:
        run_serial_check()
        return 0

    if "--led-test" in args:
        run_led_test()
        return 0

    run_ai_monitor()
    return 0
