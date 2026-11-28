#pragma once

#include <array>
#include <cstdint>
#include <cstdlib>

struct DisplayPower {
  enum Mode : uint8_t { On, Off, Schedule };
  Mode mode = On;
  uint8_t brightness = 55;
  uint16_t on = 8 * 60;
  uint16_t off = 23 * 60;
  int16_t offset = 0;
  int8_t manual = -1;
  uint32_t expires = 0;
  uint16_t idle = 120;
  uint8_t rotation = 0;
  uint64_t rotationRevision = 0;

  bool read(const char *frame) {
    std::array<int64_t, 10> fields{};
    fields[7] = 120;
    for (uint8_t slot = 0; slot < fields.size(); ++slot) {
      char *end = nullptr;
      fields[slot] = strtoll(frame, &end, 10);
      if (end == frame) return false;
      if (slot >= 6 && *end == '\0') break;
      if (*end != (slot == fields.size() - 1 ? '\0' : ',')) return false;
      frame = end + 1;
    }
    if (fields[0] < On || fields[0] > Schedule || fields[1] < 1 || fields[1] > 100 ||
        fields[2] < 0 || fields[2] > 1439 || fields[3] < 0 || fields[3] > 1439 ||
        fields[4] < -720 || fields[4] > 840 || fields[5] < -1 || fields[5] > 1 ||
        fields[6] < 0 || fields[6] > UINT32_MAX ||
        fields[7] < 0 || fields[7] > 600 || fields[8] < 0 || fields[8] > 3 || fields[9] < 0 || fields[9] > 9999999999999LL ||
        (fields[0] == Schedule && fields[2] == fields[3])) return false;
    *this = {static_cast<Mode>(fields[0]), static_cast<uint8_t>(fields[1]),
             static_cast<uint16_t>(fields[2]), static_cast<uint16_t>(fields[3]),
             static_cast<int16_t>(fields[4]), static_cast<int8_t>(fields[5]),
             static_cast<uint32_t>(fields[6]), static_cast<uint16_t>(fields[7]), static_cast<uint8_t>(fields[8]), static_cast<uint64_t>(fields[9])};
    return true;
  }

  bool operator==(const DisplayPower &other) const {
    return mode == other.mode && brightness == other.brightness && on == other.on &&
           off == other.off && offset == other.offset && manual == other.manual &&
           expires == other.expires && idle == other.idle && rotation == other.rotation && rotationRevision == other.rotationRevision;
  }

  bool lit(int64_t epoch) const {
    if (mode != Schedule) return mode == On;
    if (epoch < 1700000000) return true;
    if (manual >= 0 && epoch < expires) return manual == 1;
    const int32_t minute = (epoch / 60 + offset) % 1440;
    return on < off ? minute >= on && minute < off : minute >= on || minute < off;
  }

  uint8_t level() const { return (brightness * 255 + 50) / 100; }
};
