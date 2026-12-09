// SPDX-License-Identifier: MIT
#include <cmath>
#include <vector>

#include "../node/src/hs_core/cmj_detector.h"
#include "mini_test.h"
#include "synthetic.h"

using hs::CmjDetector;
using hs::JumpResult;
using hs::DetectorConfig;
using hs::kCriticalFlags;

namespace {

std::vector<JumpResult> runMagnitudes(const std::vector<float>& m, CmjDetector& det) {
  std::vector<JumpResult> jumps;
  for (float v : m) {
    if (det.pushMagnitude(v)) jumps.push_back(det.lastJump());
  }
  return jumps;
}

// Where the continuous release phase crosses the flight threshold:
// (1 + cos(pi*tau/Tr)) / 2 = thr  ->  lead before take-off = Tr * (1 - acos(2 thr - 1)/pi).
double releaseLeadS(double releaseS, double thr) {
  return releaseS * (1.0 - std::acos(2.0 * thr - 1.0) / 3.14159265358979323846);
}

}  // namespace

TEST(height_from_flight_time_matches_my_jump_lab) {
  // My Jump Lab CSV, 2026-09-11: 695.83 ms -> 59.37 cm (g = 9.81).
  CHECK_NEAR(hs::heightFromFlightCm(0.69583f), 59.37, 0.01);
  CHECK_NEAR(hs::heightFromFlightCm(0.0f), 0.0, 1e-9);
}

TEST(single_cmj_detected_with_expected_timing) {
  synth::CmjSpec spec;
  synth::CmjTruth truth;
  const std::vector<float> m = synth::makeCmj(spec, &truth);
  CmjDetector det;
  const std::vector<JumpResult> jumps = runMagnitudes(m, det);
  CHECK_EQ(jumps.size(), static_cast<size_t>(1));
  if (jumps.empty()) return;
  const JumpResult& j = jumps[0];
  const double fs = spec.fs;
  const double lead = releaseLeadS(spec.releaseS, det.config().flightThresholdG);
  // Take-off is detected where the release crosses 0.35 g, `lead` before true take-off.
  CHECK_NEAR(j.takeoffSample / fs, truth.takeoffS - lead, 1.5 / fs);
  // Landing is detected within a few milliseconds of true landing.
  CHECK(j.landingSample / fs >= truth.landingS - 1.0 / fs);
  CHECK(j.landingSample / fs <= truth.landingS + 3e-3);
  // Flight time carries the take-off lead as a positive bias.
  CHECK_NEAR(j.flightS, spec.flightS + lead, 4e-3);
  // Onset is found shortly after the true start of the (gradual) unweighting.
  CHECK(j.onsetSample >= 0);
  CHECK(j.onsetSample / fs >= truth.onsetS - 2.0 / fs);
  CHECK(j.onsetSample / fs <= truth.onsetS + 0.030);
  CHECK_EQ(j.flags, static_cast<uint16_t>(0));
  CHECK_NEAR(j.confidence, 1.0, 1e-6);
  CHECK(j.propulsionPeakG > 2.0f);
  CHECK(j.unweightMinG < 0.5f);
  CHECK(j.landingPeakG > 3.0f);
  CHECK_NEAR(j.quietMeanG, 1.0, 0.01);
  CHECK(j.rsiMod > 0.4f && j.rsiMod < 0.9f);
}

TEST(flight_error_is_stable_across_heights) {
  // The bias must not depend on jump height: only the release shape sets it.
  std::vector<double> err;
  for (double flight : {0.45, 0.55, 0.65, 0.75}) {
    synth::CmjSpec spec;
    spec.flightS = flight;
    CmjDetector det;
    const std::vector<JumpResult> jumps = runMagnitudes(synth::makeCmj(spec, nullptr), det);
    CHECK_EQ(jumps.size(), static_cast<size_t>(1));
    if (!jumps.empty()) err.push_back(jumps[0].flightS - flight);
  }
  if (err.size() == 4) {
    double lo = err[0], hi = err[0];
    for (double e : err) {
      lo = std::fmin(lo, e);
      hi = std::fmax(hi, e);
    }
    CHECK(hi - lo < 2.0 / 800.0);  // within two samples across 45-75 cm
  }
}

TEST(six_jumps_in_a_set_are_counted) {
  std::vector<float> all;
  for (int k = 0; k < 6; ++k) {
    synth::CmjSpec spec;
    spec.flightS = 0.58 + 0.02 * k;
    const std::vector<float> m = synth::makeCmj(spec, nullptr);
    all.insert(all.end(), m.begin(), m.end());
  }
  CmjDetector det;
  const std::vector<JumpResult> jumps = runMagnitudes(all, det);
  CHECK_EQ(jumps.size(), static_cast<size_t>(6));
  for (size_t i = 0; i < jumps.size(); ++i) {
    CHECK_EQ(jumps[i].index, static_cast<uint16_t>(i + 1));
    CHECK_EQ(jumps[i].flags, static_cast<uint16_t>(0));
  }
}

TEST(short_dip_during_unweighting_is_not_a_flight) {
  // A fast countermovement can dip below 0.35 g for tens of milliseconds.
  synth::CmjSpec spec;
  spec.unweightDepth = 0.85;  // dips to 0.15 g
  CmjDetector det;
  const std::vector<JumpResult> jumps = runMagnitudes(synth::makeCmj(spec, nullptr), det);
  CHECK_EQ(jumps.size(), static_cast<size_t>(1));
  CHECK(det.rejectedEvents() >= 1u);
  if (!jumps.empty()) CHECK_NEAR(jumps[0].flightS, spec.flightS, 0.03);
}

TEST(long_free_fall_is_rejected) {
  std::vector<float> m(1600, 1.0f);
  m.insert(m.end(), 1400, 0.0f);  // 1.75 s of free fall: a dropped node
  m.insert(m.end(), 80, 5.0f);
  m.insert(m.end(), 1600, 1.0f);
  CmjDetector det;
  const std::vector<JumpResult> jumps = runMagnitudes(m, det);
  CHECK_EQ(jumps.size(), static_cast<size_t>(0));
  CHECK(det.rejectedEvents() >= 1u);
}

TEST(missing_quiet_stance_is_flagged) {
  synth::CmjSpec spec;
  spec.quietBeforeS = 0.3;  // shorter than the 0.5 s quiet window
  CmjDetector det;
  const std::vector<JumpResult> jumps = runMagnitudes(synth::makeCmj(spec, nullptr), det);
  CHECK_EQ(jumps.size(), static_cast<size_t>(1));
  if (!jumps.empty()) {
    CHECK((jumps[0].flags & hs::kFlagNoQuiet) != 0);
    CHECK(jumps[0].confidence < 1.0f);
  }
}

TEST(clipping_is_flagged) {
  synth::CmjSpec spec;
  synth::CmjTruth truth;
  const std::vector<float> m = synth::makeCmj(spec, &truth);
  CmjDetector det;
  std::vector<JumpResult> jumps;
  const size_t clipAt = static_cast<size_t>((truth.landingS + 0.02) * spec.fs);
  for (size_t i = 0; i < m.size(); ++i) {
    if (det.pushMagnitude(m[i], i == clipAt, false)) jumps.push_back(det.lastJump());
  }
  CHECK_EQ(jumps.size(), static_cast<size_t>(1));
  if (!jumps.empty()) {
    CHECK((jumps[0].flags & hs::kFlagClipAcc) != 0);
    CHECK(jumps[0].critical());
  }
}

TEST(recompute_rescales_to_measured_rate) {
  synth::CmjSpec spec;
  CmjDetector det;
  const std::vector<JumpResult> jumps = runMagnitudes(synth::makeCmj(spec, nullptr), det);
  CHECK_EQ(jumps.size(), static_cast<size_t>(1));
  if (jumps.empty()) return;
  JumpResult j = jumps[0];
  const float f800 = j.flightS;
  j.recompute(792.0f);  // sensor clock 1 % slow -> same samples span more time
  CHECK_NEAR(j.flightS, f800 * 800.0 / 792.0, 1e-5);
  CHECK_NEAR(j.heightCm, hs::heightFromFlightCm(j.flightS), 1e-4);
}

TEST(raw_frames_and_magnitudes_agree) {
  // Feeding raw frames (z axis only) gives the same jump as feeding |a|.
  synth::CmjSpec spec;
  const std::vector<float> m = synth::makeCmj(spec, nullptr);
  DetectorConfig v1;
  v1.refineVertical = false;  // compare the |a| stage only
  CmjDetector a(v1), b;
  JumpResult ja = JumpResult(), jb = JumpResult();
  int na = 0, nb = 0;
  for (float v : m) {
    hs::bmi270::RawFrame f = {0, 0, 0, 0, 0, static_cast<int16_t>(std::lround(v * 2048.0f))};
    if (a.push(f)) { ja = a.lastJump(); ++na; }
    const float q = static_cast<int16_t>(std::lround(v * 2048.0f)) / 2048.0f;
    if (b.pushMagnitude(std::fabs(q))) { jb = b.lastJump(); ++nb; }
  }
  CHECK_EQ(na, 1);
  CHECK_EQ(nb, 1);
  CHECK_NEAR(ja.takeoffSample, jb.takeoffSample, 1e-6);
  CHECK_NEAR(ja.landingSample, jb.landingSample, 1e-6);
}

// v2: with raw frames, take-off and landing are refined on the vertical component.
static std::vector<hs::bmi270::RawFrame> zOnlyFrames(const std::vector<float>& m) {
  std::vector<hs::bmi270::RawFrame> out;
  for (float v : m) out.push_back({0, 0, 0, 0, 0, static_cast<int16_t>(std::lround(v * 2048.0f))});
  return out;
}

TEST(vertical_refinement_keeps_a_clean_jump) {
  // Without rocking the vertical crossings are the |a| crossings; only the
  // constant offset is subtracted.
  synth::CmjSpec spec;
  const std::vector<float> m = synth::makeCmj(spec, nullptr);
  DetectorConfig v1;
  v1.refineVertical = false;
  CmjDetector a(v1), b;
  JumpResult ja = JumpResult(), jb = JumpResult();
  for (const auto& f : zOnlyFrames(m)) {
    if (a.push(f)) ja = a.lastJump();
    if (b.push(f)) jb = b.lastJump();
  }
  CHECK(jb.refined);
  CHECK(!ja.refined);
  CHECK_NEAR(jb.takeoffSample, ja.takeoffSample, 1.0);
  CHECK_NEAR(jb.landingSample, ja.landingSample, 1.0);
  CHECK_NEAR(jb.flightS, (jb.landingSample - jb.takeoffSample) / 800.0 - 0.028, 1e-5);
  CHECK_EQ(jb.flags & kCriticalFlags, 0);
}

TEST(vertical_refinement_ignores_rocking_after_takeoff) {
  // The failure seen on 9 Dec: after take-off the node rocks on the belt. A
  // 1.5 g horizontal oscillation for 150 ms keeps |a| above 0.35 g, so the
  // |a| take-off comes late; the vertical component does not see it.
  synth::CmjSpec spec;
  synth::CmjTruth truth;
  const std::vector<float> m = synth::makeCmj(spec, &truth);
  std::vector<hs::bmi270::RawFrame> frames = zOnlyFrames(m);
  const size_t k0 = static_cast<size_t>(truth.takeoffS * spec.fs) + 2;
  const size_t k1 = k0 + static_cast<size_t>(0.15 * spec.fs);
  for (size_t k = k0; k < k1; ++k) {
    const double t = static_cast<double>(k - k0) / spec.fs;
    frames[k].ax = static_cast<int16_t>(std::lround(1.5 * std::sin(2 * 3.14159265358979 * 25.0 * t) * 2048.0));
  }
  DetectorConfig v1;
  v1.refineVertical = false;
  CmjDetector a(v1), b;
  JumpResult ja = JumpResult(), jb = JumpResult();
  int na = 0, nb = 0;
  for (const auto& f : frames) {
    if (a.push(f)) { ja = a.lastJump(); ++na; }
    if (b.push(f)) { jb = b.lastJump(); ++nb; }
  }
  CHECK_EQ(na, 1);
  CHECK_EQ(nb, 1);
  // Reference: the same jump without rocking, |a| events.
  CmjDetector c(v1);
  JumpResult jc = JumpResult();
  for (const auto& f : zOnlyFrames(m))
    if (c.push(f)) jc = c.lastJump();
  CHECK(ja.flightS < jc.flightS - 0.10);  // v1 loses most of the rocking
  CHECK(jb.refined);
  CHECK_NEAR(jb.flightS + 0.028, jc.flightS, 0.002);  // v2 recovers it
}
