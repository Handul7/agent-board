"""Messages for the setup commands, in Korean or English."""

import functools
import os
from pathlib import Path
import re
import subprocess
import sys

TRANSLATIONS = Path(__file__).resolve().parent / "dashboard" / "i18n.js"


@functools.lru_cache(maxsize=None)
def korean():
    language = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG")
    if not language and sys.platform == "darwin":
        languages = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLanguages"], stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, universal_newlines=True).stdout
        language = re.sub(r'[\s("]', "", languages)
    return (language or "").startswith("ko")


def pick(ko, en):
    return ko if korean() else en


def say(ko, en):
    print(pick(ko, en), flush=True)


def ask(ko, en, default=True):
    try:
        answer = input(pick(ko, en) + (" [Y/n] " if default else " [y/N] "))
    except EOFError:
        return False  # Never change anything without an answer.
    answer = answer.strip().lower()
    return default if not answer else answer in ("y", "yes", "ㅛ")


def translate(message):
    """Errors shared with the dashboard are Korean. Their English is in the dashboard's list."""
    if korean():
        return message
    try:
        found = re.search(r'^\s*"' + re.escape(message) + r'":\s*"((?:[^"\\]|\\.)*)"', TRANSLATIONS.read_text("utf-8"), re.M)
    except OSError:
        found = None
    return found.group(1) if found else message


def explain(error):
    if isinstance(error, subprocess.CalledProcessError):
        command = error.cmd if isinstance(error.cmd, str) else " ".join(map(str, error.cmd))
        return pick("실행하지 못한 명령", "This command failed") + ": " + command
    return translate(str(error))


def run(main):
    """Show a problem as one message instead of a Python traceback."""
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(explain(error))
