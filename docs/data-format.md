# Data formats and endpoints

All device-facing endpoints are Supabase Edge Functions under
`https://<project-ref>.supabase.co/functions/v1/`. They are deployed with platform
JWT checks off and authenticate themselves.

## Device authentication

Every device request carries

| Header | Value |
| --- | --- |
| `x-device-id` | e.g. `hs-node-01` (`[a-z0-9-]{3,32}`) |
| `x-device-token` | 64 hex characters (256 random bits) from `tools/new_device_token.py` |

The database stores only `SHA-256(token)`; the comparison is constant-time and is
done even for unknown ids, so timing does not reveal valid device ids.

## `POST device-ingest`

`Content-Type: application/json`, at most 256 kB.

```json
{ "type": "selftest" | "heartbeat" | "session", "device_id": "hs-node-01", "payload": { } }
```

`selftest` and `heartbeat` payloads are stored as they are in `device_events`.

### Session JSON

```json
{
  "session_id": "1b4e28ba-2fa1-41d2-883f-0016d3cca427",
  "seq": 12,
  "fw": "node-0.1.0",
  "started_at_ms": 1795689600123,
  "time_source": "ntp",
  "duration_s": 95.2,
  "frames": 76100,
  "odr_nominal_hz": 800,
  "odr_measured_hz": 799.412,
  "fifo_overflows": 0,
  "gravity_g": [0.012, -0.991, 0.081],
  "calibration_sd_g": 0.006,
  "sync_frames": [0, 76100],
  "battery_pct_start": 92,
  "battery_pct_end": 89,
  "raw_frames_stored": 76100,
  "raw_truncated": false,
  "jumps": [
    {
      "idx": 1, "takeoff_frame": 4123.62, "landing_frame": 4645.17, "onset_frame": 3402,
      "ttt_ms": 902.0, "rsi_mod": 0.585, "flight_ms": 652.43, "height_cm": 52.20,
      "propulsion_peak_g": 2.41, "unweight_min_g": 0.43, "landing_peak_g": 5.86,
      "quiet_mean_g": 1.0012, "quiet_sd_g": 0.0063, "flags": 0, "confidence": 1.0
    }
  ]
}
```

- `session_id` is a version-4 UUID made on the node; the server upserts by it.
- Frame indices count from the first FIFO frame of the set; with `odr_measured_hz`
  they give times. `started_at_ms` is Unix time in ms (`null` if the clock was unset).
- `time_source`: `ntp` (synced this boot), `rtc` (on-board RX8130 clock, last set by
  NTP), `none`.
- Validation rejects non-finite numbers, out-of-range values, duplicate jump indices
  and more than 50 jumps (`_shared/validate.ts`).

### Jump quality flags

| Bit | Value | Name | Critical |
| --- | --- | --- | --- |
| 0 | 1 | accelerometer clipped | yes |
| 1 | 2 | gyroscope clipped | |
| 2 | 4 | no quiet stance before the jump | |
| 3 | 8 | movement onset not found | |
| 4 | 16 | flight time outside 0.25–0.95 s | yes |
| 5 | 32 | propulsion peak below 1.3 g | |
| 6 | 64 | landing peak below 2 g | yes |
| 7 | 128 | FIFO overflow during the jump | yes |
| 8 | 256 | quiet-stance mean more than 0.05 g from 1 g | |
| 9 | 512 | voided by the athlete (KEY2) | yes |

Critical flags (mask 721) exclude a jump from session means and show "?" on the node.

## `POST device-raw`

`Content-Type: application/octet-stream`, header `x-session-id`, at most 4 MB. The
session JSON must be uploaded first. The file is checked and stored in the private
`raw-imu` bucket as `<device>/<session>.hsr`.

### HSR1 raw file

Little-endian. Implemented in `firmware/node/src/hs_core/raw_format.h` (writer),
`analysis/honestsignal/rawfile.py` (reader and writer) and
`server/supabase/functions/_shared/hsr.ts` (check).

| Offset | Type | Field |
| --- | --- | --- |
| 0 | char[4] | magic `HSR1` |
| 4 | u16 | version (1) |
| 6 | u16 | header size (64) |
| 8 | u8[16] | session UUID (RFC 4122 byte order) |
| 24 | i64 | set start, Unix ms (0 if unknown) |
| 32 | f32 | measured sample rate (Hz) |
| 36 | f32 | accelerometer LSB per g (2048) |
| 40 | f32 | gyroscope LSB per °/s (16.4) |
| 44 | u16 | frame size (12) |
| 46 | u16 | number of windows |
| 48 | u32 | frames in the whole set |
| 52 | u8[12] | reserved |

Each window: a 16-byte header (u16 jump index, u16 flags, u32 first frame, u32 frame
count, u32 reserved) followed by the frames. A frame is the raw FIFO frame: gyro x, y,
z then accel x, y, z as int16. The file ends with a CRC-32 (IEEE, as `zlib.crc32`) of
everything before it. A window spans 1 s before movement onset (2.5 s before take-off
if no onset was found) to 1 s after landing.

## `POST whoop-webhook`

Registered in the WHOOP developer dashboard (model v2). Verified with
`X-WHOOP-Signature` = base64(HMAC-SHA256(client secret, `X-WHOOP-Signature-Timestamp`
+ raw body)); timestamps older than 5 minutes are refused; events are de-duplicated by
`trace_id`. The function answers at once and fetches the changed record in the
background.

## `GET whoop-oauth`

OAuth redirect URI. WHOOP requires a self-generated `state` to be exactly eight
characters, too short for a signature, so `tools/whoop_link.py` stores a random
8-character state (A–Z, a–z, 0–9) in `whoop_oauth_states` with the athlete it belongs
to and a 10-minute expiry. The function accepts a state once (it is marked used in the
same update that checks it) and only before it expires; tokens are stored server-side
only. WHOOP rotates the refresh token on every refresh and invalidates the old access
token, so refreshes take a 30-second lease on the token row (`claim_whoop_refresh`);
the webhook and the daily job share it, and a caller that loses the lease waits for the
holder's new token instead of refreshing again.

## Published REST data

`GET https://<project-ref>.supabase.co/rest/v1/published_cmj_daily?select=*` with the
anon key returns `athlete` (pseudonymous code), `day`, `jumps`, `mean_height_cm`.
Nothing else is readable with the anon key.

## My Jump Lab history (cleaned CSV)

`tools/import_myjumplab.py` turns the app's export into `data/private/myjumplab_clean.csv`
(personal data, git-ignored) and uploads that file. One row per countermovement jump:

| Column | Meaning |
| --- | --- |
| `athlete` | Pseudonymous code (A01); names and teams in the export are dropped |
| `session_date_local`, `session_id` | Local date of the test; stable UUID v5 of athlete and date, so re-imports overwrite |
| `idx` | Jump order within the session (by time) |
| `ts_local`, `tz`, `tz_basis` | Wall-clock time as exported, the zone of the place it was recorded, and whether that place is `confirmed` or `assumed` |
| `ts_utc` | `ts_local` in UTC (what the database stores) |
| `flight_ms`, `height_cm` | Flight time from 240 fps video, and the app's height |
| `height_from_flight_cm` | g·t²/8 with g = 9.81 m/s²; must match `height_cm` within 0.05 cm |
| `ttt_ms`, `rsi_mod` | Empty for this app's flight-time jumps |
| `include` | 0 = excluded from means (uploaded with the `voided` flag 512, kept for audit) |
| `flags`, `note` | `suspect_frame_label`: more than 3 × TE (1.69 cm) from the session median in a session of 3 or more jumps; `height_flight_mismatch`: height disagrees with flight time |
| `mjl_colour` | The app's colour tag, kept for reference, not used |
