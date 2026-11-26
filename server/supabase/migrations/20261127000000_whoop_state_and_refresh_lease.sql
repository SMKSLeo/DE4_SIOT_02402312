-- HonestSignal: WHOOP OAuth state kept server-side, and one refresher at a time.
--
-- 1. WHOOP requires a self-generated OAuth `state` to be exactly eight
--    characters (developer.whoop.com/docs/developing/oauth), too short to
--    carry a signature. The link tool therefore stores a random 8-character
--    state with the athlete it belongs to; the whoop-oauth function accepts it
--    once and only before it expires.
-- 2. WHOOP rotates refresh tokens: a refresh invalidates the old refresh token
--    and the old access token, so two concurrent refreshes (webhook and daily
--    job) would leave one of them with dead tokens. A short lease on the token
--    row lets only one caller refresh; the other waits and re-reads.

create table public.whoop_oauth_states (
  state text primary key check (state ~ '^[A-Za-z0-9]{8}$'),
  athlete_id uuid not null references public.athletes (id) on delete cascade,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  used_at timestamptz
);
comment on table public.whoop_oauth_states is
  'One-time OAuth states for linking WHOOP. Service role only: RLS on, no policies.';
alter table public.whoop_oauth_states enable row level security;
revoke all on public.whoop_oauth_states from anon, authenticated;

alter table public.whoop_tokens add column refresh_lock_until timestamptz;

-- Takes the refresh lease for one athlete's tokens. True when the caller now
-- holds it (no lease, or the previous one expired), false when another caller
-- holds it. The lease expires on its own, so a crashed refresher cannot block
-- refreshes for longer than p_lease_s.
create function public.claim_whoop_refresh(p_athlete uuid, p_lease_s integer default 30)
returns boolean
language sql volatile
set search_path = ''
as $$
  with claimed as (
    update public.whoop_tokens
       set refresh_lock_until = now() + make_interval(secs => p_lease_s)
     where athlete_id = p_athlete
       and (refresh_lock_until is null or refresh_lock_until < now())
    returning 1
  )
  select exists (select 1 from claimed)
$$;
revoke all on function public.claim_whoop_refresh(uuid, integer) from public, anon, authenticated;
grant execute on function public.claim_whoop_refresh(uuid, integer) to service_role;
