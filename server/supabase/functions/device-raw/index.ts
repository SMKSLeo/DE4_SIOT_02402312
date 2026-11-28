// SPDX-License-Identifier: MIT
// POST /functions/v1/device-raw
// Headers: x-device-id, x-device-token, x-session-id, content-type: application/octet-stream
// Body:    one HSR1 file (docs/data-format.md), at most 4 MB
//
// The file is checked (magic, layout, CRC-32, session id) and stored in the
// private "raw-imu" bucket as <device>/<session>.hsr.
import { authenticateDevice } from "../_shared/device_auth.ts";
import { checkHsr } from "../_shared/hsr.ts";
import { error, json, readBody } from "../_shared/http.ts";
import { serviceClient } from "../_shared/supabase.ts";

const MAX_BYTES = 4 * 1024 * 1024;

Deno.serve(async (req) => {
  if (req.method !== "POST") return error(405, "POST only");
  const db = serviceClient();
  const device = await authenticateDevice(req, db);
  if (device instanceof Response) return device;

  const sessionId = (req.headers.get("x-session-id") ?? "").toLowerCase();
  const raw = await readBody(req, MAX_BYTES);
  if (raw instanceof Response) return raw;
  let info;
  try {
    info = checkHsr(raw);
  } catch (e) {
    console.warn(`[device-raw] 422 from ${device.id} (${sessionId}): ${(e as Error).message}`);
    return error(422, `invalid HSR1 file: ${(e as Error).message}`);
  }
  if (info.sessionId !== sessionId) {
    console.warn(`[device-raw] 422 from ${device.id}: header session ${info.sessionId} != ${sessionId}`);
    return error(422, "x-session-id does not match the file");
  }

  const { data: session } = await db.from("cmj_sessions").select("id, device_id").eq("id", sessionId).maybeSingle();
  if (!session) return error(409, "upload the session JSON first");
  if (session.device_id !== device.id) return error(403, "session belongs to another device");

  const path = `${device.id}/${sessionId}.hsr`;
  const { error: se } = await db.storage
    .from("raw-imu")
    .upload(path, raw, { contentType: "application/octet-stream", upsert: true });
  if (se) return error(500, "could not store file");
  await db.from("cmj_sessions").update({ raw_object_path: path }).eq("id", sessionId);
  return json(201, { ok: true, path, windows: info.windows, bytes: raw.byteLength });
});
