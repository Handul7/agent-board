#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1
python3 remote_setup.py install
open 'http://127.0.0.1:8787/'
