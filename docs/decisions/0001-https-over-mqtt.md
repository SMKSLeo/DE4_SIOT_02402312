# ADR 0001: HTTPS uploads instead of MQTT

Status: accepted, 2026-11-25

## Context

The course introduces MQTT for IoT messaging. The node produces one set of jumps a few
times a week: a small JSON summary and about 200 kB of raw IMU windows, uploaded when a
phone hotspot is available. Between sets there is nothing to send.

## Decision

Upload each set with two HTTPS POSTs (JSON, then the raw file) to Supabase Edge Functions,
after saving it to flash. Retry from the flash queue until the server acknowledges.

## Consequences

- An explicit 2xx acknowledgement per set makes store-and-forward simple: delete only
  after success; the server upserts by session UUID, so retries are harmless.
- No broker to run or secure; TLS and authentication use the same mechanisms as the
  rest of the backend.
- Binary payloads go as they are (no base64 or topic size limits).
- Lost: low-latency streaming and server-to-device messages. Live streaming is not a
  requirement (the node shows results itself); if it became one, MQTT over TLS to a
  managed broker would be added alongside, not instead.
