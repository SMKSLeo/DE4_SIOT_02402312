// SPDX-License-Identifier: MIT
#include "session.h"

#include <Arduino.h>
#include <LittleFS.h>

#include "src/hs_core/json_writer.h"
#include "src/hs_core/raw_format.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

namespace node {

namespace {

constexpr const char* kQueueDir = "/q";
constexpr const char* kRejectedDir = "/rejected";
bool g_fsReady = false;
char g_json[12288];

struct Window {
  uint16_t jumpIndex;
  uint16_t flags;
  uint32_t first;
  uint32_t count;
};

// Raw window for one jump, clipped to what the recorder kept.
Window windowFor(const hs::JumpResult& j, float fs, uint32_t stored) {
  double start = j.onsetSample >= 0 ? j.onsetSample - HS_WINDOW_BEFORE_ONSET_S * fs
                                    : j.takeoffSample - HS_WINDOW_BEFORE_TAKEOFF_S * fs;
  double end = j.landingSample + HS_WINDOW_AFTER_LANDING_S * fs;
  if (start < 0) start = 0;
  if (end > stored) end = stored;
  Window w = {j.index, j.flags, 0, 0};
  if (end > start) {
    w.first = static_cast<uint32_t>(start);
    w.count = static_cast<uint32_t>(end) - w.first;
  }
  return w;
}

bool buildJson(const SetData& s, const Recorder& rec) {
  hs::JsonWriter w(g_json, sizeof(g_json));
  w.beginObject().str("type", "session").str("device_id", HS_DEVICE_ID).beginObject("payload");
  w.str("session_id", s.uuidStr).integer("seq", s.seq).str("fw", HS_NODE_VERSION);
  if (s.startUnixMs > 0) {
    w.integer("started_at_ms", s.startUnixMs);
  } else {
    w.null("started_at_ms");
  }
  w.str("time_source", s.timeSource)
      .num("duration_s", (s.endUs - s.startUs) / 1e6, 3)
      .integer("frames", s.frames)
      .num("odr_nominal_hz", hs::bmi270::kOdrNominalHz, 1)
      .num("odr_measured_hz", s.odrHz, 3)
      .integer("fifo_overflows", s.fifoOverflows);
  w.beginArray("gravity_g");
  for (int i = 0; i < 3; ++i) w.num(nullptr, s.gravity[i], 4);
  w.endArray();
  w.num("calibration_sd_g", s.calibSdG, 4);
  w.beginArray("sync_frames").integer(nullptr, s.syncStartFrame).integer(nullptr, s.syncEndFrame).endArray();
  w.integer("battery_pct_start", s.batteryPctStart).integer("battery_pct_end", s.batteryPctEnd);
  w.integer("raw_frames_stored", rec.stored()).boolean("raw_truncated", rec.truncated());
  w.beginArray("jumps");
  for (uint16_t i = 0; i < s.jumpCount; ++i) {
    const hs::JumpResult& j = s.jumps[i];
    w.beginObject()
        .integer("idx", j.index)
        .num("takeoff_frame", j.takeoffSample, 2)
        .num("landing_frame", j.landingSample, 2);
    if (j.onsetSample >= 0) {
      w.num("onset_frame", j.onsetSample, 0).num("ttt_ms", j.tttS * 1000.0, 1).num("rsi_mod", j.rsiMod, 3);
    } else {
      w.null("onset_frame").null("ttt_ms").null("rsi_mod");
    }
    w.num("flight_ms", j.flightS * 1000.0, 2)
        .num("height_cm", j.heightCm, 2)
        .num("propulsion_peak_g", j.propulsionPeakG, 3)
        .num("unweight_min_g", j.unweightMinG, 3)
        .num("landing_peak_g", j.landingPeakG, 3)
        .num("quiet_mean_g", j.quietMeanG, 4)
        .num("quiet_sd_g", j.quietSdG, 4)
        .integer("flags", j.flags)
        .num("confidence", j.confidence, 3)
        .endObject();
  }
  w.endArray().endObject().endObject();
  return w.ok();
}

bool writeAll(File& f, const uint8_t* data, size_t len, uint32_t* crc) {
  size_t done = 0;
  while (done < len) {
    const size_t n = (len - done > 4096) ? 4096 : len - done;
    if (f.write(data + done, n) != n) return false;
    *crc = hs::rawfmt::crc32Update(*crc, data + done, n);
    done += n;
  }
  return true;
}

bool writeRaw(const char* path, const SetData& s, const Recorder& rec) {
  Window windows[HS_MAX_JUMPS_PER_SET];
  uint16_t nw = 0;
  uint32_t framesInWindows = 0;
  for (uint16_t i = 0; i < s.jumpCount; ++i) {
    const Window w = windowFor(s.jumps[i], s.odrHz, rec.stored());
    if (w.count == 0) continue;
    windows[nw++] = w;
    framesInWindows += w.count;
  }
  const size_t bytes = hs::rawfmt::fileSize(nw, framesInWindows);
  if (bytes > HS_RAW_MAX_BYTES || bytes + 16384 > storageFreeBytes()) {
    Serial.printf("[store] raw file of %u bytes does not fit\n", static_cast<unsigned>(bytes));
    return false;
  }
  File f = LittleFS.open(path, "w");
  if (!f) return false;
  uint32_t crc = 0;
  hs::rawfmt::FileHeader h;
  memcpy(h.sessionUuid, s.uuid, 16);
  h.startUnixMs = s.startUnixMs;
  h.odrHz = s.odrHz;
  h.accLsbPerG = hs::bmi270::kAccLsbPerG;
  h.gyrLsbPerDps = hs::bmi270::kGyrLsbPerDps;
  h.windowCount = nw;
  h.totalFrames = s.frames;
  uint8_t hdr[hs::rawfmt::kFileHeaderBytes];
  hs::rawfmt::encodeFileHeader(h, hdr);
  bool ok = writeAll(f, hdr, sizeof(hdr), &crc);
  for (uint16_t i = 0; ok && i < nw; ++i) {
    hs::rawfmt::WindowHeader wh = {windows[i].jumpIndex, windows[i].flags, windows[i].first, windows[i].count};
    uint8_t whb[hs::rawfmt::kWindowHeaderBytes];
    hs::rawfmt::encodeWindowHeader(wh, whb);
    ok = writeAll(f, whb, sizeof(whb), &crc);
    // RawFrame is six little-endian int16 in FIFO order: write it as stored.
    const uint8_t* data = reinterpret_cast<const uint8_t*>(rec.frames() + windows[i].first);
    if (ok) ok = writeAll(f, data, static_cast<size_t>(windows[i].count) * hs::rawfmt::kFrameBytes, &crc);
  }
  uint8_t trailer[4];
  hs::rawfmt::putU32(trailer, crc);
  if (ok) ok = f.write(trailer, 4) == 4;
  f.close();
  if (!ok) LittleFS.remove(path);
  return ok;
}

}  // namespace

bool storageBegin() {
  g_fsReady = LittleFS.begin(true);  // format on first use
  if (g_fsReady && !LittleFS.exists(kQueueDir)) LittleFS.mkdir(kQueueDir);
  return g_fsReady;
}

uint32_t storageFreeBytes() {
  if (!g_fsReady) return 0;
  return static_cast<uint32_t>(LittleFS.totalBytes() - LittleFS.usedBytes());
}

void queuePaths(const char* uuid, char jsonPath[64], char rawPath[64]) {
  snprintf(jsonPath, 64, "%s/%s.json", kQueueDir, uuid);
  snprintf(rawPath, 64, "%s/%s.hsr", kQueueDir, uuid);
}

uint16_t queueCount() {
  if (!g_fsReady) return 0;
  uint16_t n = 0;
  File dir = LittleFS.open(kQueueDir);
  if (!dir) return 0;
  for (File e = dir.openNextFile(); e; e = dir.openNextFile()) {
    if (strstr(e.name(), ".json")) ++n;
  }
  return n;
}

bool queueOldest(char uuidOut[37]) {
  // Session files are named by UUID, so "oldest" means lowest set number:
  // each JSON starts with the seq field; the queue is small, so read them all.
  if (!g_fsReady) return false;
  File dir = LittleFS.open(kQueueDir);
  if (!dir) return false;
  bool found = false;
  long bestSeq = 0;
  for (File e = dir.openNextFile(); e; e = dir.openNextFile()) {
    const char* name = e.name();
    const char* base = strrchr(name, '/');
    base = base ? base + 1 : name;
    if (!strstr(base, ".json") || strlen(base) < 41) continue;
    char head[160] = "";
    const size_t got = e.read(reinterpret_cast<uint8_t*>(head), sizeof(head) - 1);
    head[got] = '\0';
    const char* p = strstr(head, "\"seq\":");
    const long seq = p ? atol(p + 6) : 0;
    if (!found || seq < bestSeq) {
      found = true;
      bestSeq = seq;
      memcpy(uuidOut, base, 36);
      uuidOut[36] = '\0';
    }
  }
  return found;
}

bool queueRemove(const char* uuid) {
  char jp[64], rp[64];
  queuePaths(uuid, jp, rp);
  bool ok = true;
  if (LittleFS.exists(jp)) ok = LittleFS.remove(jp) && ok;
  if (LittleFS.exists(rp)) ok = LittleFS.remove(rp) && ok;
  return ok;
}

bool queueSetAside(const char* uuid) {
  if (!g_fsReady) return false;
  if (!LittleFS.exists(kRejectedDir)) LittleFS.mkdir(kRejectedDir);
  char jp[64], rp[64], jd[64], rd[64];
  queuePaths(uuid, jp, rp);
  snprintf(jd, sizeof(jd), "%s/%s.json", kRejectedDir, uuid);
  snprintf(rd, sizeof(rd), "%s/%s.hsr", kRejectedDir, uuid);
  bool ok = true;
  if (LittleFS.exists(jp)) ok = LittleFS.rename(jp, jd) && ok;
  if (LittleFS.exists(rp)) ok = LittleFS.rename(rp, rd) && ok;
  return ok || queueRemove(uuid);
}

uint16_t rejectedCount() {
  if (!g_fsReady || !LittleFS.exists(kRejectedDir)) return 0;
  uint16_t n = 0;
  File dir = LittleFS.open(kRejectedDir);
  for (File e = dir.openNextFile(); e; e = dir.openNextFile()) {
    if (strstr(e.name(), ".json")) ++n;
  }
  return n;
}

bool sessionSave(const SetData& s, const Recorder& rec) {
  if (!g_fsReady) return false;
  if (!buildJson(s, rec)) {
    Serial.println("[store] session JSON did not fit the buffer");
    return false;
  }
  char jp[64], rp[64];
  queuePaths(s.uuidStr, jp, rp);
  // Raw first: the JSON file marks a complete queue entry.
  if (rec.available() && s.jumpCount > 0) {
    if (!writeRaw(rp, s, rec)) Serial.println("[store] raw windows not saved");
  }
  File f = LittleFS.open(jp, "w");
  if (!f) return false;
  const size_t len = strlen(g_json);
  const bool ok = f.write(reinterpret_cast<const uint8_t*>(g_json), len) == len;
  f.close();
  if (!ok) LittleFS.remove(jp);
  Serial.printf("[store] saved %s (%u jumps, %u bytes JSON)\n", s.uuidStr, s.jumpCount, static_cast<unsigned>(len));
  return ok;
}

}  // namespace node
