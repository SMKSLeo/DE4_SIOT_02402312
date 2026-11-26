// SPDX-License-Identifier: MIT
// HonestSignal self-test - implementation. See selftest.ino for the overview.
// Kept out of the .ino so the Arduino prototype generator does not reorder it.

#include <Arduino.h>
#include <M5Unified.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <esp_timer.h>
#include <math.h>
#include <stdarg.h>
#include <time.h>

#include "bmi270.h"
#include "ca_certs.h"
#include "config.h"

#if __has_include("secrets.h")
#include "secrets.h"
#define HS_HAVE_SECRETS 1
#else
#include "secrets.example.h"
#define HS_HAVE_SECRETS 0
#endif

#include "selftest_app.h"

namespace selftest {

namespace bmi = hs::bmi270;

// ---------------------------------------------------------------------------
// Results

enum class Verdict : uint8_t { NotRun, Pass, Warn, Fail, Skip };

static const char* verdictText(Verdict v) {
  switch (v) {
    case Verdict::Pass: return "PASS";
    case Verdict::Warn: return "WARN";
    case Verdict::Fail: return "FAIL";
    case Verdict::Skip: return "SKIP";
    default: return "----";
  }
}

static uint16_t verdictColour(Verdict v) {
  switch (v) {
    case Verdict::Pass: return TFT_GREEN;
    case Verdict::Warn: return TFT_YELLOW;
    case Verdict::Fail: return TFT_RED;
    case Verdict::Skip: return TFT_LIGHTGREY;
    default: return TFT_DARKGREY;
  }
}

enum Page : uint8_t {
  P_CONFIG,
  P_GRAVITY,
  P_FACES,
  P_RATE,
  P_SHAKE,
  P_WIFI,
  P_UPLOAD,
  P_BATTERY,
  P_SUMMARY,
  P_COUNT
};

struct CheckResult {
  const char* key;    // id in the JSON summary
  const char* title;  // shown in serial logs
  const char* label;  // short name for the summary screen
  Verdict verdict;
  char detail[96];
};

static CheckResult g_results[P_SUMMARY] = {
    {"imu_config", "IMU config", "1 IMU", Verdict::NotRun, ""},
    {"gravity", "Gravity", "2 Gravity", Verdict::NotRun, ""},
    {"six_faces", "Six faces", "3 Faces", Verdict::NotRun, ""},
    {"sample_rate", "Sample rate", "4 Rate", Verdict::NotRun, ""},
    {"shake_clip", "Shake", "5 Shake", Verdict::NotRun, ""},
    {"wifi_ntp", "Wi-Fi + time", "6 Wi-Fi", Verdict::NotRun, ""},
    {"upload", "Upload", "7 Upload", Verdict::NotRun, ""},
    {"battery", "Battery", "8 Battery", Verdict::NotRun, ""},
};

// Values that also go into the JSON summary.
static float g_measuredOdrHz = 0.0f;
static float g_gravityG = 0.0f;
static bool g_fifoOverflowSeen = false;
static int g_rssi = 0;

static void setResult(Page page, Verdict v, const char* fmt, ...) {
  CheckResult& r = g_results[page];
  r.verdict = v;
  va_list args;
  va_start(args, fmt);
  vsnprintf(r.detail, sizeof(r.detail), fmt, args);
  va_end(args);
  Serial.printf("[selftest] %-12s %s  %s\n", r.title, verdictText(v), r.detail);
}

// ---------------------------------------------------------------------------
// Screen and sound

static void beep(bool good) {
  M5.Speaker.tone(good ? 2400.0f : 600.0f, good ? 80 : 300);
}

static void drawHeader(Page page, const char* title) {
  auto& d = M5.Display;
  d.fillScreen(TFT_BLACK);
  d.fillRect(0, 0, d.width(), 20, TFT_NAVY);
  d.setFont(&fonts::Font2);
  d.setTextColor(TFT_WHITE, TFT_NAVY);
  d.setTextDatum(textdatum_t::top_left);
  d.drawString(title, 4, 2);
  char buf[12];
  snprintf(buf, sizeof(buf), "%u/%u", (unsigned)page + 1, (unsigned)P_COUNT);
  d.setTextDatum(textdatum_t::top_right);
  d.drawString(buf, d.width() - 4, 2);
  d.setTextDatum(textdatum_t::top_left);
  d.setTextColor(TFT_WHITE, TFT_BLACK);
}

static void drawFooter(const char* text) {
  auto& d = M5.Display;
  d.fillRect(0, d.height() - 18, d.width(), 18, TFT_DARKGREY);
  d.setFont(&fonts::Font2);
  d.setTextColor(TFT_WHITE, TFT_DARKGREY);
  d.setTextDatum(textdatum_t::top_left);
  d.drawString(text, 4, d.height() - 17);
  d.setTextColor(TFT_WHITE, TFT_BLACK);
}

// Body text, line n (0-based) below the header.
static void line(int n, uint16_t colour, const char* fmt, ...) {
  char buf[64];
  va_list args;
  va_start(args, fmt);
  vsnprintf(buf, sizeof(buf), fmt, args);
  va_end(args);
  auto& d = M5.Display;
  d.setFont(&fonts::Font2);
  d.setTextColor(colour, TFT_BLACK);
  d.setTextDatum(textdatum_t::top_left);
  const int y = 24 + n * 18;
  d.fillRect(0, y, d.width(), 18, TFT_BLACK);
  d.drawString(buf, 4, y);
}

static void showVerdict(Page page) {
  const CheckResult& r = g_results[page];
  auto& d = M5.Display;
  d.fillRect(0, d.height() - 40, d.width(), 22, TFT_BLACK);
  d.setFont(&fonts::Font2);
  d.setTextColor(verdictColour(r.verdict), TFT_BLACK);
  d.setTextDatum(textdatum_t::top_left);
  d.drawString(verdictText(r.verdict), 4, d.height() - 38);
  drawFooter("KEY1 next   KEY2 repeat");
  beep(r.verdict == Verdict::Pass || r.verdict == Verdict::Skip);
}

enum class Action : uint8_t { Next, Repeat };

static Action waitNextOrRepeat() {
  for (;;) {
    M5.update();
    if (M5.BtnA.wasPressed()) return Action::Next;
    if (M5.BtnB.wasPressed()) return Action::Repeat;
    delay(10);
  }
}

static void waitForKey1() {
  for (;;) {
    M5.update();
    if (M5.BtnA.wasPressed()) return;
    delay(10);
  }
}

// ---------------------------------------------------------------------------
// BMI270 over the internal I2C bus

static uint8_t g_imuAddr = 0;
static bool g_imuReady = false;

static bool imuWrite(uint8_t reg, uint8_t value) {
  return M5.In_I2C.writeRegister8(g_imuAddr, reg, value, HS_I2C_FREQ_HZ);
}

static uint8_t imuRead8(uint8_t reg) {
  return M5.In_I2C.readRegister8(g_imuAddr, reg, HS_I2C_FREQ_HZ);
}

static bool imuRead(uint8_t reg, uint8_t* buf, size_t len) {
  return M5.In_I2C.readRegister(g_imuAddr, reg, buf, len, HS_I2C_FREQ_HZ);
}

static bool imuFind() {
  const uint8_t candidates[2] = {bmi::kAddrPrimary, bmi::kAddrSecondary};
  for (uint8_t addr : candidates) {
    if (M5.In_I2C.readRegister8(addr, bmi::REG_CHIP_ID, HS_I2C_FREQ_HZ) == bmi::kChipId) {
      g_imuAddr = addr;
      return true;
    }
  }
  return false;
}

static bool imuConfigure() {
  bool ok = true;
  ok = imuWrite(bmi::REG_PWR_CONF, bmi::PWR_CONF_VALUE) && ok;
  delayMicroseconds(500);  // datasheet: wait 450 us after leaving power-save
  ok = imuWrite(bmi::REG_PWR_CTRL, bmi::PWR_CTRL_VALUE) && ok;
  delay(2);
  ok = imuWrite(bmi::REG_ACC_CONF, bmi::ACC_CONF_VALUE) && ok;
  ok = imuWrite(bmi::REG_ACC_RANGE, bmi::ACC_RANGE_VALUE) && ok;
  ok = imuWrite(bmi::REG_GYR_CONF, bmi::GYR_CONF_VALUE) && ok;
  ok = imuWrite(bmi::REG_GYR_RANGE, bmi::GYR_RANGE_VALUE) && ok;
  ok = imuWrite(bmi::REG_FIFO_DOWNS, bmi::FIFO_DOWNS_VALUE) && ok;
  ok = imuWrite(bmi::REG_FIFO_CONFIG_0, bmi::FIFO_CONFIG_0_VALUE) && ok;
  ok = imuWrite(bmi::REG_FIFO_CONFIG_1, bmi::FIFO_CONFIG_1_VALUE) && ok;
  delay(60);  // gyro start-up and filter settling
  ok = imuWrite(bmi::REG_CMD, bmi::CMD_FIFO_FLUSH) && ok;
  imuRead8(bmi::REG_INT_STATUS_1);  // clear latched status bits
  return ok;
}

static void fifoFlush() {
  imuWrite(bmi::REG_CMD, bmi::CMD_FIFO_FLUSH);
  imuRead8(bmi::REG_INT_STATUS_1);
  delay(2);
}

static constexpr size_t kChunkFrames = 16;

// Reads every complete frame in the FIFO and calls fn(frame) for each.
// Sets *overflow when the FIFO filled up since the previous call.
template <typename Fn>
static size_t fifoDrain(Fn fn, bool* overflow) {
  uint8_t lenBytes[2];
  if (!imuRead(bmi::REG_FIFO_LENGTH_0, lenBytes, 2)) return 0;
  const uint16_t fill = bmi::fifoLength(lenBytes[0], lenBytes[1]);
  const uint8_t status = imuRead8(bmi::REG_INT_STATUS_1);
  if ((status & bmi::INT1_FIFO_FULL) || fill >= bmi::kFifoNearFullBytes) {
    if (overflow) *overflow = true;
  }
  const size_t frames = fill / bmi::kFrameBytes;
  uint8_t buf[kChunkFrames * bmi::kFrameBytes];
  bmi::RawFrame decoded[kChunkFrames];
  size_t done = 0;
  size_t delivered = 0;
  while (done < frames) {
    size_t n = frames - done;
    if (n > kChunkFrames) n = kChunkFrames;
    if (!imuRead(bmi::REG_FIFO_DATA, buf, n * bmi::kFrameBytes)) break;
    const size_t got = bmi::decodeFrames(buf, n * bmi::kFrameBytes, decoded, n);
    for (size_t i = 0; i < got; ++i) fn(decoded[i]);
    delivered += got;
    done += n;
  }
  return delivered;
}

static inline float accG(int16_t raw) { return raw / bmi::kAccLsbPerG; }
static inline float gyrDps(int16_t raw) { return raw / bmi::kGyrLsbPerDps; }

// Running statistics over accelerometer frames.
struct AccStats {
  double sx, sy, sz;   // sums of axis values (g)
  double sm, smm;      // sum and sum of squares of |a| (g)
  uint32_t n;
  void reset() { sx = sy = sz = sm = smm = 0.0; n = 0; }
  void add(const bmi::RawFrame& f) {
    const double x = accG(f.ax), y = accG(f.ay), z = accG(f.az);
    const double m = sqrt(x * x + y * y + z * z);
    sx += x; sy += y; sz += z; sm += m; smm += m * m; ++n;
  }
  double mx() const { return n ? sx / n : 0.0; }
  double my() const { return n ? sy / n : 0.0; }
  double mz() const { return n ? sz / n : 0.0; }
  double meanVectorNorm() const { return sqrt(mx() * mx() + my() * my() + mz() * mz()); }
  double magSd() const {
    if (n < 2) return 0.0;
    const double mean = sm / n;
    const double var = (smm - n * mean * mean) / (n - 1);
    return var > 0 ? sqrt(var) : 0.0;
  }
};

// ---------------------------------------------------------------------------
// 1. IMU configuration

static void checkConfig() {
  drawHeader(P_CONFIG, "1 IMU config");
  if (!imuFind()) {
    g_imuReady = false;
    line(0, TFT_RED, "BMI270 not found (0x68/0x69)");
    setResult(P_CONFIG, Verdict::Fail, "BMI270 not found at 0x68 or 0x69");
    showVerdict(P_CONFIG);
    return;
  }
  const bool wrote = imuConfigure();
  const uint8_t accConf = imuRead8(bmi::REG_ACC_CONF);
  const uint8_t accRange = imuRead8(bmi::REG_ACC_RANGE);
  const uint8_t gyrConf = imuRead8(bmi::REG_GYR_CONF);
  const uint8_t gyrRange = imuRead8(bmi::REG_GYR_RANGE);
  const uint8_t fifoCfg1 = imuRead8(bmi::REG_FIFO_CONFIG_1);
  const uint8_t err = imuRead8(bmi::REG_ERR);
  const uint8_t internal = imuRead8(bmi::REG_INTERNAL_STATUS);

  const bool matches = accConf == bmi::ACC_CONF_VALUE && accRange == bmi::ACC_RANGE_VALUE &&
                       gyrConf == bmi::GYR_CONF_VALUE && gyrRange == bmi::GYR_RANGE_VALUE &&
                       fifoCfg1 == bmi::FIFO_CONFIG_1_VALUE;
  // ERR_REG bit0 fatal, bit6 FIFO error. Bit7 (aux) may be set because
  // M5Unified probes for a magnetometer that the StickS3 does not have.
  const bool errorsClear = (err & 0x41) == 0;
  const bool initOk = (internal & 0x0F) == 0x01;
  g_imuReady = wrote && matches && errorsClear;

  line(0, TFT_WHITE, "addr 0x%02X  init 0x%02X  err 0x%02X", g_imuAddr, internal, err);
  line(1, accConf == bmi::ACC_CONF_VALUE ? TFT_GREEN : TFT_RED, "acc 800 Hz   conf 0x%02X", accConf);
  line(2, accRange == bmi::ACC_RANGE_VALUE ? TFT_GREEN : TFT_RED, "acc +/-16 g  range 0x%02X", accRange);
  line(3, (gyrConf == bmi::GYR_CONF_VALUE && gyrRange == bmi::GYR_RANGE_VALUE) ? TFT_GREEN : TFT_RED,
       "gyr 800 Hz +/-2000  0x%02X/0x%02X", gyrConf, gyrRange);

  Verdict v = Verdict::Fail;
  if (g_imuReady) v = initOk ? Verdict::Pass : Verdict::Warn;
  setResult(P_CONFIG, v, "addr=0x%02X acc=0x%02X/0x%02X gyr=0x%02X/0x%02X fifo=0x%02X err=0x%02X init=0x%02X",
            g_imuAddr, accConf, accRange, gyrConf, gyrRange, fifoCfg1, err, internal);
  showVerdict(P_CONFIG);
}

static bool requireImu(Page page) {
  if (g_imuReady) return true;
  line(0, TFT_RED, "IMU not configured (see 1)");
  setResult(page, Verdict::Fail, "IMU not configured");
  showVerdict(page);
  return false;
}

// ---------------------------------------------------------------------------
// 2. Gravity

static void checkGravity() {
  drawHeader(P_GRAVITY, "2 Gravity");
  if (!requireImu(P_GRAVITY)) return;
  line(0, TFT_WHITE, "Lay the node flat, screen up.");
  line(1, TFT_WHITE, "Do not touch it.");
  drawFooter("KEY1 start (2 s)");
  waitForKey1();
  line(2, TFT_CYAN, "measuring...");
  delay(500);  // let the hand move away
  fifoFlush();
  AccStats s;
  s.reset();
  bool overflow = false;
  const uint32_t t0 = millis();
  while (millis() - t0 < 2000) {
    fifoDrain([&](const bmi::RawFrame& f) { s.add(f); }, &overflow);
    delay(20);
  }
  const double g = s.meanVectorNorm();
  const double sd = s.magSd();
  g_gravityG = (float)g;
  line(2, TFT_WHITE, "|a| = %.3f g   sd %.3f g", g, sd);
  line(3, TFT_WHITE, "x %.2f  y %.2f  z %.2f", s.mx(), s.my(), s.mz());
  Verdict v = Verdict::Pass;
  if (fabs(g - 1.0) >= HS_GRAVITY_TOLERANCE_G) v = Verdict::Fail;
  else if (sd >= HS_STILL_SD_MAX_G) v = Verdict::Warn;  // it moved; repeat
  if (s.n < 1000) v = Verdict::Fail;
  setResult(P_GRAVITY, v, "norm=%.4f g sd=%.4f g n=%lu", g, sd, (unsigned long)s.n);
  showVerdict(P_GRAVITY);
}

// ---------------------------------------------------------------------------
// 3. Six faces

static void checkFaces() {
  drawHeader(P_FACES, "3 Six faces");
  if (!requireImu(P_FACES)) return;
  line(0, TFT_WHITE, "Rest it on each face in turn.");
  drawFooter("KEY1 finish");
  const char* names[6] = {"+X", "-X", "+Y", "-Y", "+Z", "-Z"};
  bool seen[6] = {false, false, false, false, false, false};
  AccStats s;
  s.reset();
  bool overflow = false;
  fifoFlush();
  uint32_t lastDraw = 0;
  for (;;) {
    M5.update();
    if (M5.BtnA.wasPressed()) break;
    fifoDrain([&](const bmi::RawFrame& f) { s.add(f); }, &overflow);
    if (s.n >= 200) {  // 0.25 s window
      const double v[3] = {s.mx(), s.my(), s.mz()};
      for (int axis = 0; axis < 3; ++axis) {
        const int o1 = (axis + 1) % 3, o2 = (axis + 2) % 3;
        if (fabs(v[o1]) < HS_FACE_OFF_AXIS_G && fabs(v[o2]) < HS_FACE_OFF_AXIS_G) {
          if (v[axis] > HS_FACE_ON_AXIS_G && !seen[axis * 2]) { seen[axis * 2] = true; beep(true); }
          if (v[axis] < -HS_FACE_ON_AXIS_G && !seen[axis * 2 + 1]) { seen[axis * 2 + 1] = true; beep(true); }
        }
      }
      if (millis() - lastDraw > 250) {
        lastDraw = millis();
        line(1, TFT_WHITE, "x %+.2f  y %+.2f  z %+.2f g", v[0], v[1], v[2]);
        auto& d = M5.Display;
        const int y = 24 + 2 * 18 + 4;
        for (int i = 0; i < 6; ++i) {
          const int x = 4 + i * 38;
          d.fillRect(x, y, 34, 22, seen[i] ? TFT_DARKGREEN : TFT_DARKGREY);
          d.setTextColor(TFT_WHITE, seen[i] ? TFT_DARKGREEN : TFT_DARKGREY);
          d.setTextDatum(textdatum_t::middle_center);
          d.drawString(names[i], x + 17, y + 11);
        }
        d.setTextDatum(textdatum_t::top_left);
      }
      s.reset();
    }
    delay(10);
  }
  int count = 0;
  char missing[24] = "";
  for (int i = 0; i < 6; ++i) {
    if (seen[i]) {
      ++count;
    } else {
      strncat(missing, names[i], sizeof(missing) - strlen(missing) - 1);
      strncat(missing, " ", sizeof(missing) - strlen(missing) - 1);
    }
  }
  setResult(P_FACES, count == 6 ? Verdict::Pass : Verdict::Fail, "%d/6 faces%s%s", count,
            count == 6 ? "" : " missing ", missing);
  showVerdict(P_FACES);
}

// ---------------------------------------------------------------------------
// 4. Sample rate: FIFO frames against the ESP32 crystal clock

static void checkRate() {
  drawHeader(P_RATE, "4 Sample rate");
  if (!requireImu(P_RATE)) return;
  line(0, TFT_WHITE, "Counts IMU samples for %d s.", HS_RATE_TEST_SECONDS);
  line(1, TFT_WHITE, "Expect about %d.", (int)(bmi::kOdrNominalHz * HS_RATE_TEST_SECONDS));
  drawFooter("KEY1 start");
  waitForKey1();
  bool overflow = false;
  uint32_t frames = 0;
  fifoFlush();
  const int64_t t0 = esp_timer_get_time();
  const int64_t duration = (int64_t)HS_RATE_TEST_SECONDS * 1000000LL;
  int lastSecond = -1;
  while (esp_timer_get_time() - t0 < duration) {
    frames += fifoDrain([](const bmi::RawFrame&) {}, &overflow);
    const int second = (int)((esp_timer_get_time() - t0) / 1000000LL);
    if (second != lastSecond) {
      lastSecond = second;
      line(2, TFT_CYAN, "%d s   %lu samples", second, (unsigned long)frames);
    }
    delay(15);
  }
  frames += fifoDrain([](const bmi::RawFrame&) {}, &overflow);
  const double elapsed = (esp_timer_get_time() - t0) / 1e6;
  const double hz = frames / elapsed;
  const double errorPct = 100.0 * (hz - bmi::kOdrNominalHz) / bmi::kOdrNominalHz;
  g_measuredOdrHz = (float)hz;
  g_fifoOverflowSeen = g_fifoOverflowSeen || overflow;
  line(2, TFT_WHITE, "%lu samples in %.3f s", (unsigned long)frames, elapsed);
  line(3, TFT_WHITE, "rate %.2f Hz (%+.2f %%)", hz, errorPct);
  if (overflow) {
    line(4, TFT_RED, "FIFO overflow!");
  } else {
    line(4, TFT_GREEN, "no FIFO overflow");
  }
  // Within 1 %: pass. Within 3 %: usable, because every set measures its own
  // rate against the ESP32 clock and heights use the measured rate.
  Verdict v = Verdict::Fail;
  if (!overflow && fabs(errorPct) < 100.0 * HS_ODR_TOLERANCE) {
    v = Verdict::Pass;
  } else if (!overflow && fabs(errorPct) < 3.0) {
    v = Verdict::Warn;
  }
  setResult(P_RATE, v, "rate=%.3f Hz err=%+.3f%% frames=%lu overflow=%d", hz, errorPct, (unsigned long)frames,
            overflow ? 1 : 0);
  showVerdict(P_RATE);
}

// ---------------------------------------------------------------------------
// 5. Shake: peaks and clipping

static void checkShake() {
  drawHeader(P_SHAKE, "5 Shake");
  if (!requireImu(P_SHAKE)) return;
  line(0, TFT_WHITE, "Hold it firmly and shake hard");
  line(1, TFT_WHITE, "for %d s after the beep.", HS_SHAKE_TEST_SECONDS);
  drawFooter("KEY1 start");
  waitForKey1();
  for (int i = 3; i > 0; --i) {
    line(2, TFT_CYAN, "starting in %d", i);
    delay(700);
  }
  beep(true);
  bool overflow = false;
  float peakAcc = 0.0f, peakGyr = 0.0f;
  uint32_t clippedAcc = 0, clippedGyr = 0, n = 0;
  fifoFlush();
  const uint32_t t0 = millis();
  while (millis() - t0 < (uint32_t)HS_SHAKE_TEST_SECONDS * 1000UL) {
    fifoDrain(
        [&](const bmi::RawFrame& f) {
          const float x = accG(f.ax), y = accG(f.ay), z = accG(f.az);
          const float a = sqrtf(x * x + y * y + z * z);
          const float gx = gyrDps(f.gx), gy = gyrDps(f.gy), gz = gyrDps(f.gz);
          const float w = sqrtf(gx * gx + gy * gy + gz * gz);
          if (a > peakAcc) peakAcc = a;
          if (w > peakGyr) peakGyr = w;
          if (bmi::isClipped(f)) ++clippedAcc;
          if (bmi::isGyroClipped(f)) ++clippedGyr;
          ++n;
        },
        &overflow);
    line(2, TFT_CYAN, "peak %.1f g   %.0f dps", peakAcc, peakGyr);
    delay(15);
  }
  beep(true);
  g_fifoOverflowSeen = g_fifoOverflowSeen || overflow;
  line(2, TFT_WHITE, "peak |a| %.1f g  |w| %.0f dps", peakAcc, peakGyr);
  line(3, clippedAcc || clippedGyr ? TFT_YELLOW : TFT_GREEN, "clipped: acc %lu  gyr %lu",
       (unsigned long)clippedAcc, (unsigned long)clippedGyr);
  // A hand shake rarely reaches 16 g. Clipping here is a warning, not a
  // failure: what matters is that landings do not clip (checked per jump).
  Verdict v = (clippedAcc || clippedGyr) ? Verdict::Warn : Verdict::Pass;
  if (n < 1000 || overflow) v = Verdict::Fail;
  setResult(P_SHAKE, v, "peak_acc=%.2f g peak_gyr=%.0f dps clip_acc=%lu clip_gyr=%lu n=%lu", peakAcc, peakGyr,
            (unsigned long)clippedAcc, (unsigned long)clippedGyr, (unsigned long)n);
  showVerdict(P_SHAKE);
}

// ---------------------------------------------------------------------------
// 6. Wi-Fi and NTP

static bool timeIsSet() { return time(nullptr) > 1767225600;  /* 2026-01-01 */ }

static bool connectWifi(uint32_t timeoutMs) {
  if (WiFi.status() == WL_CONNECTED) return true;
  WiFi.mode(WIFI_STA);
  WiFi.begin(HS_WIFI_SSID, HS_WIFI_PASSWORD);
  const uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < timeoutMs) {
    M5.update();
    delay(100);
  }
  return WiFi.status() == WL_CONNECTED;
}

static void utcString(char* out, size_t len) {
  const time_t now = time(nullptr);
  struct tm tmv;
  gmtime_r(&now, &tmv);
  strftime(out, len, "%Y-%m-%dT%H:%M:%SZ", &tmv);
}

static void checkWifi() {
  drawHeader(P_WIFI, "6 Wi-Fi + time");
  if (!HS_HAVE_SECRETS) {
    line(0, TFT_LIGHTGREY, "No secrets.h - see README.");
    setResult(P_WIFI, Verdict::Skip, "no secrets.h");
    showVerdict(P_WIFI);
    return;
  }
  line(0, TFT_WHITE, "Hotspot on, Maximise");
  line(1, TFT_WHITE, "Compatibility on.");
  drawFooter("KEY1 connect");
  waitForKey1();
  line(2, TFT_CYAN, "joining %s ...", HS_WIFI_SSID);
  if (!connectWifi(HS_WIFI_TIMEOUT_MS)) {
    line(2, TFT_RED, "could not join %s", HS_WIFI_SSID);
    setResult(P_WIFI, Verdict::Fail, "wifi status=%d", (int)WiFi.status());
    showVerdict(P_WIFI);
    return;
  }
  g_rssi = WiFi.RSSI();
  line(2, TFT_GREEN, "%s  %d dBm", WiFi.localIP().toString().c_str(), g_rssi);
  configTime(0, 0, "pool.ntp.org", "time.google.com", "time.cloudflare.com");
  line(3, TFT_CYAN, "syncing clock (NTP)...");
  const uint32_t t0 = millis();
  while (!timeIsSet() && millis() - t0 < HS_NTP_TIMEOUT_MS) delay(100);
  char utc[24];
  utcString(utc, sizeof(utc));
  const bool timeOk = timeIsSet();
  if (timeOk) {
    line(3, TFT_GREEN, "%s", utc);
  } else {
    line(3, TFT_RED, "NTP failed");
  }
  setResult(P_WIFI, timeOk ? Verdict::Pass : Verdict::Fail, "rssi=%d dBm ip=%s utc=%s", g_rssi,
            WiFi.localIP().toString().c_str(), timeOk ? utc : "unset");
  showVerdict(P_WIFI);
}

// ---------------------------------------------------------------------------
// JSON summary (also the upload body)

static char g_json[2048];

static const char* buildJson(bool forUpload) {
  char utc[24];
  utcString(utc, sizeof(utc));
  int n = 0;
  auto add = [&](const char* fmt, ...) {
    if (n < 0 || n >= (int)sizeof(g_json)) return;
    va_list args;
    va_start(args, fmt);
    const int w = vsnprintf(g_json + n, sizeof(g_json) - n, fmt, args);
    va_end(args);
    n = (w < 0) ? -1 : n + w;
  };
  if (forUpload) add("{\"type\":\"selftest\",\"device_id\":\"%s\",\"payload\":", HS_DEVICE_ID);
  add("{\"fw\":\"%s\",\"device_id\":\"%s\",\"imu_addr\":%u,\"odr_hz\":%.3f,\"gravity_g\":%.4f,"
      "\"fifo_overflow\":%s,\"rssi_dbm\":%d,\"battery_pct\":%ld,\"battery_mv\":%d,\"psram_bytes\":%lu,"
      "\"utc\":\"%s\",\"checks\":{",
      HS_SELFTEST_VERSION, HS_DEVICE_ID, (unsigned)g_imuAddr, g_measuredOdrHz, g_gravityG,
      g_fifoOverflowSeen ? "true" : "false", g_rssi, (long)M5.Power.getBatteryLevel(),
      (int)M5.Power.getBatteryVoltage(), (unsigned long)ESP.getPsramSize(), timeIsSet() ? utc : "");
  for (int i = 0; i < P_SUMMARY; ++i) {
    add("%s\"%s\":{\"v\":\"%s\",\"d\":\"%s\"}", i ? "," : "", g_results[i].key, verdictText(g_results[i].verdict),
        g_results[i].detail);
  }
  add("}}");
  if (forUpload) add("}");
  if (n < 0 || n >= (int)sizeof(g_json)) {
    snprintf(g_json, sizeof(g_json), "{\"error\":\"summary too long\"}");
  }
  return g_json;
}

// ---------------------------------------------------------------------------
// 7. Upload over HTTPS

static int postJson(const char* url, const char* body, String* reply) {
  WiFiClientSecure client;
#if HS_TLS_INSECURE_FOR_DEBUG
  client.setInsecure();
#else
  client.setCACert(HS_ROOT_CA_BUNDLE);
#endif
  HTTPClient http;
  http.setTimeout(HS_HTTP_TIMEOUT_MS);
  if (!http.begin(client, url)) return -1000;
  http.addHeader("Content-Type", "application/json");
  http.addHeader("x-device-id", HS_DEVICE_ID);
  http.addHeader("x-device-token", HS_DEVICE_TOKEN);
  const int code = http.POST((uint8_t*)body, strlen(body));
  if (reply) *reply = http.getString();
  if (code < 0) {
    char tlsError[96] = "";
    client.lastError(tlsError, sizeof(tlsError));
    Serial.printf("[selftest] HTTP error %d (%s) TLS: %s\n", code, HTTPClient::errorToString(code).c_str(),
                  tlsError);
  }
  http.end();
  return code;
}

static void checkUpload() {
  drawHeader(P_UPLOAD, "7 Upload");
  if (!HS_HAVE_SECRETS || strlen(HS_INGEST_URL) == 0 || strlen(HS_DEVICE_TOKEN) == 0) {
    line(0, TFT_LIGHTGREY, "Server not configured yet.");
    line(1, TFT_LIGHTGREY, "Set HS_INGEST_URL and token.");
    setResult(P_UPLOAD, Verdict::Skip, "ingest url or token not set");
    showVerdict(P_UPLOAD);
    return;
  }
  line(0, TFT_WHITE, "Posts this self-test result");
  line(1, TFT_WHITE, "to the server (HTTPS).");
  drawFooter("KEY1 send");
  waitForKey1();
  if (!connectWifi(HS_WIFI_TIMEOUT_MS)) {
    line(2, TFT_RED, "no Wi-Fi");
    setResult(P_UPLOAD, Verdict::Fail, "no wifi");
    showVerdict(P_UPLOAD);
    return;
  }
  line(2, TFT_CYAN, "sending...");
  String reply;
  const uint32_t t0 = millis();
  const int code = postJson(HS_INGEST_URL, buildJson(true), &reply);
  const uint32_t ms = millis() - t0;
  const bool ok = code >= 200 && code < 300;
  line(2, ok ? TFT_GREEN : TFT_RED, "HTTP %d in %lu ms", code, (unsigned long)ms);
  line(3, TFT_WHITE, "%.30s", reply.c_str());
  setResult(P_UPLOAD, ok ? Verdict::Pass : Verdict::Fail, "http=%d ms=%lu", code, (unsigned long)ms);
  showVerdict(P_UPLOAD);
}

// ---------------------------------------------------------------------------
// 8. Battery and endurance

static Preferences g_prefs;

static void runEndurance() {
  drawHeader(P_BATTERY, "8 Endurance run");
  line(0, TFT_WHITE, "Unplug USB. Sampling at 800 Hz");
  line(1, TFT_WHITE, "with Wi-Fi and screen on.");
  drawFooter("KEY1 stop");
  if (HS_HAVE_SECRETS) connectWifi(HS_WIFI_TIMEOUT_MS);
  bool overflow = false;
  uint32_t frames = 0;
  fifoFlush();
  const uint32_t t0 = millis();
  uint32_t lastLog = 0;
  g_prefs.begin("hs-selftest", false);
  for (;;) {
    M5.update();
    if (M5.BtnA.wasPressed()) break;
    frames += fifoDrain([](const bmi::RawFrame&) {}, &overflow);
    const uint32_t elapsed = millis() - t0;
    if (elapsed - lastLog >= 60000UL || lastLog == 0) {
      lastLog = elapsed ? elapsed : 1;
      const uint32_t minutes = elapsed / 60000UL;
      const long pct = (long)M5.Power.getBatteryLevel();
      const int mv = (int)M5.Power.getBatteryVoltage();
      g_prefs.putUInt("end_min", minutes);
      g_prefs.putInt("end_pct", (int)pct);
      g_prefs.putInt("end_mv", mv);
      line(2, TFT_CYAN, "%lu min   battery %ld %% (%d mV)", (unsigned long)minutes, pct, mv);
      line(3, overflow ? TFT_RED : TFT_WHITE, "samples %lu%s", (unsigned long)frames, overflow ? "  OVERFLOW" : "");
      Serial.printf("[endurance] min=%lu pct=%ld mv=%d frames=%lu overflow=%d\n", (unsigned long)minutes, pct, mv,
                    (unsigned long)frames, overflow ? 1 : 0);
    }
    delay(20);
  }
  g_prefs.end();
}

static void checkBattery() {
  drawHeader(P_BATTERY, "8 Battery");
  g_prefs.begin("hs-selftest", true);
  const uint32_t lastMin = g_prefs.getUInt("end_min", 0);
  const int lastPct = g_prefs.getInt("end_pct", -1);
  g_prefs.end();
  const long pct = (long)M5.Power.getBatteryLevel();
  const int mv = (int)M5.Power.getBatteryVoltage();
  line(0, TFT_WHITE, "battery %ld %%   %d mV", pct, mv);
  if (lastPct >= 0) {
    line(1, lastMin >= HS_ENDURANCE_MIN_MINUTES ? TFT_GREEN : TFT_YELLOW, "last run: %lu min, ended %d %%",
         (unsigned long)lastMin, lastPct);
  } else {
    line(1, TFT_LIGHTGREY, "no endurance run recorded yet");
  }
  const unsigned long psram = (unsigned long)ESP.getPsramSize();
  line(2, psram > 0 ? TFT_WHITE : TFT_YELLOW, "PSRAM %lu MB%s", psram >> 20, psram > 0 ? "" : " (raw capture off)");
  line(3, TFT_WHITE, "Hold KEY2 1 s: endurance run");
  drawFooter("KEY1 next");
  for (;;) {
    M5.update();
    if (M5.BtnA.wasPressed()) break;
    if (M5.BtnB.pressedFor(1000)) {
      runEndurance();
      checkBattery();
      return;
    }
    delay(10);
  }
  Verdict v = (pct >= 0 && mv > 0) ? Verdict::Pass : Verdict::Warn;
  if (lastPct >= 0 && lastMin < HS_ENDURANCE_MIN_MINUTES) v = Verdict::Warn;
  setResult(P_BATTERY, v, "pct=%ld mv=%d psram_mb=%lu last_run_min=%lu last_run_end_pct=%d", pct, mv, psram >> 20,
            (unsigned long)lastMin, lastPct);
}

// ---------------------------------------------------------------------------
// Summary

static void showSummary() {
  drawHeader(P_SUMMARY, "Summary");
  auto& d = M5.Display;
  d.setFont(&fonts::Font2);
  d.setTextDatum(textdatum_t::top_left);
  for (int i = 0; i < P_SUMMARY; ++i) {
    const int col = i / 4, row = i % 4;
    const int x = 4 + col * 118, y = 24 + row * 22;
    d.setTextColor(verdictColour(g_results[i].verdict), TFT_BLACK);
    d.drawString(verdictText(g_results[i].verdict), x, y);
    d.setTextColor(TFT_WHITE, TFT_BLACK);
    d.drawString(g_results[i].label, x + 42, y);
  }
  drawFooter("KEY1 restart  KEY2 print JSON");
  Serial.print("HS_SELFTEST_JSON ");
  Serial.println(buildJson(false));
}

// ---------------------------------------------------------------------------

static uint8_t g_page = P_CONFIG;

void setup() {
  auto cfg = M5.config();
  cfg.serial_baudrate = 115200;
  cfg.internal_imu = true;  // M5Unified resets the BMI270 and loads its config blob
  M5.begin(cfg);
  M5.Display.setRotation(1);
  M5.Display.setBrightness(160);
  M5.Speaker.begin();
  M5.Speaker.setVolume(HS_SPEAKER_VOLUME);
  delay(300);
  Serial.printf("\n[selftest] HonestSignal %s  board=%d  imu_type=%d  secrets=%d\n", HS_SELFTEST_VERSION,
                (int)M5.getBoard(), (int)M5.Imu.getType(), HS_HAVE_SECRETS);
}

void loop() {
  switch (g_page) {
    case P_CONFIG: checkConfig(); break;
    case P_GRAVITY: checkGravity(); break;
    case P_FACES: checkFaces(); break;
    case P_RATE: checkRate(); break;
    case P_SHAKE: checkShake(); break;
    case P_WIFI: checkWifi(); break;
    case P_UPLOAD: checkUpload(); break;
    case P_BATTERY:
      checkBattery();
      g_page = P_SUMMARY;
      return;
    default: {
      showSummary();
      for (;;) {
        M5.update();
        if (M5.BtnA.wasPressed()) {
          g_page = P_CONFIG;
          return;
        }
        if (M5.BtnB.wasPressed()) {
          Serial.print("HS_SELFTEST_JSON ");
          Serial.println(buildJson(false));
          beep(true);
        }
        delay(10);
      }
    }
  }
  if (waitNextOrRepeat() == Action::Next) g_page = (uint8_t)(g_page + 1);
}

}  // namespace selftest
