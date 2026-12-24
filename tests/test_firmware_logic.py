"""Host checks for the firmware headers that do not depend on Arduino."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parent.parent / "firmware" / "AgentScreen"
COMPILER = shutil.which("c++") or shutil.which("g++")
SOURCE = r"""
#include <cstdio>
#include "Roster.h"
#include "ScreenLayout.h"

#define CHECK(value) do { if (!(value)) { printf("line %d: %s\n", __LINE__, #value); return 1; } } while (0)

int main() {
  Roster roster;
  CHECK(roster.turn(1, 0, true).badge == 0);
  CHECK(roster.replace("5:2:1,6:1:2,7:2:3,8:P:4,9:4:5"));
  // Two running chats take turns; a badge that no longer matches starts over.
  CHECK(roster.turn(1, 0, false).badge == 5);
  CHECK(roster.turn(1, 5, false).badge == 5);
  CHECK(roster.turn(1, 5, true).badge == 7);
  CHECK(roster.turn(1, 7, true).badge == 5);
  CHECK(roster.turn(1, 6, true).badge == 5);
  // A single match stays put.
  CHECK(roster.turn(2, 8, true).badge == 8);
  CHECK(roster.turn(3, 9, true).badge == 9);

  // The strips sent for the round outline must cover every pixel of the ring.
  constexpr int side = 466, radius = side / 2 - 10, stroke = 2, rows = 6;
  constexpr int outer = 4 * radius * radius, inner = 4 * (radius - stroke) * (radius - stroke);
  int sent = 0;
  for (int y = 10; y < side - 10; y += rows) {
    const int lines = std::min(rows, side - 10 - y);
    const auto span = ringSpan(y, lines, side, inner, outer);
    const bool joined = span.end >= side / 2;
    CHECK(span.first % 2 == 0 && span.end % 2 == 0 && lines % 2 == 0);
    CHECK(span.first >= 0 && span.first < span.end);
    sent += lines * (joined ? side - 2 * span.first : 2 * (span.end - span.first));
    for (int row = y; row < y + lines; ++row) {
      for (int x = 0; x < side; ++x) {
        const int dx = 2 * x + 1 - side, dy = 2 * row + 1 - side, distance = dx * dx + dy * dy;
        if (distance < inner || distance > outer) continue;
        const int mirrored = std::min(x, side - 1 - x);
        CHECK(mirrored >= span.first && (joined || mirrored < span.end));
      }
    }
  }
  CHECK(sent * 8 < side * side);
  return 0;
}
"""


@unittest.skipUnless(COMPILER, "needs a C++ compiler")
class FirmwareLogicTests(unittest.TestCase):
    def test_headers(self):
        with tempfile.TemporaryDirectory() as directory:
            source, binary = Path(directory) / "check.cpp", Path(directory) / "check"
            source.write_text(SOURCE)
            subprocess.run([COMPILER, "-std=c++17", "-I", str(FIRMWARE), str(source), "-o", str(binary)], check=True)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout)
