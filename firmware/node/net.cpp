// SPDX-License-Identifier: MIT
#include "net.h"

#include <HTTPClient.h>
#include <M5Unified.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <esp_sntp.h>
#include <sys/time.h>
#include <time.h>

#include "ca_certs.h"
#include "config.h"

#if __has_include("secrets.h")
#include "secrets.h"
#define HS_HAVE_SECRETS 1
#else
#include "secrets.example.h"
#define HS_HAVE_SECRETS 0
#endif

namespace node {

namespace {

constexpr time_t kValidAfter = 1767225600;  // 2026-01-01T00:00:00Z
const char* g_timeSource = "none";
bool g_ntpDone = false;
bool g_ntpStarted = false;

}  // namespace

bool netConfigured() { return HS_HAVE_SECRETS && strlen(HS_WIFI_SSID) > 0; }

void netBegin() {
  // Clock first: the RTC keeps UTC across power cycles, so sets recorded
  // without network still get a wall-clock timestamp.
  if (M5.Rtc.isEnabled()) {
    M5.Rtc.setSystemTimeFromRtc();
    if (time(nullptr) > kValidAfter) g_timeSource = "rtc";
  }
  if (!netConfigured()) return;
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(HS_WIFI_SSID, HS_WIFI_PASSWORD);
}

void netLoop() {
  if (!netConfigured()) return;
  if (WiFi.status() == WL_CONNECTED && !g_ntpStarted) {
    configTime(0, 0, "pool.ntp.org", "time.google.com", "time.cloudflare.com");
    g_ntpStarted = true;
  }
  if (g_ntpStarted && !g_ntpDone && sntp_get_sync_status() == SNTP_SYNC_STATUS_COMPLETED &&
      time(nullptr) > kValidAfter) {
    g_ntpDone = true;
    g_timeSource = "ntp";
    if (M5.Rtc.isEnabled()) {
      const time_t now = time(nullptr);
      struct tm utc;
      gmtime_r(&now, &utc);
      M5.Rtc.setDateTime(&utc);
    }
  }
}

bool netConnected() { return WiFi.status() == WL_CONNECTED; }

int netRssi() { return netConnected() ? WiFi.RSSI() : 0; }

bool netEnsureConnected(uint32_t timeoutMs) {
  if (!netConfigured()) return false;
  if (netConnected()) return true;
  if (WiFi.status() != WL_IDLE_STATUS) WiFi.begin(HS_WIFI_SSID, HS_WIFI_PASSWORD);
  const uint32_t t0 = millis();
  while (!netConnected() && millis() - t0 < timeoutMs) {
    M5.update();
    delay(100);
  }
  return netConnected();
}

bool netTimeValid() { return time(nullptr) > kValidAfter; }

const char* netTimeSource() { return netTimeValid() ? g_timeSource : "none"; }

int64_t netUnixMs() {
  if (!netTimeValid()) return 0;
  struct timeval tv;
  gettimeofday(&tv, nullptr);
  return static_cast<int64_t>(tv.tv_sec) * 1000LL + tv.tv_usec / 1000;
}

int netPost(const char* url, const char* contentType, Stream& body, size_t size, const char* sessionId,
            String* reply) {
  WiFiClientSecure client;
#if HS_TLS_INSECURE_FOR_DEBUG
  client.setInsecure();
#else
  client.setCACert(HS_ROOT_CA_BUNDLE);
#endif
  HTTPClient http;
  http.setTimeout(HS_HTTP_TIMEOUT_MS);
  if (!http.begin(client, url)) return -1000;
  http.addHeader("Content-Type", contentType);
  http.addHeader("x-device-id", HS_DEVICE_ID);
  http.addHeader("x-device-token", HS_DEVICE_TOKEN);
  if (sessionId) http.addHeader("x-session-id", sessionId);
  const int code = http.sendRequest("POST", &body, size);
  if (reply) *reply = http.getString();
  if (code < 0) {
    char tlsError[96] = "";
    client.lastError(tlsError, sizeof(tlsError));
    Serial.printf("[net] POST %s failed: %d %s (TLS: %s)\n", url, code, HTTPClient::errorToString(code).c_str(),
                  tlsError);
  }
  http.end();
  return code;
}

}  // namespace node
