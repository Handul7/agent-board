#pragma once

#include <stdint.h>
#include <string.h>

enum class Action : uint8_t { None, Next, Previous, Wifi, First, Connection, Pair, Home, Alerts, Rotate, Usage };

struct ButtonMapping {
  Action userShort{Action::Next};
  Action userLong{Action::Wifi};
  Action bootShort{Action::Previous};
  Action bootLong{Action::Connection};
  Action powerShort{Action::Rotate};

  bool operator==(const ButtonMapping &other) const {
    return userShort == other.userShort && userLong == other.userLong &&
           bootShort == other.bootShort && bootLong == other.bootLong &&
           powerShort == other.powerShort;
  }

  bool read(const char *frame) {
    if (strlen(frame) != 5) return false;
    Action values[5];
    for (uint8_t index = 0; index < 5; ++index) {
      if (frame[index] < '0' ||
          frame[index] > '0' + static_cast<uint8_t>(Action::Usage)) return false;
      values[index] = static_cast<Action>(frame[index] - '0');
    }
    *this = {values[0], values[1], values[2], values[3], values[4]};
    return true;
  }
};
