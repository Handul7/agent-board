#include "RemoteLink.h"

#include <HTTPClient.h>
#include <NetworkClientSecure.h>
#include <Preferences.h>
#include <Update.h>
#include <WebServer.h>
#include <WiFi.h>
#include <atomic>
#include <esp_heap_caps.h>
#include <esp_random.h>
#include <esp_sntp.h>
#include <esp_system.h>
#include <esp_wifi.h>
#include <mbedtls/base64.h>
#include <mbedtls/platform.h>
#include <time.h>

#include "FunnelRoots.h"

namespace remote {
namespace {
// Seven chat titles, two recent alerts, and seven optional user portraits.
constexpr size_t kMaxSnapshot = 105000;
constexpr uint32_t kPollMs = 3500;
constexpr char kNamespace[] = "codex-screen";

void *tlsCalloc(size_t count, size_t size) {
  // Keep TLS record buffers out of the internal heap used by the AMOLED driver.
  void *memory = heap_caps_calloc(count, size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  return memory ? memory : heap_caps_calloc(count, size, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
}
struct Settings {
  char ssid[33];
  char password[65];
  char url[225];
  char token[65];
};

Settings settings{};
QueueHandle_t incoming = nullptr;
portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
bool usbActive = false;
char applied[35] = {};
uint32_t selection = 0;
std::atomic<bool> provisioning{false};
std::atomic<bool> associated{false};
std::atomic<bool> networkTime{false};
std::atomic<uint16_t> disconnectReason{0};
std::atomic<int> httpStatus{0};
std::atomic<uint16_t> lastWifiReason{0};
std::atomic<uint32_t> wifiDisconnects{0};
uint32_t bootId = 0;
// MD5 of the last image installed over Wi-Fi ("-" before the first update), the image the
// host is offering, and one that failed since boot so it is not retried in a loop.
char installedFirmware[33] = "-";
char offeredFirmware[33] = {};
char failedFirmware[33] = {};
size_t offeredSize = 0;
std::atomic<uint8_t> updating{0};
unsigned resetReason = 0;
std::atomic<uint32_t> requestFailures{0};
std::atomic<int> lastRequestError{0};
std::atomic<int> lastTlsError{0};
std::atomic<uint32_t> pollCount{0};
std::atomic<uint32_t> tlsHandshakes{0};
uint32_t screenReport = 55U << 1;
uint64_t screenRotationRevision = 0;
std::atomic<BoardView> currentView{BoardView::Home};
WebServer portal(IPAddress(192, 168, 4, 1), 80);
char accessName[24] = {};
char accessPassword[13] = {};
uint32_t portalStarted = 0;
uint32_t rebootAt = 0;

constexpr char kSetupPage[] = R"HTML(<!doctype html><html lang="ko">
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>보드 Wi-Fi 설정</title>
<style>body{max-width:28rem;margin:3rem auto;padding:0 1rem;font:1rem system-ui;color:#1b2440}label,input,button{display:block;width:100%;box-sizing:border-box}input{margin:.35rem 0 1.3rem;padding:.75rem;border:1px solid #9ba7c2;border-radius:.5rem;font:inherit}button{padding:.75rem;background:#2c4ec6;color:white;border:0;border-radius:.5rem;font:inherit}</style>
<h1>보드 Wi-Fi 설정</h1><p>보드가 접속할 2.4 GHz 네트워크를 입력하세요.</p>
<form method="post" action="/wifi"><label>Wi-Fi 이름<input name="ssid" required maxlength="32"></label>
<label>Wi-Fi 비밀번호<input name="password" maxlength="64" type="password"></label>
<button>저장 후 연결</button></form></html>)HTML";

bool decode(const char *encoded, char *destination, size_t capacity) {
  size_t length = 0;
  if (mbedtls_base64_decode(reinterpret_cast<uint8_t *>(destination), capacity - 1, &length,
                            reinterpret_cast<const uint8_t *>(encoded), strlen(encoded)) != 0 ||
      memchr(destination, 0, length)) return false;
  destination[length] = '\0';
  return true;
}

bool isHex(const char *value, size_t length) {
  for (size_t i = 0; i < length; ++i) {
    if (!((value[i] >= '0' && value[i] <= '9') || (value[i] >= 'a' && value[i] <= 'f'))) return false;
  }
  return true;
}

bool valid(const Settings &value) {
  return value.ssid[0] && strncmp(value.url, "https://", 8) == 0 &&
         strstr(value.url, ".ts.net/v1/board/") &&
         strlen(value.token) == 64 && isHex(value.token, 64);
}

void saveNetwork() {
  const String ssid = portal.arg("ssid");
  const String password = portal.arg("password");
  Settings next = settings;
  if (!ssid.length() || ssid.length() >= sizeof(next.ssid) || password.length() >= sizeof(next.password) ||
      strlen(ssid.c_str()) != ssid.length() || strlen(password.c_str()) != password.length()) {
    portal.send(400, "text/plain; charset=utf-8", "Wi-Fi 이름이나 비밀번호의 길이를 확인하세요.");
    return;
  }
  strlcpy(next.ssid, ssid.c_str(), sizeof(next.ssid));
  strlcpy(next.password, password.c_str(), sizeof(next.password));
  Preferences values;
  if (!values.begin(kNamespace, false) || values.putBytes("wifi", &next, sizeof(next)) != sizeof(next)) {
    portal.send(500, "text/plain; charset=utf-8", "설정을 저장할 수 없습니다.");
    return;
  }
  portal.send(200, "text/plain; charset=utf-8", "저장했습니다. 보드가 다시 시작되고 새 Wi-Fi로 연결합니다.");
  rebootAt = millis();
}

class Buffer : public Stream {
 public:
  explicit Buffer(char *data) : data_(data) {}
  size_t size() const { return used_; }
  bool ended() const { return used_ && data_[used_ - 1] == '\n'; }
  size_t write(uint8_t byte) override { return write(&byte, 1); }
  size_t write(const uint8_t *data, size_t length) override {
    if (length > kMaxSnapshot - used_) return 0;
    memcpy(data_ + used_, data, length);
    used_ += length;
    data_[used_] = '\0';
    return length;
  }
  int available() override { return 0; }
  int read() override { return -1; }
  int peek() override { return -1; }
  void flush() override {}
 private:
  char *data_;
  size_t used_ = 0;
};

// One TLS session is kept open across polls. A fresh handshake every 3.5 s costs
// noticeable CPU and PSRAM bandwidth that the display loop shares.
NetworkClientSecure tls;
HTTPClient request;

// Ends a request, keeping the connection only when its response was read in full.
struct RequestScope {
  bool complete = false;
  ~RequestScope() {
    request.end();
    if (!complete) tls.stop();
  }
};

void poll(const char *previous, uint32_t selected) {
  static bool configured = false;
  if (!configured) {
    tls.setCACert(kFunnelRoots);
    tls.setHandshakeTimeout(5);
    request.setReuse(true);
    request.setConnectTimeout(4500);
    request.setTimeout(4500);
    configured = true;
  }
  ++pollCount;
  RequestScope scope;
  int status = HTTPC_ERROR_CONNECTION_REFUSED;
  for (int attempt = 0; attempt < 2; ++attempt) {
  const bool reused = tls.connected();
  if (!reused) ++tlsHandshakes;
  if (!request.begin(tls, settings.url)) return;
  const char *headers[] = {"ETag", "X-Firmware"};
  request.collectHeaders(headers, 2);
  request.addHeader("X-Board-Firmware", installedFirmware);
  request.addHeader("X-Board-Build", __DATE__ " " __TIME__);
  char netHeader[64];
  snprintf(netHeader, sizeof(netHeader), "%lu,%lu,%lu,%lu",
           static_cast<unsigned long>(pollCount.load()), static_cast<unsigned long>(tlsHandshakes.load()),
           static_cast<unsigned long>(millis() / 1000),
           static_cast<unsigned long>(heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) / 1024));
  request.addHeader("X-Board-Net", netHeader);
  request.addHeader("Authorization", String("Bearer ") + settings.token);
  request.addHeader("X-Board-Buttons", "4");
  request.addHeader("X-Board-Touch", "5");
  request.addHeader("X-Board-Priority", "1");
  char linkHeader[80];
  snprintf(linkHeader, sizeof(linkHeader), "%08lx,%u,%lu,%u,%lu,%d,%d",
           static_cast<unsigned long>(bootId), resetReason,
           static_cast<unsigned long>(wifiDisconnects.load()), unsigned(lastWifiReason.load()),
           static_cast<unsigned long>(requestFailures.load()), lastRequestError.load(), lastTlsError.load());
  request.addHeader("X-Board-Link", linkHeader);
  request.addHeader("X-Board-Views", "1");
  request.addHeader("X-Board-View-Hints", "1");
  request.addHeader("X-Board-Usage", "2");
  const auto view = currentView.load();
  request.addHeader("X-Board-View", viewName(view));
  if (view == BoardView::Focus) request.addHeader("X-Board-Focus", "1");
  request.addHeader("X-Board-Display-Version", "4");
  portENTER_CRITICAL(&lock);
  const uint32_t screen = screenReport;
  const uint64_t rotationRevision = screenRotationRevision;
  portEXIT_CRITICAL(&lock);
  char screenHeader[40];
  snprintf(screenHeader, sizeof(screenHeader), "%u,%u,%u,%u,%u,%llu",
           unsigned(screen & 1), unsigned((screen >> 1) & 127),
           unsigned((screen >> 8) & 1), unsigned((screen >> 9) & 3), unsigned((screen >> 11) & 3),
           static_cast<unsigned long long>(rotationRevision));
  request.addHeader("X-Board-Display", screenHeader);
  request.addHeader("X-Board-Selected", String(selected));
  request.addHeader("X-Board-Rssi", String(WiFi.RSSI()));
  if (*previous) request.addHeader("If-None-Match", previous);
  status = request.GET();
  // The host may have closed a kept-alive connection while it sat idle. That fails at
  // once, so retry on a fresh connection instead of waiting for the next poll.
  if (status < 0 && reused && attempt == 0) {
    request.end();
    tls.stop();
    continue;
  }
  break;
  }
  httpStatus.store(status);
  if (status != 200 && status != 304) {
    ++requestFailures;
    lastRequestError = status;
    char description[80];
    lastTlsError = status < 0 ? tls.lastError(description, sizeof(description)) : 0;
  }
  const String offer = request.header("X-Firmware");
  if ((status == 200 || status == 304) && offer.length() > 33 && offer[32] == ',' && isHex(offer.c_str(), 32) &&
      strncmp(offer.c_str(), installedFirmware, 32) != 0 && strncmp(offer.c_str(), failedFirmware, 32) != 0) {
    const long size = atol(offer.c_str() + 33);
    if (size > 0) {
      memcpy(offeredFirmware, offer.c_str(), 32);
      offeredFirmware[32] = '\0';
      offeredSize = static_cast<size_t>(size);
    }
  }
  if (status == 304 || request.getSize() == 0) scope.complete = true;
  const String revision = request.header("ETag");
  if (revision.length() != 34 || revision[0] != '"' || revision[33] != '"' ||
      !isHex(revision.c_str() + 1, 32)) return;

  Packet packet{};
  strlcpy(packet.revision, revision.c_str(), sizeof(packet.revision));
  if (status == 304 && strcmp(previous, packet.revision) == 0) {
    xQueueSend(incoming, &packet, 0);
  } else if (status == 200 && (request.getSize() == -1 ||
                             (request.getSize() > 0 && request.getSize() <= kMaxSnapshot))) {
    packet.frames = static_cast<char *>(heap_caps_malloc(kMaxSnapshot + 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (!packet.frames) return;
    Buffer result(packet.frames);
    const int read = request.writeToStream(&result);
    const bool whole = read > 0 && static_cast<size_t>(read) == result.size() && result.ended() &&
                       (request.getSize() < 0 || read == request.getSize());
    scope.complete = whole && request.getSize() >= 0;
    if (!whole || xQueueSend(incoming, &packet, 0) != pdTRUE) free(packet.frames);
  }
}

// Download the offered image over the same authenticated HTTPS route, verify its size and
// MD5, and restart into it. A failure leaves the running firmware untouched.
void installUpdate() {
  char md5[33];
  memcpy(md5, offeredFirmware, sizeof(md5));
  const size_t size = offeredSize;
  offeredFirmware[0] = '\0';
  updating.store(1);
  tls.stop();  // Free the polling session's buffers for the download.
  bool installed = false;
  {
    NetworkClientSecure download;
    download.setCACert(kFunnelRoots);
    download.setHandshakeTimeout(5);
    HTTPClient fetch;
    fetch.setConnectTimeout(4500);
    fetch.setTimeout(8000);
    if (fetch.begin(download, String(settings.url) + "/firmware")) {
      fetch.addHeader("Authorization", String("Bearer ") + settings.token);
      if (fetch.GET() == 200 && fetch.getSize() > 0 && static_cast<size_t>(fetch.getSize()) == size &&
          Update.begin(size) && Update.setMD5(md5)) {
        installed = Update.writeStream(*fetch.getStreamPtr()) == size && Update.end();
        if (!installed) Update.abort();
      }
      fetch.end();
    }
  }
  if (installed) {
    Preferences values;
    if (values.begin(kNamespace, false)) values.putString("fw-md5", md5);
    values.end();
    updating.store(2);
    delay(1500);
    ESP.restart();
  }
  memcpy(failedFirmware, md5, sizeof(failedFirmware));
  ++requestFailures;
  updating.store(0);
}

void worker(void *) {
  WiFi.onEvent([](arduino_event_id_t event, arduino_event_info_t info) {
    if (event == ARDUINO_EVENT_WIFI_STA_CONNECTED) {
      disconnectReason.store(0);
      associated.store(true);
    } else if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
      const auto reason = info.wifi_sta_disconnected.reason;
      disconnectReason.store(reason);
      associated.store(false);
      if (!provisioning.load()) {
        lastWifiReason.store(reason);
        wifiDisconnects.fetch_add(1);
      }
    }
  });
  sntp_set_time_sync_notification_cb([](timeval *) { networkTime.store(true); });
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(settings.ssid, settings.password);
  configTzTime("UTC0", "time.apple.com", "time.cloudflare.com");
  for (;;) {
    char previous[35];
    bool usb;
    uint32_t selected;
    portENTER_CRITICAL(&lock);
    memcpy(previous, applied, sizeof(previous));
    usb = usbActive;
    selected = selection;
    portEXIT_CRITICAL(&lock);

    if (!usb && !provisioning.load() && uxQueueMessagesWaiting(incoming) == 0 &&
        WiFi.status() == WL_CONNECTED && time(nullptr) > 1700000000)
      poll(previous, selected);
    if (offeredFirmware[0]) {
      portENTER_CRITICAL(&lock);
      usb = usbActive;
      portEXIT_CRITICAL(&lock);
      if (usb) offeredFirmware[0] = '\0';
      else installUpdate();
    }
    delay(kPollMs);
  }
}
}

bool save(char *frame) {
  Preferences values;
  if (!values.begin(kNamespace, false)) return false;
  if (strcmp(frame, "-") == 0) {
    provisioning.store(true);
    // Older firmware also copied station credentials into the ESP-IDF Wi-Fi store.
    bool erased = WiFi.mode(WIFI_STA) && esp_wifi_set_storage(WIFI_STORAGE_FLASH) == ESP_OK;
    if (erased) {
      WiFi.setAutoReconnect(false);
      wifi_config_t empty{}, verified{};
      erased = WiFi.disconnect(false, false) &&
               esp_wifi_set_config(WIFI_IF_STA, &empty) == ESP_OK &&
               esp_wifi_get_config(WIFI_IF_STA, &verified) == ESP_OK &&
               !verified.sta.ssid[0] && !verified.sta.password[0];
      esp_wifi_set_storage(WIFI_STORAGE_RAM);
    }
    if (erased && values.isKey("wifi")) erased = values.remove("wifi");
    if (!erased) {
      WiFi.setAutoReconnect(true);
      provisioning.store(false);
    }
    return erased && !values.isKey("wifi");
  }
  if (strncmp(frame, "URL,", 4) == 0) {
    // Change hosts without exporting or replacing saved Wi-Fi credentials.
    Settings next{};
    if (values.getBytes("wifi", &next, sizeof(next)) != sizeof(next)) return false;
    next.ssid[sizeof(next.ssid) - 1] = '\0';
    next.password[sizeof(next.password) - 1] = '\0';
    next.token[sizeof(next.token) - 1] = '\0';
    if (!decode(frame + 4, next.url, sizeof(next.url))) return false;
    return valid(next) && values.putBytes("wifi", &next, sizeof(next)) == sizeof(next);
  }
  if (strncmp(frame, "TOKEN,", 6) == 0) {
    // Replace a rotated host token without exporting or replacing saved Wi-Fi credentials.
    Settings next{};
    if (values.getBytes("wifi", &next, sizeof(next)) != sizeof(next)) return false;
    next.ssid[sizeof(next.ssid) - 1] = '\0';
    next.password[sizeof(next.password) - 1] = '\0';
    next.url[sizeof(next.url) - 1] = '\0';
    const char *token = frame + 6;
    if (strlen(token) != 64 || !isHex(token, 64)) return false;
    strlcpy(next.token, token, sizeof(next.token));
    return valid(next) && values.putBytes("wifi", &next, sizeof(next)) == sizeof(next);
  }
  char *fields[4] = {frame};
  for (size_t i = 1; i < 4; ++i) {
    char *separator = strchr(fields[i - 1], ',');
    if (!separator) return false;
    *separator = '\0';
    fields[i] = separator + 1;
  }
  Settings next{};
  if (!decode(fields[0], next.ssid, sizeof(next.ssid)) ||
      !decode(fields[1], next.password, sizeof(next.password)) ||
      !decode(fields[2], next.url, sizeof(next.url)) || strlen(fields[3]) != 64) return false;
  strlcpy(next.token, fields[3], sizeof(next.token));
  return valid(next) && values.putBytes("wifi", &next, sizeof(next)) == sizeof(next);
}

bool begin() {
  WiFi.persistent(false);
  Preferences values;
  if (!values.begin(kNamespace, true) ||
      values.getBytes("wifi", &settings, sizeof(settings)) != sizeof(settings)) return false;
  settings.ssid[sizeof(settings.ssid) - 1] = '\0';
  settings.password[sizeof(settings.password) - 1] = '\0';
  settings.url[sizeof(settings.url) - 1] = '\0';
  settings.token[sizeof(settings.token) - 1] = '\0';
  if (!valid(settings)) return false;
  values.getString("fw-md5", installedFirmware, sizeof(installedFirmware));
  if (strlen(installedFirmware) != 32 || !isHex(installedFirmware, 32)) strlcpy(installedFirmware, "-", sizeof(installedFirmware));
  // Install once, before Wi-Fi authentication and the HTTPS worker use Mbed TLS.
  if (psramFound()) mbedtls_platform_set_calloc_free(tlsCalloc, heap_caps_free);
  bootId = esp_random();
  resetReason = static_cast<unsigned>(esp_reset_reason());
  incoming = xQueueCreate(1, sizeof(Packet));
  if (!incoming) return false;
  if (xTaskCreate(worker, "screen-https", 10000, nullptr, 1, nullptr) == pdPASS) return true;
  vQueueDelete(incoming);
  incoming = nullptr;
  return false;
}

LinkStatus linkStatus() {
  return {httpStatus.load(), disconnectReason.load(), associated.load(),
          incoming && WiFi.status() == WL_CONNECTED, networkTime.load()};
}

uint8_t updateState() { return updating.load(); }
const char *installedUpdate() { return installedFirmware; }

void printDiagnostics(Print &output) {
  output.printf("NET CHECK http=%d tls=%d failures=%lu polls=%lu handshakes=%lu heap=%lu largest=%lu ip=%s dns=%s\n",
    httpStatus.load(), lastTlsError.load(), static_cast<unsigned long>(requestFailures.load()),
    static_cast<unsigned long>(pollCount.load()), static_cast<unsigned long>(tlsHandshakes.load()),
    static_cast<unsigned long>(heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT)),
    static_cast<unsigned long>(heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT)),
    WiFi.localIP().toString().c_str(), WiFi.dnsIP().toString().c_str());
}

void watchUsb(bool active) {
  if (!incoming) return;
  portENTER_CRITICAL(&lock);
  usbActive = active;
  if (active) {
    applied[0] = '\0';
    selection = 0;
  }
  portEXIT_CRITICAL(&lock);
}

bool receive(Packet &packet) {
  return incoming && xQueueReceive(incoming, &packet, 0) == pdTRUE;
}

void confirm(const char *revision, uint32_t selected) {
  portENTER_CRITICAL(&lock);
  strlcpy(applied, revision, sizeof(applied));
  selection = selected;
  portEXIT_CRITICAL(&lock);
}

void select(uint32_t badge) {
  portENTER_CRITICAL(&lock);
  selection = badge;
  portEXIT_CRITICAL(&lock);
}

void reportScreen(bool on, uint8_t brightness, bool clockReady, uint8_t pairing, uint8_t rotation,
                  uint64_t rotationRevision) {
  portENTER_CRITICAL(&lock);
  screenReport = uint32_t(on) | (uint32_t(brightness) << 1) |
                 (uint32_t(clockReady) << 8) | (uint32_t(pairing) << 9) | (uint32_t(rotation) << 11);
  screenRotationRevision = rotationRevision;
  portEXIT_CRITICAL(&lock);
}

void reportView(BoardView view) { currentView.store(view); }

bool startPortal() {
  if (!incoming) return false;
  snprintf(accessName, sizeof(accessName), "AgentBoard-%04X", static_cast<unsigned>(esp_random() & 0xFFFF));
  snprintf(accessPassword, sizeof(accessPassword), "%08X", static_cast<unsigned>(esp_random()));
  provisioning.store(true);
  if (!WiFi.mode(WIFI_AP_STA) || !WiFi.softAP(accessName, accessPassword)) {
    provisioning.store(false);
    WiFi.mode(WIFI_STA);
    return false;
  }
  static bool handlersReady = false;
  if (!handlersReady) {
    portal.on("/", HTTP_GET, [] {
      portal.sendHeader("Cache-Control", "no-store");
      portal.send(200, "text/html; charset=utf-8", kSetupPage);
    });
    portal.on("/wifi", HTTP_POST, saveNetwork);
    handlersReady = true;
  }
  portal.begin();
  portalStarted = millis();
  rebootAt = 0;
  return true;
}

bool servicePortal() {
  if (!provisioning.load()) return false;
  portal.handleClient();
  if (rebootAt && millis() - rebootAt >= 700) ESP.restart();
  if (millis() - portalStarted < 180000) return true;
  stopPortal();
  return false;
}

void stopPortal() {
  if (!provisioning.load()) return;
  portal.stop();
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_STA);
  provisioning.store(false);
}

const char *portalName() { return accessName; }
const char *portalPassword() { return accessPassword; }
}
