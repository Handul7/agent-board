#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>

struct Placement {
  int16_t x;
  int16_t y;
  int16_t size;

  bool operator==(const Placement &other) const {
    return x == other.x && y == other.y && size == other.size;
  }
};

struct DrawBox {
  int16_t x, y, width, height;
};

// Keep even-sized transfer windows inside the status outline, including the
// corners of a text or image rectangle rather than just its center point.
class PanelBounds {
 public:
  constexpr PanelBounds(int16_t width, bool round)
      : center_(width / 2), radius_(round ? center_ - 18 : 44),
        flat_(round ? 0 : center_ - 58) {}

  bool fits(int16_t width, int16_t height) const {
    return width <= widthAt(center_, height);
  }

  int16_t widthAt(int16_t y, int16_t height) const {
    const int16_t edge = std::abs(y - center_) + height / 2 + 2;
    return 2 * std::max(0, halfSpan(edge) - 2);
  }

  DrawBox place(int16_t x, int16_t y, int16_t width, int16_t height) const {
    const int16_t yTravel = halfSpan(width / 2 + 2) - height / 2 - 2;
    y = std::clamp(y, static_cast<int16_t>(center_ - yTravel),
                   static_cast<int16_t>(center_ + yTravel));
    const int16_t xTravel = (widthAt(y, height) - width) / 2;
    x = std::clamp(x, static_cast<int16_t>(center_ - xTravel),
                   static_cast<int16_t>(center_ + xTravel));
    return {static_cast<int16_t>((x - width / 2) & ~1),
            static_cast<int16_t>((y - height / 2) & ~1), width, height};
  }

 private:
  int halfSpan(int16_t edge) const {
    const int curved = std::max(0, edge - flat_);
    if (curved > radius_) return 0;
    return flat_ + static_cast<int>(std::sqrt(radius_ * radius_ - curved * curved));
  }

  int16_t center_, radius_, flat_;
};

struct ScreenLayout {
  Placement face{240, 227, 20};
  Placement name{240, 67, 4};
  Placement title{240, 423, 75};
  Placement status{240, 387, 4};

  bool operator==(const ScreenLayout &other) const {
    return face == other.face && name == other.name && title == other.title &&
           status == other.status;
  }

  bool read(const char *data) {
    std::array<int16_t, 12> values{};
    for (size_t i = 0; i < values.size(); ++i) {
      if (*data < '0' || *data > '9') return false;
      char *end = nullptr;
      const long value = strtol(data, &end, 10);
      if (value > 480 || *end != (i + 1 == values.size() ? '\0' : ',')) return false;
      values[i] = static_cast<int16_t>(value);
      data = end + 1;
    }
    constexpr int16_t minSize[] = {4, 2, 45, 2};
    constexpr int16_t maxSize[] = {21, 7, 110, 7};
    for (size_t i = 0; i < 4; ++i) {
      const int16_t size = values[i * 3 + 2];
      if (size < minSize[i] || size > maxSize[i]) return false;
    }
    *this = {{values[0], values[1], values[2]}, {values[3], values[4], values[5]},
             {values[6], values[7], values[8]}, {values[9], values[10], values[11]}};
    return true;
  }
};

constexpr ScreenLayout kDefaultLayout{};
