# Server (Supabase)

Postgres schema, row-level security, a private Storage bucket and four Edge Functions.

```
supabase/
  config.toml                    function settings (JWT check off for self-authenticating endpoints)
  migrations/                    schema, views, RLS, storage bucket, erase function
  functions/
    device-ingest/               node JSON: self-tests and sessions (upsert by session UUID)
    device-raw/                  node HSR1 raw files -> Storage
    whoop-webhook/               signed WHOOP events -> fetch changed record
    whoop-oauth/                 one-time WHOOP connection (single-use 8-character state)
    _shared/                     auth, validation, HSR check, crypto (+ Deno tests)
  tests/                         stubs + smoke test for plain PostgreSQL / PGlite
```

## Set up (once)

1. Create a project at supabase.com (a UK or EU region). Note the project ref.
2. Install the Supabase CLI and link: `supabase link --project-ref <ref>` (run inside `server/`).
3. Apply the schema: `supabase db push`. Recent CLI versions target a local Docker stack
   by default; if it says so, run `supabase db push --remote` (or `--linked` on older
   versions) to push to the linked project. Run it again after pulling new migrations.
4. Secrets for the functions (never in git), in the dashboard under Edge Functions →
   Secrets, or:
   ```bash
   supabase secrets set WHOOP_CLIENT_ID=... WHOOP_CLIENT_SECRET=...
   ```
   `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are provided to functions by the platform.
   (`WHOOP_STATE_SECRET` from earlier versions is no longer used and can be deleted.)
5. Deploy: `supabase functions deploy --use-api` (all four; `--use-api` avoids Docker).
6. Register the node: `python tools/new_device_token.py hs-node-01 A01`, run the printed
   SQL in the SQL editor, put the token and the two function URLs in `secrets.h`.
7. WHOOP (developer.whoop.com): create an app with redirect URI
   `https://<ref>.supabase.co/functions/v1/whoop-oauth` and webhook URL
   `https://<ref>.supabase.co/functions/v1/whoop-webhook` (model v2), scopes recovery,
   cycles, sleep, workout and profile. Then, with `SUPABASE_URL`,
   `SUPABASE_SERVICE_ROLE_KEY` and `WHOOP_CLIENT_ID` set, `python tools/whoop_link.py A01`
   and open the printed link within 10 minutes (it works once).
8. History:
   - CMJ: `python tools/import_myjumplab.py export.csv --athlete A01` cleans a My Jump Lab
     export into `data/private/myjumplab_clean.csv` (add `--away START..END=Zone` for days
     spent in another time zone); check it, then run it on the cleaned file with `--push`.
   - WHOOP: `python tools/daily_job.py --days 60` once, with `WHOOP_CLIENT_ID` and
     `WHOOP_CLIENT_SECRET` also set, loads the history the webhook never saw. Cycles (day
     strain) have no webhook event and arrive only through this job.
9. Daily job: in GitHub, Settings → Secrets and variables → Actions, add `SUPABASE_URL`,
   `SUPABASE_SECRET_KEY` (or `SUPABASE_SERVICE_ROLE_KEY`), `WHOOP_CLIENT_ID`,
   `WHOOP_CLIENT_SECRET` as secrets and `DAILY_JOB_ENABLED` = `true` as a variable.

On Windows, run the tools with the Python that has the package installed, for example
`py -3.12 tools\import_myjumplab.py ...`.

## Check it

```bash
curl -s https://<ref>.supabase.co/rest/v1/published_cmj_daily?select=* -H "apikey: <anon key>"
```

The self-test's check 7 posts to `device-ingest`; the result appears on the dashboard's
*Data quality* page.

## Tests

- `deno test supabase/functions/_shared/` - payload validation, HSR1 check, crypto (RFC 4231 HMAC vector).
- `deno check supabase/functions/*/index.ts` - type checks against supabase-js.
- Migrations + `tests/smoke.sql` on PostgreSQL 16 in CI, or locally on PGlite:
  `npm i @electric-sql/pglite && node supabase/tests/run_pglite.mjs`. The smoke test
  checks constraints, views, RLS (no rows for non-team users, rows for a coach, anon
  limited to the published view) and the erase function.
