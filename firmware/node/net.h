// SPDX-License-Identifier: MIT
// Wi-Fi, wall-clock time (NTP with the on-board RX8130 RTC as fallback) and
// authenticated HTTPS uploads.
#pragma once

#include <Arduino.h>
#include <stdint.h>

namespace node {

void netBegin();   // starts Wi-Fi in the background and sets the clock from the RTC
void netLoop();    // call from loop(): notices NTP sync and writes it to the RTC

bool netConfigured();  // Wi-Fi credentials present
bool netConnected();
int netRssi();
bool netEnsureConnected(uint32_t timeoutMs);

bool netTimeValid();
const char* netTimeSource();  // "ntp", "rtc" or "none"
int64_t netUnixMs();          // 0 when the clock is not set

// POSTs size bytes from body to url with the device headers. sessionId may be
// nullptr. Returns the HTTP status, or a negative HTTPClient error code.
int netPost(const char* url, const char* contentType, Stream& body, size_t size, const char* sessionId,
            String* reply);

}  // namespace node
