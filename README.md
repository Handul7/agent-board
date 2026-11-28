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
4. Review and trust the Agent Board hooks in Codex settings. Open Board settings and select your device.

For operation on charger power, connect the board to a 2.4 GHz Wi-Fi network and keep the Mac host online. The [Mac mini and Tailscale guide](Mac-mini-setup.md) covers optional remote access. The app host service uses macOS LaunchAgents and Swift. Browsers on other devices can access a configured dashboard.

## Display and controls

The board shows **Ready**, **Working**, **Check**, and **Done**. A short press of **PWR** rotates the display 90° clockwise by default. The first press wakes a sleeping board. Board settings also expose a rotation preview and a physical-button mapping menu. Touch directions follow the display.

Use [the custom portrait guide](docs/portraits.md) to browse the built-in images or replace an image from the dashboard.

## Local data

The Mac host stores its board registrations and configuration under `~/Library/Application Support/CodexAgentScreen`. The demo's separate `state/` directory is ignored by Git. Wi-Fi credentials move directly to the selected board, and custom images are stored on the host and sent to the board. The dashboard sends task state and chat titles to the board. Configure Tailscale only if remote access is needed.

[한국어 이미지 교체 가이드](docs/portraits.md#한국어)
