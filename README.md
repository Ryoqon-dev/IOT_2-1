<h1 align="center">Project F · 스마트 헬스장 모니터</h1>

<p align="center">웹캠으로 운동 기구의 사용 여부를 분석하고, 대시보드와 현장 LED에 실시간으로 표시합니다.</p>

<p align="center"><strong>사물인터넷(TIPS) 팀 프로젝트</strong> · Windows · Python 3.11 · Arduino Uno</p>

<p align="center"><a href="#빠른-시작">빠른 시작</a> · <a href="#arduino-연결">Arduino 연결</a> · <a href="#운동-영상-안내">운동 영상 안내</a> · <a href="#오픈소스와-openapi">오픈소스와 OpenAPI</a></p>

<p align="center"><img src="docs/dashboard.png" width="720" alt="확인 중, 사용 가능, 사용 중을 구분하고 실내 자전거가 사용 중일 때 걷기 영상을 안내하는 Project F 대시보드"></p>

<p align="center"><sub>예시 상태를 입력해 캡처한 실제 대시보드 화면</sub></p>

## 어떻게 동작하나요?

```mermaid
flowchart LR
    CAM[USB 웹캠] --> ROI[OpenCV · 기구별 영역 선택]
    ROI --> AI[TensorFlow · 점유 확률]
    AI --> STATE[10초 연속 감지로 상태 확정]
    STATE --> UI[Tkinter 대시보드]
    STATE --> SERIAL[USB 또는 HC-06 · 주기적으로 상태 전송]
    SERIAL --> LED[Arduino · 빨강 / 초록 LED]
    STATE --> GUIDE[운동 영상 선택 · 실내 자전거 또는 걷기]
    KSPO[국민체력100 OpenAPI] -. 영상 링크 .-> GUIDE
    GUIDE --> UI
```

- 영상에서 모니터링할 운동 기구의 영역(ROI)을 순서대로 선택합니다. 기본값으로 최대 **6개**의 영역을 분석합니다.
- 시작 직후나 영상 분석 오류가 발생한 기구는 회색 **확인 중**으로 표시합니다. 점유 확률이 **90% 이상으로 10초간** 유지되면 `사용 중`, **90% 미만으로 10초간** 유지되면 `사용 가능`으로 확정합니다. 관측이 **5초 이상** 비면 해당 기구 상태를 다시 확인합니다.
- 처음 **4개** 영역은 Arduino LED와 대응합니다. **빨강**은 사용 중, **초록**은 사용 가능이며, 확인 중이거나 선택하지 않은 영역의 LED는 꺼집니다.
- 지정한 실내 자전거가 비어 있으면 **사용법 보기**가 표시되고, 점유가 확정되면 **대체 운동 보기**로 전환됩니다.
- 영상은 PC에서 처리하며 저장하거나 외부로 전송하지 않습니다. 모델과 라벨은 저장소에 포함되어 있습니다.

## 빠른 시작

Windows PowerShell에서 실행하세요. Python **3.11 x64**, Tkinter가 포함된 Python 설치 환경, 웹캠이 필요합니다. 모델 추론은 CPU에서 실행됩니다.

TensorFlow를 불러올 때 DLL 오류가 발생하면 Microsoft Visual C++ 재배포 가능 패키지 설치 여부를 확인하세요. [TensorFlow Windows 설치 안내](https://www.tensorflow.org/install/pip#windows-native)

```powershell
git clone https://github.com/Ryoqon-dev/IOT_2-1.git
cd IOT_2-1
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py --check
```

Arduino 없이 먼저 실행하려면 아래처럼 시리얼을 끄고 시작하세요.

```powershell
$env:ENABLE_SERIAL = '0'
.\.venv\Scripts\python.exe main.py
```

1. 영상 창에서 기구 주변을 마우스로 드래그하고 `Space` 또는 `Enter`로 저장합니다.
2. 추가할 기구가 없으면 `c`를 눌러 영역 선택을 마칩니다. 최대 개수까지 선택하면 곧바로 모니터링이 시작됩니다.
3. 영상 창에서 `q`를 누르거나 영상 창 또는 대시보드를 닫아 종료합니다.

### 연결 점검

아래 옵션은 각각 실행합니다. 각 점검은 명령이 실패하면 0이 아닌 종료 코드를 반환합니다.

| 옵션 | 확인하는 내용 |
| --- | --- |
| `--check` | 모델과 라벨 로드, 샘플 1장의 추론, 카메라와 COM 포트 후보 목록 |
| `--camera-check` | 웹캠 열기와 프레임 수신 |
| `--serial-check` | COM 포트 목록과 포트 열기. Arduino 응답이나 LED 동작은 다음 단계에서 확인 |
| `--led-test` | 각 LED 채널을 차례로 켜는 패턴 전송. 점등은 육안으로 확인 |

```powershell
.\.venv\Scripts\python.exe main.py --camera-check
```

카메라가 여러 대면 `$env:USB_CAMERA_INDEXES = '1,0'`처럼 직접 지정합니다. 내장 카메라를 사용하려면 `$env:ALLOW_INTEGRATED_CAMERA = '1'`을 설정하세요. 프레임을 읽지 못하면 Windows 카메라 권한과 다른 앱의 카메라 점유 상태를 확인하세요.

## Arduino 연결

Arduino Uno, 빨강 LED 4개, 초록 LED 4개, LED별 전류 제한 저항이 필요합니다. USB 케이블로 먼저 점등을 확인하고, 무선으로 사용하려면 HC-06을 추가로 연결합니다.

기존에 스케치를 올려 둔 Arduino도 최신 스케치를 다시 업로드하세요. 자동 모니터링에서 사용하는 `M:` 명령은 최신 스케치에서 처리합니다.

| ROI / 명령 인덱스 | 빨강 LED | 초록 LED |
| --- | --- | --- |
| ROI 1 / `0` | D3 | D4 |
| ROI 2 / `1` | D5 | D6 |
| ROI 3 / `2` | D7 | D8 |
| ROI 4 / `3` | D9 | D10 |

각 핀은 전류 제한 저항을 거쳐 LED의 양극에 연결하고, 음극은 GND에 연결합니다. HC-06의 `TXD`는 Arduino의 `D11(RX)`로, Arduino의 `D12(TX)`는 **3.3V 로직 레벨 변환**을 거쳐 HC-06의 `RXD`로 연결합니다. GND를 공유하고, 모듈의 전원 전압은 사용 중인 보드의 사양을 따릅니다. [Arduino Uno R3](https://docs.arduino.cc/hardware/uno-rev3/) · [HC-06 배선 안내](https://dcc-ex.com/legacy-docs/reference/hardware/bluetooth/hc-05-06.html)

1. Arduino IDE에서 [`HC06_MultiLED_Controller_4equip_fixed.ino`](arduino/HC06_MultiLED_Controller_4equip_fixed/HC06_MultiLED_Controller_4equip_fixed.ino)를 열고 Arduino Uno를 선택해 업로드합니다.
2. USB로 연결했다면 USB COM 포트, HC-06을 페어링했다면 Bluetooth **송신(Outgoing)** COM 포트를 지정합니다. 예시의 `COM4`는 본인 포트에 맞춰 바꿉니다.

   ```powershell
   $env:ENABLE_SERIAL = '1'
   $env:SERIAL_PORT = 'COM4'
   .\.venv\Scripts\python.exe main.py --serial-check
   .\.venv\Scripts\python.exe main.py --led-test
   .\.venv\Scripts\python.exe main.py
   ```

스케치는 USB와 HC-06 양쪽에서 `9600` baud로 줄바꿈(`\n`)으로 구분한 명령을 받습니다. 모니터링 중에는 상태가 변할 때와 약 **1초마다** `M:10--` 형식으로 전송합니다. 이 예시에서 ROI 1은 빨강, ROI 2는 초록, ROI 3·4는 소등입니다. Arduino는 상태 신호를 **5초간** 받지 못하면 모든 LED를 끕니다.

수동 테스트는 모니터링 프로그램을 종료한 상태에서 진행합니다. `S:1010`은 ROI 1·3을 빨강, 2·4를 초록으로 표시합니다. `E0:1`은 첫 번째 기구만 빨강으로 바꾸고, `ALL:0`은 모두 초록으로 바꿉니다. 시리얼 모니터나 다른 프로그램에서 같은 COM 포트를 사용 중이면 닫아 주세요.

Arduino CLI로 스케치가 빌드되는지 확인할 수 있습니다. [Arduino CLI 설치](https://docs.arduino.cc/arduino-cli/installation/)

```powershell
arduino-cli core update-index
arduino-cli core install arduino:avr
arduino-cli compile --fqbn arduino:avr:uno arduino/HC06_MultiLED_Controller_4equip_fixed
```

## 운동 영상 안내

`--exercise-guide` 뒤에 **실내 자전거를 선택할 ROI 번호**를 적습니다. 실내 자전거를 두 번째로 선택하는 경우 아래처럼 실행합니다. 상태가 확정되면 버튼을 사용할 수 있습니다. `사용 가능` 상태에서는 실내 자전거타기 영상이, `사용 중` 상태에서는 대체 유산소 운동인 걷기 영상이 브라우저에서 열립니다. [실내 자전거타기](https://www.youtube.com/watch?v=7q4Qz15toLo) · [걷기](https://www.youtube.com/watch?v=PtvDeH7B--k)

```powershell
.\.venv\Scripts\python.exe main.py --exercise-guide 2
```

### OpenAPI 연결

공공데이터포털에서 **국민체력100 동영상 정보** 활용을 신청한 뒤 일반 인증키를 현재 PowerShell 세션에 설정하세요. 프로그램은 시작할 때 두 운동의 영상 링크를 백그라운드에서 조회합니다. 인증키가 없거나 한쪽 영상 조회에 실패하면 해당 운동의 국민체력100 공개 영상 링크를 사용합니다. [국민체력100 동영상 정보 API](https://www.data.go.kr/data/15108846/openapi.do)

```powershell
$secureKey = Read-Host '국민체력100 일반 인증키(Decoding)' -AsSecureString
$env:KSPO_SERVICE_KEY = [Net.NetworkCredential]::new('', $secureKey).Password
.\.venv\Scripts\python.exe main.py --exercise-guide 2
```

자료 출처는 서울올림픽기념국민체육진흥공단 국민체력100입니다. 프로그램은 `TODZ_VDO_TRNG_VIDEO_I`의 운동명 검색 결과에서 영상 링크를 읽습니다.

## 파일 구성

| 파일 | 역할 |
| --- | --- |
| [`main.py`](main.py) | 실행 진입점 |
| [`project_f_common.py`](project_f_common.py) | 환경 변수와 기본 설정 |
| [`project_f_features.py`](project_f_features.py) | ROI 선택, AI 추론, 대시보드, 시리얼 통신 |
| [`project_f_state.py`](project_f_state.py) | 점유 판정, 확정 대기 시간, 관측 중단 처리 |
| [`project_f_exercise_guides.py`](project_f_exercise_guides.py) | 국민체력100 운동 영상 링크 조회 |
| [`keras_model.h5`](keras_model.h5), [`labels.txt`](labels.txt) | 학습 모델과 `Empty` / `Occupied` 클래스 |
| [`arduino/`](arduino/) | Arduino LED 제어 스케치 |

## 변경 검증

`main`에 푸시하거나 Pull Request를 열면 상태 전환·시리얼 전송 테스트, 모델 샘플 추론, Arduino Uno 스케치 빌드가 실행됩니다. [GitHub Actions 실행 내역](https://github.com/Ryoqon-dev/IOT_2-1/actions)

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 오픈소스와 OpenAPI

| 활용 구분 | 도구 및 활용 내용 |
| --- | --- |
| 오픈소스 도구 | 스케치 컴파일에는 [Arduino CLI](https://github.com/arduino/arduino-cli), Python 가상환경과 패키지 설치에는 [uv](https://github.com/astral-sh/uv), 변경 이력 관리에는 [Git](https://git-scm.com/)을 사용했습니다. |
| 오픈소스 라이브러리 | 카메라와 영역 선택은 [OpenCV](https://github.com/opencv/opencv), 기구 점유 분류는 [TensorFlow](https://github.com/tensorflow/tensorflow)와 [TF-Keras](https://github.com/keras-team/tf-keras), PC의 COM 포트 통신은 [pySerial](https://github.com/pyserial/pyserial), Arduino의 HC-06 통신은 [SoftwareSerial](https://github.com/arduino/ArduinoCore-avr/tree/master/libraries/SoftwareSerial)을 사용합니다. |
| 공공데이터 / OpenAPI | 실내 자전거의 점유 상태에 따라 기구 사용법 또는 대체 운동 영상을 안내합니다. [국민체육진흥공단 국민체력100 동영상 정보 API](https://www.data.go.kr/data/15108846/openapi.do) |
