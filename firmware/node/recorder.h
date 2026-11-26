// SPDX-License-Identifier: MIT
// Continuous raw capture of one set into PSRAM. At the end of the set the
// windows around each jump are cut out and written to flash (session.cpp).
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "src/hs_core/bmi270.h"

namespace node {

class Recorder {
 public:
  // Allocates room for maxFrames in PSRAM. Returns false without PSRAM;
  // the node then keeps measuring but does not keep raw data.
  bool begin(uint32_t maxFrames);
  bool available() const { return frames_ != nullptr; }

  void reset() {
    total_ = 0;
    stored_ = 0;
  }

  void push(const hs::bmi270::RawFrame& f) {
    if (frames_ && stored_ < capacity_) frames_[stored_++] = f;
    ++total_;
  }

  uint32_t total() const { return total_; }    // frames seen in this set
  uint32_t stored() const { return stored_; }  // frames kept (<= capacity)
  bool truncated() const { return total_ > stored_; }
  const hs::bmi270::RawFrame* frames() const { return frames_; }
  uint32_t capacity() const { return capacity_; }

 private:
  hs::bmi270::RawFrame* frames_ = nullptr;
  uint32_t capacity_ = 0;
  uint32_t total_ = 0;
  uint32_t stored_ = 0;
};

}  // namespace node
