# ADR 0005: WHOOP OAuth state and token refresh

Status: accepted, 2026-11-27 (replaces the signed-state design of 2026-11-25)

## Context

Two constraints in WHOOP's OAuth documentation (developer.whoop.com/docs/developing/oauth)
broke the first design:

1. A self-generated `state` "must be eight characters long". The first design packed
   `<athlete code>.<expiry>.<HMAC>` into the state (about 60 characters), which WHOOP may reject.
2. Every refresh returns a new refresh token, invalidates the old one, and invalidates the
   old access token. The webhook function and the daily job both refreshed on their own, so
   two refreshes close together would leave one caller holding dead tokens and could lock
   the athlete out until they reconnected.

## Options considered

| Option | For | Against |
| --- | --- | --- |
| Random 8-character state stored server-side (chosen) | Meets WHOOP's rule; single use and expiry enforced by the database; no shared secret to manage | One extra table and an insert from the link tool |
| Signed state truncated to 8 characters | No table | 8 characters cannot hold an athlete code, an expiry and a useful MAC |
| Refresh only in the daily job | Simple | Webhook fetches would fail for up to a day once the access token expires |
| Lease on the token row (chosen) | Works across Deno and Python callers through one SQL function; expires on its own if a caller crashes | Callers that lose the lease wait (at most the lease length) |

## Decision

- `tools/whoop_link.py` stores a random state from [A–Za–z0–9]{8} (62⁸ ≈ 2·10¹⁴ values) in
  `whoop_oauth_states` with the athlete and a 10-minute expiry. `whoop-oauth` claims it with a
  single conditional update (unused, not expired), so a replayed callback finds nothing.
- `claim_whoop_refresh(athlete, 30 s)` takes a lease on `whoop_tokens`. Only the holder
  refreshes; it re-reads the row first in case someone refreshed in between, saves the rotated
  tokens and clears the lease. Others wait and re-read. A request that gets 401 re-reads the
  token once and retries, because a refresh elsewhere invalidates the old access token.
- The same logic exists in `_shared/whoop.ts` (Edge Functions) and `honestsignal.whoop`
  (daily job), each with tests that simulate WHOOP's rotation.

## Consequences

`WHOOP_STATE_SECRET` is no longer needed. The redirect URI sent in the token exchange is built
from `SUPABASE_URL`, not from the request URL seen inside the Edge runtime, so it always matches
the URI registered with WHOOP.
