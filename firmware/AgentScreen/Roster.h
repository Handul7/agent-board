#pragma once

#include <cstddef>
#include <cstdint>

class Roster {
 public:
  static constexpr uint8_t kCapacity = 7;
  // Ten decimal digits, two colons, a status digit, a portrait digit and a separator.
  static constexpr size_t kFrameSize = kCapacity * 15 + 1;

  struct Card {
    uint32_t badge;
    uint8_t status;
    uint8_t portrait;
  };

  bool replace(const char *frame) {
    Card incoming[kCapacity] = {};
    uint8_t count = 0;
    const uint32_t preferred = selected().badge;
    uint8_t selectedIndex = 0;
    uint32_t priorityBadge = 0;
    uint8_t priorityIndex = 0;
    while (*frame) {
      if (count == kCapacity || *frame < '1' || *frame > '9') return false;
      uint32_t badge = 0;
      do {
        const uint32_t digit = *frame++ - '0';
        if (badge > (UINT32_MAX - digit) / 10) return false;
        badge = badge * 10 + digit;
      } while (*frame >= '0' && *frame <= '9');
      if (*frame != ':') return false;
      ++frame;
      const char state = *frame++;
      const bool priority = state == 'P';
      if (priority) {
        if (priorityBadge) return false;
        priorityBadge = badge;
        priorityIndex = count;
      } else if (state < '1' || state > '4') {
        return false;
      }
      const uint8_t status = priority ? 2 : static_cast<uint8_t>(state - '1');
      uint8_t portrait = static_cast<uint8_t>((badge - 1) % kCapacity);
      if (*frame == ':') {
        ++frame;
        if (*frame < '1' || *frame > '0' + kCapacity) return false;
        portrait = static_cast<uint8_t>(*frame++ - '1');
      }
      for (uint8_t i = 0; i < count; ++i) {
        if (incoming[i].badge == badge) return false;
      }
      if (badge == preferred) selectedIndex = count;
      incoming[count++] = {badge, status, portrait};
      if (!*frame) break;
      if (*frame++ != ',' || !*frame) return false;
    }

    count_ = count;
    selected_ = priorityBadge && priorityBadge != priorityBadge_ ? priorityIndex : selectedIndex;
    priorityBadge_ = priorityBadge;
    for (uint8_t i = 0; i < count_; ++i) cards_[i] = incoming[i];
    return true;
  }

  void next() {
    if (count_) selected_ = (selected_ + 1) % count_;
  }

  void previous() {
    if (count_) selected_ = (selected_ + count_ - 1) % count_;
  }

  void first() { selected_ = 0; }

  // The card with this status after 'badge' when advancing, otherwise 'badge' itself.
  // Falls back to the first match, or to an empty card when no chat has the status.
  Card turn(uint8_t status, uint32_t badge, bool advance) const {
    int first = -1, current = -1, after = -1;
    for (int i = 0; i < count_; ++i) {
      if (cards_[i].status != status) continue;
      if (first < 0) first = i;
      if (current >= 0 && after < 0) after = i;
      if (cards_[i].badge == badge) current = i;
    }
    if (first < 0) return {0, status, kCapacity - 1};
    if (current < 0) return cards_[first];
    if (!advance) return cards_[current];
    return cards_[after >= 0 ? after : first];
  }

  Card selected() const { return count_ ? cards_[selected_] : Card{0, 0, kCapacity - 1}; }
  Card card(uint8_t index) const { return cards_[index]; }
  uint8_t count() const { return count_; }
  uint8_t index() const { return selected_; }
  uint32_t priority() const { return priorityBadge_; }

 private:
  Card cards_[kCapacity] = {};
  uint8_t count_ = 0;
  uint8_t selected_ = 0;
  uint32_t priorityBadge_ = 0;
};
