// SPDX-License-Identifier: MIT
#include <cstring>
#include <string>

#include "../node/src/hs_core/bmi270.h"
#include "../node/src/hs_core/json_writer.h"
#include "../node/src/hs_core/raw_format.h"
#include "../node/src/hs_core/uuid.h"
#include "mini_test.h"

namespace bmi = hs::bmi270;

TEST(fifo_length_uses_14_bits) {
  CHECK_EQ(bmi::fifoLength(0x34, 0x12), static_cast<uint16_t>(0x1234));
  CHECK_EQ(bmi::fifoLength(0xFF, 0xFF), static_cast<uint16_t>(0x3FFF));  // top two bits ignored
}

TEST(headerless_frame_is_gyro_then_accel) {
  // gx=1 gy=-2 gz=300 ax=2048 ay=-2048 az=-32768, little-endian.
  const uint8_t frame[12] = {0x01, 0x00, 0xFE, 0xFF, 0x2C, 0x01, 0x00, 0x08, 0x00, 0xF8, 0x00, 0x80};
  bmi::RawFrame out[2];
  CHECK_EQ(bmi::decodeFrames(frame, sizeof(frame), out, 2), static_cast<size_t>(1));
  CHECK_EQ(out[0].gx, static_cast<int16_t>(1));
  CHECK_EQ(out[0].gy, static_cast<int16_t>(-2));
  CHECK_EQ(out[0].gz, static_cast<int16_t>(300));
  CHECK_EQ(out[0].ax, static_cast<int16_t>(2048));
  CHECK_EQ(out[0].ay, static_cast<int16_t>(-2048));
  CHECK_EQ(out[0].az, static_cast<int16_t>(-32768));
  CHECK(bmi::isClipped(out[0]));
  CHECK(!bmi::isGyroClipped(out[0]));
}

TEST(empty_fifo_frames_and_partial_frames_are_skipped) {
  uint8_t buf[30];
  for (size_t i = 0; i < 24; i += 2) {
    buf[i] = 0x00;
    buf[i + 1] = 0x80;
  }
  // Second frame valid: all zeros except az = 2048.
  memset(buf + 12, 0, 12);
  buf[22] = 0x00;
  buf[23] = 0x08;
  bmi::RawFrame out[4];
  // 30 bytes = two whole frames plus 6 stray bytes.
  CHECK_EQ(bmi::decodeFrames(buf, sizeof(buf), out, 4), static_cast<size_t>(1));
  CHECK_EQ(out[0].az, static_cast<int16_t>(2048));
}

TEST(configuration_constants_match_datasheet) {
  CHECK_EQ(bmi::ACC_CONF_VALUE & 0x0F, 0x0B);          // 800 Hz
  CHECK_EQ((bmi::ACC_CONF_VALUE >> 4) & 0x07, 0x02);   // normal filter
  CHECK_EQ(bmi::ACC_CONF_VALUE >> 7, 1);               // performance mode
  CHECK_EQ(bmi::ACC_RANGE_VALUE, 0x03);                // +/-16 g
  CHECK_EQ(bmi::GYR_CONF_VALUE & 0x0F, 0x0B);          // 800 Hz
  CHECK_EQ(bmi::GYR_RANGE_VALUE, 0x00);                // +/-2000 dps
  CHECK_EQ(bmi::FIFO_CONFIG_1_VALUE, 0xC0);            // gyr_en | acc_en, headerless
  CHECK_NEAR(bmi::kAccLsbPerG, 32768.0 / 16.0, 1e-9);
}

TEST(crc32_matches_ieee_check_value) {
  const char* s = "123456789";
  CHECK_EQ(hs::rawfmt::crc32Update(0, reinterpret_cast<const uint8_t*>(s), 9), 0xCBF43926u);
  // Incremental update gives the same result.
  uint32_t crc = hs::rawfmt::crc32Update(0, reinterpret_cast<const uint8_t*>(s), 4);
  crc = hs::rawfmt::crc32Update(crc, reinterpret_cast<const uint8_t*>(s) + 4, 5);
  CHECK_EQ(crc, 0xCBF43926u);
}

TEST(raw_file_header_layout) {
  hs::rawfmt::FileHeader h;
  for (int i = 0; i < 16; ++i) h.sessionUuid[i] = static_cast<uint8_t>(i);
  h.startUnixMs = 1795689600123LL;
  h.odrHz = 799.5f;
  h.accLsbPerG = 2048.0f;
  h.gyrLsbPerDps = 16.4f;
  h.windowCount = 6;
  h.totalFrames = 123456;
  uint8_t out[hs::rawfmt::kFileHeaderBytes];
  hs::rawfmt::encodeFileHeader(h, out);
  CHECK(std::memcmp(out, "HSR1", 4) == 0);
  CHECK_EQ(out[4], 1);
  CHECK_EQ(out[6], 64);
  CHECK_EQ(out[8 + 15], 15);
  CHECK_EQ(out[44], 12);
  CHECK_EQ(out[46], 6);
  float odr;
  std::memcpy(&odr, out + 32, 4);
  CHECK_NEAR(odr, 799.5, 1e-6);
  CHECK_EQ(hs::rawfmt::fileSize(2, 100), static_cast<size_t>(64 + 32 + 1200 + 4));
}

TEST(json_writer_builds_nested_escaped_output) {
  char buf[256];
  hs::JsonWriter w(buf, sizeof(buf));
  w.beginObject()
      .str("id", "a\"b\\c\n")
      .num("h", 52.3456, 2)
      .integer("n", 6)
      .boolean("ok", true)
      .null("t")
      .beginArray("j")
      .num(nullptr, 1.5, 1)
      .num(nullptr, NAN, 1)
      .endArray()
      .endObject();
  CHECK(w.ok());
  CHECK_EQ(std::string(w.c_str()),
           std::string("{\"id\":\"a\\\"b\\\\c\\n\",\"h\":52.35,\"n\":6,\"ok\":true,\"t\":null,\"j\":[1.5,null]}"));
}

TEST(json_writer_reports_overflow) {
  char buf[16];
  hs::JsonWriter w(buf, sizeof(buf));
  w.beginObject().str("key", "a value that does not fit").endObject();
  CHECK(!w.ok());
}

TEST(uuid_v4_bits_and_format) {
  uint8_t rnd[16], u[16];
  for (int i = 0; i < 16; ++i) rnd[i] = 0xFF;
  hs::makeUuidV4(rnd, u);
  char s[37];
  hs::uuidToString(u, s);
  CHECK_EQ(std::string(s), std::string("ffffffff-ffff-4fff-bfff-ffffffffffff"));
}
