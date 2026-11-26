// SPDX-License-Identifier: MIT
// GET /functions/v1/whoop-oauth?code=...&state=...   (OAuth redirect URI)
//
// One-time connection of an athlete's WHOOP account. The authorisation link
// (made by tools/whoop_link.py) carries state = "<athlete code>.<expiry>.<HMAC>",
// signed with WHOOP_STATE_SECRET, so a callback cannot be forged or replayed
// after it expires. Tokens are stored server-side only (whoop_tokens, no RLS
// policies: service role only).
import { hmacSha256Base64, timingSafeEqual } from "../_shared/crypto.ts";
import { serviceClient } from "../_shared/supabase.ts";
import { WHOOP_API, WHOOP_TOKEN_URL } from "../_shared/whoop.ts";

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
  if (!code) return page(400, "Missing authorisation code.");
  const [athlete, expiry, sig] = state.split(".");
  const secret = Deno.env.get("WHOOP_STATE_SECRET") ?? "";
  const expected = (await hmacSha256Base64(secret, new TextEncoder().encode(`${athlete}.${expiry}`)))
    .replace(/[+/=]/g, (c) => ({ "+": "-", "/": "_", "=": "" }[c] as string));
  if (!secret || !sig || !timingSafeEqual(expected, sig) || Number(expiry) < Date.now() / 1000) {
    return page(403, "This connection link is invalid or has expired.");
  }
  const tokenRes = await fetch(WHOOP_TOKEN_URL, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      code,
      redirect_uri: `${url.origin}${url.pathname}`,
      client_id: Deno.env.get("WHOOP_CLIENT_ID") ?? "",
      client_secret: Deno.env.get("WHOOP_CLIENT_SECRET") ?? "",
    }),
  });
  if (!tokenRes.ok) return page(502, `WHOOP refused the code (${tokenRes.status}).`);
  const t = await tokenRes.json();
  const profileRes = await fetch(`${WHOOP_API}/v2/user/profile/basic`, {
    headers: { Authorization: `Bearer ${t.access_token}` },
  });
  if (!profileRes.ok) return page(502, "Could not read the WHOOP profile.");
  const profile = await profileRes.json();
  const db = serviceClient();
  const { data: a } = await db.from("athletes").select("id").eq("code", athlete).maybeSingle();
  if (!a) return page(404, "Unknown athlete code.");
  const { error } = await db.from("whoop_tokens").upsert({
    athlete_id: a.id,
    whoop_user_id: profile.user_id,
    access_token: t.access_token,
    refresh_token: t.refresh_token,
    expires_at: new Date(Date.now() + (t.expires_in ?? 3600) * 1000).toISOString(),
    scope: t.scope ?? null,
    updated_at: new Date().toISOString(),
  });
  return error ? page(500, "Could not save the connection.") : page(200, "WHOOP connected. You can close this page.");
});
