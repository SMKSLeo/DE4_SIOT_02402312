// SPDX-License-Identifier: MIT
// Tiny test harness for the host-side unit tests (no external dependencies).
#pragma once

#include <cmath>
#include <cstdio>
#include <functional>
#include <string>
#include <vector>

namespace mt {

struct Case {
  const char* name;
  std::function<void()> fn;
};

inline std::vector<Case>& registry() {
  static std::vector<Case> cases;
  return cases;
}

inline int& failures() {
  static int count = 0;
  return count;
}

struct Register {
  Register(const char* name, std::function<void()> fn) { registry().push_back({name, fn}); }
};

template <typename T>
inline std::string str(const T& v) {
  return std::to_string(v);
}
inline std::string str(const std::string& v) { return "\"" + v + "\""; }
inline std::string str(const char* v) { return v ? std::string(v) : "(null)"; }

inline void fail(const char* file, int line, const std::string& msg) {
  std::fprintf(stderr, "  FAIL %s:%d: %s\n", file, line, msg.c_str());
  ++failures();
}

inline int runAll() {
  int failedCases = 0;
  for (const Case& c : registry()) {
    const int before = failures();
    c.fn();
    const bool ok = failures() == before;
    std::printf("%s %s\n", ok ? "[ ok ]" : "[FAIL]", c.name);
    if (!ok) ++failedCases;
  }
  std::printf("\n%zu tests, %d failed\n", registry().size(), failedCases);
  return failedCases == 0 ? 0 : 1;
}

}  // namespace mt

#define MT_CAT2(a, b) a##b
#define MT_CAT(a, b) MT_CAT2(a, b)
#define TEST(name)                                                        \
  static void name();                                                     \
  static mt::Register MT_CAT(reg_, name)(#name, name);                    \
  static void name()

#define CHECK(cond)                                                       \
  do {                                                                    \
    if (!(cond)) mt::fail(__FILE__, __LINE__, "CHECK(" #cond ")");        \
  } while (0)

#define CHECK_EQ(a, b)                                                    \
  do {                                                                    \
    const auto va_ = (a);                                                 \
    const auto vb_ = (b);                                                 \
    if (!(va_ == vb_))                                                    \
      mt::fail(__FILE__, __LINE__,                                        \
               std::string("CHECK_EQ(" #a ", " #b ") got ") +             \
                   mt::str(va_) + " vs " + mt::str(vb_));                 \
  } while (0)

#define CHECK_NEAR(a, b, tol)                                             \
  do {                                                                    \
    const double va_ = (a);                                               \
    const double vb_ = (b);                                               \
    if (!(std::fabs(va_ - vb_) <= (tol)))                                 \
      mt::fail(__FILE__, __LINE__,                                        \
               std::string("CHECK_NEAR(" #a ", " #b ") got ") +           \
                   std::to_string(va_) + " vs " + std::to_string(vb_));   \
  } while (0)
