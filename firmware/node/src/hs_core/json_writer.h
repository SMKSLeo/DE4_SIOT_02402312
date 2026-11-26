// SPDX-License-Identifier: MIT
// Minimal JSON writer into a fixed buffer (no heap). Escapes strings and
// writes non-finite numbers as null. ok() turns false if the buffer was too
// small, in which case the output must not be sent.
#pragma once

#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace hs {

class JsonWriter {
 public:
  JsonWriter(char* buf, size_t cap) : buf_(buf), cap_(cap), len_(0), ok_(cap > 0), depth_(0) {
    if (cap_) buf_[0] = '\0';
    first_[0] = true;
  }

  JsonWriter& beginObject(const char* key = nullptr) { return open(key, '{'); }
  JsonWriter& endObject() { return close('}'); }
  JsonWriter& beginArray(const char* key = nullptr) { return open(key, '['); }
  JsonWriter& endArray() { return close(']'); }

  JsonWriter& str(const char* key, const char* value) {
    prefix(key);
    if (!value) return raw("null");
    return escaped(value);
  }

  JsonWriter& num(const char* key, double value, int decimals = 3) {
    prefix(key);
    if (!isfinite(value)) return raw("null");
    char tmp[40];
    snprintf(tmp, sizeof(tmp), "%.*f", decimals, value);
    return raw(tmp);
  }

  JsonWriter& integer(const char* key, long long value) {
    prefix(key);
    char tmp[24];
    snprintf(tmp, sizeof(tmp), "%lld", value);
    return raw(tmp);
  }

  JsonWriter& boolean(const char* key, bool value) {
    prefix(key);
    return raw(value ? "true" : "false");
  }

  JsonWriter& null(const char* key) {
    prefix(key);
    return raw("null");
  }

  bool ok() const { return ok_ && depth_ == 0; }
  size_t length() const { return len_; }
  const char* c_str() const { return buf_; }

 private:
  static constexpr int kMaxDepth = 8;

  JsonWriter& open(const char* key, char bracket) {
    prefix(key);
    const char s[2] = {bracket, '\0'};
    raw(s);
    if (depth_ + 1 >= kMaxDepth) {
      ok_ = false;
      return *this;
    }
    ++depth_;
    first_[depth_] = true;
    return *this;
  }

  JsonWriter& close(char bracket) {
    if (depth_ == 0) {
      ok_ = false;
      return *this;
    }
    --depth_;
    const char s[2] = {bracket, '\0'};
    return raw(s);
  }

  void prefix(const char* key) {
    if (depth_ > 0) {
      if (!first_[depth_]) raw(",");
      first_[depth_] = false;
    }
    if (key) {
      escaped(key);
      raw(":");
    }
  }

  JsonWriter& escaped(const char* value) {
    raw("\"");
    for (const char* p = value; *p; ++p) {
      const unsigned char c = static_cast<unsigned char>(*p);
      switch (c) {
        case '"': raw("\\\""); break;
        case '\\': raw("\\\\"); break;
        case '\n': raw("\\n"); break;
        case '\r': raw("\\r"); break;
        case '\t': raw("\\t"); break;
        default:
          if (c < 0x20) {
            char esc[8];
            snprintf(esc, sizeof(esc), "\\u%04x", c);
            raw(esc);
          } else {
            const char one[2] = {static_cast<char>(c), '\0'};
            raw(one);
          }
      }
    }
    return raw("\"");
  }

  JsonWriter& raw(const char* s) {
    const size_t n = strlen(s);
    if (!ok_ || len_ + n + 1 > cap_) {
      ok_ = false;
      return *this;
    }
    memcpy(buf_ + len_, s, n + 1);
    len_ += n;
    return *this;
  }

  char* buf_;
  size_t cap_;
  size_t len_;
  bool ok_;
  int depth_;
  bool first_[kMaxDepth];
};

}  // namespace hs
