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
    whoop-oauth/                 one-time WHOOP connection (signed state)
    _shared/                     auth, validation, HSR check, crypto (+ Deno tests)
  tests/                         stubs + smoke test for plain PostgreSQL / PGlite
```

## Set up (once)

1. Create a project at supabase.com (region: London). Note the project ref.
2. Install the Supabase CLI and link: `supabase link --project-ref <ref>` (run inside `server/`).
3. Apply the schema: `supabase db push`.
4. Secrets for the functions (never in git):
   ```bash
   supabase secrets set WHOOP_CLIENT_ID=... WHOOP_CLIENT_SECRET=... WHOOP_STATE_SECRET=$(openssl rand -hex 32)
   ```
   `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are provided to functions by the platform.
5. Deploy: `supabase functions deploy device-ingest device-raw whoop-webhook whoop-oauth`.
6. Register the node: `python tools/new_device_token.py hs-node-01 A01`, run the printed
   SQL in the SQL editor, put the token and the two function URLs in `secrets.h`.
7. WHOOP (developer.whoop.com): create an app with redirect URI
   `https://<ref>.supabase.co/functions/v1/whoop-oauth` and webhook URL
   `https://<ref>.supabase.co/functions/v1/whoop-webhook` (model v2). Then
   `python tools/whoop_link.py A01` and open the link once.
8. History: `python tools/import_myjumplab.py export.csv --athlete A01 --push`.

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
