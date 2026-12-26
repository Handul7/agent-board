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
  static constexpr uint8_t kUnknown = 255;
  struct Tool {
    char name[13] = {};
    char window[6] = {};
    uint8_t left = 0;
    uint32_t resets = 0;

    bool known() const { return left <= 100; }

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

  // name,percent left,reset time,window;...  A percent of - is not known yet.
  bool read(const char *frame) {
    UsageReport next;
    while (*frame) {
      if (next.count == kCapacity) return false;
      auto &tool = next.tools[next.count++];
      uint32_t left = 0;
      if (!readWord(frame, tool.name, sizeof(tool.name)) || *frame++ != ',' ||
          !(*frame == '-' ? ++frame, left = kUnknown : BoardOverview::readUnsigned(frame, 100, left)) || *frame++ != ',' ||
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

constexpr uint16_t kUsageLow = 0xFA69;
constexpr uint16_t kUsageTrack = 0x2127;
constexpr uint16_t kUsageNote = 0x9CDB;
constexpr uint16_t kUsageTitle = 0x579C;
constexpr uint8_t kUsageLowPercent = 20;

inline uint16_t usageColor(const UsageReport &report, uint8_t index) {
  constexpr uint16_t colors[] = {0xDBAA, 0x4C7F, 0x150F};  // Claude, Gemini and GPT brand colors.
  if (!report.tools[index].known()) return kUsageNote;
  return report.tools[index].left <= kUsageLowPercent ? kUsageLow : colors[index];
}

// The reset time turns red as well, because Claude's own color is close to red.
inline uint16_t usageNoteColor(const UsageReport::Tool &tool) {
  return tool.left <= kUsageLowPercent ? kUsageLow : kUsageNote;
}

inline void usagePercent(char (&out)[5], const UsageReport::Tool &tool, const char *unit) {
  if (tool.known()) snprintf(out, sizeof(out), "%u%s", unsigned(tool.left), unit);
  else strcpy(out, "--");
}

inline void usageNote(char (&out)[28], const UsageReport::Tool &tool, uint32_t now) {
  if (!tool.known()) {
    strcpy(out, "No data yet");
    return;
  }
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
  const uint8_t left = report.tools[index].known() ? report.tools[index].left : 0;
  const float turn = left * 2 * float(M_PI) / 100;
  return {radius, radius - kStroke, std::sin(turn), -std::cos(turn), left,
          usageColor(report, index)};
}

// The idle screen joins the tools into one ring. Each has a third, filled clockwise: left, top, right.
struct IdleRing {
  static constexpr int kStroke = 14;
  int radius = 0, inner = 0;
  uint8_t count = 0;
  float starts[UsageReport::kCapacity]{}, ends[UsageReport::kCapacity]{}, fills[UsageReport::kCapacity]{};
  uint16_t colors[UsageReport::kCapacity]{};
  static constexpr float kTurn = 2 * float(M_PI);

  IdleRing() = default;
  IdleRing(const UsageReport &report, int outer) : radius(outer), inner(outer - kStroke), count(report.count) {
    const float part = kTurn / count, gap = 0.13f;  // Room for two round ends and some space.
    for (uint8_t i = 0; i < count; ++i) {
      starts[i] = float(M_PI) + i * part + gap / 2;  // From the bottom, clockwise from the top.
      ends[i] = starts[i] + part - gap;
      const uint8_t left = report.tools[i].known() ? report.tools[i].left : 0;
      fills[i] = left ? starts[i] + (part - gap) * left / 100 : -1;
      colors[i] = usageColor(report, i);
    }
  }

  bool paint(float dx, float dy, uint16_t &out) const {
    const float distance = dx * dx + dy * dy;
    if (distance > radius * radius || distance < inner * inner) return false;
    const float middle = (radius + inner) / 2.0f, cap = kStroke / 2.0f;
    float angle = std::atan2(dx, -dy);
    if (angle < 0) angle += kTurn;
    const auto reaches = [&](float from, float to) {
      const float at = angle < from ? angle + kTurn : angle;
      if (at >= from && at <= to) return true;
      for (const float end : {from, to}) {
        const float x = dx - middle * std::sin(end), y = dy + middle * std::cos(end);
        if (x * x + y * y <= cap * cap) return true;
      }
      return false;
    };
    for (uint8_t i = 0; i < count; ++i) {
      // Allow the caps on both sides of the part before looking closer.
      if (!reaches(starts[i], ends[i])) continue;
      out = fills[i] >= 0 && reaches(starts[i], fills[i]) ? colors[i] : kUsageTrack;
      return true;
    }
    return false;
  }
};

struct IdleTexts {
  char clock[6] = "--:--";
  char date[12] = "";
  char weather[6] = "";

  // offset: minutes ahead of UTC. temperature: a number and its unit, or empty.
  IdleTexts(uint32_t now, int offset, const char *temperature) {
    snprintf(weather, sizeof(weather), "%s", temperature);
    if (now < 1700000000) return;
    const uint32_t local = now + offset * 60, day = local / 86400;
    snprintf(clock, sizeof(clock), "%02u:%02u", unsigned(local / 3600 % 24), unsigned(local / 60 % 60));
    // Civil date from a day count, with years that start in March.
    const uint32_t doe = (day + 719468) % 146097;
    const uint32_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    const uint32_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100), month = (5 * doy + 2) / 153;
    constexpr const char *kDays[] = {"Thu", "Fri", "Sat", "Sun", "Mon", "Tue", "Wed"};
    constexpr const char *kMonths[] = {"Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb"};
    snprintf(date, sizeof(date), "%s %u %s", kDays[day % 7], unsigned(doy - (153 * month + 2) / 5 + 1), kMonths[month]);
  }
};

inline bool readWeather(const char *frame, char (&out)[6]) {
  const size_t length = strlen(frame);
  if (length) {
    const char *digit = *frame == '-' ? frame + 1 : frame;
    const char unit = frame[length - 1];
    if (length >= sizeof(out) || digit >= frame + length - 1 || (unit != 'C' && unit != 'F')) return false;
    for (; digit < frame + length - 1; ++digit)
      if (*digit < '0' || *digit > '9') return false;
  }
  strcpy(out, frame);
  return true;
}

// Both boards share this picture. side is the panel's width.
template <typename Canvas>
void drawIdleClock(Canvas &canvas, const IdleTexts &texts, int side, uint8_t step) {
  constexpr int8_t kShiftX[] = {0, 4, 4, 0}, kShiftY[] = {0, 0, 4, 4};
  canvas.text(texts.clock, ((side / 2 - 140) & ~1) + kShiftX[step], side / 2 - 116 + kShiftY[step], 10, 0xFFFF);
}

template <typename Canvas>
void drawIdle(Canvas &canvas, const UsageReport &report, const IdleTexts &texts, int side, uint8_t step) {
  constexpr int8_t kShiftX[] = {0, 4, 4, 0}, kShiftY[] = {0, 0, 4, 4};
  const int dx = kShiftX[step], dy = kShiftY[step], middle = side / 2;
  const auto width = [](const char *text, int size) { return int(strlen(text)) * 6 * size - size; };
  if (report.count) {
    const IdleRing ring(report, 214);
    canvas.rings(&ring, 1, dx, dy);
  }
  drawIdleClock(canvas, texts, side, step);

  // The font has no degree sign, so a small box stands between the number and its unit.
  char number[6] = "";
  const size_t length = strlen(texts.weather);
  if (length) memcpy(number, texts.weather, length - 1);
  constexpr int kGap = 26, kDegree = 12;
  const int dateWidth = width(texts.date, 3);
  const int weatherWidth = length ? width(number, 3) + 4 + kDegree + width("C", 3) : 0;
  int x = (middle - (dateWidth + (length ? kGap + weatherWidth : 0)) / 2) & ~1;
  const int y = middle - 10 + dy;
  canvas.text(texts.date, x + dx, y, 3, kUsageNote);
  if (length) {
    x = (x + dateWidth + kGap + 1) & ~1;
    canvas.text(number, x + dx, y, 3, 0xFFFF);
    x = (x + width(number, 3) + 5) & ~1;
    canvas.bar(x + dx, y, 8, 2, 0xFFFF);
    canvas.bar(x + dx, y + 6, 8, 2, 0xFFFF);
    canvas.bar(x + dx, y + 2, 2, 4, 0xFFFF);
    canvas.bar(x + 6 + dx, y + 2, 2, 4, 0xFFFF);
    canvas.text(texts.weather + length - 1, x + kDegree + dx, y, 3, 0xFFFF);
  }
  for (uint8_t i = 0; i < report.count; ++i) {
    const auto &tool = report.tools[i];
    const int center = middle + (2 * i - report.count + 1) * 50;
    char percent[5];
    usagePercent(percent, tool, "%");
    canvas.text(tool.name, ((center - width(tool.name, 2) / 2) & ~1) + dx, middle + 52 + dy, 2, usageColor(report, i));
    canvas.text(percent, ((center - width(percent, 3) / 2) & ~1) + dx, middle + 78 + dy, 3, usageColor(report, i));
  }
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
    constexpr int kRow = 64, kLeft = 116, kRight = 350;
    canvas.text("Quota left", ((kMiddle - width("Quota left", 2) / 2) & ~1) + dx, 108 + dy, 2, kUsageTitle);
    for (uint8_t i = 0; i < report.count; ++i) {
      const auto &tool = report.tools[i];
      const int y = 156 + i * kRow;
      const uint16_t color = usageColor(report, i);
      usagePercent(percent, tool, "");
      usageNote(note, tool, now);
      canvas.text(tool.name, kLeft + dx, y + dy, 3, color);
      // The window's name does not fit beside the number.
      const char *reset = strstr(note, "resets");
      canvas.text(reset ? reset : note, kLeft + dx, y + 28 + dy, 2, usageNoteColor(tool));
      canvas.text(percent, ((kRight - width(percent, 5)) & ~1) + dx, y + 2 + dy, 5, color);
    }
    return;
  }
  constexpr int kLeft = 46, kWidth = 384;
  canvas.text("Quota left", ((240 - width("Quota left", 3) / 2) & ~1) + dx, 34 + dy, 3, kUsageTitle);
  for (uint8_t i = 0; i < report.count; ++i) {
    const int y = 84 + i * 126;
    const auto &tool = report.tools[i];
    const uint16_t color = usageColor(report, i);
    usagePercent(percent, tool, "%");
    usageNote(note, tool, now);
    canvas.text(tool.name, kLeft + dx, y + 8 + dy, 4, color);
    canvas.text(percent, ((kLeft + kWidth - width(percent, 5)) & ~1) + dx, y + dy, 5, color);
    const int filled = tool.known() && tool.left ? std::max(4, (kWidth * tool.left / 100) & ~1) : 0;
    if (filled) canvas.bar(kLeft + dx, y + 50 + dy, filled, 14, color);
    if (filled < kWidth) canvas.bar(kLeft + filled + dx, y + 50 + dy, kWidth - filled, 14, kUsageTrack);
    canvas.text(note, kLeft + dx, y + 74 + dy, 2, usageNoteColor(tool));
  }
}
