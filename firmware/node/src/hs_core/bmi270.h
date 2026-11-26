// SPDX-License-Identifier: MIT
// HonestSignal - BMI270 register map, node configuration and FIFO decoding.
//
// Portable C++ (no Arduino headers) so the same code runs on the node and in
// the host unit tests. Register values were checked against the Bosch BMI270
// datasheet and Bosch's BMI2 SensorAPI (bmi2_defs.h, bmi2.c).
//
// This file exists twice: firmware/node/src/hs_core/bmi270.h and
// firmware/selftest/bmi270.h. CI fails if the two copies differ.
#pragma once

#include <stddef.h>
#include <stdint.h>

namespace hs {
namespace bmi270 {

// ---- I2C -------------------------------------------------------------------
// M5Stack documents 0x68 for the StickS3; 0x69 is probed as a fallback.
constexpr uint8_t kAddrPrimary = 0x68;
constexpr uint8_t kAddrSecondary = 0x69;
constexpr uint8_t kChipId = 0x24;

// ---- Registers ---------------------------------------------------------------
constexpr uint8_t REG_CHIP_ID = 0x00;
constexpr uint8_t REG_ERR = 0x02;
constexpr uint8_t REG_STATUS = 0x03;
constexpr uint8_t REG_ACC_X_LSB = 0x0C;
constexpr uint8_t REG_GYR_X_LSB = 0x12;
constexpr uint8_t REG_INT_STATUS_1 = 0x1D;  // cleared on read
constexpr uint8_t REG_INTERNAL_STATUS = 0x21;
constexpr uint8_t REG_TEMPERATURE_0 = 0x22;
constexpr uint8_t REG_FIFO_LENGTH_0 = 0x24;
constexpr uint8_t REG_FIFO_DATA = 0x26;
constexpr uint8_t REG_ACC_CONF = 0x40;
constexpr uint8_t REG_ACC_RANGE = 0x41;
constexpr uint8_t REG_GYR_CONF = 0x42;
constexpr uint8_t REG_GYR_RANGE = 0x43;
constexpr uint8_t REG_FIFO_DOWNS = 0x45;
constexpr uint8_t REG_FIFO_CONFIG_0 = 0x48;
constexpr uint8_t REG_FIFO_CONFIG_1 = 0x49;
constexpr uint8_t REG_PWR_CONF = 0x7C;
constexpr uint8_t REG_PWR_CTRL = 0x7D;
constexpr uint8_t REG_CMD = 0x7E;

constexpr uint8_t CMD_FIFO_FLUSH = 0xB0;

// ---- Node configuration (see docs/decisions/0002-imu-configuration.md) ------
// ACC_CONF  bit7 filter_perf=1 | bits6:4 bwp=0b010 (normal) | bits3:0 odr=0xB (800 Hz)
constexpr uint8_t ACC_CONF_VALUE = 0xAB;
// ACC_RANGE 0x03 = +/-16 g (landing impacts must not clip)
constexpr uint8_t ACC_RANGE_VALUE = 0x03;
// GYR_CONF  bit7 filter_perf=1 | bit6 noise_perf=1 | bits5:4 bwp=0b10 (normal) | bits3:0 odr=0xB (800 Hz)
constexpr uint8_t GYR_CONF_VALUE = 0xEB;
// GYR_RANGE 0x00 = +/-2000 dps
constexpr uint8_t GYR_RANGE_VALUE = 0x00;
// FIFO_DOWNS bit7 acc_fifo_filt_data=1 | bit3 gyr_fifo_filt_data=1 | no down-sampling
constexpr uint8_t FIFO_DOWNS_VALUE = 0x88;
// FIFO_CONFIG_0 stream mode (do not stop when full), no sensor-time frames
constexpr uint8_t FIFO_CONFIG_0_VALUE = 0x00;
// FIFO_CONFIG_1 bit7 gyr_en | bit6 acc_en | bit4 header_en=0 -> headerless gyro+accel
constexpr uint8_t FIFO_CONFIG_1_VALUE = 0xC0;
// PWR_CTRL bit3 temp_en | bit2 acc_en | bit1 gyr_en (aux off)
constexpr uint8_t PWR_CTRL_VALUE = 0x0E;
// PWR_CONF 0x00 = advanced power save off (needed for performance mode)
constexpr uint8_t PWR_CONF_VALUE = 0x00;

// INT_STATUS_1 bits
constexpr uint8_t INT1_FIFO_FULL = 0x01;
constexpr uint8_t INT1_FIFO_WATERMARK = 0x02;
constexpr uint8_t INT1_ERROR = 0x04;
constexpr uint8_t INT1_GYR_DRDY = 0x40;
constexpr uint8_t INT1_ACC_DRDY = 0x80;

// ---- Scale factors for the configured ranges ---------------------------------
constexpr float kAccLsbPerG = 2048.0f;   // 32768 / 16 g
constexpr float kGyrLsbPerDps = 16.4f;   // datasheet sensitivity at +/-2000 dps
constexpr float kOdrNominalHz = 800.0f;
constexpr int16_t kClipRaw = 32700;      // |raw| at or above this counts as clipped

// ---- FIFO ------------------------------------------------------------------
// Headerless frame with gyro and accel enabled: 12 bytes, little-endian int16,
// gyro x,y,z first, then accel x,y,z (Bosch SensorAPI: accel starts at +6).
constexpr size_t kFrameBytes = 12;
constexpr size_t kFifoCapacityBytes = 2048;
// Byte level treated as "about to overflow" when we read the length registers.
constexpr size_t kFifoNearFullBytes = kFifoCapacityBytes - 4 * kFrameBytes;

struct RawFrame {
  int16_t gx, gy, gz;
  int16_t ax, ay, az;
};

inline int16_t le16(const uint8_t* p) {
  return static_cast<int16_t>(static_cast<uint16_t>(p[0]) |
                              (static_cast<uint16_t>(p[1]) << 8));
}

// FIFO fill level in bytes from FIFO_LENGTH_0 / FIFO_LENGTH_1.
inline uint16_t fifoLength(uint8_t lsb, uint8_t msb) {
  return static_cast<uint16_t>(lsb | ((msb & 0x3F) << 8));
}

// A frame of 0x8000 in every field is what the FIFO returns when it is read
// past its fill level; such frames are skipped.
inline bool isEmptyFrame(const uint8_t* p) {
  for (size_t i = 0; i < kFrameBytes; i += 2) {
    if (!(p[i] == 0x00 && p[i + 1] == 0x80)) return false;
  }
  return true;
}

// Decodes whole frames from a FIFO burst. Returns the number written to out.
inline size_t decodeFrames(const uint8_t* buf, size_t len, RawFrame* out, size_t maxOut) {
  size_t n = 0;
  for (size_t i = 0; i + kFrameBytes <= len && n < maxOut; i += kFrameBytes) {
    const uint8_t* p = buf + i;
    if (isEmptyFrame(p)) continue;
    out[n].gx = le16(p + 0);
    out[n].gy = le16(p + 2);
    out[n].gz = le16(p + 4);
    out[n].ax = le16(p + 6);
    out[n].ay = le16(p + 8);
    out[n].az = le16(p + 10);
    ++n;
  }
  return n;
}

inline bool isClipped(const RawFrame& f) {
  return f.ax >= kClipRaw || f.ax <= -kClipRaw || f.ay >= kClipRaw || f.ay <= -kClipRaw ||
         f.az >= kClipRaw || f.az <= -kClipRaw;
}

inline bool isGyroClipped(const RawFrame& f) {
  return f.gx >= kClipRaw || f.gx <= -kClipRaw || f.gy >= kClipRaw || f.gy <= -kClipRaw ||
         f.gz >= kClipRaw || f.gz <= -kClipRaw;
}

}  // namespace bmi270
}  // namespace hs
