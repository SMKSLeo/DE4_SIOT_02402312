// SPDX-License-Identifier: MIT
// POST /functions/v1/whoop-webhook  (registered in the WHOOP developer dashboard, model v2)
//
// 1. Verify X-WHOOP-Signature = base64(HMAC-SHA256(secret, timestamp + raw body)),
//    timestamp in ms and no older than 5 minutes (replay guard).
// 2. Record the event by trace_id; duplicates are acknowledged and dropped.
// 3. Answer 200 at once (WHOOP expects < 1 s; it retries 5 times over an hour)
//    and fetch the changed record in the background.
// Missed deliveries are caught by the daily reconciliation job (tools/daily_job.py).
import { hmacSha256Base64, timingSafeEqual } from "../_shared/crypto.ts";
import { error, json, readBody } from "../_shared/http.ts";
import { serviceClient } from "../_shared/supabase.ts";
import { resourcePath, tokenFor, WHOOP_API } from "../_shared/whoop.ts";

const MAX_SKEW_MS = 5 * 60 * 1000;

declare const EdgeRuntime: { waitUntil(p: Promise<unknown>): void } | undefined;

async function handleEvent(event: { user_id: number; id: string; type: string; trace_id: string }) {
  const db = serviceClient();
  const mark = (status: string, err?: string) =>
    db.from("whoop_events").update({ status, error: err ?? null, processed_at: new Date().toISOString() })
      .eq("trace_id", event.trace_id);
  try {
    const target = resourcePath(event.type, String(event.id));
    if (!target) return void (await mark("ignored"));
    if (event.type.endsWith(".deleted")) {
      await db.from("whoop_records").delete().eq("kind", target.kind).eq("whoop_id", String(event.id));
      return void (await mark("done"));
    }
    const token = await tokenFor(db, event.user_id);
    if (!token) return void (await mark("error", "no token for user"));
    if (target.kind === "recovery") {
      // Recovery is fetched through its cycle: sleep -> cycle_id -> /v2/cycle/{id}/recovery
      const sleepRes = await fetch(`${WHOOP_API}${target.path}`, {
        headers: { Authorization: `Bearer ${token.access_token}` },
      });
      if (!sleepRes.ok) throw new Error(`sleep fetch ${sleepRes.status}`);
      const sleep = await sleepRes.json();
      const recRes = await fetch(`${WHOOP_API}/v2/cycle/${sleep.cycle_id}/recovery`, {
        headers: { Authorization: `Bearer ${token.access_token}` },
      });
      if (!recRes.ok) throw new Error(`recovery fetch ${recRes.status}`);
      const rec = await recRes.json();
      await db.from("whoop_records").upsert({
        kind: "recovery",
        whoop_id: String(event.id),
        athlete_id: token.athlete_id,
        start_at: sleep.start,
        end_at: sleep.end,
        score_state: rec.score_state,
        payload: rec,
        updated_at: new Date().toISOString(),
      });
    } else {
      const res = await fetch(`${WHOOP_API}${target.path}`, {
        headers: { Authorization: `Bearer ${token.access_token}` },
      });
      if (!res.ok) throw new Error(`fetch ${res.status}`);
      const rec = await res.json();
      await db.from("whoop_records").upsert({
        kind: target.kind,
        whoop_id: String(event.id),
        athlete_id: token.athlete_id,
        start_at: rec.start,
        end_at: rec.end,
        score_state: rec.score_state,
        payload: rec,
        updated_at: new Date().toISOString(),
      });
    }
    await mark("done");
  } catch (e) {
    await mark("error", (e as Error).message);
  }
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return error(405, "POST only");
  const secret = Deno.env.get("WHOOP_CLIENT_SECRET");
  if (!secret) return error(500, "webhook secret not configured");
  const raw = await readBody(req, 64 * 1024);
  if (raw instanceof Response) return raw;
  const ts = req.headers.get("x-whoop-signature-timestamp") ?? "";
  const sig = req.headers.get("x-whoop-signature") ?? "";
  if (!/^\d{10,16}$/.test(ts) || Math.abs(Date.now() - Number(ts)) > MAX_SKEW_MS) return error(401, "stale timestamp");
  const message = new Uint8Array([...new TextEncoder().encode(ts), ...raw]);
  if (!timingSafeEqual(await hmacSha256Base64(secret, message), sig)) return error(401, "bad signature");

  let event;
  try {
    event = JSON.parse(new TextDecoder().decode(raw));
  } catch {
    return error(400, "invalid JSON");
  }
  const db = serviceClient();
  const { data: inserted } = await db
    .from("whoop_events")
    .upsert(
      { trace_id: event.trace_id, user_id: event.user_id, type: event.type, entity_id: String(event.id) },
      { onConflict: "trace_id", ignoreDuplicates: true },
    )
    .select("trace_id");
  if (!inserted || inserted.length === 0) return json(200, { ok: true, duplicate: true });
  const work = handleEvent(event);
  if (typeof EdgeRuntime !== "undefined") EdgeRuntime.waitUntil(work);
  else await work;
  return json(200, { ok: true });
});
