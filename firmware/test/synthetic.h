// SPDX-License-Identifier: MIT
// Deterministic synthetic CMJ profiles for the host tests.
//
// |a| (specific force, g) for one countermovement jump, built from the same
// phase model as analysis/honestsignal/simulate.py:
//   quiet stance -> unweighting dip -> braking/propulsion hump ->
//   release to 0 g at take-off -> free fall -> landing impact -> quiet stance.
// The hump amplitude is solved so that the take-off velocity matches the
// requested flight time (impulse-momentum), so the profile is physically
// consistent. This verifies the implementation, not the physiology:
// agreement with reality is established against video (docs/validation.md).
#pragma once

#include <cmath>
#include <vector>

namespace synth {

struct CmjSpec {
  double fs = 800.0;
  double quietBeforeS = 2.0;
  double unweightS = 0.35;   // Tu
  double unweightDepth = 0.6;  // Au, g below body weight
  double humpS = 0.45;       // Th
  double releaseS = 0.06;    // Tr, body weight -> 0 at take-off
  double flightS = 0.60;     // true flight time
  double landingTau = 0.035;
  double landingStepTau = 0.05;
  double quietAfterS = 2.0;
  double noiseAmp = 0.004;   // deterministic sway, g
  double wobbleAmp = 0.03;   // strap wobble during flight, g
};

struct CmjTruth {
  double onsetS;
  double takeoffS;
  double landingS;
};

constexpr double kG = 9.81;

inline double sq(double x) { return x * x; }

// Returns |a| samples and fills the true event times (seconds from start).
inline std::vector<float> makeCmj(const CmjSpec& s, CmjTruth* truth) {
  const double pi = 3.14159265358979323846;
  const double vTo = kG * s.flightS / 2.0;  // take-off velocity for this flight time
  // Net impulse from onset to take-off must equal vTo:
  //   -Au*Tu/2 + Ah*2*Th/pi - Tr/2 = vTo/g
  const double ah = (vTo / kG + s.unweightDepth * s.unweightS / 2.0 + s.releaseS / 2.0) * pi / (2.0 * s.humpS);
  // Landing: alpha impulse plus a smooth step back to body weight; net
  // impulse A*tau*e - tauStep = vTo/g stops the fall.
  const double al = (vTo / kG + s.landingStepTau) / (s.landingTau * std::exp(1.0));

  const double t0 = s.quietBeforeS;
  const double t1 = t0 + s.unweightS;
  const double t2 = t1 + s.humpS;
  const double t3 = t2 + s.releaseS;  // take-off
  const double t4 = t3 + s.flightS;   // landing
  const double tEnd = t4 + s.quietAfterS;
  if (truth) {
    truth->onsetS = t0;
    truth->takeoffS = t3;
    truth->landingS = t4;
  }
  std::vector<float> out;
  const size_t n = static_cast<size_t>(tEnd * s.fs);
  out.reserve(n);
  for (size_t i = 0; i < n; ++i) {
    const double t = static_cast<double>(i) / s.fs;
    const double noise = s.noiseAmp * (std::sin(2 * pi * 1.3 * t) + 0.5 * std::sin(2 * pi * 7.1 * t + 1.0));
    double m;
    if (t < t0) {
      m = 1.0 + noise;
    } else if (t < t1) {
      m = 1.0 - s.unweightDepth * sq(std::sin(pi * (t - t0) / s.unweightS)) + noise;
    } else if (t < t2) {
      m = 1.0 + ah * std::sin(pi * (t - t1) / s.humpS) + noise;
    } else if (t < t3) {
      m = 0.5 * (1.0 + std::cos(pi * (t - t2) / s.releaseS));
    } else if (t < t4) {
      m = std::fabs(s.wobbleAmp * std::sin(2 * pi * 18.0 * (t - t3)) * std::exp(-(t - t3) / 0.15));
    } else {
      const double u = t - t4;
      m = al * (u / s.landingTau) * std::exp(1.0 - u / s.landingTau) + (1.0 - std::exp(-u / s.landingStepTau)) +
          noise;
    }
    out.push_back(static_cast<float>(m));
  }
  return out;
}

}  // namespace synth
