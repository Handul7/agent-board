# AGENTS.md

Guidance for AI coding agents (Codex, Claude Code and others) working in this repository.

## What this is

Agent Board shows the state of AI agent tasks on two Waveshare ESP32-S3 AMOLED boards and provides a dashboard to configure them.

- **Square**: ESP32-S3-Touch-AMOLED-2.16, 480×480, buttons GPIO18 / BOOT / PWR.
- **Round**: ESP32-S3-Touch-AMOLED-1.75C, 466×466, buttons BOOT / PWR. Built with `-DAGENT_BOARD_ROUND_175C`.

Other people install it with `get.sh`, so every message, error and default must make sense to a first-time user. The owner runs the host on an always-on Mac mini. Boards connect over USB, BLE or Wi-Fi (through Tailscale Funnel).

## Layout

| Path | Role |
| --- | --- |
| `firmware/AgentScreen/` | Arduino firmware for both boards. `MotionFrames.h` is generated; never edit it by hand. |
| `bridge.py` | Codex hook receiver, state database and the USB bridge to a board. |
| `agent_sources.py`, `agent_hub.py` | Adapters for other agent tools and the alert inbox. See `docs/integrations.md`. |
| `remote.py` | Three loopback HTTP servers: local dashboard (8787), board endpoint (8788), remote dashboard (8789). |
| `remote_setup.py`, `install.py` | macOS installer, Tailscale, Cloudflare, token and OTA commands. |
| `agent_reports.py` | Hook receiver for agent tools (Claude Code, Muse Code, Antigravity). Must stay silent and never fail the agent's turn. |
| `access_jwt.py`, `firmware_update.py` | Cloudflare Access JWT verification and Wi-Fi firmware staging. |
| `dashboard/` | Plain HTML/CSS/JS, no build step. Korean strings are the keys; add English to `i18n.js`. |
| `guided_setup.py`, `terminal.py` | The guided installer, and Korean/English messages for every setup command. |
| `tests/` | `unittest` suite. Needs no board, network or Codex. |

## Commands

```sh
python3 -m unittest discover -s tests -t .       # run before every commit
python3 remote.py --demo --state-dir ./state/demo --admin-port 8787   # dashboard without a board
```

Build firmware with `firmware/build.sh square|round`; board options are in `docs/firmware.md`. GitHub Actions compiles both. Use ESP32 Arduino core 3.3.10 and the GFX and SensorLib versions shipped with the Waveshare examples (newer SensorLib releases define a conflicting `Gesture` type).

## Rules

- Python uses the standard library only (plus `pyserial` for USB). Do not add dependencies.
- Never commit anything from `state/`: tokens, Wi-Fi credentials, chat titles and logs live there.
- All three servers bind to 127.0.0.1. Keep it that way; remote access goes through Tailscale or Cloudflare.
- The board endpoint authenticates with a per-board bearer token. The remote dashboard authenticates with a Tailscale identity header or a verified Cloudflare Access JWT.
- Firmware and host negotiate features with version headers (`X-Board-…`) and USB capability replies. Old firmware must keep working with a new host: add a capability, do not change an existing frame.
- NVS namespace `codex-screen`, install directory `CodexAgentScreen` and the LaunchAgent labels are legacy names kept for compatibility. Do not rename them without a migration.
- Dashboard text: write the Korean string in code and add its English translation to `dashboard/i18n.js`. In setup commands use `say` or `pick` from `terminal.py`.
- A firmware change is not verified until it is compiled for both boards. Say so when you could not build or test on hardware.
