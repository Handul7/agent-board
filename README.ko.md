<p align="center"><img src="docs/images/banner.ko.webp" alt="Agent Board: AI 에이전트의 상태를 보여 주는 탁상 보드" width="100%"></p>

<p align="center"><a href="README.md">English</a> · <b>한국어</b></p>

<p align="center">
  <a href="LICENSE"><img alt="Code: MIT" src="https://img.shields.io/badge/code-MIT-4c8a52?style=flat-square"></a>
  <a href="LICENSE-CHARACTERS.md"><img alt="Characters: CC BY 4.0" src="https://img.shields.io/badge/characters-CC_BY_4.0-c0584f?style=flat-square"></a>
  <img alt="board: Waveshare ESP32-S3" src="https://img.shields.io/badge/board-Waveshare_ESP32--S3-31405f?style=flat-square">
  <img alt="host: macOS" src="https://img.shields.io/badge/host-macOS-31405f?style=flat-square">
  <img alt="python: 3.9+" src="https://img.shields.io/badge/python-3.9+-31405f?style=flat-square">
</p>

# <img src="docs/images/icon.webp" width="40" align="top" alt=""> 에이전트 보드

AI 에이전트의 상태를 보여 주는 작은 책상용 화면입니다. 어떤 에이전트가 일하는 중인지, 승인을 기다리는지, 끝났는지 알려 줍니다. 쉬는 동안에는 시각과 남은 사용량을 보여 줍니다. 보드가 없어도 브라우저의 시뮬레이터에서 같은 화면을 볼 수 있습니다.

<p align="center"><img src="docs/images/desk-ko.png" alt="밤 풍경 책상 위에 사각형 보드가 놓인 시뮬레이터" width="820"></p>

| 항목 | 내용 |
| --- | --- |
| 주소 | 없음. 내 Mac의 <http://127.0.0.1:8787/>에서 열립니다 |
| 만든 방법 | Python, Arduino C++, HTML, CSS, JavaScript |
| 실행 환경 | Mac과 Waveshare ESP32-S3 터치 화면 보드, 또는 시뮬레이터 |
| 공개 범위 | 공개 |

## 하는 일

- **모든 에이전트를 한눈에.** Codex, Claude Code, Antigravity, Muse Code, OpenClaw를 보여 줍니다. 따로 계정이나 API 키가 필요 없습니다.
- **남은 사용량.** Claude, Gemini, GPT의 남은 양을 보여 줍니다.
- **세 가지 연결.** USB, Bluetooth, Wi-Fi 중에서 고릅니다.
- **개인정보.** 모두 내 Mac에서 실행됩니다. 대화 내용은 저장하거나 보내지 않고 제목과 상태만 사용합니다.

| Ready | Working | Check | Done |
| --- | --- | --- | --- |
| 쉬는 중. 시각, 기온, 남은 사용량 표시 | 일하는 중 | 승인이 필요함 | 작업이 끝남 |

<p align="center"><img src="docs/images/square.ko.webp" alt="사각형 보드의 네 화면: 시계와 남은 사용량, Working, Check, Done" width="100%"><br><img src="docs/images/round.ko.webp" alt="원형 보드의 네 화면: 시계와 남은 사용량, Working, Check, Done" width="100%"></p>

## 보드

Waveshare에서 파는 완제품 터치 화면 두 가지를 씁니다. ESP32-S3 칩에 Wi-Fi, Bluetooth와 AMOLED 화면이 함께 붙어 있어 납땜할 것이 없습니다. 데이터 전송이 되는 USB 케이블도 필요합니다.

| 모양 | Waveshare 모델 | 화면 | 버튼 |
| --- | --- | --- | --- |
| 사각형 | [ESP32-S3-Touch-AMOLED-2.16](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-2.16/Resources-And-Documents) | 2.16인치, 480 × 480 | GPIO18, BOOT, PWR |
| 원형 | [ESP32-S3-Touch-AMOLED-1.75C](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-1.75C/Resources-And-Documents) | 1.75인치, 466 × 466 | BOOT, PWR |

## 시작하기

### 보드 없이 시뮬레이터로 보기

Python 3.9 이상이 있는 Mac이면 됩니다. 예시 작업이 든 대시보드가 열립니다. 아무것도 설치하지 않고 에이전트 설정도 건드리지 않습니다.

```sh
git clone https://github.com/Handul7/Agent-Board.git
cd Agent-Board
python3 remote.py --demo --state-dir ./state/demo --admin-port 8887 --device-port 8888 --serve-port 8889
```

<http://127.0.0.1:8887/>을 엽니다. **데스크**에서 사각형과 원형 보드를 바꿔 봅니다. **보드 설정 → 디자인 미리보기**에서는 Ready, Working, Check, Done을 바꾸고 터치와 밀기를 시험할 수 있습니다. 끝낼 때는 터미널에서 `Ctrl+C`를 누릅니다.

### 내 Mac에 설치하기

보드가 있으면 먼저 연결하고, 터미널에 붙여 넣으세요.

```sh
curl -fsSL https://raw.githubusercontent.com/Handul7/Agent-Board/main/get.sh | bash
```

대시보드를 설치하고, 연결할 에이전트를 물어본 뒤, 보드를 알아보고 완성된 펌웨어를 올립니다. Apple 개발자 도구가 없으면 설치 창이 열립니다. 설치를 마친 뒤 명령을 다시 실행하세요. Codex를 쓴다면 Codex 설정 → **Hooks**에서 Agent Board 항목을 신뢰로 표시하세요.

### 명령

홈 폴더의 `agent-board` 폴더에서 실행합니다.

| 할 일 | 명령 |
| --- | --- |
| 모두 업데이트 | 설치 명령을 다시 실행 |
| 보드 추가 | `python3 remote_setup.py board` |
| 에이전트 연결 | `python3 remote_setup.py claude` (또는 `muse`, `antigravity`) |
| 바깥 기온 표시 | `python3 remote_setup.py weather Seoul` |
| 문제 찾기 | `python3 remote_setup.py check` |
| 삭제 | `python3 remote_setup.py uninstall` |

잘 안 되면 `check` 결과와 함께 [문제를 알려 주세요](https://github.com/Handul7/Agent-Board/issues/new/choose).

## 문서

| 문서 | 내용 |
| --- | --- |
| [사용 안내](docs/guide.ko.md) | 화면 조작, Wi-Fi, 외부 접속 |
| [내 이미지로 바꾸기](docs/portraits.md#한국어) | 캐릭터 교체 |
| [에이전트와 사용량](docs/integrations.md#한국어) | 에이전트마다 연결하는 방법 |
| [펌웨어](docs/firmware.md) | 직접 빌드하기 (영어) |

## 폴더

| 경로 | 내용 |
| --- | --- |
| `firmware/` | 보드에서 도는 프로그램 |
| `dashboard/` | 대시보드와 시뮬레이터 |
| `remote_setup.py`, `guided_setup.py` | 설치와 연결 |
| `agent_sources.py`, `agent_reports.py`, `bridge.py` | 에이전트 상태 읽기 |
| `tests/` | 보드 없이 도는 검사 |

## 라이선스

| 대상 | 권한 |
| --- | --- |
| 코드 | [MIT](LICENSE) |
| 캐릭터와 그림 | [CC BY 4.0](LICENSE-CHARACTERS.md): 출처를 적으면 자유롭게 사용 |
| 다른 소프트웨어 | [각자의 라이선스](THIRD_PARTY.md) |
