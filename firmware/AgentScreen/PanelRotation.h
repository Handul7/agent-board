#pragma once

#include "ScreenLayout.h"

inline DrawBox rotatedBox(DrawBox box, int16_t side, uint8_t turn) {
  switch (turn) {
    case 1: return {int16_t(side - box.y - box.height), box.x, box.height, box.width};
    case 2: return {int16_t(side - box.x - box.width), int16_t(side - box.y - box.height), box.width, box.height};
    case 3: return {box.y, int16_t(side - box.x - box.width), box.height, box.width};
    default: return box;
  }
}

inline void rotateTouch(int16_t &x, int16_t &y, int16_t side, uint8_t turn) {
  // Touch coordinates arrive in the panel's native orientation.
  const auto point = rotatedBox({x, y, 1, 1}, side, uint8_t((4 - turn) & 3));
  x = point.x;
  y = point.y;
}

inline void rotatePixels(const uint16_t *input, int16_t width, int16_t height,
                         uint8_t turn, uint16_t *output) {
  if (turn == 2) {
    std::reverse_copy(input, input + width * height, output);
    return;
  }
  // The output of a quarter turn is stored in rows of 'height' pixels.
  for (int16_t column = 0; column < width; ++column) {
    const int destRow = turn == 1 ? column : width - 1 - column;
    for (int16_t row = 0; row < height; ++row) {
      const int destColumn = turn == 1 ? height - 1 - row : row;
      output[destRow * height + destColumn] = input[row * width + column];
    }
  }
}
