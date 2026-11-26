# Security and privacy

The system handles health-related personal data (resting heart rate, HRV, sleep,
wellness, pain, body weight). Under UK GDPR, data concerning health is special-category
data (Article 9): it needs explicit consent, data minimisation and appropriate security.

## Data minimisation and pseudonymisation

| Data | Stored | Not stored |
| --- | --- | --- |
| Identity | athlete code (e.g. `A01`) | names; the importer drops name and team columns |
| CMJ | heights, flight times, raw IMU windows | video (stays on the athlete's phone) |
| Check-in | the five scores, resting HR, weight, pain 0–10 | free-text chats, screenshots |
| WHOOP | recovery, HRV, resting HR, sleep, strain, workouts | anything not needed for the daily summary |

Only the athlete's own data are used. Other athletes appear in no file, table or figure.
Testing anyone else needs their consent and an anonymised code.

## Threats and mitigations

| Asset | Threat | Mitigation |
| --- | --- | --- |
| Upload endpoint | Forged or replayed device data | Per-device 256-bit token over TLS; only its SHA-256 hash in the database; constant-time comparison; device id must match the payload; idempotent upsert by session UUID |
| Data in transit | Eavesdropping, man in the middle | HTTPS everywhere; the node verifies the server certificate against pinned public roots (`ca_certs.h`, Mozilla store), never `setInsecure()` in normal builds |
| Database | Unauthorised reads | Row Level Security on every table; signed-in users read only with an administrator-set team role; the anon key reads only `published_cmj_daily` (daily CMJ means by code) |
| Service-role key | Leak gives full access | Used only server-side (Edge Functions, dashboard backend, scheduled job) from platform secrets; never in the firmware, the browser or git |
| WHOOP webhook | Forged events, replays, duplicates | HMAC-SHA256 signature over timestamp + raw body, 5-minute replay window, de-duplication by `trace_id` |
| WHOOP OAuth | Forged or replayed callback, token theft | Random 8-character `state` stored server-side, single use, 10-minute expiry; tokens stored server-side in a table with no RLS policies (service role only); only the WHOOP user ID is kept from the profile |
| WHOOP token refresh | Two refreshers invalidating each other's rotated tokens | 30-second lease on the token row (`claim_whoop_refresh`), shared by the webhook and the daily job; retry once on 401 |
| Secrets in git | Accidental commit | `secrets.h`, `.env`, `.streamlit/secrets.toml` are git-ignored; templates are committed instead |
| Raw files | Malformed upload | Size limits; HSR1 magic, layout and CRC checked; session must exist and belong to the device |
| Node | Lost or stolen | It stores no personal data beyond queued jump data; the device token can be revoked (`devices.active = false`) |
| Dashboard | Public exposure | Private Streamlit app, viewers invited by email |

## Retention and rights

- Raw IMU files are kept until the end of the project; aggregated data until the
  athlete asks otherwise.
- `public.erase_athlete('<code>')` deletes every row for an athlete (service role only),
  supporting the right to erasure; the raw files under the device's prefix in the
  `raw-imu` bucket are deleted with the Storage API at the same time.
- WHOOP access ends when the athlete revokes it in WHOOP; the stored tokens are then
  deleted.

## Brand and copyright material

Imperial College fonts and logos are licensed for university business and are not
redistributed in this repository. Course handouts and third-party reports are not
included.
