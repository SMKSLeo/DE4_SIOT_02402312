// SPDX-License-Identifier: MIT
// WHOOP API v2 helpers: token refresh and record fetch.
import type { SupabaseClient } from "npm:@supabase/supabase-js@2";

export const WHOOP_API = "https://api.prod.whoop.com/developer";
export const WHOOP_TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token";

interface TokenRow {
  athlete_id: string;
  whoop_user_id: number;
  access_token: string;
  refresh_token: string;
  expires_at: string;
}

export async function tokenFor(db: SupabaseClient, whoopUserId: number): Promise<TokenRow | null> {
  const { data } = await db.from("whoop_tokens").select("*").eq("whoop_user_id", whoopUserId).maybeSingle();
  if (!data) return null;
  if (new Date(data.expires_at).getTime() - Date.now() > 60_000) return data as TokenRow;
  // Refresh (requires the "offline" scope at authorisation time).
  const res = await fetch(WHOOP_TOKEN_URL, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "refresh_token",
      refresh_token: data.refresh_token,
      client_id: Deno.env.get("WHOOP_CLIENT_ID") ?? "",
      client_secret: Deno.env.get("WHOOP_CLIENT_SECRET") ?? "",
      scope: "offline",
    }),
  });
  if (!res.ok) throw new Error(`token refresh failed: ${res.status}`);
  const t = await res.json();
  const row = {
    ...data,
    access_token: t.access_token,
    refresh_token: t.refresh_token ?? data.refresh_token,
    expires_at: new Date(Date.now() + (t.expires_in ?? 3600) * 1000).toISOString(),
    updated_at: new Date().toISOString(),
  };
  await db.from("whoop_tokens").update(row).eq("athlete_id", data.athlete_id);
  return row as TokenRow;
}

/** Path of the v2 resource named by a webhook event. */
export function resourcePath(type: string, id: string): { kind: string; path: string } | null {
  const [entity] = type.split(".");
  if (entity === "sleep") return { kind: "sleep", path: `/v2/activity/sleep/${id}` };
  if (entity === "workout") return { kind: "workout", path: `/v2/activity/workout/${id}` };
  // v2 recovery events carry the id of the sleep the recovery belongs to.
  if (entity === "recovery") return { kind: "recovery", path: `/v2/activity/sleep/${id}` };
  return null;
}
