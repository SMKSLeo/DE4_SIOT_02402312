# ADR 0004: Supabase backend and Streamlit dashboard

Status: accepted, 2026-11-25

## Options considered

| Option | For | Against |
| --- | --- | --- |
| Supabase (Postgres, Storage, Edge Functions, REST) | Relational schema with constraints; row-level security; REST API for publishing; serverless endpoints for the node and WHOOP webhooks; free tier | Free projects pause after a week idle (the daily job keeps it active) |
| Firebase | Mature mobile SDKs | Document store makes constraints and joins harder; less natural for time series with SQL views |
| ThingSpeak / Adafruit IO | Quick IoT dashboards | Fixed field limits, weak access control for health data, no custom logic |
| Self-hosted server | Full control | Hosting, patching and TLS are on us; no time for it |

## Decision

Supabase for storage, API and endpoints; Streamlit Community Cloud (one private app,
viewers invited by email) for the coach and athlete interface; GitHub Actions for the
daily job.

## Consequences

All personal data sit in one Postgres database with RLS, which makes the privacy story
auditable (`server/supabase/migrations`). The dashboard reads with the service role on the
server side only.
