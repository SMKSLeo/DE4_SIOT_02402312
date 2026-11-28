// SPDX-License-Identifier: MIT
import { deepStrictEqual as assertEquals, ok as assert } from "node:assert/strict";
import { parseSession } from "./validate.ts";
import { checkHsr } from "./hsr.ts";
import { crc32, hmacSha256Base64, sha256Hex, timingSafeEqual } from "./crypto.ts";

const good = {
  session_id: "1b4e28ba-2fa1-41d2-883f-0016d3cca427",
  seq: 3,
  fw: "node-0.1.0",
  started_at_ms: 1795689600123,
  time_source: "ntp",
  duration_s: 95.2,
  frames: 76100,
  odr_nominal_hz: 800,
  odr_measured_hz: 799.4,
  fifo_overflows: 0,
  gravity_g: [0.01, -0.99, 0.08],
  calibration_sd_g: 0.006,
  sync_frames: [0, 76100],
  jumps: [{ idx: 1, flight_ms: 652.1, height_cm: 52.15, flags: 0, confidence: 1, ttt_ms: 812, onset_frame: 2400 }],
};

Deno.test("valid session parses", () => {
  const r = parseSession(good);
  assert(r.ok);
  if (r.ok) {
    assertEquals(r.value.session.started_at, "2026-11-26T10:40:00.123Z");
    assertEquals(r.value.jumps[0].height_cm, 52.15);
    assertEquals(r.value.jumps[0].landing_frame, null);
  }
});

Deno.test("bad values are rejected", () => {
  assert(!parseSession({ ...good, session_id: "not-a-uuid" }).ok);
  assert(!parseSession({ ...good, odr_measured_hz: 1200 }).ok);
  assert(!parseSession({ ...good, jumps: [{ idx: 1, flight_ms: "x", height_cm: 1 }] }).ok);
  assert(!parseSession({ ...good, jumps: [good.jumps[0], good.jumps[0]] }).ok);
  assert(!parseSession({ ...good, jumps: [{ ...good.jumps[0], flight_ms: Number.NaN }] }).ok);
});

Deno.test("a clipped landing (|a| above 16 g on several axes) is accepted", () => {
  // First home test, 28 Nov 2026: 25.575 g was refused by the old 20 g bound.
  assert(parseSession({ ...good, jumps: [{ ...good.jumps[0], landing_peak_g: 25.575, flags: 1 }] }).ok);
});

Deno.test("a rejection names the field and its allowed range", () => {
  const r = parseSession({ ...good, jumps: [{ ...good.jumps[0], landing_peak_g: 31 }] });
  assert(!r.ok);
  if (!r.ok) assertEquals(r.error, "jumps[0].landing_peak_g: 31 is not a number in [0, 28]");
  const s = parseSession({ ...good, odr_measured_hz: 650 });
  assert(!s.ok);
  if (!s.ok) assert(s.error.startsWith("odr_measured_hz: 650"));
});

Deno.test("crypto helpers", async () => {
  assertEquals(crc32(new TextEncoder().encode("123456789")), 0xcbf43926);
  assertEquals(
    await sha256Hex("abc"),
    "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
  );
  assert(timingSafeEqual("abc", "abc"));
  assert(!timingSafeEqual("abc", "abd"));
  assert(!timingSafeEqual("abc", "abcd"));
  // RFC 4231 test case 2, base64 of 5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843
  const mac = await hmacSha256Base64("Jefe", new TextEncoder().encode("what do ya want for nothing?"));
  assertEquals(mac, "W9zBRr9gdU5qBCQmCJV1x1oAPwidJzmDnexYuWTsOEM=");
});

function buildHsr(sessionHex: string, windows: number[][]): Uint8Array {
  const frames = windows.reduce((n, w) => n + w.length, 0);
  const size = 64 + windows.length * 16 + frames * 12 + 4;
  const buf = new Uint8Array(size);
  const v = new DataView(buf.buffer);
  buf.set(new TextEncoder().encode("HSR1"), 0);
  v.setUint16(4, 1, true);
  v.setUint16(6, 64, true);
  for (let i = 0; i < 16; i++) buf[8 + i] = parseInt(sessionHex.slice(2 * i, 2 * i + 2), 16);
  v.setFloat32(32, 799.5, true);
  v.setUint16(44, 12, true);
  v.setUint16(46, windows.length, true);
  v.setUint32(48, 1000, true);
  let pos = 64;
  windows.forEach((w, k) => {
    v.setUint16(pos, k + 1, true);
    v.setUint32(pos + 8, w.length, true);
    pos += 16 + w.length * 12;
  });
  v.setUint32(size - 4, crc32(buf.subarray(0, size - 4)), true);
  return buf;
}

Deno.test("HSR1 structure and CRC are checked", () => {
  const hex = "1b4e28ba2fa141d2883f0016d3cca427";
  const file = buildHsr(hex, [[0, 0, 0], [0, 0]]);
  const info = checkHsr(file);
  assertEquals(info.sessionId, "1b4e28ba-2fa1-41d2-883f-0016d3cca427");
  assertEquals(info.windows, 2);
  file[100] ^= 0xff;
  let threw = false;
  try {
    checkHsr(file);
  } catch {
    threw = true;
  }
  assert(threw);
});
