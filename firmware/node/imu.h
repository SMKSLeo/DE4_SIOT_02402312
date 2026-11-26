// SPDX-License-Identifier: MIT
// BMI270 access for the node: configuration and FIFO read-out over
// M5Unified's internal I2C bus.
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "src/hs_core/bmi270.h"

namespace node {

struct ImuStatus {
  uint8_t address;      // 0 when not found
  bool configured;      // registers read back as written
  uint8_t errReg;
  uint32_t overflows;   // FIFO overflow events since begin()
};

// Finds the BMI270 (after M5.begin() has loaded its config blob) and applies
// the node configuration. Returns false if the sensor is missing or a
// register did not read back as written.
bool imuBegin();

// Clears the FIFO, e.g. at the start of a set.
void imuFlush();

// Reads all complete frames currently in the FIFO into out (at most maxOut).
// Sets *overflow when frames were lost since the previous call.
size_t imuDrain(hs::bmi270::RawFrame* out, size_t maxOut, bool* overflow);

const ImuStatus& imuStatus();

}  // namespace node
