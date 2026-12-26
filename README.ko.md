<p align="center"><img src="docs/images/banner.ko.webp" alt="Agent Board: AI 에이전트의 상태를 보여 주는 탁상 보드" width="100%"></p>

<p align="center"><a href="README.md">English</a> · <b>한국어</b></p>

<p align="center">
  <a href="LICENSE"><img alt="Code: MIT" src="https://img.shields.io/badge/code-MIT-4c8a52?style=flat-square"></a>
  <a href="LICENSE-ARTWORK.md"><img alt="Characters: CC BY 4.0" src="https://img.shields.io/badge/characters-CC_BY_4.0-c0584f?style=flat-square"></a>
  <img alt="ESP32-S3" src="https://img.shields.io/badge/board-ESP32--S3-31405f?style=flat-square">
  <img alt="macOS" src="https://img.shields.io/badge/host-macOS-31405f?style=flat-square">
  <img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9+-31405f?style=flat-square">
</p>

# <img src="docs/images/icon.webp" width="40" align="top" alt=""> 에이전트 보드

AI 에이전트의 상태를 보여주는 작은 책상용 화면입니다. 어떤 에이전트가 일하는 중인지, 승인을 기다리는지, 끝났는지 알려주고 쉬는 동안에는 남은 사용량을 보여줍니다.

![에이전트 보드 데스크 화면](docs/images/desk-ko.png)

- **에이전트:** Codex, Claude Code, Antigravity, `muse` 명령, OpenClaw. 따로 계정이나 API 키가 필요 없습니다.
- **사용량:** Claude, Gemini, GPT
- **연결:** USB, Bluetooth, Wi-Fi
- **개인정보:** 모두 내 Mac에서 실행됩니다. 대화 내용은 저장하거나 보내지 않고 제목과 상태만 사용합니다.

## 준비물

- 작업하는 동안 켜 두는 Mac
- 아래 보드 중 하나와 USB 데이터 케이블

| 모양 | Waveshare 모델 |
| --- | --- |
| 사각형 | ESP32-S3-Touch-AMOLED-2.16 |
| 원형 | ESP32-S3-Touch-AMOLED-1.75C |

보드가 아직 없어도 대시보드만 먼저 설치할 수 있습니다.

## 설치

보드를 Mac에 연결하고 터미널에 붙여 넣으세요.

```sh
curl -fsSL https://raw.githubusercontent.com/Handul7/agent-board/main/get.sh | bash
```

대시보드를 설치하고, 연결할 에이전트를 물어본 뒤, 보드를 알아보고 완성된 펌웨어를 올립니다. Apple 개발자 도구가 없으면 설치 창이 열립니다. 설치를 마친 뒤 명령을 다시 실행하세요. 끝나면 대시보드(<http://127.0.0.1:8787/>)가 열립니다.

Codex를 쓴다면 Codex 설정 → **Hooks**에서 Agent Board 항목을 신뢰로 표시하세요.

## 명령

홈 폴더의 `agent-board` 폴더에서 실행합니다.

| 할 일 | 명령 |
| --- | --- |
| 모두 업데이트 | 설치 명령을 다시 실행 |
| 보드 추가 | `python3 remote_setup.py board` |
| 에이전트 연결 | `python3 remote_setup.py claude` (또는 `muse`, `antigravity`) |
| 문제 찾기 | `python3 remote_setup.py check` |
| 삭제 | `python3 remote_setup.py uninstall` |

## 안내서

- [사용 안내](Mac-mini-setup.md): 화면 조작, Wi-Fi, 외부 접속
- [내 이미지로 바꾸기](docs/portraits.md#한국어)
- [에이전트와 사용량](docs/integrations.md) (영어)
- [펌웨어 직접 빌드](docs/firmware.md) (영어)

잘 안 되면 `check` 결과와 함께 [문제를 알려주세요](https://github.com/Handul7/agent-board/issues/new/choose).

## 라이선스

코드는 [MIT 라이선스](LICENSE)입니다. 캐릭터 디자인의 저작권은 Handul7에게 있고, [출처를 표시](LICENSE-ARTWORK.md)하면 자유롭게 쓸 수 있습니다(CC BY 4.0). 펌웨어에 포함된 [다른 소프트웨어](THIRD_PARTY.md)도 확인하세요.
