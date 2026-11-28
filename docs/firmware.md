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
