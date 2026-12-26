# Agent Board

Agent Board shows live task states on Waveshare ESP32-S3 AMOLED displays and provides a dashboard for configuring the boards. It includes seven original animated portraits and supports custom images.

- **Square** · ESP32-S3-Touch-AMOLED-2.16, 480 × 480
- **Round** · ESP32-S3-Touch-AMOLED-1.75C, 466 × 466

The dashboard follows the browser's preferred language. It supports Korean and English, with English as the fallback. Use the language menu at the bottom of a page to override the device preference. Actual chat titles stay in their original language. The firmware uses short English status labels.

## Install

Connect the board to a Mac with a USB data cable and paste this into Terminal:

```sh
curl -fsSL https://raw.githubusercontent.com/Handul7/agent-board/main/get.sh | bash
```

It installs the dashboard, asks which agents to connect, recognizes the board, writes the ready-made firmware and opens the dashboard. Everything else it needs is downloaded. If Apple's developer tools are missing, macOS offers to install them first. Run the same command again to update.

To add a board later, connect it and run `python3 remote_setup.py board` in the `agent-board` folder.

**한국어** · 보드를 USB 데이터 케이블로 Mac에 연결하고 위 명령을 터미널에 붙여 넣으세요. 대시보드 설치, 에이전트 연결, 펌웨어 올리기까지 차례로 진행합니다. 업데이트할 때도 같은 명령을 실행하세요.

## Try the dashboard

Run this from the repository root with Python 3.9 or newer. It needs no board.

```sh
python3 remote.py --demo --state-dir ./state/demo --admin-port 8787
```

Open [Desk](http://127.0.0.1:8787/#desk) to watch one board, choose another below it, or switch to Overview for team counts. Desk offers only the models you have connected, and all of them before the first connection. Edit view saves the portrait, task and size for each board in this browser. If a pinned task hides an approval, Desk shows how many more need you. Full screen keeps the display awake where the browser allows it. Use [Board settings](http://127.0.0.1:8787/#boards) to change a physical display.

The demo includes sample tasks, statuses, quota, layout controls, and portrait previews without a physical board. If the live console already occupies ports 8787–8789, add `--admin-port 8887 --device-port 8888 --serve-port 8889` and open port 8887 instead.

## Connect a board

The installer above does the first three steps. By hand:

1. Use the [firmware build and upload guide](docs/firmware.md) for your exact board model.
2. On macOS, install Xcode Command Line Tools, Python 3.9 or newer, and `pyserial` into the Python environment you use. Run `python3 remote_setup.py install` from the repository root.
3. Connect one board by USB. Run `python3 install.py --apply --board square` or use `--board round` for the 1.75C. Add `--board-port /dev/cu.usbmodem…` if more than one ESP32 is attached.
4. Review and trust the Agent Board hooks in Codex settings. Open Board settings and select your device. The Connection section contains Wi-Fi and Bluetooth. Use Display for brightness, sleep, layout, rotation, and portraits, or Controls for buttons and touch gestures.

For operation on charger power, keep the Mac host online and connect the board to 2.4 GHz Wi-Fi. After setting up Tailscale on the host, run `python3 remote_setup.py tailscale`. Open the dashboard on that Mac and go to **Connection → Wi-Fi**. Keep the board plugged in by USB or, for Bluetooth setup, wake it and hold **BOOT** until **WI-FI SETUP** appears. Scan for networks in Chrome, or enter the network name and password. The [Mac mini and Tailscale guide](Mac-mini-setup.md) covers optional remote access. The app host service uses macOS LaunchAgents and Swift. Browsers on other devices can access a configured dashboard.

For an always-on setup, run task collection, the dashboard and the relay on the same Mac. Register both boards against that host, then test them on charger power with the previous host's forwarding services stopped. The displays can sleep while Wi-Fi continues updating. See the [host migration checklist](Mac-mini-setup.md#노트북에서-상시-호스트로-옮기기).

## Display and controls

For local operation without Wi-Fi, open the dashboard in Chrome on the Mac running Agent Board. Wake the board, hold BOOT to open pairing, then choose **Connection → Bluetooth → Start BLE task sync** and select your exact board model. Enter the board's code in the Mac pairing dialog if prompted. Keep the Chrome dashboard tab open and the Mac awake. The board receives task states, titles and settings over encrypted BLE and reports its touch selection and display state back to the dashboard. The updated firmware advertises again after a disconnect or power cycle. The open dashboard retries a lost connection. After reloading the page, Chrome versions that support restoring device access reconnect automatically. In other versions, click **Start BLE task sync** again. This mode requires the BLE task sync firmware.

**Wi-Fi 없이 사용** · Mac Chrome 대시보드에서 **연결 → Bluetooth → BLE 작업 전송 시작**을 누르고 보드를 선택하세요. 처음에는 보드 화면을 깨우고 BOOT를 길게 눌러 페어링을 여세요. Mac이 요청하면 보드 화면의 코드를 입력하세요. 대시보드 탭과 Mac을 켜 둔 동안 작업 상태·제목·설정이 BLE로 전달됩니다. 보드에서 채팅을 바꾸면 대시보드에도 반영됩니다.

The board shows **Ready**, **Working**, **Check**, and **Done**. A short press of **PWR** rotates the display 90° clockwise by default. The first press wakes a sleeping board. Board settings also expose a rotation preview and a physical-button mapping menu. Touch directions follow the display.

The display wakes in the main view. While nothing is running, that view shows how much Claude, Gemini and GPT quota is left, or the character if no numbers are known. Tap its right half to open a chat. Tap right or left to browse chats. Swipe up for recent alerts, swipe down for the overview and down again for the main view, or hold for about 0.8 seconds to see the connection. A single tap closes the connection or setup screen. When several tasks are working or waiting for approval, the main view shows each in turn. A chat or the alerts page returns to the main view after a minute without a touch. A new approval request wakes a sleeping display for a minute, and once more after five minutes if it is still waiting and nobody touched the board. These are the defaults. Open **Board controls** below the dashboard preview to see your saved assignments. Under **Touch gestures → Test gestures**, you can try a change before sending it.

If the board stops updating, check **Connection details** for the time and transport of its last response. The board’s **CONNECTION** screen shows whether it is joining Wi-Fi, waiting for an IP address, syncing its clock, or waiting for the host. A six-digit code on the board is for Bluetooth pairing. Enter it in the pairing prompt on your computer.

**한국어 빠른 조작** · 잠든 화면을 한 번 눌러 깨우면 기본 화면이 나타납니다. 쉬는 중에는 남은 사용량, 작업 중에는 캐릭터가 보입니다. 기본 설정에서 좌우를 탭하면 채팅을 넘기고, 위로 밀면 최근 알림이 열립니다. 아래로 한 번 밀면 전체 현황이 열리고 한 번 더 밀면 기본 화면으로 돌아옵니다. 약 0.8초 길게 눌러 연결 상태를 확인하고 한 번 탭해 닫으세요. 저장한 배정은 대시보드의 **보드 조작 안내**에서 확인할 수 있습니다.

Use [the custom portrait guide](docs/portraits.md) to browse the built-in images or replace an image from the dashboard.

## Security and integrations

- Remote dashboard through Cloudflare Access: run `python3 remote_setup.py cloudflare --team … --aud … --origin … --user …` so the dashboard verifies the Access JWT signature itself instead of relying on headers. Details are in the [Mac mini guide](Mac-mini-setup.md#cloudflare에서-개인-대시보드-열기).
- Lost or shared a board: `python3 remote_setup.py rotate-token square` (or `round`) issues a new board token over USB. Add `--revoke` to disable the old token without the board.
- After one USB upload of current firmware, later builds install over Wi-Fi: `python3 remote_setup.py ota square path/to/AgentScreen.ino.bin`. See the [firmware guide](docs/firmware.md#update-over-wi-fi).
- Connect Claude Code, Muse or Antigravity with the command shown under **Agent activity → Connect more agents**. Other tools connect through adapters in `agent_sources.py`. See the [integration guide](docs/integrations.md).

## Development

Run the tests from the repository root with `python3 -m unittest discover -s tests -t .`. They need no board, network or Codex installation.

## License

The code is under the [MIT License](LICENSE). The character designs belong to Handul7 and are under [CC BY 4.0](LICENSE-ARTWORK.md): use them freely with a credit. [Third-party software](THIRD_PARTY.md) lists the libraries in the firmware.

코드는 MIT 라이선스로 자유롭게 쓸 수 있습니다. 캐릭터 디자인은 [출처를 표시](LICENSE-ARTWORK.md)하면 사용할 수 있습니다.

## Local data

The Mac host stores its board registrations and configuration under `~/Library/Application Support/CodexAgentScreen`. The demo's separate `state/` directory is ignored by Git. Wi-Fi credentials move directly to the selected board, and custom images are stored on the host and sent to the board. The dashboard sends task state and chat titles to the board. Configure Tailscale only if remote access is needed.

[한국어 이미지 교체 가이드](docs/portraits.md#한국어)
