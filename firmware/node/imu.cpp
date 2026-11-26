// SPDX-License-Identifier: MIT
#include "imu.h"

#include <Arduino.h>
#include <M5Unified.h>

#include "config.h"

namespace node {

namespace bmi = hs::bmi270;

namespace {

ImuStatus g_status = {0, false, 0, 0};

bool writeReg(uint8_t reg, uint8_t value) {
  return M5.In_I2C.writeRegister8(g_status.address, reg, value, HS_I2C_FREQ_HZ);
}

uint8_t readReg(uint8_t reg) { return M5.In_I2C.readRegister8(g_status.address, reg, HS_I2C_FREQ_HZ); }

bool readRegs(uint8_t reg, uint8_t* buf, size_t len) {
  return M5.In_I2C.readRegister(g_status.address, reg, buf, len, HS_I2C_FREQ_HZ);
}

}  // namespace

bool imuBegin() {
  g_status = ImuStatus{0, false, 0, 0};
  const uint8_t candidates[2] = {bmi::kAddrPrimary, bmi::kAddrSecondary};
  for (uint8_t addr : candidates) {
    if (M5.In_I2C.readRegister8(addr, bmi::REG_CHIP_ID, HS_I2C_FREQ_HZ) == bmi::kChipId) {
      g_status.address = addr;
      break;
    }
  }
  if (!g_status.address) return false;

  bool ok = writeReg(bmi::REG_PWR_CONF, bmi::PWR_CONF_VALUE);
  delayMicroseconds(500);  // 450 us after leaving power-save
  ok = writeReg(bmi::REG_PWR_CTRL, bmi::PWR_CTRL_VALUE) && ok;
  delay(2);
  ok = writeReg(bmi::REG_ACC_CONF, bmi::ACC_CONF_VALUE) && ok;
  ok = writeReg(bmi::REG_ACC_RANGE, bmi::ACC_RANGE_VALUE) && ok;
  ok = writeReg(bmi::REG_GYR_CONF, bmi::GYR_CONF_VALUE) && ok;
  ok = writeReg(bmi::REG_GYR_RANGE, bmi::GYR_RANGE_VALUE) && ok;
  ok = writeReg(bmi::REG_FIFO_DOWNS, bmi::FIFO_DOWNS_VALUE) && ok;
  ok = writeReg(bmi::REG_FIFO_CONFIG_0, bmi::FIFO_CONFIG_0_VALUE) && ok;
  ok = writeReg(bmi::REG_FIFO_CONFIG_1, bmi::FIFO_CONFIG_1_VALUE) && ok;
  delay(60);

  const bool readBack = readReg(bmi::REG_ACC_CONF) == bmi::ACC_CONF_VALUE &&
                        readReg(bmi::REG_ACC_RANGE) == bmi::ACC_RANGE_VALUE &&
                        readReg(bmi::REG_GYR_CONF) == bmi::GYR_CONF_VALUE &&
                        readReg(bmi::REG_GYR_RANGE) == bmi::GYR_RANGE_VALUE &&
                        readReg(bmi::REG_FIFO_CONFIG_1) == bmi::FIFO_CONFIG_1_VALUE;
  g_status.errReg = readReg(bmi::REG_ERR);
  g_status.configured = ok && readBack && (g_status.errReg & 0x41) == 0;
  imuFlush();
  return g_status.configured;
}

void imuFlush() {
  if (!g_status.address) return;
  writeReg(bmi::REG_CMD, bmi::CMD_FIFO_FLUSH);
  readReg(bmi::REG_INT_STATUS_1);  // clear latched status
}

size_t imuDrain(bmi::RawFrame* out, size_t maxOut, bool* overflow) {
  if (!g_status.configured) return 0;
  uint8_t lenBytes[2];
  if (!readRegs(bmi::REG_FIFO_LENGTH_0, lenBytes, 2)) return 0;
  const uint16_t fill = bmi::fifoLength(lenBytes[0], lenBytes[1]);
  const uint8_t status = readReg(bmi::REG_INT_STATUS_1);
  if ((status & bmi::INT1_FIFO_FULL) || fill >= bmi::kFifoNearFullBytes) {
    ++g_status.overflows;
    if (overflow) *overflow = true;
  }
  size_t frames = fill / bmi::kFrameBytes;
  if (frames > maxOut) frames = maxOut;
  constexpr size_t kChunk = HS_FIFO_CHUNK_FRAMES;
  uint8_t buf[kChunk * bmi::kFrameBytes];
  size_t done = 0, written = 0;
  while (done < frames) {
    size_t n = frames - done;
    if (n > kChunk) n = kChunk;
    if (!readRegs(bmi::REG_FIFO_DATA, buf, n * bmi::kFrameBytes)) break;
    written += bmi::decodeFrames(buf, n * bmi::kFrameBytes, out + written, maxOut - written);
    done += n;
  }
  return written;
}

const ImuStatus& imuStatus() { return g_status; }

}  // namespace node
