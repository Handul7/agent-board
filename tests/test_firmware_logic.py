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
#include "TouchMapping.h"
#include "UsageView.h"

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

  TouchMapping touch;
  CHECK(touch.action(Gesture::DoubleTap) == Action::Connection && touch.action(Gesture::Hold) == Action::Usage);
  CHECK(touch.read("$045871221,4" + 1) && touch.action(Gesture::DoubleTap) == Action::First);
  CHECK(touch.read("0:5871221,4") && touch.action(Gesture::DoubleTap) == Action::Usage);
  CHECK(!touch.read("095871221,4") && !touch.read("0;5871221,4") && !touch.read("0/5871221,4"));
  ButtonMapping buttons;
  CHECK(buttons.read("132:9") && buttons.bootLong == Action::Usage && !buttons.read("132;9"));

  UsageReport report;
  CHECK(report.read("Codex,85,1798370800,Week;Antigravity,100,0,Week") && report.count == 2);
  CHECK(report.tools[0].left == 85 && !strcmp(report.tools[1].name, "Antigravity"));
  const UsageReport kept = report;
  for (const char *bad : {"Codex", "Codex,101,0,5h", "Codex,5,0,", "Codex,5,0,5h;", ",5,0,5h",
                          "TooLongAToolName,5,0,5h", "a,1,0,5h;b,1,0,5h;c,1,0,5h;d,1,0,5h"})
    CHECK(!report.read(bad) && report == kept);
  char note[28];
  usageNote(note, report.tools[0], 1798270800);
  CHECK(!strcmp(note, "Week resets 28h"));
  usageNote(note, report.tools[0], 1798370800 - 11 * 60);
  CHECK(!strcmp(note, "Week resets 15m"));
  usageNote(note, report.tools[1], 1798270800);
  CHECK(!strcmp(note, "Full"));
  CHECK(report.read("Gemini,-,0,-;GPT,0,0,5h") && !report.tools[0].known() && report.tools[1].known());
  usageNote(note, report.tools[0], 1798270800);
  CHECK(!strcmp(note, "No data yet"));
  // A quarter ring is filled clockwise from the top, and an empty one is only the track.
  uint16_t color = 0;
  CHECK(report.read("a,25,0,5h;b,0,0,5h"));
  CHECK(usageRing(report, 0).paint(146, -146, color) && color == usageColor(report, 0));
  CHECK(usageRing(report, 0).paint(-146, -146, color) && color == kUsageTrack);
  CHECK(usageRing(report, 0).paint(146, 146, color) && color == kUsageTrack);
  CHECK(usageRing(report, 1).paint(0, -184, color) && color == kUsageTrack);
  CHECK(!usageRing(report, 0).paint(0, 0, color));
  // The idle ring: the first tool fills from the bottom up the left side, the second over the top.
  CHECK(report.read("a,50,0,5h;b,0,0,5h;c,100,0,5h"));
  const IdleRing ring(report, 214);
  const auto at = [&](float turn, uint16_t &out) {
    return ring.paint(207 * std::sin(turn * 2 * float(M_PI)), -207 * std::cos(turn * 2 * float(M_PI)), out);
  };
  CHECK(at(0.55f, color) && color == usageColor(report, 0));
  CHECK(at(0.80f, color) && color == kUsageTrack);
  CHECK(at(0, color) && color == kUsageTrack);
  CHECK(at(0.3f, color) && color == usageColor(report, 2));
  CHECK(!at(0.5f, color) && !ring.paint(0, 0, color));
  CHECK(report.read("") && !report.count);

  const IdleTexts texts(1798290000, 540, "-3C");
  CHECK(!strcmp(texts.clock, "22:00") && !strcmp(texts.date, "Sat 26 Dec") && !strcmp(texts.weather, "-3C"));
  CHECK(!strcmp(IdleTexts(1835395200, 0, "").date, "Tue 29 Feb") && !strcmp(IdleTexts(0, 0, "").clock, "--:--"));
  char temperature[6] = "";
  CHECK(readWeather("-12C", temperature) && !strcmp(temperature, "-12C"));
  for (const char *bad : {"C", "-C", "12", "1xC", "-1234C"}) CHECK(!readWeather(bad, temperature));
  CHECK(readWeather("", temperature) && !*temperature);

  ApprovalReminder reminder;
  const uint32_t due = ApprovalReminder::kDelayMs;
  CHECK(!reminder.due(due, true, true, true));
  reminder.start(UINT32_MAX - 1000);  // The clock wraps around while the approval waits.
  const uint32_t late = due - 1001;
  CHECK(!reminder.due(late - 1, true, true, true));
  CHECK(!reminder.due(late, true, false, false));  // No link
  CHECK(!reminder.due(late, false, true, true));   // The screen is already on.
  CHECK(reminder.due(late, true, true, true));
  CHECK(!reminder.due(late + due, true, true, true));  // Only once
  reminder.start(0);
  CHECK(!reminder.due(due, true, true, false));  // Answered
  CHECK(!reminder.due(due, true, true, true));
  reminder.start(0);
  reminder.cancel();
  CHECK(!reminder.due(due, true, true, true));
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
