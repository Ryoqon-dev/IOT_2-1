<h1 align="center">Project F · 스마트 헬스장 모니터링</h1>
<p align="center">카메라 영상으로 운동 기구 사용 상태를 추정해 PC 대시보드와 Arduino LED에 표시합니다.</p>
<p align="center"><img src="docs/dashboard.png" width="760" alt="기구별 사용 상태와 운동 안내를 표시하는 Project F 대시보드"></p>
<p align="center"><strong>Python · OpenCV · TensorFlow · Tkinter · Arduino Uno</strong></p>

## 프로젝트 개요
관심 영역(ROI)별로 운동 기구 사용 여부를 분류하고, 결과를 대시보드와 LED에 전달합니다. 영상은 PC에서 처리하며 저장하거나 서버에 전송하지 않습니다.

```mermaid
flowchart LR
 C[USB 카메라] --> R[ROI 선택] --> M[TensorFlow 분류] --> S[상태 안정화]
 S --> D[Tkinter 대시보드]
 S --> A[USB 또는 HC-06 직렬 통신] --> L[Arduino LED]
 S --> G[운동 안내]
```

## 기능
- 기구별 ROI 선택과 영상 분류, 불확실·미확인 상태 표시
- USB 직렬 또는 HC-06 연결을 통한 Arduino LED 제어
- KSPO 체력100 운동 안내 조회와 카메라·포트 점검 옵션

## 기술
| 분야 | 기술 |
| --- | --- |
| 영상 분류 | Python 3.11, OpenCV, TensorFlow/Keras |
| 화면·하드웨어 | Tkinter, Arduino Uno, HC-06 선택 연결 |
| 외부 데이터·검증 | KSPO OpenAPI, unittest, GitHub Actions, Arduino CLI |

## 빠른 시작
Windows PowerShell, Python 3.11 x64, 카메라가 필요합니다.

```powershell
git clone https://github.com/Ryoqon-dev/IOT_2-1.git
cd IOT_2-1
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py --check
.\.venv\Scripts\python.exe main.py
```

Arduino 없이 실행하려면 ENABLE_SERIAL 환경 변수를 0으로 설정합니다. API 조회에는 KSPO_SERVICE_KEY 환경 변수를 사용하고 키는 저장소에 기록하지 마세요.

## Arduino
Arduino IDE에서 [Uno 제어 스케치](arduino/HC06_MultiLED_Controller_4equip_fixed/HC06_MultiLED_Controller_4equip_fixed.ino)를 열어 업로드합니다. 배선·포트와 HC-06 RX 전압 조건을 확인하세요.

## 검증
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
arduino-cli compile --fqbn arduino:avr:uno arduino/HC06_MultiLED_Controller_4equip_fixed
```

수업 시연용 프로토타입으로, 카메라 추정은 안전 판단을 대신하지 않습니다. Clone/Fork 후 하드웨어와 API 키를 로컬 환경에 맞춰 설정하세요.
