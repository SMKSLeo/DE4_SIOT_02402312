// SPDX-License-Identifier: MIT
// Device authentication: x-device-id + x-device-token headers. The database
// keeps only SHA-256(token); the comparison is constant-time.
import type { SupabaseClient } from "npm:@supabase/supabase-js@2";
import { sha256Hex, timingSafeEqual } from "./crypto.ts";
import { error } from "./http.ts";

export interface Device {
  id: string;
  athlete_id: string | null;
}

export async function authenticateDevice(req: Request, db: SupabaseClient): Promise<Device | Response> {
  const id = req.headers.get("x-device-id") ?? "";
  const token = req.headers.get("x-device-token") ?? "";
  if (!/^[a-z0-9-]{3,32}$/.test(id) || token.length < 32) return error(401, "missing or malformed device credentials");
  const { data, error: dbError } = await db
    .from("devices")
    .select("id, athlete_id, token_sha256, active")
    .eq("id", id)
    .maybeSingle();
  if (dbError) return error(500, "device lookup failed");
  const hash = await sha256Hex(token);
  // Compare even when the device is unknown, so timing does not reveal valid ids.
  const ok = timingSafeEqual(hash, data?.token_sha256 ?? "0".repeat(64)) && data?.active === true;
  if (!ok || !data) return error(401, "unknown device or bad token");
  return { id: data.id, athlete_id: data.athlete_id };
}
