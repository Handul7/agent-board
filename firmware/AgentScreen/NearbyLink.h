#pragma once

#include <cstdint>

class Print;

namespace nearby {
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
