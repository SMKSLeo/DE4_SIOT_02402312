// SPDX-License-Identifier: MIT
// GET /functions/v1/whoop-oauth?code=...&state=...   (OAuth redirect URI)
//
// One-time connection of an athlete's WHOOP account. WHOOP requires a
// self-generated state to be exactly eight characters, too short to carry a
// signature, so tools/whoop_link.py stores a random 8-character state with the
// athlete it belongs to (whoop_oauth_states, 10-minute expiry). This function
// accepts that state once, before it expires, then exchanges the code for
// tokens. Tokens are stored server-side only (whoop_tokens, no RLS policies:
// service role only).
import { serviceClient } from "../_shared/supabase.ts";
import { WHOOP_API, WHOOP_TOKEN_URL } from "../_shared/whoop.ts";

const STATE_PATTERN = /^[A-Za-z0-9]{8}$/;

function page(status: number, text: string): Response {
  return new Response(`<!doctype html><meta charset="utf-8"><title>WHOOP</title><p>${text}</p>`, {
    status,
    headers: { "content-type": "text/html; charset=utf-8" },
  });
}

Deno.serve(async (req) => {
  const url = new URL(req.url);
  const code = url.searchParams.get("code");
  const state = url.searchParams.get("state") ?? "";
  if (url.searchParams.get("error")) return page(400, "The WHOOP connection was not approved.");
  if (!code) return page(400, "Missing authorisation code.");
  if (!STATE_PATTERN.test(state)) return page(403, "This connection link is invalid or has expired.");

  const db = serviceClient();
  // Claim the state: one row matches only if it exists, is unused and has not
  // expired; the update marks it used, so a replayed callback finds nothing.
  const now = new Date().toISOString();
  const { data: claimed } = await db
    .from("whoop_oauth_states")
    .update({ used_at: now })
    .eq("state", state)
    .is("used_at", null)
    .gt("expires_at", now)
    .select("athlete_id")
    .maybeSingle();
  if (!claimed) return page(403, "This connection link is invalid or has expired.");

  // Must equal the redirect URL registered with WHOOP. Built from SUPABASE_URL
  // rather than req.url, whose host and path inside the Edge runtime need not
  // match the public URL.
  const redirectUri = `${(Deno.env.get("SUPABASE_URL") ?? "").replace(/\/$/, "")}/functions/v1/whoop-oauth`;
  const tokenRes = await fetch(WHOOP_TOKEN_URL, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      code,
      redirect_uri: redirectUri,
      client_id: Deno.env.get("WHOOP_CLIENT_ID") ?? "",
      client_secret: Deno.env.get("WHOOP_CLIENT_SECRET") ?? "",
    }),
  });
  if (!tokenRes.ok) return page(502, `WHOOP refused the code (${tokenRes.status}).`);
  const t = await tokenRes.json();
  if (!t.refresh_token) return page(502, "WHOOP did not return a refresh token (is the offline scope enabled?).");
  const profileRes = await fetch(`${WHOOP_API}/v2/user/profile/basic`, {
    headers: { Authorization: `Bearer ${t.access_token}` },
  });
  if (!profileRes.ok) return page(502, "Could not read the WHOOP profile.");
  const profile = await profileRes.json();
  const { error } = await db.from("whoop_tokens").upsert({
    athlete_id: claimed.athlete_id,
    whoop_user_id: profile.user_id, // the only profile field stored
    access_token: t.access_token,
    refresh_token: t.refresh_token,
    expires_at: new Date(Date.now() + (t.expires_in ?? 3600) * 1000).toISOString(),
    scope: t.scope ?? null,
    refresh_lock_until: null,
    updated_at: new Date().toISOString(),
  });
  return error ? page(500, "Could not save the connection.") : page(200, "WHOOP connected. You can close this page.");
});
