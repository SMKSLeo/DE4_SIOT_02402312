// SPDX-License-Identifier: MIT
// Runs the on-device CMJ detector over a CSV of raw IMU frames and prints one
// JSON object per detected jump. Used to cross-check the C++ detector against
// the Python reference (analysis/tests/test_cross_check.py).
//
//   detect_csv FILE.csv [FS_HZ]
//
// CSV columns: gx,gy,gz,ax,ay,az (raw int16 counts, FIFO order); an optional
// header line is skipped.
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "../node/src/hs_core/cmj_detector.h"
#include "../node/src/hs_core/json_writer.h"

int main(int argc, char** argv) {
  if (argc < 2) {
    std::fprintf(stderr, "usage: %s FILE.csv [FS_HZ]\n", argv[0]);
    return 2;
  }
  FILE* f = std::fopen(argv[1], "r");
  if (!f) {
    std::perror(argv[1]);
    return 2;
  }
  hs::DetectorConfig cfg;
  if (argc >= 3) cfg.fsHz = static_cast<float>(std::atof(argv[2]));
  static hs::CmjDetector det(cfg);
  char line[256];
  while (std::fgets(line, sizeof(line), f)) {
    int v[6];
    if (std::sscanf(line, "%d,%d,%d,%d,%d,%d", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5]) != 6) continue;
    hs::bmi270::RawFrame fr = {static_cast<int16_t>(v[0]), static_cast<int16_t>(v[1]), static_cast<int16_t>(v[2]),
                               static_cast<int16_t>(v[3]), static_cast<int16_t>(v[4]), static_cast<int16_t>(v[5])};
    if (det.push(fr)) {
      const hs::JumpResult& j = det.lastJump();
      char buf[512];
      hs::JsonWriter w(buf, sizeof(buf));
      w.beginObject()
          .integer("index", j.index)
          .num("takeoff_sample", j.takeoffSample, 4)
          .num("landing_sample", j.landingSample, 4)
          .num("onset_sample", j.onsetSample, 1)
          .num("flight_s", j.flightS, 6)
          .num("height_cm", j.heightCm, 4)
          .num("ttt_s", j.tttS, 6)
          .num("rsi_mod", j.rsiMod, 5)
          .num("propulsion_peak_g", j.propulsionPeakG, 4)
          .num("unweight_min_g", j.unweightMinG, 4)
          .num("landing_peak_g", j.landingPeakG, 4)
          .num("quiet_mean_g", j.quietMeanG, 5)
          .num("quiet_sd_g", j.quietSdG, 5)
          .integer("flags", j.flags)
          .num("confidence", j.confidence, 4)
          .endObject();
      std::puts(w.c_str());
    }
  }
  std::fclose(f);
  std::fprintf(stderr, "samples=%u jumps=%u rejected=%u\n", det.samples(), det.jumpCount(), det.rejectedEvents());
  return 0;
}
