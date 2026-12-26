# Build firmware

Most people do not need this page: `python3 remote_setup.py board` writes the ready-made firmware from the latest [release](https://github.com/Handul7/agent-board/releases).

The source is in [firmware/AgentScreen](../firmware/AgentScreen). Select the exact model printed on the back of your board.

| Model | Flash | Partition scheme | Additional compiler define |
| --- | --- | --- | --- |
| ESP32-S3-Touch-AMOLED-2.16 | 16 MB | `app3M_fat9M_16MB` | none |
| ESP32-S3-Touch-AMOLED-1.75C | 32 MB | `app13M_data7M_32MB` | `AGENT_BOARD_ROUND_175C` |

Install Arduino CLI and version 3.3.10 of the Espressif ESP32 core. Use the GFX Library for Arduino and SensorLib copies shipped with the Waveshare examples, from the [square resources](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-2.16/Resources-And-Documents) or [1.75C resources](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-1.75C/Resources-And-Documents). The GFX Library 1.6.4 published upstream does not compile with this core; the Waveshare copy carries the fix. Both boards use OPI PSRAM, Hardware CDC, and USB CDC on boot.

From the repository root, build the selected model. The script holds the compiler options for each board and checks the model marker in the result.

```sh
firmware/build.sh square   # writes build/square/AgentScreen.ino.bin
firmware/build.sh round    # writes build/round/AgentScreen.ino.bin
```

A second argument changes the output directory. Further arguments go to `arduino-cli compile`, for example `firmware/build.sh square build/square --libraries PATH`.

GitHub Actions builds both models for every pull request and every push to `main`. Open the run to download the images it built. The build does not replace a check on a real board.

Back up existing flash if you need to restore factory firmware or settings. Unplug other ESP32 boards, select the port listed by `arduino-cli board list`, then run `firmware/build.sh square build/square --upload --port YOUR_PORT` (or the `round` equivalent). The same settings are available in Arduino IDE. If you already run a USB bridge for that port, stop it during the upload.

A pushed tag such as `v1.0.0` builds both images and publishes them as a release, which the installer then uses.

Return to the [dashboard setup](../README.md#connect-a-board) after the board restarts.

## Update over Wi-Fi

Once a board runs firmware with Wi-Fi update support, later builds can be sent from the host without a cable. Build the image, then stage the application image on the Mac that runs Agent Board.

```sh
firmware/build.sh square
python3 remote_setup.py ota square build/square/AgentScreen.ino.bin   # use "round" in both commands for the round board
```

The host checks that the image was built for that model. A board connected over Wi-Fi downloads it on its next poll through the same authenticated HTTPS route, verifies the size and MD5, shows **UPDATING**, and restarts. Keep the board on power. A failed download leaves the running firmware in place and is retried after the next restart. **Connection details** in the dashboard shows the progress. `python3 remote_setup.py ota square --clear` removes a staged image.

The first installation of this firmware still needs USB. An image that boots but misbehaves is not rolled back automatically, so keep a USB cable available for recovery.

Send `f` in a serial monitor to read the model marker and the last image installed over Wi-Fi.

## Connection diagnostics

In a serial monitor at 115200 baud, send `z` to read Wi-Fi association, IP, network-time and HTTP status. Send `Z` for the last TLS error, failed-request count, free internal heap, largest free block, local IP and DNS server. These commands do not reveal the stored SSID, password or board token. Connection history on the host is saved in `state/connection.log` and its rotated backup.

TLS error `-32512` (`-0x7F00`) indicates an allocation failure. Current firmware prefers PSRAM for Mbed TLS allocations and retains certificate verification. Build with `PSRAM=opi` for both supported boards. See [Espressif's Mbed TLS memory guidance](https://docs.espressif.com/projects/esp-faq/en/latest/software-framework/protocols/mbedtls.html).

After upgrading from firmware without BLE task sync, the OS may retain the old GATT service layout. If the live characteristic is missing or the status has an unexpected format, remove that board's old Bluetooth pairing and pair again through the dashboard. Its saved Wi-Fi configuration is retained.

## Custom device names

Advanced builds can define `AGENT_BOARD_BLE_NAME` as a C++ string literal to override the default Bluetooth advertising name. Set the matching `deviceNames.square` or `deviceNames.round` value in the host's private `state/remote.json` so the dashboard finds that name. Names must use 1–28 printable ASCII characters. `hostLabel` in the same private configuration controls the host name shown in the dashboard.
