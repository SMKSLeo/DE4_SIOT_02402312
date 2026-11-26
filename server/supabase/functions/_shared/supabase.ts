// SPDX-License-Identifier: MIT
import { createClient, type SupabaseClient } from "npm:@supabase/supabase-js@2";

/** Service-role client. The key is injected by the platform and never leaves the server. */
export function serviceClient(): SupabaseClient {
  const url = Deno.env.get("SUPABASE_URL");
  const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!url || !key) throw new Error("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY not set");
  return createClient(url, key, { auth: { persistSession: false, autoRefreshToken: false } });
}
