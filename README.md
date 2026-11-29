# Agent Board

Agent Board shows live task states on Waveshare ESP32-S3 AMOLED displays and provides a dashboard for configuring the boards. It includes seven original animated portraits and supports custom images.

- **Square** · ESP32-S3-Touch-AMOLED-2.16, 480 × 480
- **Round** · ESP32-S3-Touch-AMOLED-1.75C, 466 × 466

The dashboard follows the browser's preferred language. It supports Korean and English, with English as the fallback. Use the language menu to override the device preference. Actual chat titles stay in their original language. The firmware uses short English status labels.

## Try the dashboard

Run this from the repository root with Python 3.10 or newer.

```sh
python3 remote.py --demo --state-dir ./state/demo --admin-port 8787
```

Open [the local dashboard](http://127.0.0.1:8787/#boards). The demo includes sample statuses, layout controls, and portrait previews without a physical board. If the live console already occupies ports 8787–8789, add `--admin-port 8887 --device-port 8888 --serve-port 8889` and open port 8887 instead.

## Connect a board

1. Use the [firmware build and upload guide](docs/firmware.md) for your exact board model.
2. On macOS, install Xcode Command Line Tools, Python 3.10 or newer, and `pyserial` into the Python environment you use. Run `python3 remote_setup.py install` from the repository root.
3. Connect one board by USB. Run `python3 install.py --apply --board square` or use `--board round` for the 1.75C. Add `--board-port /dev/cu.usbmodem…` if more than one ESP32 is attached.
4. Review and trust the Agent Board hooks in Codex settings. Open Board settings and select your device. The Connection section contains Wi-Fi and Bluetooth. Use Display for brightness, sleep, layout, rotation, and portraits, or Controls for buttons and touch gestures.

For operation on charger power, keep the Mac host online and connect the board to 2.4 GHz Wi-Fi. After setting up Tailscale on the host, run `python3 remote_setup.py tailscale`. Open the dashboard on that Mac and go to **Connection → Wi-Fi**. Keep the board plugged in by USB or, for Bluetooth setup, wake it and hold **BOOT** until **WI-FI SETUP** appears. Scan for networks in Chrome, or enter the network name and password. The [Mac mini and Tailscale guide](Mac-mini-setup.md) covers optional remote access. The app host service uses macOS LaunchAgents and Swift. Browsers on other devices can access a configured dashboard.

## Display and controls

The board shows **Ready**, **Working**, **Check**, and **Done**. A short press of **PWR** rotates the display 90° clockwise by default. The first press wakes a sleeping board. Board settings also expose a rotation preview and a physical-button mapping menu. Touch directions follow the display.

With the display awake, tap its right half to open a chat. Tap right or left to browse chats. Swipe up for recent alerts, swipe down for the overview, or hold for about 0.8 seconds to see the connection. A single tap closes the connection or setup screen. These are the defaults. Open **Board controls** below the dashboard preview to see your saved assignments. Under **Touch gestures → Test gestures**, you can try a change before sending it.

If the board stops updating, check **Connection details** for the time and transport of its last response. The board’s **CONNECTION** screen shows whether it is joining Wi-Fi, waiting for an IP address, syncing its clock, or waiting for the host. A six-digit code on the board is for Bluetooth pairing. Enter it in the pairing prompt on your computer.

**한국어 빠른 조작** · 잠든 화면을 한 번 눌러 깨운 뒤, 오른쪽을 탭해 채팅을 여세요. 기본 배정은 좌우 탭으로 채팅 이동, 위로 밀어 최근 알림, 아래로 밀어 전체 현황, 약 0.8초 길게 눌러 연결 상태 확인입니다. 연결·설정 화면은 한 번 탭해 닫으세요. 바꾼 배정은 대시보드의 **보드 조작 안내**에서 확인할 수 있습니다.

Use [the custom portrait guide](docs/portraits.md) to browse the built-in images or replace an image from the dashboard.

## Local data

The Mac host stores its board registrations and configuration under `~/Library/Application Support/CodexAgentScreen`. The demo's separate `state/` directory is ignored by Git. Wi-Fi credentials move directly to the selected board, and custom images are stored on the host and sent to the board. The dashboard sends task state and chat titles to the board. Configure Tailscale only if remote access is needed.

[한국어 이미지 교체 가이드](docs/portraits.md#한국어)
