// SPDX-License-Identifier: MIT
// Validation of device payloads. Pure functions, unit-tested in validate_test.ts.

export type Result<T> = { ok: true; value: T } | { ok: false; error: string };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const MAX_JUMPS = 50;
// |a| is the norm of three axes, each clipped at +/-16 g, so it can reach
// 16 * sqrt(3) = 27.7 g; a clipped reading is still a valid report (it is
// flagged on the node), not malformed data.
const MAX_NORM_G = 28;

export interface JumpRow {
  idx: number;
  takeoff_frame: number | null;
  landing_frame: number | null;
  onset_frame: number | null;
  flight_ms: number;
  height_cm: number;
  ttt_ms: number | null;
  rsi_mod: number | null;
  propulsion_peak_g: number | null;
  unweight_min_g: number | null;
  landing_peak_g: number | null;
  quiet_mean_g: number | null;
  quiet_sd_g: number | null;
  flags: number;
  confidence: number | null;
}

export interface SessionRow {
  id: string;
  started_at: string | null;
  time_source: string;
  seq: number | null;
  fw: string | null;
  duration_s: number | null;
  frames: number | null;
  odr_nominal_hz: number | null;
  odr_measured_hz: number | null;
  fifo_overflows: number;
  gravity_g: number[] | null;
  calibration_sd_g: number | null;
  sync_frames: number[] | null;
  battery_pct_start: number | null;
  battery_pct_end: number | null;
  raw_frames_stored: number | null;
  raw_truncated: boolean | null;
}

// The field being read, so a rejection names it (the node only sees the reply).
let field = "";

function num(v: unknown, lo = -Infinity, hi = Infinity): number | null {
  if (v === null || v === undefined) return null;
  if (typeof v !== "number" || !Number.isFinite(v) || v < lo || v > hi) {
    throw new Error(`${field}: ${String(v)} is not a number in [${lo}, ${hi}]`);
  }
  return v;
}

function int(v: unknown, lo = -2147483648, hi = 2147483647): number | null {
  const n = num(v, lo, hi);
  if (n !== null && !Number.isInteger(n)) throw new Error(`${field}: ${n} is not an integer`);
  return n;
}

function numArray(v: unknown, len: number): number[] | null {
  if (v === null || v === undefined) return null;
  if (!Array.isArray(v) || v.length !== len) throw new Error(`${field}: expected an array of ${len} numbers`);
  return v.map((x) => num(x) as number);
}

/** Reads p[key] with reader, recording the field name for error messages. */
function at<T>(name: string, read: () => T): T {
  field = name;
  return read();
}

export function parseSession(payload: unknown): Result<{ session: SessionRow; jumps: JumpRow[] }> {
  try {
    if (typeof payload !== "object" || payload === null) throw new Error("payload must be an object");
    const p = payload as Record<string, unknown>;
    const id = String(p.session_id ?? "");
    if (!UUID.test(id)) throw new Error("session_id must be a version-4 UUID");
    const startedMs = at("started_at_ms", () => int(p.started_at_ms, 1_700_000_000_000, 4_102_444_800_000));
    const timeSource = String(p.time_source ?? "none");
    if (!["ntp", "rtc", "none"].includes(timeSource)) throw new Error("bad time_source");
    const rawJumps = p.jumps;
    if (!Array.isArray(rawJumps) || rawJumps.length > MAX_JUMPS) throw new Error("jumps must be an array (max 50)");
    const jumps: JumpRow[] = rawJumps.map((j: Record<string, unknown>, k: number) => ({
      idx: at(`jumps[${k}].idx`, () => int(j.idx, 1, 1000) as number),
      takeoff_frame: at(`jumps[${k}].takeoff_frame`, () => num(j.takeoff_frame, 0)),
      landing_frame: at(`jumps[${k}].landing_frame`, () => num(j.landing_frame, 0)),
      onset_frame: at(`jumps[${k}].onset_frame`, () => num(j.onset_frame, 0)),
      flight_ms: at(`jumps[${k}].flight_ms`, () => num(j.flight_ms, 1, 1999) as number),
      height_cm: at(`jumps[${k}].height_cm`, () => num(j.height_cm, 0, 500) as number),
      ttt_ms: at(`jumps[${k}].ttt_ms`, () => num(j.ttt_ms, 0, 10000)),
      rsi_mod: at(`jumps[${k}].rsi_mod`, () => num(j.rsi_mod, 0, 10)),
      propulsion_peak_g: at(`jumps[${k}].propulsion_peak_g`, () => num(j.propulsion_peak_g, 0, MAX_NORM_G)),
      unweight_min_g: at(`jumps[${k}].unweight_min_g`, () => num(j.unweight_min_g, 0, MAX_NORM_G)),
      landing_peak_g: at(`jumps[${k}].landing_peak_g`, () => num(j.landing_peak_g, 0, MAX_NORM_G)),
      quiet_mean_g: at(`jumps[${k}].quiet_mean_g`, () => num(j.quiet_mean_g, 0, MAX_NORM_G)),
      quiet_sd_g: at(`jumps[${k}].quiet_sd_g`, () => num(j.quiet_sd_g, 0, MAX_NORM_G)),
      flags: at(`jumps[${k}].flags`, () => int(j.flags ?? 0, 0, 65535) as number),
      confidence: at(`jumps[${k}].confidence`, () => num(j.confidence, 0, 1)),
    }));
    const idxs = new Set(jumps.map((j) => j.idx));
    if (idxs.size !== jumps.length) throw new Error("duplicate jump idx");
    const session: SessionRow = {
      id,
      started_at: startedMs === null ? null : new Date(startedMs).toISOString(),
      time_source: timeSource,
      seq: at("seq", () => int(p.seq, 0)),
      fw: p.fw === undefined ? null : String(p.fw).slice(0, 32),
      duration_s: at("duration_s", () => num(p.duration_s, 0, 86400)),
      frames: at("frames", () => int(p.frames, 0)),
      odr_nominal_hz: at("odr_nominal_hz", () => num(p.odr_nominal_hz, 0, 10000)),
      odr_measured_hz: at("odr_measured_hz", () => num(p.odr_measured_hz, 700, 900)),
      fifo_overflows: at("fifo_overflows", () => int(p.fifo_overflows ?? 0, 0) as number),
      gravity_g: at("gravity_g", () => numArray(p.gravity_g, 3)),
      calibration_sd_g: at("calibration_sd_g", () => num(p.calibration_sd_g, 0, 20)),
      sync_frames: at("sync_frames", () => numArray(p.sync_frames, 2)),
      battery_pct_start: at("battery_pct_start", () => int(p.battery_pct_start, -1, 100)),
      battery_pct_end: at("battery_pct_end", () => int(p.battery_pct_end, -1, 100)),
      raw_frames_stored: at("raw_frames_stored", () => int(p.raw_frames_stored, 0)),
      raw_truncated: p.raw_truncated === undefined ? null : Boolean(p.raw_truncated),
    };
    return { ok: true, value: { session, jumps } };
  } catch (e) {
    return { ok: false, error: (e as Error).message };
  }
}
