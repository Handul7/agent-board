#!/bin/bash
# Agent Board installer for macOS:
#   curl -fsSL https://raw.githubusercontent.com/Handul7/Agent-Board/main/get.sh | bash
set -euo pipefail

main() {
  local folder="${AGENT_BOARD_HOME:-$HOME/agent-board}"
  if [ "$(uname)" != "Darwin" ]; then
    echo "Agent Board needs a Mac. / Agent Board는 Mac에서만 설치할 수 있어요." >&2
    exit 1
  fi
  if ! xcode-select -p >/dev/null 2>&1; then
    xcode-select --install >/dev/null 2>&1 || true
    echo "Finish installing Apple's developer tools in the window that opened, then run this command again."
    echo "열린 창에서 Apple 개발자 도구 설치를 마친 뒤 이 명령을 다시 실행하세요."
    exit 1
  fi
  if [ -d "$folder/.git" ]; then
    git -C "$folder" pull --ff-only
  elif [ -e "$folder" ]; then
    echo "$folder already exists. Set AGENT_BOARD_HOME to another folder. / 이미 있는 폴더예요. AGENT_BOARD_HOME으로 다른 폴더를 지정하세요." >&2
    exit 1
  else
    git clone --depth 1 https://github.com/Handul7/Agent-Board.git "$folder"
  fi
  cd "$folder"
  # The script itself arrives on standard input, so read the answers from the terminal.
  /usr/bin/python3 remote_setup.py start </dev/tty
}

main
