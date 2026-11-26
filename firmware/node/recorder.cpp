// SPDX-License-Identifier: MIT
#include "recorder.h"

#include <Arduino.h>
#include <esp_heap_caps.h>

namespace node {

bool Recorder::begin(uint32_t maxFrames) {
  if (frames_) return true;
  const size_t bytes = static_cast<size_t>(maxFrames) * sizeof(hs::bmi270::RawFrame);
  void* p = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  if (!p) return false;
  frames_ = static_cast<hs::bmi270::RawFrame*>(p);
  capacity_ = maxFrames;
  reset();
  return true;
}

}  // namespace node
