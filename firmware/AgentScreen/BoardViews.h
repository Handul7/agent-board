#pragma once

#include <cstdint>
#include <cstring>

enum class BoardView : uint8_t { Home, Agent, Alerts, Connection, Wifi, Pairing, Focus };

inline const char *viewName(BoardView view) {
  // Older hosts understand the focused layout as a home screen.
  constexpr const char *names[] = {"home", "agent", "alerts", "connection", "wifi", "pairing", "home"};
  return names[static_cast<uint8_t>(view)];
}

struct BoardOverview {
  static constexpr uint8_t kProviders = 7;
  struct Provider {
    uint32_t badge = 0;
    char name[17] = {};
  };

  uint16_t working = 0;
  uint16_t ready = 0;
  uint16_t attention = 0;
  uint16_t complete = 0;
  bool available = false;
  Provider providers[kProviders];

  const char *provider(uint32_t badge) const {
    for (const auto &item : providers) {
      if (item.badge && badge == item.badge) return item.name;
    }
    return "";
  }

  bool operator==(const BoardOverview &other) const {
    if (working != other.working || ready != other.ready || attention != other.attention ||
        complete != other.complete || available != other.available) return false;
    for (uint8_t i = 0; i < kProviders; ++i) {
      if (providers[i].badge != other.providers[i].badge ||
          strcmp(providers[i].name, other.providers[i].name) != 0) return false;
    }
    return true;
  }

  static bool readUnsigned(const char *&text, uint32_t limit, uint32_t &out) {
    if (*text < '0' || *text > '9') return false;
    out = 0;
    do {
      const uint32_t digit = *text++ - '0';
      if (out > limit / 10 || (out == limit / 10 && digit > limit % 10)) return false;
      out = out * 10 + digit;
    } while (*text >= '0' && *text <= '9');
    return true;
  }

  bool read(const char *frame) {
    BoardOverview next;
    uint16_t *counts[] = {&next.working, &next.ready, &next.attention, &next.complete};
    for (auto count : counts) {
      uint32_t value;
      if (!readUnsigned(frame, UINT16_MAX, value)) return false;
      *count = static_cast<uint16_t>(value);
      if (count != counts[3] && *frame++ != ',') return false;
    }
    if (*frame) {
      if (*frame++ != ';' || !*frame) return false;
      for (auto &item : next.providers) {
        if (!readUnsigned(frame, UINT32_MAX, item.badge) || !item.badge || *frame++ != ':')
          return false;
        for (const auto &previous : next.providers) {
          if (&previous == &item) break;
          if (previous.badge == item.badge) return false;
        }
        uint8_t length = 0;
        for (; *frame && *frame != ','; ++frame) {
          const char letter = *frame;
          const bool allowed = (letter >= 'a' && letter <= 'z') || (letter >= 'A' && letter <= 'Z') ||
                               (letter >= '0' && letter <= '9') || letter == ' ' || letter == '-';
          if (!allowed || length == sizeof(item.name) - 1) return false;
          item.name[length++] = letter;
        }
        if (!length) return false;
        if (!*frame) break;
        if (!*++frame) return false;
      }
      if (*frame) return false;
    }
    next.available = true;
    *this = next;
    return true;
  }
};

// Lights a dark screen once more for an approval that is still waiting after five minutes.
struct ApprovalReminder {
  static constexpr uint32_t kDelayMs = 5 * 60000;
  uint32_t since = 0;
  bool armed = false;

  void start(uint32_t now) {
    since = now;
    armed = true;
  }

  void cancel() { armed = false; }

  // Without a link the pending count is unknown, so the reminder waits for the next connection.
  bool due(uint32_t now, bool dark, bool linked, bool pending) {
    if (!armed || now - since < kDelayMs || !linked) return false;
    if (!pending) armed = false;
    if (!pending || !dark) return false;
    armed = false;
    return true;
  }
};
