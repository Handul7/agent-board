#pragma once

#include <cstdint>

class Print;

namespace nearby {
struct LivePacket {
  char *frames;
  char revision[33];
};
bool takeLive(LivePacket &packet);
void confirmLive(const char *revision);
bool liveConnected();
void reportLive(uint32_t selected, uint8_t view, bool screenOn, uint8_t brightness,
                bool clockReady, uint8_t rotation, uint64_t rotationRevision, bool usb);
bool start();
bool startWifi();
bool wifiSetupActive();
void startScan();
void printScan(Print &output);
constexpr unsigned kWifiPacketSize = 512;
bool takeWifi(char (&packet)[kWifiPacketSize]);
void wifiSaved(bool saved);
void stop();
void update(uint32_t now);
uint32_t passkey();
uint8_t state();
void report(bool screenOn, uint8_t brightness, bool clockReady);
}
