// SPDX-License-Identifier: MIT
// POST /functions/v1/device-ingest
// Headers: x-device-id, x-device-token, content-type: application/json
// Body:    { "type": "selftest" | "heartbeat" | "session", "device_id": "...", "payload": { ... } }
//
// Sessions are upserted by their node-generated UUID, so a retried upload
// (store-and-forward) never creates duplicates.
import { authenticateDevice } from "../_shared/device_auth.ts";
import { error, json, readBody } from "../_shared/http.ts";
import { serviceClient } from "../_shared/supabase.ts";
import { parseSession } from "../_shared/validate.ts";

const MAX_BYTES = 256 * 1024;

Deno.serve(async (req) => {
  if (req.method !== "POST") return error(405, "POST only");
  const db = serviceClient();
  const device = await authenticateDevice(req, db);
  if (device instanceof Response) return device;

  const raw = await readBody(req, MAX_BYTES);
  if (raw instanceof Response) return raw;
  let body: { type?: string; device_id?: string; payload?: unknown };
  try {
    body = JSON.parse(new TextDecoder().decode(raw));
  } catch {
    return error(400, "invalid JSON");
  }
  if (body.device_id && body.device_id !== device.id) return error(403, "device_id does not match credentials");

  const now = new Date().toISOString();
  const fw = (body.payload as { fw?: string } | undefined)?.fw ?? null;
  await db.from("devices").update({ last_seen_at: now, last_fw: fw }).eq("id", device.id);

  if (body.type === "selftest" || body.type === "heartbeat") {
    const { error: e } = await db.from("device_events").insert({
      device_id: device.id,
      type: body.type,
      payload: body.payload ?? {},
    });
    return e ? error(500, "could not store event") : json(201, { ok: true, type: body.type });
  }

  if (body.type !== "session") return error(400, "unknown type");
  if (!device.athlete_id) return error(409, "device is not assigned to an athlete");
  const parsed = parseSession(body.payload);
  if (!parsed.ok) {
    // Logged so a rejected upload can be diagnosed from the function logs.
    console.warn(`[device-ingest] 422 from ${device.id}: ${parsed.error}`);
    return error(422, parsed.error);
  }
  const { session, jumps } = parsed.value;

  const { error: se } = await db.from("cmj_sessions").upsert(
    { ...session, athlete_id: device.athlete_id, device_id: device.id, source: "node", payload: body.payload },
    { onConflict: "id" },
  );
  if (se) return error(500, "could not store session");
  if (jumps.length) {
    const rows = jumps.map((j) => ({ ...j, session_id: session.id, source: "node" }));
    const { error: je } = await db.from("cmj_jumps").upsert(rows, { onConflict: "session_id,source,idx" });
    if (je) return error(500, "could not store jumps");
  }
  return json(201, { ok: true, session_id: session.id, jumps: jumps.length });
});
