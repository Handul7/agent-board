#include <Arduino.h>
#include <Arduino_GFX_Library.h>
#include <Preferences.h>
#include <TouchDrvCSTXXX.hpp>
#include <Wire.h>
#include <algorithm>
#include <font/glcdfont.h>
#include <mbedtls/base64.h>
#include <sys/time.h>
#include <time.h>
#include "ButtonMapping.h"
#include "TouchInput.h"
#include "DisplayPower.h"
#include "NearbyLink.h"
#include <miniz.h>
#include "MotionFrames.h"
#include "Roster.h"
#include "RemoteLink.h"
#include "ScreenLayout.h"
#include "PanelRotation.h"
#include "UsageView.h"

namespace {

#if defined(AGENT_BOARD_ROUND_175) || defined(AGENT_BOARD_ROUND_175C)
constexpr bool kRound = true;
constexpr int16_t kWidth = 466;
constexpr int16_t kHeight = 466;
constexpr int16_t kDotY = 440;
constexpr int16_t kFooterY = 433;
#else
// Waveshare ESP32-S3-Touch-AMOLED-2.16.
constexpr bool kRound = false;
constexpr int16_t kWidth = 480;
constexpr int16_t kHeight = 480;
constexpr int16_t kDotY = 454;
constexpr int16_t kFooterY = 447;
#endif
// Lets the host confirm that a firmware image was built for this board model.
#if defined(AGENT_BOARD_ROUND_175) || defined(AGENT_BOARD_ROUND_175C)
constexpr char kModelMarker[] = "agent-board-model:round";
#else
constexpr char kModelMarker[] = "agent-board-model:square";
#endif
constexpr int16_t kCenter = kWidth / 2;
constexpr PanelBounds kContentBounds(kWidth, kRound);
constexpr int8_t kDisplayCs = 12;
constexpr int8_t kDisplayClock = 38;
#ifdef AGENT_BOARD_ROUND_175C
// The 1.75C routes panel and touch reset to GPIO1 and GPIO2.
constexpr int8_t kDisplayReset = 1;
constexpr int8_t kTouchReset = 2;
#else
constexpr int8_t kDisplayReset = 39;
constexpr int8_t kTouchReset = 40;
#endif
constexpr int8_t kTouchInterrupt = 11;
constexpr int8_t kUserButton = 18;
constexpr int8_t kBootButton = 0;
constexpr int8_t kI2cData = 15;
constexpr int8_t kI2cClock = 14;
constexpr uint8_t kDisplayOrientation = 0xA0;
constexpr uint16_t kBackground = 0x0842;
constexpr uint16_t kMuted = 0x9CDB;
constexpr uint16_t kWhite = 0xF79E;
constexpr uint32_t kLinkTimeoutMs = 6500;
constexpr uint32_t kWifiTimeoutMs = 17500;
constexpr uint32_t kReturnMs = 60000;
constexpr uint32_t kAlertWakeMs = 60000;
constexpr uint32_t kCelebrationMs = 5000;
constexpr uint8_t kMaxTouchPoints = 2;  // The Waveshare CST92xx driver supports two points.
constexpr int16_t kTitleWidth = 416;
constexpr int16_t kTitleHeight = 72;
constexpr size_t kTitleBytes = kTitleWidth / 8 * kTitleHeight;
constexpr size_t kArtWidth = 64, kArtHeight = 40;
constexpr size_t kArtBytes = kArtWidth * kArtHeight * sizeof(uint16_t);
constexpr size_t kArtEncodedBytes = ((kArtBytes + 2) / 3) * 4;
constexpr uint16_t kCustomFrameBase = 60000;
uint16_t *customPortraits[motion::kCount]{};
constexpr size_t kTitleEncodedBytes = ((kTitleBytes + 2) / 3) * 4;

struct Status {
  const char *label;
  uint16_t color;
};

constexpr Status kStatuses[] = {
    {"Ready", 0x579C},
    {"Working", 0x955F},
    {"Check", 0xFD2A},
    {"Done", 0x8752},
};
constexpr uint8_t kStatusCount = sizeof(kStatuses) / sizeof(kStatuses[0]);
constexpr char kNames[][7] = {"RODI", "JARVIS", "YUL", "LUDWIG", "ANNE", "ARGOS", "DOTS"};
static_assert(sizeof(kNames) / sizeof(kNames[0]) == motion::kCount);

Arduino_ESP32QSPI displayBus(kDisplayCs, kDisplayClock, 4, 5, 6, 7);
Arduino_CO5300 display(&displayBus, kDisplayReset, 0, kWidth, kHeight, kRound ? 6 : 0, 0, 0, 0);
DisplayPower displayPower;
bool rotationChanged = false;

class BoardTouch : public TouchDrvCST92xx {
 public:
  enum Report { Missing, Released, Pressed };

  Report readContact(int16_t &x, int16_t &y) {
    uint8_t command[] = {highByte(CST92XX_READ_COMMAND), lowByte(CST92XX_READ_COMMAND), CST92XX_ACK};
    uint8_t data[(kRound ? 1 : kMaxTouchPoints) * 5 + 5]{};
    if (comm->writeThenRead(command, 2, data, sizeof(data)) != 0) return Missing;
    // The Waveshare CST9217 driver reads one point without writing an ACK back.
    if (!kRound && comm->writeBuffer(command, sizeof(command)) != 0) return Missing;
    if (data[6] != CST92XX_ACK) return Missing;
    const uint8_t points = data[5] & 0x7F;
    if (points > kMaxTouchPoints) return Missing;
    if (!points || (data[0] & 0x0F) != 0x06) return Released;
    x = (data[1] << 4) | (data[3] >> 4);
    y = (data[2] << 4) | (data[3] & 0x0F);
    if (x > kWidth || y > kHeight) return Missing;
    updateXY(1, &x, &y);
    x = std::clamp<int16_t>(x, 0, kWidth - 1);
    y = std::clamp<int16_t>(y, 0, kHeight - 1);
    rotateTouch(x, y, kWidth, displayPower.rotation);
    return Pressed;
  }
};

BoardTouch touch;

uint8_t activeStatus = 0;
bool displayReady = false;
bool touchReady = false;
volatile bool touchPending = false;
uint32_t touchCount = 0;
uint32_t lastLinkPacket = 0;
bool liveMode = false;
bool awaitingLinkStatus = false;
bool rosterMode = false;
int frameType = 0;
bool frameOverflow = false;
size_t frameLength = 0;
Roster roster;
ScreenLayout layout = kDefaultLayout;
bool wifiConfigured = false;
bool wifiLive = false;
bool bleLive = false;
bool wifiPanel = false;
bool wifiHelp = false;
uint32_t wifiHelpAt = 0;
bool connectionPanel = false;
uint32_t connectionPanelAt = 0;
ButtonMapping buttons;
TouchMapping touchMapping;
bool screenLit = true;
bool wakeOverride = false;
bool alertWake = false;
uint32_t alertWakeAt = 0;
uint32_t lastActivity = 0;
bool wasAllowed = false;
uint32_t lastPairRequest = 0;
uint32_t lastPairPin = 0;
uint8_t brightnessLevel = 0;
bool powerButtonReady = false;
uint32_t lastUsbPacket = 0;
bool usbActive = false;
struct Title {
  uint32_t badge = 0;
  uint8_t pixels[kTitleBytes];
};
uint32_t activeBadge = 0;
uint8_t activePortrait = motion::kCount - 1;
uint16_t drawnFrame = UINT16_MAX;
BoardView page = BoardView::Focus;
BoardOverview overview;
UsageReport usage;
char weather[6] = "";
bool redrawRequired = true;
bool awaitingViewQuery = false;
bool linkedBefore = false;
uint32_t completionAt = 0;
bool celebrating = false;
uint32_t drawnAlertMinute = 0;
struct Notice {
  uint8_t kind = 0;
  uint32_t epoch = 0;
  uint8_t pixels[kTitleBytes]{};
};
// Rarely touched buffers live in PSRAM. Wi-Fi, TLS and Bluetooth need the internal heap.
struct LargeBuffers {
  Title titles[Roster::kCapacity];
  Notice notices[2];
  uint8_t title[kTitleBytes];
  uint16_t portrait[kArtWidth * kArtHeight];
  char usb[kArtEncodedBytes + 28];
};
LargeBuffers *large = nullptr;
// One strip of pixels shared by the drawing functions, which never nest.
constexpr int16_t kStripRows = 6;
uint16_t strip[kWidth * kStripRows];

void IRAM_ATTR onTouch() {
  touchPending = true;
}

int16_t panelX(int16_t x) { return int32_t(x) * kWidth / 480; }
int16_t panelY(int16_t y) { return int32_t(y) * kHeight / 480; }

void drawPanelBitmap(int16_t x, int16_t y, uint16_t *pixels, int16_t width, int16_t height) {
  const uint8_t turn = displayPower.rotation;
  if (turn == 0) {
    display.draw16bitRGBBitmap(x, y, pixels, width, height);
    return;
  }
  // Preserve the panel's native QSPI address offsets, including the round panel's column offset.
  constexpr int16_t kRows = 6;
  static uint16_t rotated[kWidth * kRows];
  for (int16_t offset = 0; offset < height; offset += kRows) {
    const int16_t rows = std::min(kRows, int16_t(height - offset));
    const DrawBox window = rotatedBox({x, int16_t(y + offset), width, rows}, kWidth, turn);
    rotatePixels(pixels + offset * width, width, rows, turn, rotated);
    display.draw16bitRGBBitmap(window.x, window.y, rotated, window.width, window.height);
  }
}

void fillPanelRect(int16_t x, int16_t y, int16_t w, int16_t h, uint16_t color) {
  const auto rect = rotatedBox({x, y, w, h}, kWidth, displayPower.rotation);
  display.fillRect(rect.x, rect.y, rect.width, rect.height, color);
}

void fillPanelCircle(int16_t x, int16_t y, int16_t radius, uint16_t color) {
  const auto point = rotatedBox({x, y, 1, 1}, kWidth, displayPower.rotation);
  display.fillCircle(point.x, point.y, radius, color);
}

// CO5300 text uses the same even-aligned rectangular transfers as the title
// bitmaps. Drawing the individual font strokes can use odd transfer windows.
template <typename Ink>
void drawTextRows(const DrawBox &box, uint16_t color, Ink ink) {
  for (int16_t row = 0; row < box.height; row += kStripRows) {
    const int16_t lines = std::min(kStripRows, static_cast<int16_t>(box.height - row));
    for (int16_t line = 0; line < lines; ++line) {
      for (int16_t col = 0; col < box.width; ++col) {
        strip[line * box.width + col] = ink(col, row + line) ? color : kBackground;
      }
    }
    drawPanelBitmap(box.x, box.y + row, strip, box.width, lines);
  }
}

void drawAscii(const char *text, const DrawBox &box, uint8_t size, uint16_t color) {
  drawTextRows(box, color, [=](int16_t x, int16_t y) {
    const int16_t column = x / size;
    const uint8_t stroke = column % 6;
    const auto symbol = static_cast<uint8_t>(text[column / 6]);
    return stroke < 5 && (pgm_read_byte(font + symbol * 5 + stroke) & (1 << (y / size)));
  });
}

void printAt(const char *text, int16_t centerX, int16_t centerY, uint8_t size, uint16_t color) {
  const int16_t columns = 6 * strlen(text);
  if (!columns) return;
  while (size > 2 && columns * size > kContentBounds.widthAt(centerY, 8 * size)) --size;
  while (size > 1 && !kContentBounds.fits(columns * size, 8 * size)) --size;
  if (kContentBounds.fits(columns * size, 8 * size)) {
    drawAscii(text, kContentBounds.place(centerX, centerY, columns * size, 8 * size), size, color);
  }
}

void printCentered(const char *text, int16_t y, uint8_t size, uint16_t color) {
  printAt(text, kCenter, y + 4 * size, size, color);
}

Title *findTitle(uint32_t badge) {
  for (auto &title : large->titles) {
    if (title.badge == badge) return &title;
  }
  return nullptr;
}

void drawMono(const uint8_t *source, int16_t sourceWidth, int16_t sourceHeight,
              const DrawBox &box, uint16_t color) {
  const int16_t stride = (sourceWidth + 7) / 8;
  drawTextRows(box, color, [=](int16_t x, int16_t y) {
    const size_t row = y * sourceHeight / box.height * stride;
    const int16_t sample = x * sourceWidth / box.width;
    return source[row + sample / 8] & (0x80 >> (sample % 8));
  });
}

void drawTitle(const uint8_t *pixels, const Placement &at, uint16_t color = kWhite) {
  if (!pixels) return;
  const int16_t y = panelY(at.y);
  int16_t width = (kTitleWidth * at.size / 100) & ~1;
  int16_t height = (kTitleHeight * at.size / 100) & ~1;
  // Preserve the title's alignment with the portrait. Modest width reductions
  // near the curved edge are preferable to moving the title into the portrait.
  const int16_t available = std::max(kContentBounds.widthAt(y, height), static_cast<int16_t>(width * 4 / 5));
  const int16_t limited = std::min({width, available, kContentBounds.widthAt(kCenter, height)});
  height = (height * limited / width) & ~1;
  width = limited & ~1;
  drawMono(pixels, kTitleWidth, kTitleHeight, kContentBounds.place(panelX(at.x), y, width, height), color);
}

// Position the visible Korean letters, including two-line chat titles, inside
// the lower arc. The title transport also carries unused bitmap margins.
void drawAgentTitle(const uint8_t *source, const Placement &at) {
  if (!source) return;
  constexpr int stride = kTitleWidth / 8;
  int x0 = kTitleWidth, y0 = kTitleHeight, x1 = -1, y1 = -1;
  for (int y = 0; y < kTitleHeight; ++y) {
    for (int byte = 0; byte < stride; ++byte) {
      if (!source[y * stride + byte]) continue;
      x0 = std::min(x0, byte * 8);
      x1 = std::max(x1, byte * 8 + 7);
      y0 = std::min(y0, y);
      y1 = y;
    }
  }
  if (x1 < x0) return;
  const int sw = x1 - x0 + 1, sh = y1 - y0 + 1;
  const int y = panelY(at.y);
  int height = std::max(2, panelY(sh * at.size / 100) & ~1);
  if (layout.title == kDefaultLayout.title) height = std::min(height, 38);
  int width = std::max(2, (sw * height / sh) & ~1);
  const int maxWidth = std::max<int>(30, kContentBounds.widthAt(y, height));
  if (width > maxWidth) {
    height = std::max(2, (height * maxWidth / width) & ~1);
    width = maxWidth & ~1;
  }
  auto box = kContentBounds.place(panelX(at.x), y, width, height);
  drawTextRows(box, kWhite, [=](int16_t col, int16_t row) {
    const int sx = x0 + col * sw / width, sy = y0 + row * sh / height;
    return source[sy * stride + sx / 8] & (0x80 >> (sx % 8));
  });
}

const uint8_t *titlePixels(uint32_t badge) {
  const Title *title = badge ? findTitle(badge) : nullptr;
  return title ? title->pixels : nullptr;
}

uint16_t animationFrame(uint32_t now, uint8_t state, uint8_t actor, uint32_t badge) {
  if (customPortraits[actor]) return kCustomFrameBase + actor;
  static uint32_t started = 0, lastBadge = UINT32_MAX;
  static uint8_t lastState = 255, lastActor = 255;
  static BoardView lastPage = BoardView::Pairing;
  if (page != lastPage || badge != lastBadge || actor != lastActor || state != lastState) {
    started = now;
    lastPage = page;
    lastBadge = badge;
    lastState = state;
    lastActor = actor;
  }
  uint32_t age = now - started;
  if (state < 2) age %= state == 0 ? 14000 : 9600;
  const unsigned step = std::min<unsigned>(age / motion::kStepMs, motion::kSteps - 1);
  return motion::sequence[actor][state][step];
}

constexpr size_t kTilePixels = motion::kWidth * motion::kHeight;
struct MotionBuffers {
  tinfl_decompressor inflater;
  uint16_t tile[kTilePixels], delta[kTilePixels];
};
MotionBuffers *motionBuffers = nullptr;
uint16_t decodedFrame = UINT16_MAX;

bool decodeFrame(uint16_t id) {
  if (decodedFrame == id) return true;
  if (id >= kCustomFrameBase) {
    const auto *art = customPortraits[id - kCustomFrameBase];
    for (size_t y = 0; y < motion::kHeight; ++y) {
      for (size_t x = 0; x < motion::kWidth; ++x)
        motionBuffers->tile[y * motion::kWidth + x] =
            art[(y * kArtHeight / motion::kHeight) * kArtWidth + x * kArtWidth / motion::kWidth];
    }
    decodedFrame = id;
    return true;
  }
  const auto &frame = motion::frames[id];
  if (frame.parent != UINT16_MAX && !decodeFrame(frame.parent)) return false;
  auto &b = *motionBuffers;
  auto *output = reinterpret_cast<uint8_t *>(frame.parent == UINT16_MAX ? b.tile : b.delta);
  size_t inputBytes = frame.bytes, outputBytes = sizeof(b.tile);
  tinfl_init(&b.inflater);
  const auto result = tinfl_decompress(&b.inflater, motion::data + frame.offset, &inputBytes,
      output, output, &outputBytes, TINFL_FLAG_PARSE_ZLIB_HEADER | TINFL_FLAG_USING_NON_WRAPPING_OUTPUT_BUF);
  if (result != TINFL_STATUS_DONE || outputBytes != sizeof(b.tile)) {
    decodedFrame = UINT16_MAX;
    Serial.println("MOTION DECODE FAIL");
    return false;
  }
  if (frame.parent != UINT16_MAX) {
    for (size_t i = 0; i < kTilePixels; ++i) b.tile[i] ^= b.delta[i];
  }
  decodedFrame = id;
  return true;
}

struct InkSpan { uint8_t first, end; };
InkSpan previousInk[motion::kHeight];
void drawFace(uint16_t frame, const Placement &at) {
  if (!motionBuffers || !decodeFrame(frame)) return;
  // The frame includes the effects. Clip transfers to the interior of the
  // outline, including when a custom layout places the character off center.
  const int width = panelX(18 * at.size) * 480 / 362;
  const int height = width * 300 / 480;
  const int left = panelX(at.x) - width / 2;
  const int top = panelY(at.y) - width * 153 / 480;
  constexpr int kBatch = 4;
  uint8_t sampleX[kWidth];
  const int xMin = std::max(0, left + 1) & ~1;
  const int xMax = std::min<int>(kWidth, left + width) & ~1;
  for (int x = xMin; x < xMax; ++x)
    sampleX[x] = std::clamp((x - left) * int(motion::kWidth) / width, 0, int(motion::kWidth) - 1);
  InkSpan currentInk[motion::kHeight];
  for (unsigned row = 0; row < motion::kHeight; ++row) {
    const auto *line = motionBuffers->tile + row * motion::kWidth;
    unsigned first = 0, end = motion::kWidth;
    while (first < end && line[first] == kBackground) ++first;
    while (end > first && line[end - 1] == kBackground) --end;
    currentInk[row] = {uint8_t(first), uint8_t(end)};
  }
  const int bottom = std::min<int>(kHeight, top + height) & ~1;
  for (int y = std::max(0, top + 1) & ~1; y < bottom; y += kBatch) {
    const int lines = std::min(kBatch, bottom - y);
    const int span = kContentBounds.widthAt(y + lines / 2, lines);
    int first = motion::kWidth, end = 0;
    for (int row = 0; row < lines; ++row) {
      const int sy = std::clamp((y + row - top) * int(motion::kHeight) / height, 0, int(motion::kHeight) - 1);
      for (const auto ink : {currentInk[sy], previousInk[sy]}) {
        if (ink.first >= ink.end) continue;
        first = std::min(first, int(ink.first));
        end = std::max(end, int(ink.end));
      }
    }
    if (first >= end) continue;
    const int inkLeft = (left + first * width / int(motion::kWidth)) & ~1;
    const int inkEnd = (left + (end * width + int(motion::kWidth) - 1) / int(motion::kWidth) + 1) & ~1;
    const int x0 = std::max({xMin, (kCenter - span / 2 + 1) & ~1, inkLeft});
    const int x1 = std::min({xMax, (kCenter + span / 2) & ~1, inkEnd});
    if (x0 >= x1) continue;
    uint16_t *dest = strip;
    for (int row = 0; row < lines; ++row) {
      const int sy = std::clamp((y + row - top) * int(motion::kHeight) / height, 0, int(motion::kHeight) - 1);
      const uint16_t *source = motionBuffers->tile + sy * motion::kWidth;
      for (int x = x0; x < x1; ++x) *dest++ = source[sampleX[x]];
    }
    drawPanelBitmap(x0, y, strip, x1 - x0, lines);
  }
  memcpy(previousInk, currentInk, sizeof(currentInk));
  drawnFrame = frame;
}

void drawStatusFrame(uint16_t accent) {
  if (kRound) {
    constexpr int16_t radius = kCenter - 10;
    constexpr int16_t stroke = 2;
    constexpr int32_t outer = 4 * radius * radius;
    constexpr int32_t inner = 4 * (radius - stroke) * (radius - stroke);
    // The screen is already cleared, so send only the windows that the ring crosses.
    for (int16_t y = 10; y < kHeight - 10; y += kStripRows) {
      const int16_t lines = std::min<int16_t>(kStripRows, kHeight - 10 - y);
      const auto span = ringSpan(y, lines, kWidth, inner, outer);
      const bool joined = span.end >= kCenter;
      const int16_t width = joined ? kWidth - 2 * span.first : span.end - span.first;
      for (uint8_t side = 0; side < (joined ? 1 : 2); ++side) {
        const int16_t left = side ? kWidth - span.end : span.first;
        for (int16_t row = 0; row < lines; ++row) {
          const int32_t dy = 2 * (y + row) + 1 - kHeight;
          for (int16_t x = 0; x < width; ++x) {
            const int32_t dx = 2 * (left + x) + 1 - kWidth;
            const int32_t distance = dx * dx + dy * dy;
            strip[row * width + x] = distance >= inner && distance <= outer ? accent : kBackground;
          }
        }
        drawPanelBitmap(left, y, strip, width, lines);
      }
    }
    return;
  }
  constexpr int16_t inset = 6, stroke = 2, radius = 52;
  constexpr int16_t right = kWidth - inset, bottom = kHeight - inset;
  fillPanelRect(inset + radius, inset, kWidth - 2 * (inset + radius), stroke, accent);
  fillPanelRect(inset + radius, bottom - stroke, kWidth - 2 * (inset + radius), stroke, accent);
  fillPanelRect(inset, inset + radius, stroke, kHeight - 2 * (inset + radius), accent);
  fillPanelRect(right - stroke, inset + radius, stroke, kHeight - 2 * (inset + radius), accent);

  // Keep the CO5300 write windows even-aligned while drawing individual arc pixels.
  constexpr int32_t outer = 4 * radius * radius;
  constexpr int32_t inner = 4 * (radius - stroke) * (radius - stroke);
  static_assert(radius * radius <= kWidth * kStripRows);
  for (int sideY = 0; sideY < 2; ++sideY) {
    for (int sideX = 0; sideX < 2; ++sideX) {
      for (int16_t row = 0; row < radius; ++row) {
        const int32_t dy = sideY ? 2 * row + 1 : 2 * (radius - row) - 1;
        for (int16_t column = 0; column < radius; ++column) {
          const int32_t dx = sideX ? 2 * column + 1 : 2 * (radius - column) - 1;
          const int32_t distance = dx * dx + dy * dy;
          strip[row * radius + column] = distance >= inner && distance <= outer ? accent : kBackground;
        }
      }
      drawPanelBitmap(sideX ? right - radius : inset, sideY ? bottom - radius : inset,
                                strip, radius, radius);
    }
  }
}

void formatCounted(char (&line)[24], const char *label, uint16_t number, bool numberFirst = false) {
  char count[5];
  if (number > 999) memcpy(count, "999+", sizeof(count));
  else snprintf(count, sizeof(count), "%u", unsigned(number));

  if (numberFirst) snprintf(line, sizeof(line), "%s %s", count, label);
  else snprintf(line, sizeof(line), "%s %s", label, count);
}

void printCounted(const char *label, uint16_t number, int16_t x, int16_t y,
                  uint8_t size, uint16_t color, bool numberFirst = false) {
  char line[24];
  formatCounted(line, label, number, numberFirst);
  printAt(line, x, y, size, color);
}

void drawHomeCounts(uint16_t working, uint16_t ready) {
  char active[24], idle[24];
  formatCounted(active, kStatuses[1].label, working);
  formatCounted(idle, kStatuses[0].label, ready);
  const int16_t activeColumns = 6 * strlen(active);
  const int16_t idleColumns = 6 * strlen(idle);
  constexpr int16_t gap = 12;
  const int16_t y = panelY(397);
  uint8_t size = 3;
  while (size > 1 && (activeColumns + idleColumns) * size + gap > kContentBounds.widthAt(y, 8 * size)) {
    --size;
  }
  const auto group = kContentBounds.place(kCenter, y, (activeColumns + idleColumns) * size + gap, 8 * size);
  const int16_t activeWidth = activeColumns * size;
  const int16_t idleX = group.x + activeWidth + gap;
  const int16_t idleWidth = idleColumns * size;
  drawAscii(active, {group.x, group.y, activeWidth, group.height}, size, kStatuses[1].color);
  drawAscii(idle, {idleX, group.y, idleWidth, group.height}, size, kStatuses[0].color);
}

void drawName(const Roster::Card &card, const Placement &at) {
  char name[28];
  const char *provider = overview.provider(card.badge);
  snprintf(name, sizeof(name), "%s%s%s", kNames[card.portrait], *provider ? " / " : "", provider);
  printAt(name, panelX(at.x), panelY(at.y), at.size, kWhite);
}

BoardView visibleView() {
  if (nearby::state() == 1) return BoardView::Pairing;
  if (wifiPanel || wifiHelp) return BoardView::Wifi;
  if (connectionPanel) return BoardView::Connection;
  return page;
}

bool contentVisible() {
  return displayReady && screenLit && visibleView() == page;
}

struct TeamCounts {
  uint16_t ready = 0;
  uint16_t working = 0;
  uint16_t attention = 0;
  uint16_t complete = 0;
};

TeamCounts teamCounts() {
  if (overview.available) return {overview.ready, overview.working, overview.attention, overview.complete};
  uint16_t counts[kStatusCount]{};
  for (uint8_t i = 0; i < roster.count(); ++i) ++counts[roster.card(i).status];
  if (!rosterMode && liveMode) ++counts[activeStatus];
  return {counts[0], counts[1], counts[2], counts[3]};
}

Roster::Card cardForStatus(uint8_t state) { return roster.turn(state, 0, false); }

// Character view gives each running or waiting task a turn, one motion cycle at a time.
constexpr uint32_t kFocusTurnMs = 9600;
uint32_t focusBadge = 0;
uint32_t focusTurnAt = 0;
uint32_t completedBadge = 0;

void spotlight(uint32_t badge) {
  focusBadge = badge;
  focusTurnAt = millis();
}

Roster::Card featuredCard(uint8_t state, uint32_t now) {
  if (state == 3) return roster.turn(state, completedBadge, false);
  if (page != BoardView::Focus || state == 0) return cardForStatus(state);
  const bool due = now - focusTurnAt >= kFocusTurnMs;
  const auto card = roster.turn(state, focusBadge, due);
  if (due || card.badge != focusBadge) focusTurnAt = now;
  focusBadge = card.badge;
  return card;
}

uint8_t homeStatus(const TeamCounts &counts) {
  if (counts.attention) return 2;
  if (celebrating) return 3;
  if (counts.working) return 1;
  return 0;
}

constexpr Placement kHomeFace{240, 243, 12};
// Keep the entire animation tile between the text rows, even for custom art.
constexpr Placement kFocusFace{240, 228, kRound ? 17 : 18};
constexpr Placement kFocusTitle{240, kRound ? 379 : 391, kRound ? 74 : 82};

bool onHomeScreen() {
  return page == BoardView::Home || page == BoardView::Focus;
}

// What character view currently shows. Updates to other chats leave the screen alone.
struct FocusDrawn {
  bool valid = false;
  bool titleChanged = false;
  uint8_t state = 0;
  uint16_t count = 0;
  uint32_t badge = 0;
} focusDrawn;

uint16_t primaryCount(const TeamCounts &counts, uint8_t state) {
  return state == 2 ? counts.attention : state == 1 ? counts.working : 0;
}

void drawFocus(uint32_t now, uint8_t state, const Roster::Card &card, uint16_t count) {
  const auto &status = kStatuses[state];
  // Only an approval request gets a full-brightness outline.
  drawStatusFrame(state == 2 ? status.color : (status.color & 0xF7DE) >> 1);
  if (count > 1)
    printCounted(status.label, count, kCenter, panelY(70), 5, status.color);
  else
    printAt(status.label, kCenter, panelY(70), 5, status.color);
  drawFace(animationFrame(now, state, card.portrait, card.badge), kFocusFace);
  if (card.badge && state) drawTitle(titlePixels(card.badge), kFocusTitle);
  focusDrawn = {true, false, state, count, card.badge};
}

const char *connectionStage();
const char *drawnHomeStage = "";

// Character view gives way to the quota when asked for it, and to a clock while no task needs the screen.
bool usageAsked = false;

bool usageShown() { return page == BoardView::Focus && liveMode && usage.count && usageAsked; }

bool idleShown(uint8_t state) {
  return page == BoardView::Focus && liveMode && !state && !usageShown() && time(nullptr) >= 1700000000;
}

struct PanelCanvas {
  void text(const char *value, int16_t x, int16_t y, uint8_t size, uint16_t color) {
    drawAscii(value, {x, y, int16_t(6 * strlen(value) * size), int16_t(8 * size)}, size, color);
  }

  void bar(int16_t x, int16_t y, int16_t width, int16_t height, uint16_t color) {
    fillPanelRect(x, y, width, height, color);
  }

  template <typename Ring>
  void rings(const Ring *rings, uint8_t count, int16_t dx, int16_t dy) {
    if (!count) return;
    const int16_t radius = rings[0].radius;
    const int32_t hole = rings[count - 1].inner;
    const int16_t left = (kCenter + dx - radius) & ~1, width = 2 * radius + 2;
    for (int16_t y = (kCenter + dy - radius) & ~1; y < kCenter + dy + radius; y += kStripRows) {
      // Skip the empty middle, which the text fills.
      const int32_t edge = std::max(abs(y - kCenter - dy), abs(y + kStripRows - kCenter - dy));
      const int16_t half = edge < hole ? int16_t(sqrtf(hole * hole - edge * edge)) - 2 : 0;
      const int16_t inner = half > 0 ? (radius - half) & ~1 : width / 2 & ~1;
      for (uint8_t side = 0; side < 2; ++side) {
        const int16_t first = side ? width - inner : 0, span = side || half > 0 ? inner : width;
        for (int16_t row = 0; row < kStripRows; ++row) {
          for (int16_t x = 0; x < span; ++x) {
            uint16_t color = kBackground;
            const float px = left + first + x + 0.5f - kCenter - dx, py = y + row + 0.5f - kCenter - dy;
            for (uint8_t i = 0; i < count && !rings[i].paint(px, py, color); ++i) {}
            strip[row * span + x] = color;
          }
        }
        drawPanelBitmap(left + first, y, strip, span, kStripRows);
        if (half <= 0) break;
      }
    }
  }
};

char drawnUsageNotes[UsageReport::kCapacity + 1][28];

// True once whenever the reset countdown or the position on the panel is due for a change.
bool usageNotesChanged() {
  const time_t now = time(nullptr);
  char notes[UsageReport::kCapacity + 1][28]{};
  for (uint8_t i = 0; i < usage.count; ++i) usageNote(notes[i], usage.tools[i], now);
  notes[UsageReport::kCapacity][0] = '1' + usageStep(now);
  if (!memcmp(notes, drawnUsageNotes, sizeof(notes))) return false;
  memcpy(drawnUsageNotes, notes, sizeof(notes));
  return true;
}

void drawUsageHome(uint8_t state, uint16_t count) {
  usageNotesChanged();
  if (!kRound) drawStatusFrame((kStatuses[0].color & 0xF7DE) >> 1);
  PanelCanvas canvas;
  drawUsage(canvas, usage, kRound, time(nullptr));
  focusDrawn = {true, false, state, count, 0};
}

void drawStatus();

// What the idle screen shows. A new minute replaces only the clock.
struct IdleDrawn {
  UsageReport usage;
  IdleTexts texts{0, 0, ""};
  uint8_t step = 0;
} idleDrawn;

void drawIdleHome() {
  const time_t now = time(nullptr);
  idleDrawn = {usage, IdleTexts(now, displayPower.offset, weather), usageStep(now)};
  PanelCanvas canvas;
  drawIdle(canvas, idleDrawn.usage, idleDrawn.texts, kWidth, idleDrawn.step);
  focusDrawn = {true, false, 0, 0, 0};
}

void refreshIdleHome() {
  const time_t now = time(nullptr);
  const IdleTexts texts(now, displayPower.offset, weather);
  if (!(usage == idleDrawn.usage) || usageStep(now) != idleDrawn.step || strcmp(texts.date, idleDrawn.texts.date) ||
      strcmp(texts.weather, idleDrawn.texts.weather)) {
    drawStatus();
  } else if (strcmp(texts.clock, idleDrawn.texts.clock)) {
    idleDrawn.texts = texts;
    PanelCanvas canvas;
    drawIdleClock(canvas, texts, kWidth, idleDrawn.step);
  }
}

void drawHome(uint32_t now) {
  if (!liveMode) {
    drawStatusFrame(kMuted);
    printAt(linkedBefore || wifiConfigured ? "Offline" : "Waiting",
            kCenter, panelY(112), 5, kMuted);
    drawFace(animationFrame(now, 0, motion::kCount - 1, 0), kHomeFace);
    // Show where a configured board is stuck without opening the connection screen.
    drawnHomeStage = wifiConfigured ? connectionStage() : "Hold BOOT for Wi-Fi";
    printAt(drawnHomeStage, kCenter, panelY(403), 2, kMuted);
    return;
  }
  const auto counts = teamCounts();
  const uint8_t state = homeStatus(counts);
  const uint16_t accent = kStatuses[state].color;
  const auto card = featuredCard(state, now);
  const uint16_t primary = primaryCount(counts, state);
  if (usageShown()) {
    drawUsageHome(state, primary);
    return;
  }
  if (idleShown(state)) {
    drawIdleHome();
    return;
  }
  if (page == BoardView::Focus) {
    drawFocus(now, state, card, primary);
    return;
  }
  drawStatusFrame(accent);
  if (primary)
    printCounted(kStatuses[state].label, primary, kCenter, panelY(85), 5, accent);
  else
    printAt(state == 3 ? kStatuses[3].label : "All ready", kCenter, panelY(85), 5, accent);
  if (card.badge && state) {
    drawName(card, {240, 135, 3});
    drawTitle(titlePixels(card.badge), {240, 351, 82});
  }
  drawFace(animationFrame(now, state, card.portrait, card.badge), kHomeFace);
  drawHomeCounts(counts.working, counts.ready);
}

void drawAgentText() {
  const uint16_t accent = kStatuses[activeStatus].color;
  if (activeBadge) drawName(roster.selected(), layout.name);
  drawAgentTitle(titlePixels(activeBadge), layout.title);
  printAt(kStatuses[activeStatus].label, panelX(layout.status.x), panelY(layout.status.y),
          layout.status.size, accent);
  if (rosterMode) {
    if (roster.count()) {
      constexpr int16_t kDotGap = 18;
      const int16_t first = kCenter - (roster.count() - 1) * kDotGap / 2;
      for (uint8_t i = 0; i < roster.count(); ++i) {
        const bool selected = i == roster.index();
        fillPanelCircle(first + i * kDotGap, kDotY, selected ? 5 : 3, selected ? kWhite : kMuted);
      }
    } else {
      printCentered("NO CHATS YET", kFooterY, 2, kMuted);
    }
  } else {
    printCentered(liveMode ? "CODEX LIVE" : wifiConfigured ? "WI-FI RECONNECTING" :
                  touchReady ? "TAP TO PREVIEW" : "USB CONTROL",
                  kFooterY, 2, kMuted);
  }
}

void drawAgent(uint32_t now) {
  drawStatusFrame(kStatuses[activeStatus].color);
  drawFace(animationFrame(now, activeStatus, activePortrait, activeBadge), layout.face);
  drawAgentText();
}

void drawNotice(uint8_t kind, uint32_t epoch, const uint8_t *pixels, int16_t centerY) {
  const uint16_t accent = kind == 4 ? kStatuses[3].color : kStatuses[2].color;
  const char *label = kind == 5 ? "Failed" : kStatuses[kind == 4 ? 3 : 2].label;
  const time_t now = time(nullptr);
  const bool dated = epoch && now >= epoch;
  printAt(label, dated ? panelX(164) : kCenter, panelY(centerY - 39), 4, accent);
  if (dated) {
    const uint32_t minutes = (now - epoch) / 60;
    if (!minutes)
      printAt("Just now", panelX(334), panelY(centerY - 39), 2, kMuted);
    else
      printCounted(minutes < 60 ? "min ago" : minutes < 1440 ? "h ago" : "d ago",
                   std::min(uint32_t{1000}, minutes < 60 ? minutes : minutes < 1440 ? minutes / 60 : minutes / 1440),
                   panelX(334), panelY(centerY - 39), 2, kMuted, true);
  }
  drawTitle(pixels, {240, int16_t(centerY + 10), 82});
}

void drawAlerts() {
  drawnAlertMinute = time(nullptr) / 60;
  drawStatusFrame(teamCounts().attention ? kStatuses[2].color : kMuted);
  printAt("Recent alerts", kCenter, panelY(83), 4, kWhite);
  if (touchReady) {
    // Only advertise a shortcut that is actually assigned on this board.
    const char *homeHints[] = {nullptr, "Double tap: home", "Hold: home", "Swipe up: home",
                               "Swipe down: home", "Swipe left: home", "Swipe right: home",
                               "Tap left: home", "Tap right: home"};
    static_assert(sizeof(homeHints) / sizeof(homeHints[0]) == TouchMapping::kSize);
    for (uint8_t i = 1; i < TouchMapping::kSize; ++i) {
      if (touchMapping.action(static_cast<Gesture>(i)) == Action::Home) {
        printAt(homeHints[i], kCenter, panelY(403), 2, kMuted);
        break;
      }
    }
  }
  const auto fallback = cardForStatus(2);
  if (!large->notices[0].kind && !large->notices[1].kind && !fallback.badge) {
    printAt("No alerts", kCenter, panelY(240), 4, kMuted);
    return;
  }
  if (!large->notices[0].kind && !large->notices[1].kind)
    drawNotice(3, 0, titlePixels(fallback.badge), 228);
  else {
    for (uint8_t i = 0; i < 2; ++i) {
      const auto &notice = large->notices[i];
      if (notice.kind) drawNotice(notice.kind, notice.epoch, notice.pixels, 195 + i * 124);
    }
  }
}

void drawStatus() { redrawRequired = true; }

// Character view compares new data with what it shows; other pages repaint.
void dataChanged() {
  if (page != BoardView::Focus || !liveMode || !focusDrawn.valid) drawStatus();
}

uint32_t lastRedrawUs = 0, slowestRedrawUs = 0, redrawCount = 0;

void redrawContent(uint32_t now) {
  if (!contentVisible()) return;
  if (redrawRequired || (page == BoardView::Alerts && drawnAlertMinute != time(nullptr) / 60)) {
    redrawRequired = false;
    focusDrawn.valid = false;
    const uint32_t started = micros();
    memset(previousInk, 0, sizeof(previousInk));
    display.fillScreen(kBackground);
    if (onHomeScreen()) drawHome(now);
    if (page == BoardView::Agent) drawAgent(now);
    if (page == BoardView::Alerts) drawAlerts();
    lastRedrawUs = micros() - started;
    slowestRedrawUs = std::max(slowestRedrawUs, lastRedrawUs);
    ++redrawCount;
    return;
  }
  if (page == BoardView::Agent) {
    const uint16_t frame = animationFrame(now, activeStatus, activePortrait, activeBadge);
    if (frame == drawnFrame) return;
    drawFace(frame, layout.face);
    if (!(layout == kDefaultLayout)) drawAgentText();
  }
  if (onHomeScreen() && liveMode) {
    const auto counts = teamCounts();
    const uint8_t state = homeStatus(counts);
    const auto card = featuredCard(state, now);
    if (page == BoardView::Focus) {
      const bool showingUsage = usageShown();
      if (!showingUsage && (state != focusDrawn.state || primaryCount(counts, state) != focusDrawn.count)) {
        drawStatus();
        return;
      }
      if (!showingUsage && state && (card.badge != focusDrawn.badge || focusDrawn.titleChanged)) {
        // The title box has a fixed size and an opaque background, so it needs no clearing.
        const uint8_t *title = titlePixels(card.badge);
        if (!title) {
          drawStatus();
          return;
        }
        drawTitle(title, kFocusTitle);
        focusDrawn.badge = card.badge;
        focusDrawn.titleChanged = false;
      }
      if (showingUsage) {
        static uint32_t checkedAt = 0;
        if (now - checkedAt >= 1000) {
          checkedAt = now;
          if (usageNotesChanged()) drawStatus();
        }
        return;
      }
      if (idleShown(state)) {
        static uint32_t refreshedAt = 0;
        if (now - refreshedAt >= 1000) {
          refreshedAt = now;
          refreshIdleHome();
        }
        return;
      }
    }
    const uint16_t frame = animationFrame(now, state, card.portrait, card.badge);
    if (frame != drawnFrame) drawFace(frame, page == BoardView::Focus ? kFocusFace : kHomeFace);
  }
}

void selectStatus(uint8_t status) {
  if (status == activeStatus) {
    return;
  }
  activeStatus = status;
  drawStatus();
}

uint32_t pageShownAt = 0;

void showPage(BoardView next) {
  if (page == next && !usageAsked) return;
  page = next;
  usageAsked = false;
  pageShownAt = millis();
  drawStatus();
}

void noteCompletion(uint32_t badge = 0) {
  // The overview repeats a completion that the roster has already identified.
  if (badge || !celebrating) completedBadge = badge;
  completionAt = millis();
  celebrating = true;
  dataChanged();
}

// The approval that last lit the screen. Kept across a dropped link so the same
// pending request does not wake the screen again after a reconnect.
uint32_t wokenPriority = 0;
uint16_t knownAttention = 0;

ApprovalReminder reminder;

void lightForAttention() {
  alertWakeAt = millis();
  alertWake = true;
  connectionPanel = false;
  showPage(BoardView::Focus);
}

void wakeForAttention() {
  reminder.start(millis());
  if (usageAsked) showPage(BoardView::Focus);
  if (!screenLit && displayPower.lit(time(nullptr))) lightForAttention();
}

void reportStatus() {
  Serial.printf("CHECK display=%s size=%dx%d touch=%s taps=%lu state=%u mode=%s\n",
                displayReady ? "OK" : "FAIL",
                displayReady ? display.width() : 0,
                displayReady ? display.height() : 0,
                touchReady ? touch.getModelName() : "FAIL",
                static_cast<unsigned long>(touchCount),
                static_cast<unsigned>(activeStatus + 1), liveMode ? "live" : "preview");
}

void applyCard() {
  const auto current = roster.selected();
  activeBadge = current.badge;
  activeStatus = current.status;
  activePortrait = current.portrait;
}

void reportRoster() {
  unsigned titleMask = 0;
  for (uint8_t i = 0; i < roster.count(); ++i) {
    if (findTitle(roster.card(i).badge)) titleMask |= 1u << i;
  }
  Serial.printf("ROSTER count=%u chat=%lu state=%u taps=%lu titles=%u art=%u\n",
                static_cast<unsigned>(roster.count()),
                static_cast<unsigned long>(activeBadge),
                static_cast<unsigned>(activeStatus + 1),
                static_cast<unsigned long>(touchCount), titleMask,
                activeBadge ? static_cast<unsigned>(activePortrait + 1) : 0);
}

bool rosterHas(uint32_t badge) {
  for (uint8_t i = 0; i < roster.count(); ++i) {
    if (roster.card(i).badge == badge) return true;
  }
  return false;
}

bool applyRoster(const char *frame) {
  const uint8_t oldCount = roster.count();
  const uint32_t oldPriority = roster.priority();
  const uint8_t oldIndex = roster.index();
  const uint32_t oldBadge = activeBadge;
  const uint8_t oldStatus = activeStatus;
  const uint8_t oldPortrait = activePortrait;
  Roster::Card previous[Roster::kCapacity];
  for (uint8_t i = 0; i < oldCount; ++i) previous[i] = roster.card(i);
  if (!roster.replace(frame)) return false;
  for (auto &title : large->titles) {
    if (title.badge && !rosterHas(title.badge)) title.badge = 0;
  }
  lastLinkPacket = millis();
  const bool repaint = !rosterMode || !liveMode;
  bool rosterChanged = oldCount != roster.count();
  for (uint8_t i = 0; i < roster.count(); ++i) {
    const auto current = roster.card(i);
    if (i >= oldCount || current.badge != previous[i].badge ||
        current.status != previous[i].status || current.portrait != previous[i].portrait) rosterChanged = true;
    if (!repaint && current.status == 3) {
      for (uint8_t j = 0; j < oldCount; ++j) {
        if (current.badge == previous[j].badge && previous[j].status != 3) noteCompletion(current.badge);
      }
    }
    if (current.status == 2) {
      // Show a new approval at once instead of waiting for its turn.
      bool known = false;
      for (uint8_t j = 0; j < oldCount; ++j) known |= current.badge == previous[j].badge && previous[j].status == 2;
      if (!known) spotlight(current.badge);
    }
  }
  liveMode = rosterMode = true;
  linkedBefore = true;
  if (roster.priority() && roster.priority() != oldPriority && roster.priority() != wokenPriority)
    wakeForAttention();
  wokenPriority = roster.priority();
  applyCard();
  if (repaint) {
    drawStatus();
  } else if (rosterChanged || oldIndex != roster.index() ||
      oldBadge != activeBadge || oldStatus != activeStatus || oldPortrait != activePortrait) {
    dataChanged();
  }
  if (!wifiLive) reportRoster();
  return true;
}

bool decodeTitle(const char *encoded) {
  size_t size = 0;
  return strlen(encoded) == kTitleEncodedBytes &&
         mbedtls_base64_decode(large->title, sizeof(large->title), &size,
                               reinterpret_cast<const uint8_t *>(encoded), kTitleEncodedBytes) == 0 &&
         size == sizeof(large->title);
}

bool applyTitle(const char *frame) {
  if (!rosterMode || *frame < '1' || *frame > '9') return false;
  char *end = nullptr;
  const auto badge = strtoull(frame, &end, 10);
  if (badge > UINT32_MAX || *end != ':' || !rosterHas(static_cast<uint32_t>(badge)) ||
      !decodeTitle(end + 1)) return false;

  Title *title = findTitle(static_cast<uint32_t>(badge));
  if (!title) title = findTitle(0);
  if (!title) return false;
  const bool changed = title->badge != badge || memcmp(title->pixels, large->title, kTitleBytes) != 0;
  memcpy(title->pixels, large->title, kTitleBytes);
  title->badge = static_cast<uint32_t>(badge);
  lastLinkPacket = millis();
  if (changed && badge == focusDrawn.badge) focusDrawn.titleChanged = true;
  if (changed && (page != BoardView::Agent || activeBadge == badge)) dataChanged();
  if (!wifiLive) Serial.printf("TITLE chat=%lu bytes=%u\n", static_cast<unsigned long>(badge),
                              static_cast<unsigned>(kTitleBytes));
  return true;
}

bool applyOverview(const char *frame) {
  BoardOverview next;
  if (!next.read(frame)) return false;
  if (next == overview) return true;
  if (overview.available && next.complete > overview.complete) noteCompletion();
  if (next.attention > overview.attention && next.attention > knownAttention) wakeForAttention();
  knownAttention = next.attention;
  overview = next;
  dataChanged();
  return true;
}

bool applyNotice(const char *frame) {
  if (*frame < '1' || *frame > '2') return false;
  auto &notice = large->notices[*frame++ - '1'];
  if (!*frame) {
    if (notice.kind && page == BoardView::Alerts) drawStatus();
    notice.kind = 0;
    return true;
  }
  if (*frame++ != ':' || *frame < '3' || *frame > '5') return false;
  const uint8_t kind = *frame++ - '0';
  if (*frame++ != ':') return false;
  uint32_t epoch;
  if (!BoardOverview::readUnsigned(frame, UINT32_MAX, epoch) || *frame++ != ':' || !decodeTitle(frame))
    return false;
  if (notice.kind == kind && notice.epoch == epoch && memcmp(notice.pixels, large->title, kTitleBytes) == 0)
    return true;
  notice.kind = kind;
  notice.epoch = epoch;
  memcpy(notice.pixels, large->title, kTitleBytes);
  if (page == BoardView::Alerts) drawStatus();
  return true;
}

bool applyUsage(const char *frame) {
  UsageReport next;
  if (!next.read(frame)) return false;
  if (next == usage) return true;
  usage = next;
  if (usageShown()) drawStatus();  // The idle screen compares by itself.
  return true;
}

void clearOverview() {
  overview = {};
  for (auto &notice : large->notices) notice.kind = 0;
  celebrating = false;
}

bool applyPortrait(const char *frame) {
  if (frame[0] < '0' || frame[0] >= '0' + motion::kCount || frame[1] != ':') return false;
  auto *&current = customPortraits[frame[0] - '0'];
  const char *encoded = frame + 2;
  if (strcmp(encoded, "-") == 0) {
    if (!current) return true;
    free(current);
    current = nullptr;
  } else {
    if (strlen(encoded) != kArtEncodedBytes) return false;
    auto &decoded = large->portrait;
    size_t size = 0;
    if (mbedtls_base64_decode(reinterpret_cast<uint8_t *>(decoded), sizeof(decoded), &size,
                              reinterpret_cast<const uint8_t *>(encoded), kArtEncodedBytes) != 0 ||
        size != sizeof(decoded)) return false;
    if (current && memcmp(current, decoded, size) == 0) return true;
    if (!current) current = static_cast<uint16_t *>(ps_malloc(size));
    if (!current) return false;
    memcpy(current, decoded, size);
  }
  decodedFrame = UINT16_MAX;
  drawStatus();
  return true;
}

bool applyLayout(const char *frame) {
  ScreenLayout next;
  if (!next.read(frame)) return false;
  if (!(next == layout)) {
    layout = next;
    pageShownAt = millis();
    drawStatus();
  }
  return true;
}

void useUsb() {
  if (wifiLive || bleLive) {
    wifiLive = false;
    bleLive = false;
    clearOverview();
    roster.replace("");
    for (auto &title : large->titles) title.badge = 0;
  }
  lastUsbPacket = millis();
  if (!usbActive) {
    usbActive = true;
    remote::watchUsb(true);
  }
}

bool applyButtons(const char *frame) {
  ButtonMapping next;
  if (!next.read(frame)) return false;
  if (next == buttons) return true;
  Preferences storage;
  if (!storage.begin("codex-screen", false) || storage.putString("buttons", frame) != 5) return false;
  buttons = next;
  return true;
}

void loadButtons() {
  Preferences storage;
  char saved[6]{};
  if (storage.begin("codex-screen", true) && storage.getString("buttons", saved, sizeof(saved)))
    buttons.read(saved);
}

bool applyTouchMapping(const char *frame) {
  TouchMapping next;
  if (!next.read(frame)) return false;
  if (next == touchMapping) return true;
  Preferences storage;
  if (!storage.begin("codex-screen", false) || storage.putString("touch-map", frame) != strlen(frame))
    return false;
  touchMapping = next;
  if (page == BoardView::Alerts) drawStatus();
  return true;
}

void loadTouchMapping() {
  Preferences storage;
  char saved[TouchMapping::kMaxFrameSize + 1]{};
  if (storage.begin("codex-screen", true) && storage.getString("touch-map", saved, sizeof(saved)))
    touchMapping.read(saved);
}

bool storePower(const DisplayPower &next) {
  if (next == displayPower) return true;
  char frame[88];
  snprintf(frame, sizeof(frame), "%u,%u,%u,%u,%d,%d,%lu,%u,%u,%llu",
           unsigned(next.mode), unsigned(next.brightness), unsigned(next.on), unsigned(next.off),
           int(next.offset), int(next.manual), static_cast<unsigned long>(next.expires), unsigned(next.idle),
           unsigned(next.rotation), static_cast<unsigned long long>(next.rotationRevision));
  Preferences storage;
  if (!storage.begin("codex-screen", false) || storage.putString("display-power", frame) != strlen(frame))
    return false;
  if (next.mode != displayPower.mode || next.brightness != displayPower.brightness ||
      next.on != displayPower.on || next.off != displayPower.off || next.idle != displayPower.idle ||
      (next.manual >= 0 && (next.manual != displayPower.manual || next.expires != displayPower.expires))) {
    lastActivity = millis();
    wakeOverride = false;
  }
  rotationChanged |= next.rotation != displayPower.rotation;
  displayPower = next;
  return true;
}

bool applyPower(const char *frame) {
  DisplayPower next;
  if (!next.read(frame)) return false;
  if (next.rotationRevision <= displayPower.rotationRevision) {
    next.rotation = displayPower.rotation;
    next.rotationRevision = displayPower.rotationRevision;
  }
  return storePower(next);
}

void loadPower() {
  Preferences storage;
  char saved[88]{};
  if (storage.begin("codex-screen", true) && storage.getString("display-power", saved, sizeof(saved)))
    displayPower.read(saved);
}

bool setClock(const char *frame) {
  char *end = nullptr;
  const long long value = strtoll(frame, &end, 10);
  if (end == frame || *end || value < 1700000000 || value > 4102444800) return false;
  const timeval now{static_cast<time_t>(value), 0};
  return settimeofday(&now, nullptr) == 0;
}

bool startPairing(const char *frame) {
  char *end = nullptr;
  const unsigned long id = strtoul(frame, &end, 10);
  if (end == frame || *end || id == 0 || id > 0x7FFFFFFF) return false;
  if (id == lastPairRequest) return true;
  if (!nearby::start()) return false;
  lastPairRequest = id;
  return true;
}

bool applySnapshot(char *frames) {
  bool valid = true;
  char *line = frames;
  char *end = strchr(line, '\n');
  while (valid && end) {
    *end = '\0';
    switch (*line) {
      case '#': valid = applyLayout(line + 1); break;
      case ')': valid = applyPortrait(line + 1); break;
      case '%': valid = applyButtons(line + 1); break;
      case '$': valid = applyTouchMapping(line + 1); break;
      case '&': valid = applyPower(line + 1); break;
      case '[': valid = setClock(line + 1); break;
      case '*': valid = startPairing(line + 1); break;
      case '!': valid = applyRoster(line + 1); break;
      case '^': valid = applyTitle(line + 1); break;
      case '>': valid = applyOverview(line + 1); break;
      case '-': valid = applyNotice(line + 1); break;
      case '=': valid = applyUsage(line + 1); break;
      case '_': valid = readWeather(line + 1, weather); break;
      default: valid = false;
    }
    line = end + 1;
    end = strchr(line, '\n');
  }
  return valid && !*line && liveMode;
}

void readBluetooth() {
  nearby::LivePacket packet;
  if (nearby::takeLive(packet)) {
    if (!usbActive && nearby::liveConnected()) {
      if (!bleLive) {
        clearOverview();
        roster.replace("");
        for (auto &title : large->titles) title.badge = 0;
      }
      bleLive = true;
      wifiLive = false;
      remote::watchUsb(true);
      nearby::confirmLive(applySnapshot(packet.frames) ? packet.revision : "");
      Serial.println("BLE SNAPSHOT");
    } else nearby::confirmLive("");
    free(packet.frames);
  }
  if (bleLive && nearby::liveConnected()) lastLinkPacket = millis();
}

void readNetwork() {
  remote::Packet packet;
  if (!remote::receive(packet)) return;
  if (!usbActive && !bleLive) {
    if (packet.frames && packet.frames[0] == '#') {
      if (!wifiLive) {
        wifiLive = true;
        clearOverview();
        roster.replace("");
        for (auto &title : large->titles) title.badge = 0;
      }
      if (applySnapshot(packet.frames)) remote::confirm(packet.revision, activeBadge);
    } else if (!packet.frames && wifiLive) {
      lastLinkPacket = millis();
    }
  }
  free(packet.frames);
}

bool frameStart(int input) {
  return input == '!' || input == ')' || input == '^' || input == '#' || input == '~' || input == '%' ||
         input == '&' || input == '[' || input == '*' || input == '$' || input == '>' || input == '-' || input == '=' ||
         input == '_';
}

void switchCard(Action action) {
  if (rosterMode && roster.count()) {
    const bool navigating = page == BoardView::Agent;
    showPage(BoardView::Agent);
    if (action == Action::First) roster.first();
    else if (action == Action::Previous) roster.previous();
    else if (navigating) roster.next();
    applyCard();
    if (wifiLive) remote::select(activeBadge);
    drawStatus();
  }
}

void drawWifiPanel() {
  if (!displayReady || !screenLit) return;
  display.fillScreen(kBackground);
  printCentered("WI-FI SETUP", 56, 4, kWhite);
  if (wifiPanel) {
    printCentered("JOIN ON PHONE", 127, 2, kMuted);
    printCentered(remote::portalName(), 155, 3, kWhite);
    printCentered("PASSWORD", 224, 2, kMuted);
    printCentered(remote::portalPassword(), 252, 4, kWhite);
    printCentered("http://192.168.4.1", 329, 3, kStatuses[0].color);
    printCentered("TAP TO CLOSE", 407, 2, kMuted);
  } else {
    printCentered("SET UP WI-FI ON MAC", 183, 3, kWhite);
    printCentered("Open dashboard > Wi-Fi", 254, 2, kMuted);
    printCentered("TAP TO RETURN", 403, 2, kMuted);
  }
}

void closePanel() {
  if (wifiPanel) remote::stopPortal();
  wifiPanel = wifiHelp = connectionPanel = false;
  drawStatus();
}

const char *connectionStage() {
  if (liveMode) return "LINK ACTIVE";
  if (!wifiConfigured) return "SET UP WI-FI ON MAC";
  const auto link = remote::linkStatus();
  if (!link.associated) return "JOINING WI-FI";
  if (!link.hasAddress) return "WAITING FOR IP";
  if (time(nullptr) <= 1700000000) return "SYNCING CLOCK";
  return "WAITING FOR HOST";
}

const char *lastConnectionStage = "";
bool lastConnectionWireless = false;

void drawConnectionPanel() {
  if (!displayReady || !screenLit) return;
  display.fillScreen(kBackground);
  printCentered("CONNECTION", 54, 4, kWhite);
  const char *method = bleLive ? "BLE" : wifiLive ? "WI-FI" : liveMode ? "USB" : "OFFLINE";
  printCentered(method, 190, 6, liveMode ? kStatuses[0].color : kMuted);
  lastConnectionStage = connectionStage();
  lastConnectionWireless = wifiLive || bleLive;
  printCentered(lastConnectionStage, 284, 2, kMuted);
  printCentered("TAP TO RETURN", 406, 2, kWhite);
}

void drawPairingPanel(uint32_t pin) {
  display.fillScreen(kBackground);
  printCentered(nearby::wifiSetupActive() ? "WI-FI SETUP" : "BLUETOOTH", 58, 4, kWhite);
  printCentered("BLUETOOTH PAIRING CODE", 155, 2, kMuted);
  char code[11];
  snprintf(code, sizeof(code), "%06lu", static_cast<unsigned long>(pin));
  printCentered(code, 210, 7, kStatuses[0].color);
  printCentered(kRound ? "AGENT BOARD ROUND" : "AGENT BOARD SQUARE", 327, 2, kWhite);
  printCentered("TAP TO CANCEL", 403, 2, kMuted);
}

void serviceBluetoothWifi(uint32_t now) {
  static uint32_t restartAt = 0;
  if (restartAt && now - restartAt >= 2200) ESP.restart();
  char packet[nearby::kWifiPacketSize];
  if (!restartAt && nearby::takeWifi(packet)) {
    const bool saved = remote::save(packet);
    memset(packet, 0, sizeof(packet));
    nearby::wifiSaved(saved);
    if (saved) restartAt = now;
  }
}

void updateScreen(uint32_t now) {
  nearby::update(now);
  const uint32_t pin = nearby::state() == 1 ? nearby::passkey() : 0;
  const time_t epoch = time(nullptr);
  const bool allowed = displayPower.lit(epoch);
  if (allowed && !wasAllowed) {
    lastActivity = now;
    wakeOverride = false;
    reminder.cancel();  // The screen comes on now and shows the approval.
  }
  wasAllowed = allowed;
  const uint32_t idleMs = uint32_t(displayPower.idle) * 1000;
  if (wakeOverride && now - lastActivity >= 30000) wakeOverride = false;
  if (alertWake && (!allowed || now - alertWakeAt >= kAlertWakeMs)) alertWake = false;
  if (allowed && reminder.due(now, !screenLit, liveMode, teamCounts().attention)) {
    lightForAttention();
    now = alertWakeAt;
  }
  const bool light = pin || (allowed ? (!idleMs || now - lastActivity < idleMs || alertWake) : wakeOverride);
  nearby::report(displayReady && light, displayPower.brightness, epoch >= 1700000000);
  remote::reportScreen(displayReady && light, displayPower.brightness, epoch >= 1700000000, nearby::state(), displayPower.rotation, displayPower.rotationRevision);
  nearby::reportLive(activeBadge, uint8_t(visibleView()), displayReady && light, displayPower.brightness,
                     epoch >= 1700000000, displayPower.rotation, displayPower.rotationRevision, usbActive);
  if (!displayReady) return;
  const bool changed = screenLit != light;
  if (changed) {
    screenLit = light;
    if (light) {
      display.displayOn();
      brightnessLevel = 0;
      if (!wifiPanel && !wifiHelp && !pin) {
        connectionPanel = false;
        showPage(BoardView::Focus);
      }
    } else {
      display.displayOff();
    }
  }
  if (!screenLit) return;
  if (brightnessLevel != displayPower.level()) {
    brightnessLevel = displayPower.level();
    display.setBrightness(brightnessLevel);
  }
  if (changed || rotationChanged || pin != lastPairPin) {
    rotationChanged = false;
    lastPairPin = pin;
    if (pin) drawPairingPanel(pin);
    else if (wifiPanel || wifiHelp) drawWifiPanel();
    else if (connectionPanel) drawConnectionPanel();
    else drawStatus();
  }
}

bool noteActivity(uint32_t now) {
  alertWake = false;
  reminder.cancel();  // Someone is looking at the board.
  lastActivity = now;
  if (!screenLit) {
    wakeOverride = !displayPower.lit(time(nullptr));
    Serial.println("SCREEN WAKE");
    return true;
  }
  return false;
}

void runAction(Action action, uint32_t now) {
  if (action == Action::None) return;
  if (nearby::state() == 1 && action != Action::Pair) return;
  if (action == Action::Pair) {
    if (nearby::state() == 1) nearby::stop();
    else nearby::start();
  } else if (action == Action::Rotate) {
    DisplayPower next = displayPower;
    next.rotation = (next.rotation + 1) % 4;
    if (storePower(next)) Serial.printf("ROTATED %u\n", unsigned(next.rotation) * 90);
  } else if (action == Action::Wifi) {
    if (wifiPanel || wifiHelp) {
      closePanel();
    } else {
      connectionPanel = false;
      wifiPanel = remote::startPortal();
      wifiHelp = !wifiPanel;
      wifiHelpAt = now;
      drawWifiPanel();
    }
  } else if (action == Action::Connection) {
    if (wifiPanel || wifiHelp || connectionPanel) {
      closePanel();
    } else {
      connectionPanel = true;
      connectionPanelAt = now;
      drawConnectionPanel();
    }
  } else if (action == Action::Home || action == Action::Alerts) {
    if (wifiPanel || wifiHelp || connectionPanel) closePanel();
    if (action == Action::Alerts) showPage(BoardView::Alerts);
    else showPage(page == BoardView::Home ? BoardView::Focus : BoardView::Home);
  } else if (action == Action::Usage) {
    if (wifiPanel || wifiHelp || connectionPanel) closePanel();
    const bool show = !usageAsked && usage.count && liveMode;
    showPage(BoardView::Focus);
    if (show) {
      usageAsked = true;
      pageShownAt = now;
      drawStatus();
    }
  } else if (!wifiPanel && !wifiHelp && !connectionPanel) {
    switchCard(action);
  }
}

struct ButtonPress {
  bool raw = false;
  bool pressed = false;
  bool held = false;
  uint32_t changedAt = 0;
  uint32_t pressedAt = 0;

  void update(int8_t pin, Action shorter, Action longer, uint32_t now) {
    const bool input = digitalRead(pin) == LOW;
    if (input != raw) {
      raw = input;
      changedAt = now;
    }
    if (raw != pressed && now - changedAt >= 35) {
      pressed = raw;
      if (pressed) {
        pressedAt = now;
        held = noteActivity(now);
      } else if (!held) {
        runAction(shorter, now);
      }
    }
    if (pressed && !held && now - pressedAt >= 1400) {
      held = true;
      if (pin == kBootButton && !wifiLive && nearby::startWifi()) {
        closePanel();
        return;
      }
      runAction(longer, now);
    }
  }
};

ButtonPress userKey, bootKey;

// AXP2101 short-press IRQ. Only the interrupt bit is enabled or cleared.
constexpr uint8_t kPowerAddress = 0x34;
constexpr uint8_t kPowerKeyEnable = 0x41;
constexpr uint8_t kPowerKeyStatus = 0x49;
constexpr uint8_t kShortPress = 1 << 3;

int readPowerRegister(uint8_t reg) {
  Wire.beginTransmission(kPowerAddress);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(kPowerAddress, size_t{1}) != 1) return -1;
  return Wire.read();
}

bool writePowerRegister(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(kPowerAddress);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

bool setupPowerButton() {
  if (readPowerRegister(0x03) != 0x4A) return false;
  const int mask = readPowerRegister(kPowerKeyEnable);
  return mask >= 0 && writePowerRegister(kPowerKeyStatus, kShortPress) &&
         writePowerRegister(kPowerKeyEnable, mask | kShortPress);
}

void readPowerButton(uint32_t now) {
  static uint32_t lastRead = 0;
  if (!powerButtonReady || now - lastRead < 100) return;
  lastRead = now;
  const int flags = readPowerRegister(kPowerKeyStatus);
  if (flags >= 0 && (flags & kShortPress) && writePowerRegister(kPowerKeyStatus, kShortPress)) {
    if (!noteActivity(now)) runAction(buttons.powerShort, now);
  }
}

void dispatchGesture(Gesture gesture, uint32_t now) {
  if (gesture == Gesture::None) return;
  if (gesture == Gesture::Tap || gesture == Gesture::TapLeft || gesture == Gesture::TapRight) {
    ++touchCount;
    if (nearby::state() == 1) { nearby::stop(); return; }
    if (wifiPanel || wifiHelp || connectionPanel) { closePanel(); return; }
  }
  runAction(touchMapping.action(gesture), now);
  Serial.printf("GESTURE %u\n", unsigned(gesture));
}

void readTouch(uint32_t now) {
  static TouchInput input(kWidth, kRound ? 28 : 0);
  static uint32_t lastSample = 0;
  static uint32_t lastInterrupt = 0;
  static uint8_t inputRotation = 0;
  if (!touchReady) return;
  if (inputRotation != displayPower.rotation) {
    input.cancel();
    inputRotation = displayPower.rotation;
  }
  noInterrupts();
  const bool pending = touchPending;
  touchPending = false;
  interrupts();
  if (pending) lastInterrupt = now;
  const bool showingPanel = nearby::state() == 1 || wifiPanel || wifiHelp || connectionPanel;
  const bool doubleTapEnabled = !showingPanel && touchMapping.action(Gesture::DoubleTap) != Action::None;
  // Retry a missed read shortly after an interrupt, even if it never started a contact.
  const bool retry = kRound && lastInterrupt && now - lastInterrupt < 55;
  if (pending || ((input.down() || retry) && now - lastSample >= 12)) {
    lastSample = now;
    int16_t x = 0, y = 0;
    const auto contact = touch.readContact(x, y);
    if (contact == BoardTouch::Pressed) {
      if (!input.down()) input.start(now, x, y, noteActivity(now));
      lastActivity = now;
      dispatchGesture(input.sample(now, x, y), now);
    } else if (contact == BoardTouch::Released) {
      dispatchGesture(input.reportRelease(now, doubleTapEnabled, touchMapping.deadZone), now);
    }
  }
  dispatchGesture(input.tick(now, doubleTapEnabled, touchMapping.deadZone), now);
}

void readUsbFrame(int input) {
  if (!frameType && frameStart(input)) {
    frameType = input;
    frameLength = 0;
    frameOverflow = false;
  } else if (input != '\n') {
    const size_t capacity = frameType == '!' ? Roster::kFrameSize : sizeof(large->usb);
    if (frameLength + 1 < capacity) {
      large->usb[frameLength++] = static_cast<char>(input);
    } else {
      frameOverflow = true;
    }
  } else {
    const int type = frameType;
    frameType = 0;
    if (frameOverflow) return;
    large->usb[frameLength] = '\0';
    if (type == '!') {
      useUsb();
      applyRoster(large->usb);
    }
    if (type == '^') applyTitle(large->usb);
    if (type == ')' && applyPortrait(large->usb)) Serial.println("PORTRAIT OK");
    if (type == '>' && applyOverview(large->usb)) Serial.println("VIEWS OK");
    if (type == '-' && applyNotice(large->usb)) Serial.println("ALERT OK");
    if (type == '=' && applyUsage(large->usb)) Serial.println("USAGE OK");
    if (type == '_' && readWeather(large->usb, weather)) Serial.println("WEATHER OK");
    if (type == '#' && applyLayout(large->usb)) Serial.println("LAYOUT OK");
    if (type == '%' && applyButtons(large->usb)) Serial.println("BUTTONS OK");
    if (type == '$' && applyTouchMapping(large->usb)) Serial.println("TOUCH OK");
    if (type == '&' && applyPower(large->usb)) Serial.println("DISPLAY OK");
    if (type == '[' && setClock(large->usb)) Serial.println("CLOCK OK");
    if (type == '*' && startPairing(large->usb)) Serial.println("PAIR OK");
    if (type == '~') {
      const bool saved = remote::save(large->usb);
      Serial.println(saved ? "WIFI SAVED" : "WIFI INVALID");
      if (saved) {
        Serial.flush();
        delay(250);
        ESP.restart();
      }
    }
  }
}

}  // namespace

void setup() {
  large = static_cast<LargeBuffers *>(ps_calloc(1, sizeof(LargeBuffers)));
  if (!large) large = static_cast<LargeBuffers *>(calloc(1, sizeof(LargeBuffers)));
  if (!large) ESP.restart();
  motionBuffers = static_cast<MotionBuffers *>(ps_malloc(sizeof(MotionBuffers)));
  Serial.setRxBufferSize(8192);
  Serial.begin(115200);
  Wire.begin(kI2cData, kI2cClock);
  if (!kRound) pinMode(kUserButton, INPUT_PULLUP);
  pinMode(kBootButton, INPUT_PULLUP);

  displayReady = display.begin();
  if (displayReady) {
    if (!kRound) displayBus.writeC8D8(0x36, kDisplayOrientation);
    display.setTextWrap(false);
  }

  touch.setPins(kTouchReset, kTouchInterrupt);
  touchReady = touch.begin(Wire, CST92XX_SLAVE_ADDRESS, kI2cData, kI2cClock);
  if (touchReady) {
    // Use the vendor's mirror mapping on the round panel and the rotated mapping on the square.
    touch.setMaxCoordinates(kRound ? kWidth : kWidth - 1, kRound ? kHeight : kHeight - 1);
    touch.setSwapXY(!kRound);
    touch.setMirrorXY(true, kRound);
    pinMode(kTouchInterrupt, INPUT_PULLUP);
    attachInterrupt(digitalPinToInterrupt(kTouchInterrupt), onTouch, FALLING);
  }

  loadButtons();
  loadTouchMapping();
  loadPower();
  powerButtonReady = setupPowerButton();
  wifiConfigured = remote::begin();
  lastActivity = millis();
  updateScreen(lastActivity);
  redrawContent(lastActivity);
  reportStatus();
}

void loop() {
  while (Serial.available() > 0) {
    const int input = Serial.read();
    if (awaitingViewQuery && input == '?') {
      awaitingViewQuery = false;
      const BoardView view = visibleView();
      if (view == BoardView::Focus) Serial.println("FOCUS 1");
      Serial.printf("VIEW %s\n", viewName(view));
      continue;
    }
    awaitingViewQuery = false;
    if (frameType || frameStart(input)) {
      awaitingLinkStatus = false;
      readUsbFrame(input);
      continue;
    }
    if (input >= '1' && input < '1' + kStatusCount) {
      const uint8_t status = static_cast<uint8_t>(input - '1');
      if (awaitingLinkStatus) {
        useUsb();
        lastLinkPacket = millis();
        if (!liveMode || rosterMode) {
          rosterMode = false;
          roster.replace("");
          clearOverview();
          activeBadge = 0;
          activePortrait = motion::kCount - 1;
          liveMode = linkedBefore = true;
          activeStatus = status;
          drawStatus();
        } else {
          selectStatus(status);
        }
      } else if (!linkedBefore && !wifiConfigured && !liveMode) {
        showPage(BoardView::Agent);
        selectStatus(status);
      }
      reportStatus();
    } else if (input == '?') {
      reportStatus();
    } else if (input == '|') {
      Serial.println("BUTTONS V4");
      Serial.println("BUTTONS V3");
    } else if (input == ';') {
      Serial.println("TOUCH V5");
      Serial.println("TOUCH V4");
    } else if (input == '+') {
      Serial.println(kRound ? "BOARD ROUND" : "BOARD SQUARE");
    } else if (input == '(') {
      Serial.println("PRIORITY V1");
    } else if (input == 'm') {
      Serial.printf("MOTION V1 %s frame=%u\n", motionBuffers && decodedFrame != UINT16_MAX ? "OK" : "WAIT", drawnFrame);
    } else if (input == 'r') {
      Serial.printf("REDRAW last=%lums slowest=%lums count=%lu page=%s\n",
                    static_cast<unsigned long>(lastRedrawUs / 1000), static_cast<unsigned long>(slowestRedrawUs / 1000),
                    static_cast<unsigned long>(redrawCount), viewName(page));
    } else if (input == 'n' || input == 'p') {
      // Diagnostic: switch cards from the serial port and time the full redraw.
      const uint32_t at = millis();
      runAction(input == 'n' ? Action::Next : Action::Previous, at);
      const uint32_t started = micros();
      redrawContent(at);
      Serial.printf("SWITCH chat=%lu redraw=%lums\n", static_cast<unsigned long>(activeBadge),
                    static_cast<unsigned long>((micros() - started) / 1000));
    } else if (input == 'f') {
      Serial.printf("FIRMWARE %s update=%s\n", kModelMarker, remote::installedUpdate());
    } else if (input == 'z') {
      const auto wifi = remote::linkStatus();
      Serial.printf("WIFI LINK config=%u assoc=%u ip=%u sntp=%u reason=%u http=%d\n",
        unsigned(wifiConfigured), unsigned(wifi.associated), unsigned(wifi.hasAddress),
        unsigned(wifi.networkTime), unsigned(wifi.disconnectReason), wifi.httpStatus);
    } else if (input == 'Z') {
      remote::printDiagnostics(Serial);
    } else if (input == 'w') {
      Serial.println("BLE LIVE V1");
      Serial.println("WIFI SETUP BLE V2");
      Serial.println("WIFI SCAN USB V1");
    } else if (input == 'W') {
      nearby::startScan();
      Serial.println("WIFI SCAN STARTED");
    } else if (input == 'V') {
      nearby::printScan(Serial);
    } else if (input == ':') {
      Serial.println("VIEWS V2");
      awaitingViewQuery = true;
    } else if (input == 'u') {
      Serial.println("USAGE V2");
      Serial.println("USAGE V1");
    } else if (input == ']') {
      Serial.println("DISPLAY V4");
    } else if (input == '}') {
      Serial.printf("SCREEN %u,%u,%u,%u,%u,%llu\n", unsigned(displayReady && screenLit),
                    unsigned(displayPower.brightness), unsigned(time(nullptr) >= 1700000000),
                    unsigned(nearby::state()), unsigned(displayPower.rotation),
                    static_cast<unsigned long long>(displayPower.rotationRevision));
    }
    awaitingLinkStatus = input == '@';
  }

  if (usbActive && millis() - lastUsbPacket >= kLinkTimeoutMs) {
    usbActive = false;
    if (!bleLive) remote::watchUsb(false);
  }
  readBluetooth();
  readNetwork();
  const uint32_t now = millis();
  serviceBluetoothWifi(now);
  updateScreen(now);
  if (liveMode && now - lastLinkPacket >= (wifiLive ? kWifiTimeoutMs : kLinkTimeoutMs)) {
    wifiLive = bleLive = false;
    remote::watchUsb(false);
    remote::confirm("", 0);
    liveMode = false;
    rosterMode = false;
    roster.replace("");
    clearOverview();
    activeBadge = 0;
    activePortrait = motion::kCount - 1;
    activeStatus = 0;
    showPage(BoardView::Focus);
    drawStatus();
  }
  if (celebrating && now - completionAt >= kCelebrationMs) {
    celebrating = false;
    if (onHomeScreen()) drawStatus();
  }
  // A chat, alert or requested quota left open would hide what the other agents are doing.
  if (liveMode && (page == BoardView::Agent || page == BoardView::Alerts || usageAsked) &&
      now - lastActivity >= kReturnMs && now - pageShownAt >= kReturnMs)
    showPage(BoardView::Focus);
  if (!kRound) userKey.update(kUserButton, buttons.userShort, buttons.userLong, now);
  bootKey.update(kBootButton, buttons.bootShort, buttons.bootLong, now);
  readPowerButton(now);
  readTouch(now);
  if ((wifiPanel && !remote::servicePortal()) || (wifiHelp && now - wifiHelpAt >= 5000) ||
      (connectionPanel && now - connectionPanelAt >= 10000)) closePanel();
  if (screenLit && connectionPanel && visibleView() == BoardView::Connection &&
      (lastConnectionWireless != (wifiLive || bleLive) || strcmp(lastConnectionStage, connectionStage()) != 0))
    drawConnectionPanel();
  remote::reportView(visibleView());
  static uint8_t shownUpdate = 0;
  static bool shownUpdateLit = false;
  const uint8_t updating = remote::updateState();
  if (updating != shownUpdate || (updating && screenLit != shownUpdateLit)) {
    shownUpdate = updating;
    shownUpdateLit = screenLit;
    if (!updating) drawStatus();
    else if (displayReady && screenLit) {
      display.fillScreen(kBackground);
      printCentered(updating == 2 ? "RESTARTING" : "UPDATING", 190, 5, kWhite);
      printCentered("Keep power connected", 284, 2, kMuted);
    }
  }
  if (updating) {
    delay(2);
    return;
  }
  if (!liveMode && onHomeScreen() && contentVisible() && wifiConfigured &&
      drawnHomeStage != connectionStage()) drawStatus();
  redrawContent(now);

  // Touches arrive by interrupt, so a dark screen can be checked less often to save power.
  delay(screenLit || usbActive || bleLive ? 2 : 20);
}
