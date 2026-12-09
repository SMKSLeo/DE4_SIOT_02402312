// SPDX-License-Identifier: MIT
// HonestSignal - streaming countermovement-jump detector.
//
// Works on the magnitude of the accelerometer signal (specific force, in g),
// which does not depend on how the node is oriented on the belt:
//
//   quiet stance  |a| ~ 1 g, small SD   -> personal baseline for this jump
//   onset         |a| leaves the baseline by max(0.05 g, 5 SD)
//   propulsion    |a| peaks above body weight (> 1.3 g)
//   take-off      |a| falls below 0.35 g and stays there (free fall)
//   landing       |a| rises above 0.35 g again, followed by an impact peak
//
// v2 (9 Dec 2026). The |a| events find the jump, but on the belt the node
// rocks for ~0.15 s after take-off and before landing, which keeps |a| above
// the threshold: v1 read flight time ~0.2 s short against video. When raw
// frames are available, take-off and landing are therefore refined on the
// vertical component of specific force (gravity direction from the quiet
// stance, attitude tracked with the gyroscope):
//   take-off      first crossing below 0.35 g after the propulsion peak
//   landing       last crossing above 0.35 g before the impact peak
//
// Flight time = landing - take-off (crossings interpolated between samples),
// minus a constant offset measured against 120 fps video. Jump height =
// g t^2 / 8 (flight-time method, as My Jump Lab), with g = 9.81 m/s^2.
//
// The same algorithm is implemented in Python (analysis/honestsignal/detector.py)
// and the two are cross-checked in CI on synthetic jumps.
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "bmi270.h"

namespace hs {

struct DetectorConfig {
  float fsHz;                 // sample rate used to convert samples to seconds
  float flightThresholdG;     // |a| below this means no ground contact
  uint16_t takeoffConfirm;    // samples below threshold to confirm a flight
  uint16_t landingConfirm;    // samples above threshold to confirm a landing
  float minFlightS;           // shorter dips are not flights
  float maxFlightS;           // longer free fall is not a CMJ
  float quietWindowS;         // length of the quiet-stance window
  float quietSdMaxG;          // SD of |a| allowed in quiet stance
  float quietMeanTolG;        // quiet-stance mean must lie within 1 g +/- this
  float onsetMinG;            // minimum deviation that counts as movement onset
  float onsetKSd;             // onset threshold = max(onsetMinG, onsetKSd * quiet SD)
  uint16_t onsetPersist;     // samples the deviation must persist (rejects single spikes)
  float onsetRefineKSd;       // walk back from the crossing while deviation > this * SD
  float searchBackS;          // look this far before take-off for quiet stance
  float minTttS;              // onset must be at least this long before take-off
  float propulsionMinG;       // propulsion peak below this is flagged
  float impactMinG;           // landing peak below this is flagged
  float impactWindowS;        // window after landing searched for the impact peak
  float refractoryS;          // after a landing, ignore new take-offs for this long
  // v2 (9 Dec 2026): refine take-off and landing on the vertical component of
  // specific force. Co-test against video showed the node rocking on the belt
  // for ~0.15 s after take-off and before landing; the rocking is mostly not
  // vertical, so it keeps |a| above the threshold but drops out of the
  // gravity-aligned component (attitude tracked with the gyroscope).
  bool refineVertical;        // needs raw frames (push(), not pushMagnitude())
  float refineTailS;          // wait this long after the |a| landing for the impact peak
  float flightOffsetS;        // constant offset against 120 fps video, subtracted when refined

  DetectorConfig()
      : fsHz(800.0f),
        flightThresholdG(0.35f),
        takeoffConfirm(8),
        landingConfirm(3),
        minFlightS(0.20f),
        maxFlightS(1.00f),
        quietWindowS(0.50f),
        quietSdMaxG(0.05f),
        quietMeanTolG(0.10f),
        onsetMinG(0.05f),
        onsetKSd(5.0f),
        onsetPersist(12),
        onsetRefineKSd(2.0f),
        searchBackS(3.0f),
        minTttS(0.20f),
        propulsionMinG(1.30f),
        impactMinG(2.00f),
        impactWindowS(0.15f),
        refractoryS(0.50f),
        refineVertical(true),
        refineTailS(0.30f),
        flightOffsetS(0.028f) {}
};

// Quality flags (bit mask). Critical flags make the on-screen height show "?".
enum JumpFlag : uint16_t {
  kFlagClipAcc = 1u << 0,          // accelerometer clipped during the jump
  kFlagClipGyr = 1u << 1,          // gyroscope clipped during the jump
  kFlagNoQuiet = 1u << 2,          // no quiet stance found before the jump
  kFlagNoOnset = 1u << 3,          // movement onset not found
  kFlagFlightRange = 1u << 4,      // flight time outside the plausible CMJ range
  kFlagWeakPropulsion = 1u << 5,   // propulsion peak below propulsionMinG
  kFlagNoImpact = 1u << 6,         // landing peak below impactMinG
  kFlagFifoOverflow = 1u << 7,     // samples were lost during the jump (set by the node)
  kFlagGravityOdd = 1u << 8,       // quiet-stance mean far from 1 g
  kFlagVoided = 1u << 9,           // athlete voided the jump with KEY2 (set by the node)
};

constexpr uint16_t kCriticalFlags = kFlagClipAcc | kFlagFlightRange | kFlagNoImpact | kFlagFifoOverflow |
                                    kFlagVoided;

struct JumpResult {
  uint16_t index;            // 1-based within the set
  // Times in samples since the detector was reset (fractional where interpolated)
  double takeoffSample;
  double landingSample;
  double onsetSample;        // < 0 when not found
  // Derived values (recompute() refreshes them for a new sample rate)
  float flightS;
  float heightCm;
  float tttS;                // time to take-off: onset -> take-off
  float rsiMod;              // height (m) / time to take-off (s)
  // Signal features
  float propulsionPeakG;
  float unweightMinG;
  float landingPeakG;
  float quietMeanG;
  float quietSdG;
  uint16_t flags;
  float confidence;          // share of quality checks passed, 0..1
  float flightOffsetS;       // subtracted from the event interval (0 when not refined)
  bool refined;              // events refined on the vertical component (v2)

  void recompute(float fsHz);
  bool critical() const { return (flags & kCriticalFlags) != 0; }
};

// Height from flight time (s), flight-time method with g = 9.81 m/s^2.
float heightFromFlightCm(float flightS);

class CmjDetector {
 public:
  enum class State : uint8_t { Ground, Flight, Impact };

  explicit CmjDetector(const DetectorConfig& cfg = DetectorConfig());

  void reset();
  void setSampleRate(float fsHz) { cfg_.fsHz = fsHz; }
  const DetectorConfig& config() const { return cfg_; }

  // Feeds one frame. Returns true when a jump has just been completed;
  // read it with lastJump().
  bool push(const bmi270::RawFrame& frame);

  // Same, for an |a| value in g (used by tests that bypass raw frames).
  bool pushMagnitude(float magG, bool clippedAcc = false, bool clippedGyr = false);

  const JumpResult& lastJump() const { return last_; }
  State state() const { return state_; }
  uint32_t samples() const { return n_; }
  uint16_t jumpCount() const { return jumpCount_; }
  uint32_t rejectedEvents() const { return rejected_; }

  static constexpr uint32_t kRingSize = 4096;  // > (searchBack + maxFlight + impact) * 800 Hz

 private:
  float at(uint32_t sampleIndex) const { return ring_[sampleIndex % kRingSize]; }
  bool step(float m, bool clippedAcc, bool clippedGyr, const int16_t* raw);
  bool finalise();
  int64_t findOnset(uint32_t from, uint32_t to, double mu, double sd) const;
  // Returns false when no take-off or landing crossing was found.
  bool refineVertical(uint32_t base, uint32_t w, uint32_t onset, uint32_t iTo, uint32_t iLd, double* takeoff,
                      double* landing, float* impactG) const;

  DetectorConfig cfg_;
  float ring_[kRingSize];
  int16_t raw_[kRingSize][6];  // gx, gy, gz, ax, ay, az (FIFO order) for the refinement
  bool rawOk_;                 // false once a sample arrives without its raw frame
  uint32_t n_;               // samples pushed so far
  State state_;
  float prev_;               // previous |a|
  uint16_t belowCount_;
  uint16_t aboveCount_;
  double crossDown_;         // candidate take-off (interpolated sample index)
  double crossUp_;           // candidate landing
  double takeoff_;
  double landing_;
  uint32_t impactEnd_;
  float impactPeak_;
  bool armed_;               // false after a rejected free fall until ground contact
  double lastLanding_;
  int64_t lastClipAcc_;
  int64_t lastClipGyr_;
  uint16_t jumpCount_;
  uint32_t rejected_;
  JumpResult last_;
};

}  // namespace hs
