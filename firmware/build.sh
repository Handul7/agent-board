#!/usr/bin/env bash
# Usage: firmware/build.sh square|round [output directory] [extra arduino-cli options]
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
board="${1:-}"
common="PSRAM=opi,USBMode=hwcdc,CDCOnBoot=cdc"
case "$board" in
  square) options="FlashSize=16M,PartitionScheme=app3M_fat9M_16MB"; define="" ;;
  round) options="FlashSize=32M,PartitionScheme=app13M_data7M_32MB"; define="-DAGENT_BOARD_ROUND_175C" ;;
  *) echo "Usage: $0 square|round [output directory]" >&2; exit 2 ;;
esac
output="${2:-$here/../build/$board}"
shift; [ $# -gt 0 ] && shift
arduino-cli compile --fqbn "esp32:esp32:esp32s3:$options,$common" \
  --build-property "compiler.cpp.extra_flags=$define" --output-dir "$output" "$@" "$here/AgentScreen"
# The host refuses an image without this marker, so catch a mismatch here.
grep -aq "agent-board-model:$board" "$output/AgentScreen.ino.bin"
echo "Built $output/AgentScreen.ino.bin"
