# Build firmware

The source is in [firmware/AgentScreen](../firmware/AgentScreen). Select the exact model printed on the back of your board.

| Model | Flash | Partition scheme | Additional compiler define |
| --- | --- | --- | --- |
| ESP32-S3-Touch-AMOLED-2.16 | 16 MB | `app3M_fat9M_16MB` | none |
| ESP32-S3-Touch-AMOLED-1.75C | 32 MB | `app13M_data7M_32MB` | `AGENT_BOARD_ROUND_175C` |

Install Arduino CLI and the Espressif ESP32 core. This source was built with ESP32 Arduino core 3.3.10 and the GFX Library for Arduino and SensorLib shipped with the Waveshare examples. Use the corresponding vendor libraries from the [square resources](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-2.16/Resources-And-Documents) or [1.75C resources](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-1.75C/Resources-And-Documents). Both boards use OPI PSRAM, Hardware CDC, and USB CDC on boot.

From the repository root, compile the selected model.

```sh
# Square 2.16
arduino-cli compile --fqbn 'esp32:esp32:esp32s3:FlashSize=16M,PartitionScheme=app3M_fat9M_16MB,PSRAM=opi,USBMode=hwcdc,CDCOnBoot=cdc' firmware/AgentScreen

# Round 1.75C
arduino-cli compile --fqbn 'esp32:esp32:esp32s3:FlashSize=32M,PartitionScheme=app13M_data7M_32MB,PSRAM=opi,USBMode=hwcdc,CDCOnBoot=cdc' \
  --build-property 'compiler.cpp.extra_flags=-DAGENT_BOARD_ROUND_175C' firmware/AgentScreen
```

Back up existing flash if you need to restore factory firmware or settings. Unplug other ESP32 boards, select the port listed by `arduino-cli board list`, then rerun the matching command with `--upload --port YOUR_PORT`. The same settings are available in Arduino IDE. If you already run a USB bridge for that port, stop it during the upload.

Return to the [dashboard setup](../README.md#connect-a-board) after the board restarts.

## Connection diagnostics

In a serial monitor at 115200 baud, send `z` to read Wi-Fi association, IP, network-time and HTTP status. Send `Z` for the last TLS error, failed-request count, free internal heap, largest free block, local IP and DNS server. These commands do not reveal the stored SSID, password or board token. Connection history on the host is saved in `state/connection.log` and its rotated backup.

TLS error `-32512` (`-0x7F00`) indicates an allocation failure. Current firmware prefers PSRAM for Mbed TLS allocations and retains certificate verification. Build with `PSRAM=opi` for both supported boards. See [Espressif's Mbed TLS memory guidance](https://docs.espressif.com/projects/esp-faq/en/latest/software-framework/protocols/mbedtls.html).

After upgrading from firmware without BLE task sync, the OS may retain the old GATT service layout. If the live characteristic is missing or the status has an unexpected format, remove that board's old Bluetooth pairing and pair again through the dashboard. Its saved Wi-Fi configuration is retained.

## Custom device names

Advanced builds can define `AGENT_BOARD_BLE_NAME` as a C++ string literal to override the default Bluetooth advertising name. Set the matching `deviceNames.square` or `deviceNames.round` value in the host's private `state/remote.json` so the dashboard finds that name. Names must use 1–28 printable ASCII characters. `hostLabel` in the same private configuration controls the host name shown in the dashboard.
