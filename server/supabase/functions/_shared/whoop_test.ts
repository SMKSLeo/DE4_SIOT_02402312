// SPDX-License-Identifier: MIT
// Token refresh under concurrency: only the lease holder refreshes.
import assert from "node:assert/strict";
import { ensureFresh, REFRESH_MARGIN_MS, resourcePath, type TokenRow, type TokenStore } from "./whoop.ts";

const T0 = Date.parse("2026-11-27T09:30:00Z");

function row(expiresInMs: number, gen = 0): TokenRow {
  return {
    athlete_id: "a1",
    whoop_user_id: 42,
    access_token: `access-${gen}`,
    refresh_token: `refresh-${gen}`,
    expires_at: new Date(T0 + expiresInMs).toISOString(),
  };
}

/** In-memory stand-in for whoop_tokens + claim_whoop_refresh + WHOOP's token endpoint. */
function fakeStore(initial: TokenRow) {
  let current = { ...initial };
  let lockedUntil = 0;
  let clock = T0;
  const log: string[] = [];
  const store: TokenStore & { log: string[]; row(): TokenRow; holdLease(): void; refreshBySomeoneElse(): void } = {
    log,
    row: () => current,
    holdLease: () => (lockedUntil = clock + 30_000),
    refreshBySomeoneElse: () => {
      const gen = Number(current.refresh_token.split("-")[1]) + 1;
      current = { ...current, access_token: `access-${gen}`, refresh_token: `refresh-${gen}`, expires_at: new Date(clock + 3_600_000).toISOString() };
      lockedUntil = 0;
    },
    read: async () => ({ ...current }),
    claim: async () => {
      if (lockedUntil > clock) return false;
      lockedUntil = clock + 30_000;
      log.push("claim");
      return true;
    },
    save: async (_id, fields) => {
      current = { ...current, ...fields } as TokenRow;
      lockedUntil = 0;
      log.push("save");
    },
    release: async () => {
      lockedUntil = 0;
      log.push("release");
    },
    refresh: async (refreshToken) => {
      // WHOOP rotates: only the current refresh token is accepted.
      if (refreshToken !== current.refresh_token) throw new Error("invalid_grant");
      const gen = Number(refreshToken.split("-")[1]) + 1;
      log.push(`refresh ${refreshToken}`);
      return { access_token: `access-${gen}`, refresh_token: `refresh-${gen}`, expires_in: 3600 };
    },
    sleep: async (ms) => {
      clock += ms;
    },
    now: () => clock,
  };
  return store;
}

Deno.test("a fresh token is returned without refreshing", async () => {
  const store = fakeStore(row(REFRESH_MARGIN_MS + 60_000));
  const t = await ensureFresh(store, store.row());
  assert.equal(t.access_token, "access-0");
  assert.deepEqual(store.log, []);
});

Deno.test("an expiring token is refreshed once and the rotated refresh token is saved", async () => {
  const store = fakeStore(row(60_000));
  const t = await ensureFresh(store, store.row());
  assert.equal(t.access_token, "access-1");
  assert.equal(store.row().refresh_token, "refresh-1");
  assert.deepEqual(store.log, ["claim", "refresh refresh-0", "save"]);
});

Deno.test("a caller that loses the lease waits and uses the holder's new token", async () => {
  const store = fakeStore(row(60_000));
  const stale = store.row();
  store.holdLease(); // another caller is refreshing
  const originalSleep = store.sleep;
  store.sleep = async (ms) => {
    await originalSleep(ms);
    store.refreshBySomeoneElse(); // ... and finishes while we wait
  };
  const t = await ensureFresh(store, stale);
  assert.equal(t.access_token, "access-1");
  assert.ok(!store.log.some((l) => l.startsWith("refresh")), "the waiting caller must not refresh");
});

Deno.test("a caller that claims after someone else refreshed does not refresh again", async () => {
  const store = fakeStore(row(60_000));
  const stale = store.row();
  store.refreshBySomeoneElse(); // finished between our read and our claim
  const t = await ensureFresh(store, stale);
  assert.equal(t.access_token, "access-1");
  assert.deepEqual(store.log, ["claim", "release"]);
});

Deno.test("a failed refresh releases the lease", async () => {
  const store = fakeStore(row(60_000));
  store.refresh = async () => {
    throw new Error("token refresh failed: 500");
  };
  await assert.rejects(() => ensureFresh(store, store.row()), /500/);
  assert.deepEqual(store.log, ["claim", "release"]);
});

Deno.test("webhook event types map to v2 resources", () => {
  assert.deepEqual(resourcePath("sleep.updated", "s1"), { kind: "sleep", path: "/v2/activity/sleep/s1" });
  assert.deepEqual(resourcePath("recovery.updated", "s1"), { kind: "recovery", path: "/v2/activity/sleep/s1" });
  assert.equal(resourcePath("cycle.updated", "c1"), null);
});
