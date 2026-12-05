#pragma once

#include <Arduino.h>

#include "BoardViews.h"

namespace remote {
struct Packet {
  char *frames;
  char revision[35];
};

// State from the station and HTTPS worker, without the stored SSID or credentials.
struct LinkStatus {
  int httpStatus;
  uint16_t disconnectReason;
  bool associated;
  bool hasAddress;
  bool networkTime;
};

bool begin();
LinkStatus linkStatus();
void printDiagnostics(Print &output);
bool save(char *frame);
void watchUsb(bool active);
bool receive(Packet &packet);
void confirm(const char *revision, uint32_t selected);
void select(uint32_t badge);
void reportScreen(bool on, uint8_t brightness, bool clockReady, uint8_t pairing, uint8_t rotation, uint64_t rotationRevision);
void reportView(BoardView view);
bool startPortal();
bool servicePortal();
void stopPortal();
const char *portalName();
const char *portalPassword();
}
