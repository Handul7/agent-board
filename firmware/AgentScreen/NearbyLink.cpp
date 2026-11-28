#include "NearbyLink.h"

#include <Arduino.h>
#include <BLEDevice.h>
#include <BLESecurity.h>
#include <WiFi.h>
#include <array>
#include <mutex>
#include <atomic>
#include <esp_random.h>
#include <freertos/queue.h>

namespace nearby {
namespace {
constexpr char kService[] = "87347a44-f791-4c5b-8d8c-45366063c2a9";
constexpr char kCharacteristic[] = "dd5db409-456d-4c51-ba0d-7767606a9867";
constexpr char kWifiCharacteristic[] = "a32f5a7f-f210-483d-85b8-383154f89f18";
constexpr char kScanCharacteristic[] = "a32f5a7f-f210-483d-85b8-383154f89f19";
constexpr uint32_t kWindowMs = 150000;
std::atomic<bool> windowOpen{false};
std::atomic<bool> authenticated{false};
std::atomic<uint32_t> info{0};
std::atomic<uint32_t> pin{0};
BLEServer *server = nullptr;
BLECharacteristic *statusCharacteristic = nullptr;
uint32_t startedAt = 0;
std::atomic<bool> wifiArmed{false};
std::atomic<uint8_t> wifiStatus{0};
std::atomic<uint32_t> wifiSession{0};
QueueHandle_t wifiQueue = nullptr;
uint32_t wifiStartedAt = 0;

constexpr uint8_t kWifiResults = 16;
enum class ScanStatus : uint8_t { Idle, Running, Ready, Failed };
struct AccessPoint {
  int32_t signal = 0;
  uint8_t size = 0;
  uint8_t secured = 0;
  char name[32]{};
};
std::atomic<ScanStatus> scanStatus{ScanStatus::Idle};
std::atomic<bool> scanRequested{false};
bool scanning = false;
std::mutex scanLock;
std::array<AccessPoint, kWifiResults> scanResults{};
uint8_t scanCount = 0;

void updateScan() {
  if (scanRequested.exchange(false)) {
    if (WiFi.scanNetworks(true) != WIFI_SCAN_RUNNING) {
      scanStatus.store(ScanStatus::Failed);
      return;
    }
    scanning = true;
  }
  if (!scanning) return;
  const int16_t available = WiFi.scanComplete();
  if (available == WIFI_SCAN_RUNNING) return;
  scanning = false;
  if (available < 0) {
    scanStatus.store(ScanStatus::Failed);
    return;
  }
  std::array<AccessPoint, kWifiResults> results{};
  uint8_t count = 0;
  for (uint16_t index = 0; index < available && index < 256; ++index) {
    const String name = WiFi.SSID(index);
    const auto size = name.length();
    if (!size || size > sizeof(AccessPoint::name)) continue;
    const int32_t signal = WiFi.RSSI(index);
    uint8_t found = 0;
    while (found < count && (results[found].size != size ||
           memcmp(results[found].name, name.c_str(), size) != 0)) ++found;
    if (found < count) {
      if (results[found].signal >= signal) continue;
      for (uint8_t i = found; i + 1 < count; ++i) results[i] = results[i + 1];
      --count;
    }
    uint8_t slot = 0;
    while (slot < count && results[slot].signal >= signal) ++slot;
    if (slot == kWifiResults) continue;
    if (count < kWifiResults) ++count;
    for (uint8_t i = count - 1; i > slot; --i) results[i] = results[i - 1];
    auto &entry = results[slot];
    entry.signal = signal;
    entry.size = size;
    entry.secured = WiFi.encryptionType(index) != WIFI_AUTH_OPEN;
    memcpy(entry.name, name.c_str(), size);
  }
  WiFi.scanDelete();
  {
    const std::lock_guard<std::mutex> lock(scanLock);
    scanResults = results;
    scanCount = count;
  }
  scanStatus.store(ScanStatus::Ready);
}

class WifiScan : public BLECharacteristicCallbacks {
 public:
  void onRead(BLECharacteristic *characteristic) override {
    uint8_t data[20]{};
    size_t length = 2;
    if (wifiArmed.load()) {
      const auto status = scanStatus.load();
      data[0] = uint8_t(status);
      if (status == ScanStatus::Ready) {
        const std::lock_guard<std::mutex> lock(scanLock);
        data[1] = scanCount;
        if (index_ < scanCount) {
          const auto &entry = scanResults[index_];
          const uint8_t offset = tail_ ? 18 : 0;
          const uint8_t size = offset >= entry.size ? 0 : min(uint8_t(18), uint8_t(entry.size - offset));
          data[0] = 16;
          data[1] = entry.secured;
          memcpy(data + 2, entry.name + offset, size);
          length += size;
        }
      }
    }
    characteristic->setValue(data, length);
  }

  void onWrite(BLECharacteristic *characteristic) override {
    const String command = characteristic->getValue();
    if (!wifiArmed.load()) return;
    if (command == "scan") {
      index_ = 255;
      startScan();
    } else if (command.length() == 2 && command[0] >= 'A' && command[0] < 'A' + kWifiResults &&
               (command[1] == '0' || command[1] == '1')) {
      index_ = command[0] - 'A';
      tail_ = command[1] == '1';
    }
  }

 private:
  uint8_t index_ = 255;
  bool tail_ = false;
};

class Security : public BLESecurityCallbacks {
 public:
  bool onSecurityRequest() override { return windowOpen.load(); }
  void onPassKeyNotify(uint32_t key) override { pin.store(key); }
#if defined(CONFIG_NIMBLE_ENABLED)
  void onAuthenticationComplete(ble_gap_conn_desc *result) override {
    if (windowOpen.load() && result && result->sec_state.encrypted && result->sec_state.authenticated)
      authenticated.store(true);
  }
#else
  void onAuthenticationComplete(esp_ble_auth_cmpl_t result) override {
    if (windowOpen.load() && result.success) authenticated.store(true);
  }
#endif
};

class Connection : public BLEServerCallbacks {
 public:
  void onDisconnect(BLEServer *) override {
    authenticated.store(false);
    wifiArmed.store(false);
  }
};

class WifiSetup : public BLECharacteristicCallbacks {
 public:
  void onRead(BLECharacteristic *characteristic) override {
    const uint8_t result = wifiArmed.load() ? wifiStatus.load() : 4;
    characteristic->setValue(&result, 1);
  }

  void onWrite(BLECharacteristic *characteristic) override {
    const String chunk = characteristic->getValue();
    onRead(characteristic);
    if (!wifiArmed.load() || !wifiQueue || !chunk.length() ||
        chunk.length() > 20) {
      length_ = 0;
      return;
    }
    const auto session = wifiSession.load();
    if (session != session_) {
      length_ = 0;
      session_ = session;
    }
    if (chunk[0] == '~') {
      if (uxQueueMessagesWaiting(wifiQueue)) return;
      length_ = 1;
      wifiStatus.store(1);
    }
    if (!length_) return;
    for (size_t i = chunk[0] == '~' ? 1 : 0; i < chunk.length(); ++i) {
      const char value = chunk[i];
      if (value == '\n' && i + 1 == chunk.length()) {
        packet_[length_ - 1] = '\0';
        if (length_ < 2 || xQueueSend(wifiQueue, packet_, 0) != pdTRUE) wifiStatus.store(3);
        memset(packet_, 0, sizeof(packet_));
        length_ = 0;
        return;
      }
      if (value < ' ' || value > '~' || value == '~' || length_ >= sizeof(packet_)) {
        memset(packet_, 0, sizeof(packet_));
        length_ = 0;
        wifiStatus.store(3);
        return;
      }
      packet_[length_++ - 1] = value;
    }
  }

 private:
  char packet_[kWifiPacketSize]{};
  size_t length_ = 0;  // zero means no start marker; other values include the marker.
  uint32_t session_ = 0;
};

void publish(uint32_t value) {
  if (!statusCharacteristic) return;
  const uint8_t bytes[] = {1, uint8_t(value & 1), uint8_t((value >> 1) & 127), uint8_t(value >> 8)};
  statusCharacteristic->setValue(bytes, sizeof(bytes));
}

bool initialize() {
  if (server) return true;
#if defined(AGENT_BOARD_ROUND_175) || defined(AGENT_BOARD_ROUND_175C)
  BLEDevice::init("Agent Board Round");
#else
  BLEDevice::init("Agent Board Square");
#endif
  static BLESecurity security;
  security.setCapability(ESP_IO_CAP_OUT);
  security.setAuthenticationMode(true, true, true);
  security.setForceAuthentication(false);
  static Security callbacks;
  BLEDevice::setSecurityCallbacks(&callbacks);

  server = BLEDevice::createServer();
  if (!server) return false;
  static Connection connection;
  server->setCallbacks(&connection);
  server->advertiseOnDisconnect(false);
  auto *service = server->createService(BLEUUID(String(kService)), 16);
  statusCharacteristic = service->createCharacteristic(
    kCharacteristic, BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_READ_ENC |
                       BLECharacteristic::PROPERTY_READ_AUTHEN);
  statusCharacteristic->setAccessPermissions(ESP_GATT_PERM_READ_ENC_MITM);
  auto *wifi = service->createCharacteristic(
    kWifiCharacteristic, BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_WRITE |
      BLECharacteristic::PROPERTY_READ_AUTHEN | BLECharacteristic::PROPERTY_WRITE_AUTHEN);
  wifi->setAccessPermissions(ESP_GATT_PERM_READ_ENC_MITM | ESP_GATT_PERM_WRITE_ENC_MITM);
  static WifiSetup wifiCallbacks;
  wifi->setCallbacks(&wifiCallbacks);
  auto *scan = service->createCharacteristic(
    kScanCharacteristic, BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_WRITE |
      BLECharacteristic::PROPERTY_READ_AUTHEN | BLECharacteristic::PROPERTY_WRITE_AUTHEN);
  scan->setAccessPermissions(ESP_GATT_PERM_READ_ENC_MITM | ESP_GATT_PERM_WRITE_ENC_MITM);
  static WifiScan scanCallbacks;
  scan->setCallbacks(&scanCallbacks);
  const uint8_t waiting = 0;
  wifi->setValue(&waiting, 1);
  publish(info.load());
  service->start();

  auto *advertising = BLEDevice::getAdvertising();
  advertising->addServiceUUID(kService);
  advertising->setScanResponse(true);
  return true;
}
}

bool start() {
  if (!initialize()) return false;
  if (server->getConnectedCount()) return authenticated.load();
  pin.store(100000 + esp_random() % 900000);
  BLESecurity::setPassKey(true, pin.load());
  authenticated.store(false);
  windowOpen.store(true);
  startedAt = millis();
  BLEDevice::startAdvertising();
  return true;
}

bool startWifi() {
  if (!initialize() || server->getConnectedCount()) return false;
  if (!wifiQueue) wifiQueue = xQueueCreate(1, kWifiPacketSize);
  if (!wifiQueue || !start()) return false;
  xQueueReset(wifiQueue);
  wifiStartedAt = millis();
  wifiStatus.store(0);
  wifiSession.fetch_add(1);
  wifiArmed.store(true);
  return true;
}

bool wifiSetupActive() { return wifiArmed.load(); }

void startScan() {
  if (scanStatus.exchange(ScanStatus::Running) != ScanStatus::Running) scanRequested.store(true);
}

void printScan(Print &output) {
  const auto status = scanStatus.load();
  if (status == ScanStatus::Running) {
    output.println("WIFI SCAN BUSY");
  } else if (status != ScanStatus::Ready) {
    output.println("WIFI SCAN FAILED");
  } else {
    const std::lock_guard<std::mutex> lock(scanLock);
    output.printf("WIFI SCAN OK %u\n", unsigned(scanCount));
    constexpr char hex[] = "0123456789abcdef";
    for (uint8_t index = 0; index < scanCount; ++index) {
      const auto &entry = scanResults[index];
      char encoded[2 * sizeof(entry.name) + 1];
      for (uint8_t byte = 0; byte < entry.size; ++byte) {
        const auto value = static_cast<uint8_t>(entry.name[byte]);
        encoded[2 * byte] = hex[value >> 4];
        encoded[2 * byte + 1] = hex[value & 15];
      }
      encoded[2 * entry.size] = '\0';
      output.printf("WIFI AP %u %s\n", unsigned(entry.secured), encoded);
    }
  }
}

bool takeWifi(char (&packet)[kWifiPacketSize]) {
  return wifiQueue && xQueueReceive(wifiQueue, packet, 0) == pdTRUE;
}

void wifiSaved(bool saved) { wifiStatus.store(saved ? 2 : 3); }

void stop() {
  if (!windowOpen.exchange(false)) return;
  BLEDevice::stopAdvertising();
  if (!authenticated.load()) {
    wifiArmed.store(false);
    if (server->getConnectedCount()) server->disconnect(server->getConnId());
  }
}

void update(uint32_t now) {
  if (wifiArmed.load() && now - wifiStartedAt >= kWindowMs) wifiArmed.store(false);
  updateScan();
  if (!windowOpen.load()) return;
  if (authenticated.load() || now - startedAt >= kWindowMs) stop();
}

uint32_t passkey() { return pin.load(); }
uint8_t state() { return authenticated.load() ? 2 : windowOpen.load() ? 1 : 0; }

void report(bool screenOn, uint8_t brightness, bool clockReady) {
  const uint32_t value = uint32_t(screenOn) | (uint32_t(brightness) << 1) | (uint32_t(clockReady) << 8);
  if (info.exchange(value) != value) publish(value);
}
}
