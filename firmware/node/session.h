// SPDX-License-Identifier: MIT
// One set of jumps: its metadata, the jump results, and the store-and-forward
// queue on flash (LittleFS). Every finished set is written to flash first and
// uploaded afterwards, so a failed upload never loses data.
#pragma once

#include <stdint.h>

#include "config.h"
#include "recorder.h"
#include "src/hs_core/cmj_detector.h"

namespace node {

struct SetData {
  uint8_t uuid[16];
  char uuidStr[37];
  uint32_t seq;               // per-device set counter
  int64_t startUnixMs;        // 0 when the clock was not set
  char timeSource[8];         // "ntp", "rtc" or "none"
  int64_t startUs;            // esp_timer at the first FIFO flush
  int64_t endUs;              // esp_timer at the last FIFO read
  uint32_t frames;            // frames received during the set
  float odrHz;                // measured: frames / elapsed
  uint32_t fifoOverflows;
  float gravity[3];           // mean accel during calibration (g), sensor axes
  float calibSdG;             // SD of |a| during calibration
  uint32_t syncStartFrame;    // frame index of the start beep (video sync)
  uint32_t syncEndFrame;      // frame index of the end beep
  int batteryPctStart;
  int batteryPctEnd;
  uint16_t jumpCount;
  hs::JumpResult jumps[HS_MAX_JUMPS_PER_SET];
};

bool storageBegin();
uint16_t queueCount();
bool queueOldest(char uuidOut[37]);
void queuePaths(const char* uuid, char jsonPath[64], char rawPath[64]);
bool queueRemove(const char* uuid);
// Moves a set the server refused as invalid out of the queue into /rejected,
// so it cannot block the sets behind it; the files are kept for diagnosis.
bool queueSetAside(const char* uuid);
uint16_t rejectedCount();
uint32_t storageFreeBytes();

// Writes /q/<uuid>.json (session metadata and jumps) and /q/<uuid>.hsr (raw
// windows around each jump). Returns false if flash is full or unavailable.
bool sessionSave(const SetData& set, const Recorder& rec);

}  // namespace node
