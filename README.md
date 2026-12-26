# Agent Board

[한국어](README.ko.md)

A small desk display for your AI agents. It shows which agent is working, which one needs your approval and what is done, and how much quota is left while nothing runs.

![Agent Board on the desk page](docs/images/desk.png)

- **Agents:** Codex, Claude Code, Antigravity, the `muse` command and OpenClaw. No extra account or API key.
- **Quota:** Claude, Gemini and GPT.
- **Connection:** USB, Bluetooth or Wi-Fi.
- **Private:** everything runs on your Mac. Chat contents are never stored or sent, only titles and states.

## What you need

- A Mac that stays on while you work
- One of these boards, with a USB data cable:

| Shape | Waveshare model |
| --- | --- |
| Square | ESP32-S3-Touch-AMOLED-2.16 |
| Round | ESP32-S3-Touch-AMOLED-1.75C |

No board yet? The installer also sets up only the dashboard, or you can [try the demo](docs/guide.md#try-it-without-a-board).

## Install

Connect the board to the Mac and paste this into Terminal:

```sh
curl -fsSL https://raw.githubusercontent.com/Handul7/agent-board/main/get.sh | bash
```

It installs the dashboard, asks which agents to connect, recognizes the board and writes the ready-made firmware. If Apple's developer tools are missing, macOS offers to install them; run the command again afterwards. When it is done, the dashboard opens at <http://127.0.0.1:8787/>.

If you use Codex, open its settings → **Hooks** and trust the Agent Board entries.

## Commands

Run these in the `agent-board` folder in your home folder.

| To | Run |
| --- | --- |
| Update everything | the install command again |
| Add a board | `python3 remote_setup.py board` |
| Connect an agent | `python3 remote_setup.py claude` (or `muse`, `antigravity`) |
| Find out what is wrong | `python3 remote_setup.py check` |
| Remove Agent Board | `python3 remote_setup.py uninstall` |

## Guides

- [User guide](docs/guide.md): touch controls, Wi-Fi, Bluetooth and troubleshooting
- [Use your own pictures](docs/portraits.md)
- [Agents and quota](docs/integrations.md), and how to add another tool
- [Build the firmware](docs/firmware.md)

Something not working? [Open an issue](https://github.com/Handul7/agent-board/issues/new/choose) with the output of `check`.

## License

The code is under the [MIT License](LICENSE). The character designs belong to Handul7 and are free to use with a credit, under [CC BY 4.0](LICENSE-ARTWORK.md). The firmware also contains [third-party software](THIRD_PARTY.md).
