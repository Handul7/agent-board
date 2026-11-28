#pragma once

#include "ButtonMapping.h"

enum class Gesture : uint8_t { Tap, DoubleTap, Hold, Up, Down, Left, Right, TapLeft, TapRight, None };

struct TouchMapping {
  static constexpr uint8_t kSize = static_cast<uint8_t>(Gesture::None);
  static constexpr uint8_t kLegacySize = static_cast<uint8_t>(Gesture::TapLeft);
  static constexpr uint8_t kMaxFrameSize = kSize + 3;
  static constexpr uint8_t kDefaultDeadZone = 4;
  Action actions[kSize] = {Action::None, Action::First, Action::Connection, Action::Alerts,
                          Action::Home, Action::Next, Action::Previous, Action::Previous, Action::Next};
  uint8_t deadZone = kDefaultDeadZone;

  Action action(Gesture gesture) const { return actions[static_cast<uint8_t>(gesture)]; }

  bool operator==(const TouchMapping &other) const {
    return deadZone == other.deadZone && memcmp(actions, other.actions, sizeof(actions)) == 0;
  }

  bool read(const char *frame) {
    const size_t length = strlen(frame);
    const bool hasDeadZone = length > kSize && length <= kMaxFrameSize && frame[kSize] == ',';
    if (!hasDeadZone && length != kSize && length != kLegacySize) return false;
    TouchMapping next;
    const size_t actionCount = hasDeadZone ? kSize : length;
    for (size_t i = 0; i < actionCount; ++i) {
      if (frame[i] < '0' || frame[i] > '0' + static_cast<uint8_t>(Action::Alerts)) return false;
      next.actions[i] = static_cast<Action>(frame[i] - '0');
    }
    next.actions[static_cast<uint8_t>(Gesture::Tap)] = Action::None;
    if (hasDeadZone) {
      int gap = 0;
      for (size_t i = kSize + 1; i < length; ++i) {
        if (frame[i] < '0' || frame[i] > '9') return false;
        gap = gap * 10 + frame[i] - '0';
      }
      if (length == kSize + 1 || gap > 40) return false;
      next.deadZone = gap;
    }
    *this = next;
    return true;
  }
};
