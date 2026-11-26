// SPDX-License-Identifier: MIT
// HonestSignal raw IMU file format "HSR1" (little-endian).
//
// One file per set. It holds the raw FIFO frames around each detected jump,
// so the server can re-run or improve the analysis without re-flashing the
// node. Specification: docs/data-format.md. Reader: analysis/honestsignal/rawfile.py.
//
//   File header   64 bytes
//     0  char[4]  magic "HSR1"
//     4  u16      format version (1)
//     6  u16      header size (64)
//     8  u8[16]   session UUID (RFC 4122 bytes)
//    24  i64      set start, Unix time in ms (0 when the clock was not set)
//    32  f32      measured sample rate (Hz)
//    36  f32      accelerometer LSB per g
//    40  f32      gyroscope LSB per deg/s
//    44  u16      frame size in bytes (12)
//    46  u16      number of windows
//    48  u32      frames recorded in the whole set
//    52  u8[12]   reserved, zero
//   Window header 16 bytes, followed by n_frames * 12 bytes of frames
//     0  u16      jump index (1-based), 0 for a window that is not a jump
//     2  u16      jump quality flags
//     4  u32      index of the first frame, counted from the start of the set
//     8  u32      number of frames
//    12  u32      reserved, zero
//   Frame         12 bytes: gyro x,y,z then accel x,y,z as int16 (FIFO order)
//   Trailer       u32 CRC-32 (IEEE 802.3, as zlib.crc32) of all preceding bytes
#pragma once

#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace hs {
namespace rawfmt {

constexpr char kMagic[4] = {'H', 'S', 'R', '1'};
constexpr uint16_t kVersion = 1;
constexpr size_t kFileHeaderBytes = 64;
constexpr size_t kWindowHeaderBytes = 16;
constexpr size_t kFrameBytes = 12;
constexpr size_t kTrailerBytes = 4;

struct FileHeader {
  uint8_t sessionUuid[16];
  int64_t startUnixMs;
  float odrHz;
  float accLsbPerG;
  float gyrLsbPerDps;
  uint16_t windowCount;
  uint32_t totalFrames;
};

struct WindowHeader {
  uint16_t jumpIndex;
  uint16_t flags;
  uint32_t firstFrame;
  uint32_t frameCount;
};

inline void putU16(uint8_t* p, uint16_t v) {
  p[0] = static_cast<uint8_t>(v);
  p[1] = static_cast<uint8_t>(v >> 8);
}
inline void putU32(uint8_t* p, uint32_t v) {
  for (int i = 0; i < 4; ++i) p[i] = static_cast<uint8_t>(v >> (8 * i));
}
inline void putU64(uint8_t* p, uint64_t v) {
  for (int i = 0; i < 8; ++i) p[i] = static_cast<uint8_t>(v >> (8 * i));
}
inline void putF32(uint8_t* p, float f) {
  uint32_t v;
  memcpy(&v, &f, sizeof(v));
  putU32(p, v);
}

inline void encodeFileHeader(const FileHeader& h, uint8_t out[kFileHeaderBytes]) {
  memset(out, 0, kFileHeaderBytes);
  memcpy(out, kMagic, 4);
  putU16(out + 4, kVersion);
  putU16(out + 6, static_cast<uint16_t>(kFileHeaderBytes));
  memcpy(out + 8, h.sessionUuid, 16);
  putU64(out + 24, static_cast<uint64_t>(h.startUnixMs));
  putF32(out + 32, h.odrHz);
  putF32(out + 36, h.accLsbPerG);
  putF32(out + 40, h.gyrLsbPerDps);
  putU16(out + 44, static_cast<uint16_t>(kFrameBytes));
  putU16(out + 46, h.windowCount);
  putU32(out + 48, h.totalFrames);
}

inline void encodeWindowHeader(const WindowHeader& w, uint8_t out[kWindowHeaderBytes]) {
  memset(out, 0, kWindowHeaderBytes);
  putU16(out + 0, w.jumpIndex);
  putU16(out + 2, w.flags);
  putU32(out + 4, w.firstFrame);
  putU32(out + 8, w.frameCount);
}

// Incremental CRC-32 (reflected, polynomial 0xEDB88320); start with crc = 0.
inline uint32_t crc32Update(uint32_t crc, const uint8_t* data, size_t len) {
  crc = ~crc;
  for (size_t i = 0; i < len; ++i) {
    crc ^= data[i];
    for (int b = 0; b < 8; ++b) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
  }
  return ~crc;
}

inline size_t fileSize(uint16_t windows, uint32_t framesInWindows) {
  return kFileHeaderBytes + windows * kWindowHeaderBytes + framesInWindows * kFrameBytes + kTrailerBytes;
}

}  // namespace rawfmt
}  // namespace hs
