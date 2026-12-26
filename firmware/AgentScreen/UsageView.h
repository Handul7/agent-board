#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>

#include "BoardViews.h"

// Remaining quota per agent tool, shown while nothing is running.
struct UsageReport {
  static constexpr uint8_t kCapacity = 3;
  struct Tool {
    char name[13] = {};
    char window[6] = {};
    uint8_t left = 0;
    uint32_t resets = 0;

    bool operator==(const Tool &other) const {
      return left == other.left && resets == other.resets && !strcmp(name, other.name) &&
             !strcmp(window, other.window);
    }
  };
  Tool tools[kCapacity];
  uint8_t count = 0;

  bool operator==(const UsageReport &other) const {
    return count == other.count && std::equal(tools, tools + count, other.tools);
  }

  static bool readWord(const char *&text, char *out, size_t size) {
    size_t length = 0;
    for (; *text && *text != ',' && *text != ';'; ++text) {
      if (*text < ' ' || *text > '~' || length + 1 == size) return false;
      out[length++] = *text;
    }
    out[length] = '\0';
    return length;
  }

  // name,percent left,reset time,window;...
  bool read(const char *frame) {
    UsageReport next;
    while (*frame) {
      if (next.count == kCapacity) return false;
      auto &tool = next.tools[next.count++];
      uint32_t left = 0;
      if (!readWord(frame, tool.name, sizeof(tool.name)) || *frame++ != ',' ||
          !BoardOverview::readUnsigned(frame, 100, left) || *frame++ != ',' ||
          !BoardOverview::readUnsigned(frame, UINT32_MAX, tool.resets) || *frame++ != ',' ||
          !readWord(frame, tool.window, sizeof(tool.window)))
        return false;
      tool.left = left;
      if (*frame && (*frame++ != ';' || !*frame)) return false;
    }
    *this = next;
    return true;
  }
};

constexpr uint16_t kUsageLow = 0xFD2A;
constexpr uint16_t kUsageTrack = 0x2127;
constexpr uint16_t kUsageNote = 0x9CDB;
constexpr uint16_t kUsageTitle = 0x579C;
constexpr uint8_t kUsageLowPercent = 20;

inline uint16_t usageColor(const UsageReport &report, uint8_t index) {
  constexpr uint16_t colors[] = {0x667F, 0xB4DF, 0x7F14};
  return report.tools[index].left <= kUsageLowPercent ? kUsageLow : colors[index];
}

inline void usageNote(char (&out)[28], const UsageReport::Tool &tool, uint32_t now) {
  if (now < 1700000000 || tool.resets <= now) {
    snprintf(out, sizeof(out), tool.left == 100 ? "Full" : "%s limit", tool.window);
    return;
  }
  // The last hour counts in steps of five minutes, because a new text repaints the screen.
  uint32_t minutes = (tool.resets - now + 59) / 60;
  if (minutes < 60) minutes = (minutes + 4) / 5 * 5;
  const char unit = minutes >= 2880 ? 'd' : minutes >= 60 ? 'h' : 'm';
  const uint32_t size = unit == 'd' ? 1440 : unit == 'h' ? 60 : 1;
  snprintf(out, sizeof(out), "%s resets %lu%c", tool.window,
           static_cast<unsigned long>((minutes + size / 2) / size), unit);
}

// Steps through four nearby positions so that the static picture does not wear the OLED.
inline uint8_t usageStep(uint32_t now) { return now / 300 % 4; }

struct UsageRing {
  int radius, inner;  // From the center to the outer and inner edge.
  float endX, endY;   // Where the filled part ends, clockwise from the top. A unit vector.
  uint8_t left;
  uint16_t color;

  // Called for every pixel of the screen; dx and dy are measured from the center.
  bool paint(float dx, float dy, uint16_t &out) const {
    const float distance = dx * dx + dy * dy;
    if (distance > radius * radius || distance < inner * inner) return false;
    const bool before = dx * endY - dy * endX > 0;  // Within the half turn that precedes the end.
    const bool filled = left >= 100 || (left && (left <= 50 ? dx >= 0 && before : dx >= 0 || before));
    const float middle = (radius + inner) / 2.0f, cap = (radius - inner) / 2.0f;
    const auto near = [=](float x, float y) {
      return (dx - x) * (dx - x) + (dy - y) * (dy - y) <= cap * cap;
    };
    out = filled || (left && (near(0, -middle) || near(endX * middle, endY * middle))) ? color : kUsageTrack;
    return true;
  }
};

inline UsageRing usageRing(const UsageReport &report, uint8_t index) {
  constexpr int kOuter = 214, kStroke = 16, kGap = 6;
  const int radius = kOuter - index * (kStroke + kGap);
  const float turn = report.tools[index].left * 2 * float(M_PI) / 100;
  return {radius, radius - kStroke, std::sin(turn), -std::cos(turn), report.tools[index].left,
          usageColor(report, index)};
}

// Canvas: text(string, x, y, size, color) and bar(x, y, width, height, color) take the top left
// corner in panel pixels, all even. rings(array, count, dx, dy) draws around the panel's center.
template <typename Canvas>
void drawUsage(Canvas &canvas, const UsageReport &report, bool round, uint32_t now) {
  constexpr int8_t kShiftX[] = {0, 4, 4, 0}, kShiftY[] = {0, 0, 4, 4};
  const uint8_t step = usageStep(now);
  const int dx = kShiftX[step], dy = kShiftY[step];
  const auto width = [](const char *text, int size) { return int(strlen(text)) * 6 * size - size; };
  char percent[5], note[28];
  if (round) {
    constexpr int kMiddle = 233;
    UsageRing rings[UsageReport::kCapacity];
    for (uint8_t i = 0; i < report.count; ++i) rings[i] = usageRing(report, i);
    canvas.rings(rings, report.count, dx, dy);
    const auto centered = [&](const char *text, int y, int size, uint16_t color) {
      canvas.text(text, ((kMiddle - width(text, size) / 2) & ~1) + dx, y + dy, size, color);
    };
    const bool full = report.count == UsageReport::kCapacity;
    centered("Quota left", full ? 110 : 92, 2, kUsageTitle);
    if (full) {
      constexpr int kRow = 64, kLeft = 116, kRight = 350;
      for (uint8_t i = 0; i < report.count; ++i) {
        const int y = kMiddle - kRow * 3 / 2 + 21 + i * kRow;
        const uint16_t color = usageColor(report, i);
        snprintf(percent, sizeof(percent), "%u", unsigned(report.tools[i].left));
        usageNote(note, report.tools[i], now);
        canvas.text(report.tools[i].name, kLeft + dx, y + dy, 2, color);
        // The window's name does not fit beside the number.
        const char *reset = strstr(note, "resets");
        canvas.text(reset ? reset : note, kLeft + dx, y + 22 + dy, 2, kUsageNote);
        canvas.text(percent, ((kRight - width(percent, 5)) & ~1) + dx, y + dy, 5, color);
      }
      return;
    }
    const bool single = report.count == 1;
    const int size = single ? 9 : 5, name = single ? 4 : 3, block = 8 * (size + name + 2) + 18;
    const int gap = 22;
    int y = kMiddle + (single ? 0 : 12) - (block * report.count + gap * (report.count - 1)) / 2;
    for (uint8_t i = 0; i < report.count; ++i, y += block + gap) {
      const uint16_t color = usageColor(report, i);
      const int top = y & ~1;
      snprintf(percent, sizeof(percent), "%u%%", unsigned(report.tools[i].left));
      usageNote(note, report.tools[i], now);
      centered(report.tools[i].name, top, name, color);
      centered(percent, top + 8 * name + 10, size, color);
      centered(note, top + 8 * (name + size) + 18, 2, kUsageNote);
    }
    return;
  }
  constexpr int kLeft = 46, kWidth = 384;
  const int pitch = report.count == UsageReport::kCapacity ? 126 : 150;
  canvas.text("Quota left", ((240 - width("Quota left", 3) / 2) & ~1) + dx, 34 + dy, 3, kUsageTitle);
  int y = (84 + (3 * 126 - pitch * report.count) / 2) & ~1;
  for (uint8_t i = 0; i < report.count; ++i, y += pitch) {
    const auto &tool = report.tools[i];
    const uint16_t color = usageColor(report, i);
    snprintf(percent, sizeof(percent), "%u%%", unsigned(tool.left));
    usageNote(note, tool, now);
    canvas.text(tool.name, kLeft + dx, y + 16 + dy, 3, color);
    canvas.text(percent, ((kLeft + kWidth - width(percent, 5)) & ~1) + dx, y + dy, 5, color);
    const int filled = tool.left ? std::max(4, (kWidth * tool.left / 100) & ~1) : 0;
    if (filled) canvas.bar(kLeft + dx, y + 50 + dy, filled, 14, color);
    if (filled < kWidth) canvas.bar(kLeft + filled + dx, y + 50 + dy, kWidth - filled, 14, kUsageTrack);
    canvas.text(note, kLeft + dx, y + 74 + dy, 2, kUsageNote);
  }
}
