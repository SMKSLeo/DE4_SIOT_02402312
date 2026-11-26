// SPDX-License-Identifier: MIT
// WHOOP API v2 helpers: token refresh (one refresher at a time) and record fetch.
import type { SupabaseClient } from "npm:@supabase/supabase-js@2";

export const WHOOP_API = "https://api.prod.whoop.com/developer";
export const WHOOP_TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token";

/** Refresh when less than this is left on the access token. */
export const REFRESH_MARGIN_MS = 5 * 60_000;
/** How long a refresher may hold the lease (claim_whoop_refresh). */
export const LEASE_S = 30;

export interface TokenRow {
  athlete_id: string;
  whoop_user_id: number;
  access_token: string;
  refresh_token: string;
  expires_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token?: string;
  expires_in?: number;
}

/** What the refresh logic needs from the database and WHOOP (faked in tests). */
export interface TokenStore {
  read(athleteId: string): Promise<TokenRow | null>;
  claim(athleteId: string): Promise<boolean>;
  save(athleteId: string, fields: Partial<TokenRow> & { refresh_lock_until: null }): Promise<void>;
  release(athleteId: string): Promise<void>;
  refresh(refreshToken: string): Promise<TokenResponse>;
  sleep(ms: number): Promise<void>;
  now(): number;
}

export function isFresh(row: TokenRow, nowMs: number): boolean {
  return new Date(row.expires_at).getTime() - nowMs > REFRESH_MARGIN_MS;
}

/**
 * Returns a usable token row. WHOOP rotates refresh tokens and invalidates the
 * old access token on every refresh, so only the caller holding the lease
 * refreshes; any other caller waits and re-reads the row the holder saved.
 */
export async function ensureFresh(store: TokenStore, row: TokenRow, waitMs = 1000, tries = 20): Promise<TokenRow> {
  if (isFresh(row, store.now())) return row;
  for (let i = 0; i < tries; i++) {
    if (await store.claim(row.athlete_id)) {
      try {
        // Someone may have refreshed between our read and our claim.
        const current = (await store.read(row.athlete_id)) ?? row;
        if (isFresh(current, store.now())) {
          await store.release(row.athlete_id);
          return current;
        }
        const t = await store.refresh(current.refresh_token);
        const fresh: TokenRow = {
          ...current,
          access_token: t.access_token,
          refresh_token: t.refresh_token ?? current.refresh_token,
          expires_at: new Date(store.now() + (t.expires_in ?? 3600) * 1000).toISOString(),
        };
        await store.save(row.athlete_id, {
          access_token: fresh.access_token,
          refresh_token: fresh.refresh_token,
          expires_at: fresh.expires_at,
          refresh_lock_until: null,
        });
        return fresh;
      } catch (e) {
        await store.release(row.athlete_id);
        throw e;
      }
    }
    await store.sleep(waitMs);
    const current = await store.read(row.athlete_id);
    if (current && isFresh(current, store.now())) return current;
  }
  throw new Error("timed out waiting for another token refresh");
}

function supabaseStore(db: SupabaseClient): TokenStore {
  return {
    async read(athleteId) {
      const { data } = await db.from("whoop_tokens").select("*").eq("athlete_id", athleteId).maybeSingle();
      return (data as TokenRow | null) ?? null;
    },
    async claim(athleteId) {
      const { data, error } = await db.rpc("claim_whoop_refresh", { p_athlete: athleteId, p_lease_s: LEASE_S });
      if (error) throw new Error(`refresh lease: ${error.message}`);
      return data === true;
    },
    async save(athleteId, fields) {
      const { error } = await db
        .from("whoop_tokens")
        .update({ ...fields, updated_at: new Date().toISOString() })
        .eq("athlete_id", athleteId);
      if (error) throw new Error(`saving refreshed tokens: ${error.message}`);
    },
    async release(athleteId) {
      await db.from("whoop_tokens").update({ refresh_lock_until: null }).eq("athlete_id", athleteId);
    },
    async refresh(refreshToken) {
      // Requires the "offline" scope at authorisation time.
      const res = await fetch(WHOOP_TOKEN_URL, {
        method: "POST",
        headers: { "content-type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({
          grant_type: "refresh_token",
          refresh_token: refreshToken,
          client_id: Deno.env.get("WHOOP_CLIENT_ID") ?? "",
          client_secret: Deno.env.get("WHOOP_CLIENT_SECRET") ?? "",
          scope: "offline",
        }),
      });
      if (!res.ok) throw new Error(`token refresh failed: ${res.status}`);
      return await res.json();
    },
    sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
    now: () => Date.now(),
  };
}

export async function tokenFor(db: SupabaseClient, whoopUserId: number): Promise<TokenRow | null> {
  const { data } = await db.from("whoop_tokens").select("*").eq("whoop_user_id", whoopUserId).maybeSingle();
  if (!data) return null;
  return await ensureFresh(supabaseStore(db), data as TokenRow);
}

/**
 * GET a v2 resource. A 401 means another caller refreshed in the meantime
 * (which invalidates the old access token): re-read the token once and retry.
 */
export async function whoopGet(db: SupabaseClient, whoopUserId: number, path: string): Promise<unknown> {
  for (let attempt = 0; attempt < 2; attempt++) {
    const token = await tokenFor(db, whoopUserId);
    if (!token) throw new Error("no token for user");
    const res = await fetch(`${WHOOP_API}${path}`, { headers: { Authorization: `Bearer ${token.access_token}` } });
    if (res.status === 401 && attempt === 0) {
      await res.body?.cancel();
      continue;
    }
    if (!res.ok) throw new Error(`GET ${path}: ${res.status}`);
    return await res.json();
  }
  throw new Error(`GET ${path}: unauthorised`);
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
