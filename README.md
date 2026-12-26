<p align="center"><img src="docs/images/banner.webp" alt="Agent Board: a desk display for your AI agents" width="100%"></p>

<p align="center"><b>English</b> · <a href="README.ko.md">한국어</a></p>

<p align="center">
  <a href="LICENSE"><img alt="Code: MIT" src="https://img.shields.io/badge/code-MIT-4c8a52?style=flat-square"></a>
  <a href="LICENSE-CHARACTERS.md"><img alt="Characters: CC BY 4.0" src="https://img.shields.io/badge/characters-CC_BY_4.0-c0584f?style=flat-square"></a>
  <img alt="board: Waveshare ESP32-S3" src="https://img.shields.io/badge/board-Waveshare_ESP32--S3-31405f?style=flat-square">
  <img alt="host: macOS" src="https://img.shields.io/badge/host-macOS-31405f?style=flat-square">
  <img alt="python: 3.9+" src="https://img.shields.io/badge/python-3.9+-31405f?style=flat-square">
</p>

# <img src="docs/images/icon.webp" width="40" align="top" alt=""> Agent Board

A small desk display for your AI agents. It shows which agent is working, which one needs your approval and what is done. While nothing runs, it shows the time and how much quota is left. No board yet? A simulator in the browser shows the same screens.

<p align="center"><img src="docs/images/desk.png" alt="The simulator with a square board on a desk at night" width="820"></p>

| Item | Details |
| --- | --- |
| Address | None. It opens at <http://127.0.0.1:8787/> on your own Mac |
| Made with | Python, Arduino C++, HTML, CSS and JavaScript |
| Runs on | A Mac, with a Waveshare ESP32-S3 touch display or the simulator |
| Access | Public |

## What it does

- **One look at every agent.** Codex, Claude Code, Antigravity, Muse Code and OpenClaw. No extra account or API key.
- **Quota left.** Claude, Gemini and GPT.
- **Three ways to connect.** USB, Bluetooth or Wi-Fi.
- **Private.** Everything runs on your Mac. Chat contents are never stored or sent, only titles and states.

| Ready | Working | Check | Done |
| --- | --- | --- | --- |
| Nothing is running; time, temperature and quota left | An agent is at work | An agent needs your approval | The task is finished |

<p align="center"><img src="docs/images/square.webp" alt="The square board: clock and quota left, Working, Check and Done" width="100%"><br><img src="docs/images/round.webp" alt="The round board: clock and quota left, Working, Check and Done" width="100%"></p>

## The board

Agent Board runs on two ready-made touch displays from Waveshare. Each has an ESP32-S3 chip with Wi-Fi and Bluetooth and an AMOLED screen, so there is nothing to solder. You also need a USB cable that carries data.

| Shape | Waveshare model | Screen | Buttons |
| --- | --- | --- | --- |
| Square | [ESP32-S3-Touch-AMOLED-2.16](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-2.16/Resources-And-Documents) | 2.16 in, 480 × 480 | GPIO18, BOOT, PWR |
| Round | [ESP32-S3-Touch-AMOLED-1.75C](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-1.75C/Resources-And-Documents) | 1.75 in, 466 × 466 | BOOT, PWR |

## Get started

### Try the simulator without a board

You need a Mac with Python 3.9 or newer. This opens the dashboard with sample tasks. It installs nothing and touches no agent.

```sh
git clone https://github.com/Handul7/Agent-Board.git
cd Agent-Board
python3 remote.py --demo --state-dir ./state/demo --admin-port 8887 --device-port 8888 --serve-port 8889
```

Open <http://127.0.0.1:8887/>. **Desk** shows the square or round board. Under **Board settings → Design preview** you can switch between Ready, Working, Check and Done, and try taps and swipes. Press `Ctrl+C` in Terminal to stop.

### Install it on your Mac

Connect the board if you have one, then paste this into Terminal:

```sh
curl -fsSL https://raw.githubusercontent.com/Handul7/Agent-Board/main/get.sh | bash
```

It installs the dashboard, asks which agents to connect, recognizes the board and writes the ready-made firmware. If Apple's developer tools are missing, macOS offers to install them; run the command again afterwards. If you use Codex, open its settings → **Hooks** and trust the Agent Board entries.

### Commands

Run these in the `agent-board` folder in your home folder.

| To | Run |
| --- | --- |
| Update everything | the install command again |
| Add a board | `python3 remote_setup.py board` |
| Connect an agent | `python3 remote_setup.py claude` (or `muse`, `antigravity`) |
| Show the outdoor temperature | `python3 remote_setup.py weather London` |
| Find out what is wrong | `python3 remote_setup.py check` |
| Remove Agent Board | `python3 remote_setup.py uninstall` |

Something not working? [Open an issue](https://github.com/Handul7/Agent-Board/issues/new/choose) with the output of `check`.

## Documentation

| Document | What it covers |
| --- | --- |
| [User guide](docs/guide.md) | Touch controls, Wi-Fi, Bluetooth and troubleshooting |
| [Your own pictures](docs/portraits.md) | Replacing the characters |
| [Agents and quota](docs/integrations.md) | How each agent connects, and adding another tool |
| [Firmware](docs/firmware.md) | Building it yourself |

## Folders

| Path | What it holds |
| --- | --- |
| `firmware/` | The program on the board |
| `dashboard/` | The dashboard and the simulator |
| `remote_setup.py`, `guided_setup.py` | Installing and connecting |
| `agent_sources.py`, `agent_reports.py`, `bridge.py` | Reading each agent's state |
| `tests/` | Checks that need no board |

## License

| Part | Terms |
| --- | --- |
| Code | [MIT](LICENSE) |
| Characters and pictures | [CC BY 4.0](LICENSE-CHARACTERS.md): free to use with a credit |
| Other software | [Its own licenses](THIRD_PARTY.md) |
