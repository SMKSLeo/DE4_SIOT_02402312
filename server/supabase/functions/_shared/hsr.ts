// SPDX-License-Identifier: MIT
// Structural check of an HSR1 raw file (docs/data-format.md) before storage.
import { crc32 } from "./crypto.ts";

export interface HsrInfo {
  sessionId: string;
  odrHz: number;
  windows: number;
  totalFrames: number;
}

function uuidFromBytes(b: Uint8Array): string {
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

export function checkHsr(buf: Uint8Array): HsrInfo {
  if (buf.length < 68) throw new Error("file too short");
  const view = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const body = buf.subarray(0, buf.length - 4);
  if (crc32(body) !== view.getUint32(buf.length - 4, true)) throw new Error("CRC mismatch");
  if (new TextDecoder().decode(buf.subarray(0, 4)) !== "HSR1") throw new Error("bad magic");
  if (view.getUint16(4, true) !== 1 || view.getUint16(6, true) !== 64 || view.getUint16(44, true) !== 12) {
    throw new Error("unsupported layout");
  }
  const windows = view.getUint16(46, true);
  let pos = 64;
  for (let i = 0; i < windows; i++) {
    if (pos + 16 > body.length) throw new Error("truncated window header");
    const count = view.getUint32(pos + 8, true);
    pos += 16 + count * 12;
    if (pos > body.length) throw new Error("truncated frames");
  }
  if (pos !== body.length) throw new Error("trailing bytes");
  return {
    sessionId: uuidFromBytes(buf.subarray(8, 24)),
    odrHz: view.getFloat32(32, true),
    windows,
    totalFrames: view.getUint32(48, true),
  };
}
