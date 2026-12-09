// SPDX-License-Identifier: MIT
#include "cmj_detector.h"

#include <math.h>

namespace hs {

constexpr uint32_t CmjDetector::kRingSize;

namespace {
constexpr float kG = 9.81f;  // m/s^2, matches My Jump Lab

inline float absf(float x) { return x < 0 ? -x : x; }
}  // namespace

float heightFromFlightCm(float flightS) { return 100.0f * kG * flightS * flightS / 8.0f; }

void JumpResult::recompute(float fsHz) {
  flightS = static_cast<float>((landingSample - takeoffSample) / fsHz - flightOffsetS);
  heightCm = heightFromFlightCm(flightS);
  if (onsetSample >= 0) {
    tttS = static_cast<float>((takeoffSample - onsetSample) / fsHz);
    rsiMod = tttS > 0 ? (heightCm / 100.0f) / tttS : 0.0f;
  } else {
    tttS = 0.0f;
    rsiMod = 0.0f;
  }
}

CmjDetector::CmjDetector(const DetectorConfig& cfg) : cfg_(cfg) { reset(); }

void CmjDetector::reset() {
  for (uint32_t i = 0; i < kRingSize; ++i) {
    ring_[i] = 1.0f;
    for (int a = 0; a < 6; ++a) raw_[i][a] = 0;
  }
  rawOk_ = true;
  n_ = 0;
  state_ = State::Ground;
  prev_ = 1.0f;
  belowCount_ = 0;
  aboveCount_ = 0;
  crossDown_ = 0;
  crossUp_ = 0;
  takeoff_ = 0;
  landing_ = 0;
  impactEnd_ = 0;
  impactPeak_ = 0;
  armed_ = true;
  lastLanding_ = -1e9;
  lastClipAcc_ = -1;
  lastClipGyr_ = -1;
  jumpCount_ = 0;
  rejected_ = 0;
  last_ = JumpResult();
}

bool CmjDetector::push(const bmi270::RawFrame& f) {
  const float x = f.ax / bmi270::kAccLsbPerG;
  const float y = f.ay / bmi270::kAccLsbPerG;
  const float z = f.az / bmi270::kAccLsbPerG;
  const int16_t raw[6] = {f.gx, f.gy, f.gz, f.ax, f.ay, f.az};
  return step(sqrtf(x * x + y * y + z * z), bmi270::isClipped(f), bmi270::isGyroClipped(f), raw);
}

bool CmjDetector::pushMagnitude(float m, bool clippedAcc, bool clippedGyr) {
  return step(m, clippedAcc, clippedGyr, nullptr);
}

bool CmjDetector::step(float m, bool clippedAcc, bool clippedGyr, const int16_t* raw) {
  const uint32_t n = n_;
  ring_[n % kRingSize] = m;
  if (raw == nullptr) {
    rawOk_ = false;
  } else {
    for (int a = 0; a < 6; ++a) raw_[n % kRingSize][a] = raw[a];
  }
  if (clippedAcc) lastClipAcc_ = n;
  if (clippedGyr) lastClipGyr_ = n;
  const float thr = cfg_.flightThresholdG;
  bool completed = false;

  switch (state_) {
    case State::Ground:
      if (!armed_) {
        // After a rejected long free fall, wait for ground contact first.
        if (m >= thr) armed_ = true;
        break;
      }
      if (m < thr) {
        if (belowCount_ == 0) {
          // Interpolated crossing between samples n-1 and n.
          crossDown_ = (n == 0 || prev_ <= m) ? static_cast<double>(n)
                                              : static_cast<double>(n) - 1.0 + (prev_ - thr) / (prev_ - m);
        }
        if (belowCount_ < 0xFFFF) ++belowCount_;
        // Confirmed free fall, outside the refractory period after a landing.
        if (belowCount_ >= cfg_.takeoffConfirm && crossDown_ - lastLanding_ >= cfg_.refractoryS * cfg_.fsHz) {
          takeoff_ = crossDown_;
          aboveCount_ = 0;
          state_ = State::Flight;
        }
      } else {
        belowCount_ = 0;
      }
      break;

    case State::Flight:
      if (m >= thr) {
        if (aboveCount_ == 0) {
          crossUp_ = (prev_ >= m) ? static_cast<double>(n)
                                  : static_cast<double>(n) - 1.0 + (thr - prev_) / (m - prev_);
        }
        ++aboveCount_;
        if (aboveCount_ >= cfg_.landingConfirm || m >= 1.5f) {
          if (crossUp_ - takeoff_ < cfg_.minFlightS * cfg_.fsHz) {
            // A short dip below the threshold (fast unweighting), not a flight.
            ++rejected_;
            state_ = State::Ground;
            belowCount_ = 0;
          } else {
            landing_ = crossUp_;
            impactPeak_ = m;
            float wait = cfg_.impactWindowS;
            if (cfg_.refineVertical && rawOk_ && cfg_.refineTailS > wait) wait = cfg_.refineTailS;
            impactEnd_ = n + static_cast<uint32_t>(wait * cfg_.fsHz);
            state_ = State::Impact;
          }
        }
      } else {
        aboveCount_ = 0;
        if (static_cast<double>(n) - takeoff_ > cfg_.maxFlightS * cfg_.fsHz * 1.5f) {
          // Far too long to be a jump (dropped node, swinging on a strap).
          ++rejected_;
          state_ = State::Ground;
          belowCount_ = 0;
          armed_ = false;
        }
      }
      break;

    case State::Impact:
      if (m > impactPeak_) impactPeak_ = m;
      if (n >= impactEnd_) {
        completed = finalise();
        state_ = State::Ground;
        belowCount_ = 0;
        aboveCount_ = 0;
      }
      break;
  }

  prev_ = m;
  ++n_;
  return completed;
}

int64_t CmjDetector::findOnset(uint32_t from, uint32_t to, double mu, double sd) const {
  const double thr = fmax(static_cast<double>(cfg_.onsetMinG), cfg_.onsetKSd * sd);
  const double refine = fmax(0.01, cfg_.onsetRefineKSd * sd);
  uint32_t run = 0;
  for (uint32_t k = from; k < to; ++k) {
    if (fabs(at(k) - mu) > thr) {
      if (++run >= cfg_.onsetPersist) {
        // First sample of the run, then back to where the departure began.
        uint32_t j = k + 1 - run;
        while (j > from && fabs(at(j - 1) - mu) > refine) --j;
        return j;
      }
    } else {
      run = 0;
    }
  }
  return -1;
}

bool CmjDetector::finalise() {
  const float fs = cfg_.fsHz;
  lastLanding_ = landing_;

  JumpResult r;
  r.index = static_cast<uint16_t>(jumpCount_ + 1);
  r.takeoffSample = takeoff_;
  r.landingSample = landing_;
  r.onsetSample = -1;
  r.landingPeakG = impactPeak_;
  r.flags = 0;

  // --- Quiet stance: the latest window before take-off with a small SD.
  const uint32_t iTo = static_cast<uint32_t>(takeoff_);
  const uint32_t oldest = (n_ + 1 > kRingSize) ? n_ + 1 - kRingSize : 0;
  const uint32_t backSamples = static_cast<uint32_t>(cfg_.searchBackS * fs);
  const uint32_t searchStart = (iTo > backSamples && iTo - backSamples > oldest) ? iTo - backSamples : oldest;
  const uint32_t w = static_cast<uint32_t>(cfg_.quietWindowS * fs);

  bool quietFound = false;
  uint32_t quietStart = searchStart;
  int64_t baseStart = -1;  // start of the quiet window that set the baseline
  double mu = 1.0, sd = 0.02;
  if (iTo > searchStart + w) {
    // Running sums over the window ending at e (exclusive), moving backwards.
    double s = 0, ss = 0;
    for (uint32_t k = iTo - w; k < iTo; ++k) {
      const double v = at(k);
      s += v;
      ss += v * v;
    }
    for (uint32_t e = iTo;; --e) {
      const double mean = s / w;
      const double var = (ss - w * mean * mean) / (w - 1);
      const double sdev = var > 0 ? sqrt(var) : 0.0;
      if (sdev < cfg_.quietSdMaxG && absf(static_cast<float>(mean - 1.0)) < cfg_.quietMeanTolG) {
        quietFound = true;
        quietStart = e - w;
        baseStart = static_cast<int64_t>(e - w);
        mu = mean;
        sd = sdev;
        break;
      }
      if (e - w <= searchStart) break;
      // Slide one sample back: add sample e-w-1, remove sample e-1.
      const double add = at(e - w - 1), rem = at(e - 1);
      s += add - rem;
      ss += add * add - rem * rem;
    }
  }
  if (!quietFound) {
    r.flags |= kFlagNoQuiet;
  }
  r.quietMeanG = static_cast<float>(mu);
  r.quietSdG = static_cast<float>(sd);

  // --- Movement onset: first clear departure from the quiet baseline,
  // then walk back to where the departure started.
  int64_t onset = findOnset(quietStart, iTo, mu, sd);

  // The latest quiet window can overlap the first, gradual part of the
  // countermovement and bias the baseline low. Re-estimate the baseline from
  // the window that ends just before the provisional onset, then search again.
  if (quietFound && onset >= 0) {
    const uint32_t margin = static_cast<uint32_t>(0.05f * fs);
    const uint32_t o = static_cast<uint32_t>(onset);
    if (o > searchStart + w + margin) {
      const uint32_t end2 = o - margin;
      double s2 = 0, ss2 = 0;
      for (uint32_t k = end2 - w; k < end2; ++k) {
        const double v = at(k);
        s2 += v;
        ss2 += v * v;
      }
      const double mean2 = s2 / w;
      const double var2 = (ss2 - w * mean2 * mean2) / (w - 1);
      const double sd2 = var2 > 0 ? sqrt(var2) : 0.0;
      if (sd2 < cfg_.quietSdMaxG && absf(static_cast<float>(mean2 - 1.0)) < cfg_.quietMeanTolG) {
        mu = mean2;
        sd = sd2;
        r.quietMeanG = static_cast<float>(mu);
        r.quietSdG = static_cast<float>(sd);
        baseStart = static_cast<int64_t>(end2 - w);
        onset = findOnset(end2 - w, iTo, mu, sd);
      }
    }
  }
  if (quietFound && absf(static_cast<float>(mu - 1.0)) > 0.05f) r.flags |= kFlagGravityOdd;
  if (onset >= 0 && takeoff_ - static_cast<double>(onset) >= cfg_.minTttS * fs) {
    r.onsetSample = static_cast<double>(onset);
  } else {
    r.flags |= kFlagNoOnset;
  }

  // --- Propulsion peak and unweighting minimum between onset and take-off.
  const uint32_t oneSecond = static_cast<uint32_t>(fs);
  const uint32_t from = r.onsetSample >= 0 ? static_cast<uint32_t>(r.onsetSample)
                                           : (iTo > oneSecond ? iTo - oneSecond : 0);
  float peak = 0.0f, trough = 99.0f;
  for (uint32_t k = (from > oldest ? from : oldest); k <= iTo; ++k) {
    const float v = at(k);
    if (v > peak) peak = v;
    if (v < trough) trough = v;
  }
  r.propulsionPeakG = peak;
  r.unweightMinG = trough;
  if (peak < cfg_.propulsionMinG) r.flags |= kFlagWeakPropulsion;
  if (impactPeak_ < cfg_.impactMinG) r.flags |= kFlagNoImpact;

  // --- Clipping anywhere from onset to the end of the impact window.
  const int64_t clipFrom = r.onsetSample >= 0 ? static_cast<int64_t>(r.onsetSample) : static_cast<int64_t>(from);
  if (lastClipAcc_ >= clipFrom) r.flags |= kFlagClipAcc;
  if (lastClipGyr_ >= clipFrom) r.flags |= kFlagClipGyr;

  // --- v2: refine take-off and landing on the vertical component.
  r.flightOffsetS = 0.0f;
  r.refined = false;
  if (cfg_.refineVertical && rawOk_ && quietFound && r.onsetSample >= 0 && baseStart >= static_cast<int64_t>(oldest)) {
    double tk = 0, ld = 0;
    float impact = 0;
    const uint32_t base = static_cast<uint32_t>(baseStart);
    const bool ok = refineVertical(base, w, static_cast<uint32_t>(r.onsetSample), iTo, static_cast<uint32_t>(landing_),
                                   &tk, &ld, &impact);
    if (impact < cfg_.impactMinG) r.flags |= kFlagNoImpact;
    if (!ok || ld <= tk) {
      r.flags |= kFlagFlightRange;  // events not trusted: keep the |a| events, show "?"
    } else {
      r.takeoffSample = tk;
      r.landingSample = ld;
      r.flightOffsetS = cfg_.flightOffsetS;
      r.refined = true;
    }
  }

  r.recompute(fs);
  // Plausible CMJ flight: about 0.25 s (8 cm) to 0.95 s (110 cm).
  if (r.flightS < 0.25f || r.flightS > 0.95f) r.flags |= kFlagFlightRange;

  // Confidence: share of the six quality checks that passed.
  const uint16_t checks[6] = {kFlagNoQuiet, kFlagNoOnset, kFlagFlightRange, kFlagWeakPropulsion, kFlagNoImpact,
                              static_cast<uint16_t>(kFlagClipAcc | kFlagClipGyr)};
  int passed = 0;
  for (uint16_t c : checks) passed += (r.flags & c) ? 0 : 1;
  r.confidence = static_cast<float>(passed) / 6.0f;

  ++jumpCount_;
  last_ = r;
  return true;
}

bool CmjDetector::refineVertical(uint32_t base, uint32_t w, uint32_t onset, uint32_t iTo, uint32_t iLd, double* takeoff,
                                 double* landing, float* impactG) const {
  // Gravity direction from the quiet-stance window [base, base + w).
  float gx = 0, gy = 0, gz = 0;
  for (uint32_t k = base; k < base + w; ++k) {
    const int16_t* f = raw_[k % kRingSize];
    gx += f[3];
    gy += f[4];
    gz += f[5];
  }
  const float inv = 1.0f / (static_cast<float>(w) * bmi270::kAccLsbPerG);
  gx *= inv;
  gy *= inv;
  gz *= inv;
  const float gNorm = sqrtf(gx * gx + gy * gy + gz * gz);
  if (gNorm < 0.5f) return false;
  // Attitude quaternion (w, x, y, z): shortest arc from the gravity direction to +Z.
  float qw, qx, qy, qz;
  const float c = gz / gNorm;
  if (c < -0.999999f) {
    qw = 0;
    qx = 1;
    qy = 0;
    qz = 0;
  } else {
    qw = 1.0f + c;
    qx = gy / gNorm;
    qy = -gx / gNorm;
    qz = 0;
    const float qn = sqrtf(qw * qw + qx * qx + qy * qy + qz * qz);
    qw /= qn;
    qx /= qn;
    qy /= qn;
    qz /= qn;
  }
  const float thr = cfg_.flightThresholdG;
  const float dt = 1.0f / cfg_.fsHz;
  const float radPerLsb = 3.14159265f / (180.0f * bmi270::kGyrLsbPerDps);
  const uint32_t tail = static_cast<uint32_t>(cfg_.refineTailS * cfg_.fsHz);
  const uint32_t last = (iLd + tail < n_) ? iLd + tail : n_;
  float peak = -1e9f, imp = -1e9f, prev = 0;
  int64_t peakK = -1;
  bool haveTk = false, haveUp = false, haveLd = false;
  double tk = 0, lastUp = 0, ld = 0;
  for (uint32_t k = base; k <= last; ++k) {
    const int16_t* f = raw_[k % kRingSize];
    const float ax = f[3] / bmi270::kAccLsbPerG, ay = f[4] / bmi270::kAccLsbPerG, az = f[5] / bmi270::kAccLsbPerG;
    const float fz = (2.0f * (qx * qz - qy * qw) * ax + 2.0f * (qy * qz + qx * qw) * ay +
                      (1.0f - 2.0f * (qx * qx + qy * qy)) * az) /
                     gNorm;
    if (k >= onset) {
      if (k <= iTo && fz > peak) {
        peak = fz;
        peakK = k;
        haveTk = false;
        haveUp = false;
      } else if (k > base && peakK >= 0 && static_cast<int64_t>(k) > peakK) {
        if (!haveTk && prev >= thr && fz < thr) {
          tk = static_cast<double>(k) - 1.0 + (prev - thr) / (prev - fz);
          haveTk = true;
        } else if (haveTk && prev < thr && fz >= thr) {
          lastUp = static_cast<double>(k) - 1.0 + (thr - prev) / (fz - prev);
          haveUp = true;
        }
      }
      if (k >= iLd && fz > imp) {
        imp = fz;
        haveLd = haveUp;
        ld = lastUp;
      }
    }
    prev = fz;
    // Body-frame rotation over one sample: q <- q * dq.
    const float wx = f[0] * radPerLsb * dt, wy = f[1] * radPerLsb * dt, wz = f[2] * radPerLsb * dt;
    const float ang = sqrtf(wx * wx + wy * wy + wz * wz);
    if (ang > 0) {
      const float s = sinf(ang / 2) / ang, cw = cosf(ang / 2);
      const float dx = wx * s, dy = wy * s, dz = wz * s;
      const float nw = qw * cw - qx * dx - qy * dy - qz * dz;
      const float nx = qw * dx + qx * cw + qy * dz - qz * dy;
      const float ny = qw * dy - qx * dz + qy * cw + qz * dx;
      const float nz = qw * dz + qx * dy - qy * dx + qz * cw;
      const float qn = sqrtf(nw * nw + nx * nx + ny * ny + nz * nz);
      qw = nw / qn;
      qx = nx / qn;
      qy = ny / qn;
      qz = nz / qn;
    }
  }
  *impactG = imp;
  *takeoff = tk;
  *landing = ld;
  return haveTk && haveLd;
}

}  // namespace hs
