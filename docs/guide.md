# User guide

## On the board

The board shows **Ready**, **Working**, **Check** and **Done**. While nothing is running it shows the time, the date and how much Claude, Gemini and GPT quota is left.

| Do this | To |
| --- | --- |
| Tap the right or left half | Browse chats |
| Hold for a second | See the remaining quota and when it resets. Hold again to go back |
| Swipe up | See recent alerts |
| Swipe down | See the overview, and again for the main view |
| Double-tap | See the connection. Tap once to close it |
| Press **PWR** | Rotate the display by 90° |

The first touch or press only wakes a sleeping board. A new approval request wakes it for a minute, and once more after five minutes if nobody touched the board. Change gestures, buttons, brightness and sleep under **Board settings** in the dashboard. **Test gestures** there tries a change before you send it.

To see the outdoor temperature next to the date, run `python3 remote_setup.py weather London` with your city. It asks [Open-Meteo](https://open-meteo.com) every half hour, without an account, and sends only the city's rounded coordinates. `weather --off` turns it off.

## In the dashboard

- **Desk** shows one board the way it looks now. **Edit view** changes the portrait, task and size in this browser only.
- **Agent activity** lists approvals, running tasks, quota and connected agents.
- **Alerts** keeps earlier approvals and results.
- **Board settings** changes the board itself: layout, portraits, display, controls and connection.

The dashboard is in Korean and English and follows your browser. The menu at the bottom of a page changes it.

## Connect a board

Connect it by USB and run `python3 remote_setup.py board` in the `agent-board` folder. This replaces the program on the board with the released firmware and keeps saved Wi-Fi settings.

To do it by hand, [build and upload the firmware](firmware.md), then run `python3 install.py --apply --board square` (or `round`) with a Python that has `pyserial`.

## Use the board over Bluetooth

Open the dashboard in Chrome on the same Mac. Wake the board, hold **BOOT** until it opens pairing, then choose **Connection → Bluetooth → Start BLE task sync** and select the board. Enter the code from the board if the Mac asks. Keep the tab open and the Mac awake.

## Use the board over Wi-Fi

The board can then run on any charger. It needs 2.4 GHz Wi-Fi and a free [Tailscale](https://tailscale.com/download) account, which gives your Mac an address that the board can reach.

1. Install Tailscale on the Mac, sign in, and turn on [MagicDNS and HTTPS](https://tailscale.com/kb/1153/enabling-https).
2. Run `python3 remote_setup.py tailscale` and follow Tailscale if it asks you to allow Funnel.
3. Connect the board by USB. In the dashboard open **Board settings → Connection → Wi-Fi**, choose the network and enter its password.
4. Move the board to a charger. The dashboard shows **Wi-Fi** once it connects.

Step 2 makes only the board's own address public, protected by a secret token per board. The dashboard address it prints opens only for your Tailscale account. In **System Settings → Energy**, stop the Mac from sleeping while its display is off.

Later firmware arrives over Wi-Fi: run the install command again, or `python3 remote_setup.py ota square --latest` (or `round`).

If you lose a board, `python3 remote_setup.py rotate-token square --revoke` stops its access.

To open the dashboard through your own domain, `python3 remote_setup.py cloudflare --team … --aud … --origin … --user …` makes it verify Cloudflare Access sign-ins. Send the tunnel to `http://127.0.0.1:8789`.

## Troubleshooting

Start with `python3 remote_setup.py check`.

| Problem | Try |
| --- | --- |
| The dashboard does not open | `python3 remote_setup.py install` |
| The board is not found | Use a cable that carries data. Hold **BOOT** while plugging in USB, then run `board` again |
| An agent shows **Awaiting activity** | Start a new session in it and send a message. In Codex, trust the entries under **Hooks** first |
| Claude quota is missing | It needs a Pro or Max plan and an installed, signed-in `claude` command. Run `claude` in Terminal once to check |
| The board is offline on Wi-Fi | Check that the Mac is awake. Double-tap the display to see whether the board waits for Wi-Fi, its address, the clock or the host |

## Your data

Settings, titles and states are stored in `~/Library/Application Support/CodexAgentScreen/state` on your Mac. Titles and states go to your own boards. Wi-Fi passwords go straight to the board and are not kept on the Mac. `uninstall` keeps this folder. `uninstall --all` deletes it.

## Try it without a board

With Python 3.9 or newer, in a copy of this repository:

```sh
python3 remote.py --demo --state-dir ./state/demo --admin-port 8887 --device-port 8888 --serve-port 8889
```

Open <http://127.0.0.1:8887/>.
