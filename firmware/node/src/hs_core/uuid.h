// SPDX-License-Identifier: MIT
// RFC 4122 version-4 UUIDs from 16 random bytes (the node uses esp_random()).
// Session ids are generated on the device so that a retried upload is
// recognised by the server as the same set (idempotent ingest).
#pragma once

#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace hs {

inline void makeUuidV4(const uint8_t random[16], uint8_t out[16]) {
  memcpy(out, random, 16);
  out[6] = static_cast<uint8_t>((out[6] & 0x0F) | 0x40);  // version 4
  out[8] = static_cast<uint8_t>((out[8] & 0x3F) | 0x80);  // RFC 4122 variant
}

// Writes the canonical 36-character form plus a terminating zero.
inline void uuidToString(const uint8_t u[16], char out[37]) {
  snprintf(out, 37, "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x", u[0], u[1], u[2], u[3],
           u[4], u[5], u[6], u[7], u[8], u[9], u[10], u[11], u[12], u[13], u[14], u[15]);
}

}  // namespace hs
