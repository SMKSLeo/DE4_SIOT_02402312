// SPDX-License-Identifier: MIT
// HonestSignal node - application: state machine, screen, sound and the
// upload queue. See node.ino for the overview and docs/protocol.md for how a
// set is run.

#include <Arduino.h>
#include <LittleFS.h>
#include <M5Unified.h>
#include <Preferences.h>
#include <esp_timer.h>
#include <math.h>
#include <stdarg.h>

#if __has_include(<esp_random.h>)
#include <esp_random.h>
#else
#include <esp_system.h>
#endif

#include "config.h"
#include "imu.h"
#include "net.h"
#include "node_app.h"
#include "recorder.h"
#include "session.h"
#include "src/hs_core/cmj_detector.h"
#include "src/hs_core/uuid.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

namespace node {

namespace bmi = hs::bmi270;

namespace {

enum class Mode : uint8_t { Idle, Calibrating, Recording, Error };

Mode g_mode = Mode::Idle;
hs::CmjDetector g_detector;
Recorder g_recorder;
SetData g_set;
bool g_haveSet = false;          // g_set holds the last finished set
bmi::RawFrame g_frames[192];     // one FIFO drain (the FIFO holds at most 170 frames)
Preferences g_prefs;

bool g_imuOk = false;
bool g_fsOk = false;
uint32_t g_lastDrainMs = 0;
uint32_t g_lastUiMs = 0;
uint32_t g_lastActivityMs = 0;
uint32_t g_lastRetryMs = 0;
uint8_t g_infoPage = 0;
bool g_dimmed = false;
char g_uploadStatus[48] = "no upload yet";

// Set in progress
uint32_t g_overflowsAtStart = 0;
int64_t g_lastOverflowFrame = -1;
uint32_t g_calibStartFrame = 0;
uint8_t g_calibAttempts = 0;
double g_cx = 0, g_cy = 0, g_cz = 0, g_cm = 0, g_cmm = 0;
uint32_t g_cn = 0;

// ---------------------------------------------------------------------------
// Screen and sound

void beep(float hz, uint32_t ms) { M5.Speaker.tone(hz, ms); }

void flashScreen() {
  M5.Display.fillScreen(TFT_WHITE);
  delay(120);
  M5.Display.fillScreen(TFT_BLACK);
}

void wake() {
  g_lastActivityMs = millis();
  if (g_dimmed) {
    M5.Display.setBrightness(HS_BRIGHTNESS_ON);
    g_dimmed = false;
  }
}

void text(int x, int y, uint16_t colour, const lgfx::IFont* font, textdatum_t datum, const char* fmt, ...) {
  char buf[64];
  va_list args;
  va_start(args, fmt);
  vsnprintf(buf, sizeof(buf), fmt, args);
  va_end(args);
  auto& d = M5.Display;
  d.setFont(font);
  d.setTextColor(colour, TFT_BLACK);
  d.setTextDatum(datum);
  d.drawString(buf, x, y);
}

void drawStatusBar() {
  auto& d = M5.Display;
  d.fillRect(0, 0, d.width(), 18, TFT_NAVY);
  d.setFont(&fonts::Font2);
  d.setTextColor(TFT_WHITE, TFT_NAVY);
  d.setTextDatum(textdatum_t::top_left);
  char left[40];
  if (netConnected()) {
    snprintf(left, sizeof(left), "WiFi %d  %s", netRssi(), netTimeSource());
  } else {
    snprintf(left, sizeof(left), "no WiFi  %s", netTimeSource());
  }
  d.drawString(left, 4, 1);
  char right[24];
  const long pct = static_cast<long>(M5.Power.getBatteryLevel());
  snprintf(right, sizeof(right), "Q%u  %ld%%", static_cast<unsigned>(queueCount()), pct);
  d.setTextColor(pct >= 0 && pct < HS_LOW_BATTERY_PCT ? TFT_RED : TFT_WHITE, TFT_NAVY);
  d.setTextDatum(textdatum_t::top_right);
  d.drawString(right, d.width() - 4, 1);
}

void drawFooter(const char* hint) {
  auto& d = M5.Display;
  d.fillRect(0, d.height() - 18, d.width(), 18, TFT_DARKGREY);
  d.setFont(&fonts::Font2);
  d.setTextColor(TFT_WHITE, TFT_DARKGREY);
  d.setTextDatum(textdatum_t::top_left);
  d.drawString(hint, 4, d.height() - 17);
}

// Mean and SD of the valid (non-critical) heights of the last set.
void setStats(const SetData& s, int* n, float* mean, float* sd) {
  double sum = 0, sumsq = 0;
  int k = 0;
  for (uint16_t i = 0; i < s.jumpCount; ++i) {
    if (s.jumps[i].critical()) continue;
    sum += s.jumps[i].heightCm;
    sumsq += s.jumps[i].heightCm * s.jumps[i].heightCm;
    ++k;
  }
  *n = k;
  *mean = k ? static_cast<float>(sum / k) : 0.0f;
  *sd = k > 1 ? static_cast<float>(sqrt(fmax(0.0, (sumsq - k * (sum / k) * (sum / k)) / (k - 1)))) : 0.0f;
}

void drawIdle() {
  auto& d = M5.Display;
  d.fillScreen(TFT_BLACK);
  drawStatusBar();
  if (g_infoPage == 0) {
    if (g_haveSet) {
      int n;
      float mean, sd;
      setStats(g_set, &n, &mean, &sd);
      text(4, 24, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "Set %lu: %u jumps, %d valid",
           static_cast<unsigned long>(g_set.seq), g_set.jumpCount, n);
      if (n > 0) {
        text(d.width() / 2, 62, TFT_WHITE, &fonts::Font4, textdatum_t::middle_center, "%.1f cm", mean);
        text(d.width() / 2, 88, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::middle_center, "SD %.1f  CV %.1f%%", sd,
             mean > 0 ? 100.0f * sd / mean : 0.0f);
      }
    } else {
      text(d.width() / 2, 56, TFT_WHITE, &fonts::Font4, textdatum_t::middle_center, "READY");
      text(d.width() / 2, 84, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::middle_center, "%s", HS_DEVICE_ID);
    }
    text(4, 98, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "%.38s", g_uploadStatus);
    drawFooter("KEY1 start set   KEY2 info");
    return;
  }
  // Info pages
  if (g_infoPage == 1) {
    text(4, 24, TFT_WHITE, &fonts::Font2, textdatum_t::top_left, "Network");
    text(4, 44, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "SSID %.24s", HS_WIFI_SSID);
    text(4, 62, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "%s  RSSI %d dBm",
         netConnected() ? "connected" : "offline", netRssi());
    text(4, 80, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "clock: %s", netTimeSource());
  } else if (g_infoPage == 2) {
    text(4, 24, TFT_WHITE, &fonts::Font2, textdatum_t::top_left, "Storage");
    text(4, 44, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "queued %u  rejected %u", queueCount(),
         rejectedCount());
    text(4, 62, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "flash free: %lu kB",
         static_cast<unsigned long>(storageFreeBytes() / 1024));
    text(4, 80, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "raw buffer: %s %lu s",
         g_recorder.available() ? "PSRAM" : "none",
         static_cast<unsigned long>(g_recorder.capacity() / 800));
  } else {
    text(4, 24, TFT_WHITE, &fonts::Font2, textdatum_t::top_left, "Device");
    text(4, 44, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "%s  %s", HS_DEVICE_ID, HS_NODE_VERSION);
    text(4, 62, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "IMU 0x%02X  %s", imuStatus().address,
         g_imuOk ? "ok" : "FAULT");
    text(4, 80, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "last rate: %.2f Hz",
         g_haveSet ? g_set.odrHz : 0.0f);
  }
  drawFooter("KEY2 next page");
}

void drawRecording(bool full) {
  auto& d = M5.Display;
  if (full) {
    d.fillScreen(TFT_BLACK);
    drawStatusBar();
    drawFooter("KEY1 end set  KEY2 void last");
  }
  const float elapsed = static_cast<float>(g_recorder.total()) / bmi::kOdrNominalHz;
  d.fillRect(0, 20, d.width(), d.height() - 40, TFT_BLACK);
  text(4, 22, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "SET %lu   %02d:%02d",
       static_cast<unsigned long>(g_set.seq), static_cast<int>(elapsed) / 60, static_cast<int>(elapsed) % 60);
  if (g_set.jumpCount == 0) {
    text(d.width() / 2, 70, TFT_WHITE, &fonts::Font4, textdatum_t::middle_center, "jump when ready");
    return;
  }
  const hs::JumpResult& j = g_set.jumps[g_set.jumpCount - 1];
  text(4, 44, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::top_left, "J%u", j.index);
  if ((j.flags & hs::kFlagVoided) != 0) {
    text(d.width() / 2, 70, TFT_DARKGREY, &fonts::Font4, textdatum_t::middle_center, "voided");
  } else if (j.critical()) {
    text(d.width() / 2, 70, TFT_YELLOW, &fonts::Font4, textdatum_t::middle_center, "? cm");
  } else {
    text(d.width() / 2, 70, TFT_GREEN, &fonts::Font4, textdatum_t::middle_center, "%.1f cm", j.heightCm);
  }
  if (j.onsetSample >= 0) {
    text(d.width() / 2, 98, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::middle_center, "TTT %.0f ms",
         j.tttS * 1000.0f);
  }
  if (g_recorder.truncated()) {
    text(d.width() - 4, 44, TFT_ORANGE, &fonts::Font2, textdatum_t::top_right, "RAW FULL");
  }
}

void drawMessage(const char* title, const char* line1, const char* line2, uint16_t colour) {
  auto& d = M5.Display;
  d.fillScreen(TFT_BLACK);
  drawStatusBar();
  text(d.width() / 2, 52, colour, &fonts::Font4, textdatum_t::middle_center, "%s", title);
  if (line1) text(d.width() / 2, 82, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::middle_center, "%s", line1);
  if (line2) text(d.width() / 2, 100, TFT_LIGHTGREY, &fonts::Font2, textdatum_t::middle_center, "%s", line2);
}

// ---------------------------------------------------------------------------
// Uploads

// The server refused the content itself (malformed or out-of-range data), as
// opposed to network trouble (negative codes), server faults (5xx) or
// credentials and device set-up (401, 403, 409), which a later retry can fix.
bool permanentRejection(int code) { return code == 400 || code == 413 || code == 422; }

// Uploads the oldest queued set. Returns true when it left the queue
// (accepted, or refused as invalid and set aside), false to retry later.
bool uploadOldest() {
  if (strlen(HS_INGEST_URL) == 0 || strlen(HS_RAW_URL) == 0 || strlen(HS_DEVICE_TOKEN) == 0) {
    snprintf(g_uploadStatus, sizeof(g_uploadStatus), "server not configured");
    return false;
  }
  char uuid[37];
  if (!queueOldest(uuid)) return false;
  if (!netEnsureConnected(HS_WIFI_CONNECT_TIMEOUT_MS)) {
    snprintf(g_uploadStatus, sizeof(g_uploadStatus), "queued: no WiFi");
    return false;
  }
  char jp[64], rp[64];
  queuePaths(uuid, jp, rp);
  File jf = LittleFS.open(jp, "r");
  if (!jf) return false;
  String reply;
  const int code = netPost(HS_INGEST_URL, "application/json", jf, jf.size(), uuid, &reply);
  jf.close();
  if (code < 200 || code >= 300) {
    Serial.printf("[upload] %s refused: HTTP %d %s\n", uuid, code, reply.c_str());
    if (permanentRejection(code)) {
      // Retrying cannot help and would block every set queued behind it.
      queueSetAside(uuid);
      snprintf(g_uploadStatus, sizeof(g_uploadStatus), "set rejected (HTTP %d), kept aside", code);
      return true;
    }
    snprintf(g_uploadStatus, sizeof(g_uploadStatus), "upload failed: HTTP %d", code);
    return false;
  }
  if (LittleFS.exists(rp)) {
    File rf = LittleFS.open(rp, "r");
    if (rf) {
      String rawReply;
      const int rc = netPost(HS_RAW_URL, "application/octet-stream", rf, rf.size(), uuid, &rawReply);
      rf.close();
      if (rc < 200 || rc >= 300) {
        Serial.printf("[upload] %s raw refused: HTTP %d %s\n", uuid, rc, rawReply.c_str());
        if (permanentRejection(rc)) {  // metrics are in; keep the raw file for diagnosis
          queueSetAside(uuid);
          snprintf(g_uploadStatus, sizeof(g_uploadStatus), "raw rejected (HTTP %d), kept aside", rc);
          return true;
        }
        // Metrics are in; raw retried later (the server upserts by session id).
        snprintf(g_uploadStatus, sizeof(g_uploadStatus), "raw upload failed: HTTP %d", rc);
        return false;
      }
    }
  }
  queueRemove(uuid);
  snprintf(g_uploadStatus, sizeof(g_uploadStatus), "uploaded %.8s", uuid);
  Serial.printf("[upload] %s accepted\n", uuid);
  return true;
}

void drainQueue(uint8_t maxSets) {
  for (uint8_t i = 0; i < maxSets && queueCount() > 0; ++i) {
    if (!uploadOldest()) break;
  }
}

// ---------------------------------------------------------------------------
// Set lifecycle

void processFrames(size_t n) {
  for (size_t i = 0; i < n; ++i) {
    g_recorder.push(g_frames[i]);
    if (g_detector.push(g_frames[i])) {
      hs::JumpResult j = g_detector.lastJump();
      if (g_lastOverflowFrame >= 0 && j.onsetSample >= 0 && g_lastOverflowFrame >= j.onsetSample - 800) {
        j.flags |= hs::kFlagFifoOverflow;
      }
      if (g_set.jumpCount < HS_MAX_JUMPS_PER_SET) g_set.jumps[g_set.jumpCount++] = j;
      Serial.printf("[jump] %u flight=%.1f ms h=%.2f cm ttt=%.0f ms peak=%.2f g land=%.2f g flags=0x%04X\n",
                    j.index, j.flightS * 1000.0f, j.heightCm, j.tttS * 1000.0f, j.propulsionPeakG, j.landingPeakG,
                    j.flags);
      beep(j.critical() ? 600.0f : 2200.0f, j.critical() ? 250 : 60);
      if (g_mode == Mode::Recording) drawRecording(false);
    }
  }
}

size_t drainImu() {
  bool overflow = false;
  const size_t n = imuDrain(g_frames, sizeof(g_frames) / sizeof(g_frames[0]), &overflow);
  if (overflow) g_lastOverflowFrame = g_recorder.total();
  return n;
}

void startSet() {
  if (!g_imuOk) {
    beep(500, 400);
    return;
  }
  uint8_t rnd[16];
  for (int i = 0; i < 16; i += 4) {
    const uint32_t r = esp_random();
    memcpy(rnd + i, &r, 4);
  }
  memset(&g_set, 0, sizeof(g_set));
  hs::makeUuidV4(rnd, g_set.uuid);
  hs::uuidToString(g_set.uuid, g_set.uuidStr);
  g_set.seq = g_prefs.getUInt("seq", 0) + 1;
  g_prefs.putUInt("seq", g_set.seq);
  g_set.startUnixMs = netUnixMs();
  strncpy(g_set.timeSource, netTimeSource(), sizeof(g_set.timeSource) - 1);
  g_set.batteryPctStart = static_cast<int>(M5.Power.getBatteryLevel());
  g_haveSet = false;

  g_detector.reset();
  g_detector.setSampleRate(bmi::kOdrNominalHz);
  g_recorder.reset();
  g_overflowsAtStart = imuStatus().overflows;
  g_lastOverflowFrame = -1;
  g_cx = g_cy = g_cz = g_cm = g_cmm = 0;
  g_cn = 0;
  g_calibAttempts = 0;
  g_calibStartFrame = 0;

  imuFlush();
  g_set.startUs = esp_timer_get_time();
  g_set.syncStartFrame = 0;
  beep(2000, 150);  // video sync marker: beep + white flash
  flashScreen();
  g_mode = Mode::Calibrating;
  drawMessage("STAND STILL", "3 s, hands on hips", nullptr, TFT_CYAN);
  Serial.printf("[set] %lu %s started (clock %s)\n", static_cast<unsigned long>(g_set.seq), g_set.uuidStr,
                g_set.timeSource);
}

void finishSet(bool save) {
  const size_t n = drainImu();
  processFrames(n);
  g_set.endUs = esp_timer_get_time();
  g_set.frames = g_recorder.total();
  g_set.syncEndFrame = g_set.frames;
  beep(2000, 100);
  delay(150);
  beep(2000, 100);
  flashScreen();
  const double elapsed = (g_set.endUs - g_set.startUs) / 1e6;
  g_set.fifoOverflows = imuStatus().overflows - g_overflowsAtStart;
  // Frames lost in a FIFO overflow make frames/elapsed read low (788 Hz in one
  // set on 9 Dec), which would lengthen every flight. Measure the rate only on
  // overflow-free sets and otherwise reuse the last clean measurement.
  if (g_set.fifoOverflows == 0 && elapsed > 1.0) {
    g_set.odrHz = static_cast<float>(g_set.frames / elapsed);
    g_prefs.putFloat("odr", g_set.odrHz);
  } else {
    g_set.odrHz = g_prefs.getFloat("odr", HS_ODR_FALLBACK_HZ);
  }
  for (uint16_t i = 0; i < g_set.jumpCount; ++i) g_set.jumps[i].recompute(g_set.odrHz);
  g_set.batteryPctEnd = static_cast<int>(M5.Power.getBatteryLevel());
  g_mode = Mode::Idle;
  g_infoPage = 0;
  if (!save) {
    drawIdle();
    return;
  }
  g_haveSet = true;
  Serial.printf("[set] %lu ended: %u jumps, %.1f s, rate %.3f Hz, overflows %lu\n",
                static_cast<unsigned long>(g_set.seq), g_set.jumpCount, elapsed, g_set.odrHz,
                static_cast<unsigned long>(g_set.fifoOverflows));
  if (g_fsOk && sessionSave(g_set, g_recorder)) {
    snprintf(g_uploadStatus, sizeof(g_uploadStatus), "saved, uploading...");
  } else {
    snprintf(g_uploadStatus, sizeof(g_uploadStatus), "SAVE FAILED - flash full?");
    beep(500, 500);
  }
  drawIdle();
  drainQueue(3);
  drawIdle();
}

// ---------------------------------------------------------------------------
// Mode handlers

void loopCalibrating() {
  if (M5.BtnA.wasPressed()) {  // cancel
    finishSet(false);
    return;
  }
  const size_t n = drainImu();
  for (size_t i = 0; i < n; ++i) {
    const bmi::RawFrame& f = g_frames[i];
    const double x = f.ax / bmi::kAccLsbPerG, y = f.ay / bmi::kAccLsbPerG, z = f.az / bmi::kAccLsbPerG;
    const double m = sqrt(x * x + y * y + z * z);
    g_cx += x;
    g_cy += y;
    g_cz += z;
    g_cm += m;
    g_cmm += m * m;
    ++g_cn;
  }
  processFrames(n);
  if (g_cn < static_cast<uint32_t>(HS_CALIBRATION_SECONDS * bmi::kOdrNominalHz)) return;
  const double mean = g_cm / g_cn;
  const double sd = sqrt(fmax(0.0, (g_cmm - g_cn * mean * mean) / (g_cn - 1)));
  ++g_calibAttempts;
  if (sd > HS_CALIBRATION_SD_MAX_G && g_calibAttempts < 3) {
    beep(700, 200);
    drawMessage("STAY STILL", "restarting the 3 s", nullptr, TFT_YELLOW);
    g_cx = g_cy = g_cz = g_cm = g_cmm = 0;
    g_cn = 0;
    return;
  }
  g_set.gravity[0] = static_cast<float>(g_cx / g_cn);
  g_set.gravity[1] = static_cast<float>(g_cy / g_cn);
  g_set.gravity[2] = static_cast<float>(g_cz / g_cn);
  g_set.calibSdG = static_cast<float>(sd);
  beep(2600, 80);
  g_mode = Mode::Recording;
  drawRecording(true);
  Serial.printf("[set] calibrated: g=(%.3f, %.3f, %.3f) sd=%.4f g\n", g_set.gravity[0], g_set.gravity[1],
                g_set.gravity[2], g_set.calibSdG);
}

void loopRecording() {
  if (M5.BtnA.wasPressed()) {
    finishSet(true);
    return;
  }
  if (M5.BtnB.wasPressed() && g_set.jumpCount > 0) {
    g_set.jumps[g_set.jumpCount - 1].flags |= hs::kFlagVoided;
    beep(500, 80);
    delay(120);
    beep(500, 80);
    drawRecording(false);
  }
  processFrames(drainImu());
  // Running estimate of the sensor's sample rate against the ESP32 clock.
  const double elapsed = (esp_timer_get_time() - g_set.startUs) / 1e6;
  if (elapsed > 5.0) g_detector.setSampleRate(static_cast<float>(g_recorder.total() / elapsed));
  if (millis() - g_lastUiMs > 1000) {
    g_lastUiMs = millis();
    drawRecording(false);
  }
}

void loopIdle() {
  if (M5.BtnA.wasPressed()) {
    wake();
    startSet();
    return;
  }
  if (M5.BtnB.wasPressed()) {
    wake();
    g_infoPage = static_cast<uint8_t>((g_infoPage + 1) % 4);
    drawIdle();
  }
  // Keep the FIFO from overflowing while idle (data discarded).
  if (g_imuOk && millis() - g_lastDrainMs > 100) {
    g_lastDrainMs = millis();
    drainImu();
  }
  if (millis() - g_lastRetryMs > HS_RETRY_INTERVAL_MS) {
    g_lastRetryMs = millis();
    if (queueCount() > 0 && netConnected()) {
      drainQueue(3);
      drawIdle();
    }
  }
  if (millis() - g_lastUiMs > 5000) {
    g_lastUiMs = millis();
    drawStatusBar();
  }
  if (!g_dimmed && millis() - g_lastActivityMs > HS_DIM_AFTER_MS) {
    M5.Display.setBrightness(HS_BRIGHTNESS_DIM);
    g_dimmed = true;
  }
}

void loopError() {
  if (M5.BtnA.wasPressed()) {
    g_imuOk = imuBegin();
    if (g_imuOk) {
      g_mode = Mode::Idle;
      drawIdle();
    }
  }
}

}  // namespace

void setup() {
  auto cfg = M5.config();
  cfg.serial_baudrate = 115200;
  cfg.internal_imu = true;  // M5Unified resets the BMI270 and loads its config blob
  M5.begin(cfg);
  M5.Display.setRotation(1);
  M5.Display.setBrightness(HS_BRIGHTNESS_ON);
  M5.Speaker.begin();
  M5.Speaker.setVolume(HS_SPEAKER_VOLUME);
  drawMessage("HonestSignal", HS_NODE_VERSION, "starting...", TFT_WHITE);

  g_imuOk = imuBegin();
  const bool psram = g_recorder.begin(static_cast<uint32_t>(HS_MAX_SET_SECONDS * bmi::kOdrNominalHz));
  g_fsOk = storageBegin();
  g_prefs.begin("hs-node", false);
  netBegin();
  Serial.printf("\n[node] %s imu=%d addr=0x%02X psram_buffer=%d flash=%d queued=%u\n", HS_NODE_VERSION, g_imuOk,
                imuStatus().address, psram, g_fsOk, queueCount());
  g_lastActivityMs = millis();
  if (!g_imuOk) {
    g_mode = Mode::Error;
    drawMessage("IMU FAULT", "BMI270 not configured", "KEY1 retry", TFT_RED);
    return;
  }
  if (!psram) snprintf(g_uploadStatus, sizeof(g_uploadStatus), "no PSRAM: raw not kept");
  drawIdle();
}

void loop() {
  M5.update();
  netLoop();
  switch (g_mode) {
    case Mode::Idle: loopIdle(); break;
    case Mode::Calibrating: loopCalibrating(); break;
    case Mode::Recording: loopRecording(); break;
    case Mode::Error: loopError(); break;
  }
  delay(g_mode == Mode::Idle ? 10 : 5);
}

}  // namespace node
