-- HonestSignal database schema, version 1.
--
-- Layers (docs/architecture.md):
--   sensing   devices, device_events, cmj_sessions, cmj_jumps
--   context   checkins, training_sessions, whoop_records (+ whoop_events, whoop_tokens)
--   decision  coach_decisions
--   publish   published_cmj_daily (read-only aggregate exposed to the anon API key)
--
-- Personal data is pseudonymised: athletes are identified by a code (e.g. A01).
-- Row Level Security is on for every table. Writes go through Edge Functions or
-- the dashboard backend with the service role; signed-in coach/athlete users may
-- read. The anon key can read only the published aggregate view.

-- ---------------------------------------------------------------------------
-- People and devices
-- ---------------------------------------------------------------------------
create table public.athletes (
  id uuid primary key default gen_random_uuid(),
  code text not null unique check (code ~ '^[A-Z]{1,3}[0-9]{2}$'),
  created_at timestamptz not null default now()
);
comment on table public.athletes is 'Pseudonymous athletes; no names are stored.';

create table public.devices (
  id text primary key check (id ~ '^[a-z0-9-]{3,32}$'),
  athlete_id uuid references public.athletes (id),
  token_sha256 text not null check (token_sha256 ~ '^[0-9a-f]{64}$'),
  active boolean not null default true,
  created_at timestamptz not null default now(),
  last_seen_at timestamptz,
  last_fw text
);
comment on column public.devices.token_sha256 is 'SHA-256 of the device token; the token itself is never stored.';

create table public.device_events (
  id bigint generated always as identity primary key,
  device_id text not null references public.devices (id),
  type text not null check (type in ('selftest', 'heartbeat', 'error')),
  payload jsonb not null,
  received_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- Sensing: CMJ sets and jumps
-- ---------------------------------------------------------------------------
create table public.cmj_sessions (
  id uuid primary key,                       -- generated on the node: retries are idempotent
  athlete_id uuid not null references public.athletes (id),
  device_id text references public.devices (id),
  source text not null default 'node' check (source in ('node', 'video', 'myjumplab_import')),
  started_at timestamptz,
  time_source text check (time_source in ('ntp', 'rtc', 'none', 'manual')),
  seq integer,
  fw text,
  duration_s real,
  frames integer,
  odr_nominal_hz real,
  odr_measured_hz real check (odr_measured_hz is null or odr_measured_hz between 700 and 900),
  fifo_overflows integer not null default 0,
  gravity_g real[],
  calibration_sd_g real,
  sync_frames integer[],
  battery_pct_start smallint,
  battery_pct_end smallint,
  raw_frames_stored integer,
  raw_truncated boolean,
  raw_object_path text,
  context text,                              -- e.g. 'gym, before session'
  received_at timestamptz not null default now(),
  payload jsonb                              -- original device JSON, kept for audit
);
create index cmj_sessions_athlete_time on public.cmj_sessions (athlete_id, started_at);

create table public.cmj_jumps (
  id bigint generated always as identity primary key,
  session_id uuid not null references public.cmj_sessions (id) on delete cascade,
  source text not null default 'node' check (source in ('node', 'video')),
  idx smallint not null check (idx > 0),
  takeoff_frame double precision,
  landing_frame double precision,
  onset_frame double precision,
  flight_ms real not null check (flight_ms > 0 and flight_ms < 2000),
  height_cm real not null,
  ttt_ms real,
  rsi_mod real,
  propulsion_peak_g real,
  unweight_min_g real,
  landing_peak_g real,
  quiet_mean_g real,
  quiet_sd_g real,
  flags integer not null default 0,
  confidence real check (confidence is null or confidence between 0 and 1),
  unique (session_id, source, idx)
);
comment on column public.cmj_jumps.flags is
  'Quality bit mask (firmware/node/src/hs_core/cmj_detector.h). Critical: clip 1, flight range 16, no impact 64, FIFO overflow 128, voided 512.';

-- ---------------------------------------------------------------------------
-- Context: check-ins, training log, WHOOP
-- ---------------------------------------------------------------------------
create table public.checkins (
  id bigint generated always as identity primary key,
  athlete_id uuid not null references public.athletes (id),
  day date not null,
  submitted_at timestamptz not null default now(),
  sleep smallint not null check (sleep between 1 and 5),          -- 5 = worst
  stress smallint not null check (stress between 1 and 5),        -- 5 = worst
  fatigue smallint not null check (fatigue between 1 and 5),      -- 5 = worst
  soreness smallint not null check (soreness between 1 and 5),    -- 5 = worst
  sharpness smallint not null check (sharpness between 1 and 5),  -- 1 = worst
  rhr_bpm real check (rhr_bpm between 25 and 200),
  rhr_source text check (rhr_source in ('whoop', 'manual', 'other')),
  weight_kg real check (weight_kg between 30 and 200),
  pain smallint check (pain between 0 and 10),
  pain_location text,
  notes text,
  raw_text text,
  parse_warnings text[],
  unique (athlete_id, day)
);

create table public.training_sessions (
  id bigint generated always as identity primary key,
  athlete_id uuid not null references public.athletes (id),
  day date not null,
  kind text not null check (kind in ('gym', 'basketball', 'game', 'conditioning', 'other')),
  intent text check (intent in ('strength', 'max_power', 'speed', 'high_volume', 'technique', 'recovery',
                                'game', 'conditioning', 'test')),
  planned_rpe real check (planned_rpe between 0 and 10),
  srpe real check (srpe between 0 and 10),                 -- session RPE (CR-10), about 30 min after
  duration_min real check (duration_min between 0 and 600),
  load_au real generated always as (srpe * duration_min) stored,
  contacts integer check (contacts >= 0),                  -- jumps and landings
  prs real check (prs between 0 and 10),                   -- perceived recovery status before the session
  exercises jsonb,
  notes text,
  created_at timestamptz not null default now()
);
create index training_sessions_athlete_day on public.training_sessions (athlete_id, day);

create table public.whoop_tokens (
  athlete_id uuid primary key references public.athletes (id),
  whoop_user_id bigint unique,
  access_token text not null,
  refresh_token text not null,
  expires_at timestamptz not null,
  scope text,
  updated_at timestamptz not null default now()
);
comment on table public.whoop_tokens is 'OAuth tokens. Service role only: RLS on, no policies.';

create table public.whoop_events (
  trace_id text primary key,                 -- WHOOP delivers duplicates; the key drops them
  user_id bigint,
  type text not null,
  entity_id text,
  received_at timestamptz not null default now(),
  processed_at timestamptz,
  status text not null default 'queued' check (status in ('queued', 'done', 'error', 'ignored')),
  error text
);

create table public.whoop_records (
  kind text not null check (kind in ('recovery', 'sleep', 'cycle', 'workout')),
  whoop_id text not null,
  athlete_id uuid references public.athletes (id),
  start_at timestamptz,
  end_at timestamptz,
  score_state text,
  payload jsonb not null,
  updated_at timestamptz not null default now(),
  primary key (kind, whoop_id)
);

-- ---------------------------------------------------------------------------
-- Decision: what the coach decided, with what was on screen
-- ---------------------------------------------------------------------------
create table public.coach_decisions (
  id bigint generated always as identity primary key,
  athlete_id uuid not null references public.athletes (id),
  day date not null,
  decision text not null check (decision in ('progress', 'maintain', 'adjust', 'deload')),
  reason text,
  summary jsonb,
  decided_at timestamptz not null default now(),
  decided_by text
);

-- ---------------------------------------------------------------------------
-- Views
-- ---------------------------------------------------------------------------
create view public.cmj_session_summary with (security_invoker = true) as
select
  s.id as session_id,
  s.athlete_id,
  s.source,
  coalesce(s.started_at, s.received_at) as at,
  (coalesce(s.started_at, s.received_at) at time zone 'Europe/London')::date as day,
  count(j.id) as n_jumps,
  count(j.id) filter (where j.flags & 721 = 0) as n_valid,
  avg(j.height_cm) filter (where j.flags & 721 = 0) as mean_cm,
  stddev_samp(j.height_cm) filter (where j.flags & 721 = 0) as sd_cm,
  avg(j.ttt_ms) filter (where j.flags & 721 = 0 and j.ttt_ms is not null) as mean_ttt_ms,
  s.odr_measured_hz,
  s.fifo_overflows
from public.cmj_sessions s
left join public.cmj_jumps j
  on j.session_id = s.id and j.source = case when s.source = 'node' then 'node' else 'video' end
group by s.id;

-- Node and video measurements of the same jump (validation sessions), for
-- Bland-Altman analysis. Video labels are attached to the node session.
create view public.jump_pairs with (security_invoker = true) as
select
  s.id as session_id,
  s.athlete_id,
  (coalesce(s.started_at, s.received_at) at time zone 'Europe/London')::date as day,
  n.idx,
  n.height_cm as node_cm,
  v.height_cm as video_cm,
  n.flight_ms as node_flight_ms,
  v.flight_ms as video_flight_ms,
  n.ttt_ms as node_ttt_ms,
  v.ttt_ms as video_ttt_ms,
  n.flags as node_flags
from public.cmj_sessions s
join public.cmj_jumps v on v.session_id = s.id and v.source = 'video'
left join public.cmj_jumps n on n.session_id = s.id and n.source = 'node' and n.idx = v.idx
where s.source = 'node';

-- Data published through the REST API with the anon key: daily CMJ means
-- only, by pseudonymous code. No health data. Revoke the grant to unpublish.
-- Built on the base tables (not on the security-invoker view above), because
-- this view deliberately runs with its owner's rights.
create view public.published_cmj_daily as
select
  a.code as athlete,
  (coalesce(s.started_at, s.received_at) at time zone 'Europe/London')::date as day,
  count(j.id)::int as jumps,
  round(avg(j.height_cm)::numeric, 1) as mean_height_cm
from public.cmj_sessions s
join public.athletes a on a.id = s.athlete_id
join public.cmj_jumps j
  on j.session_id = s.id
 and j.source = case when s.source = 'node' then 'node' else 'video' end
 and j.flags & 721 = 0
group by a.code, 2;
comment on view public.published_cmj_daily is
  'Public, read-only aggregate (anon key). Owner-rights view by design: it exposes only these columns.';

-- ---------------------------------------------------------------------------
-- Row Level Security
-- ---------------------------------------------------------------------------
alter table public.athletes enable row level security;
alter table public.devices enable row level security;
alter table public.device_events enable row level security;
alter table public.cmj_sessions enable row level security;
alter table public.cmj_jumps enable row level security;
alter table public.checkins enable row level security;
alter table public.training_sessions enable row level security;
alter table public.whoop_tokens enable row level security;
alter table public.whoop_events enable row level security;
alter table public.whoop_records enable row level security;
alter table public.coach_decisions enable row level security;

-- Signed-in users with app_metadata.role = coach or athlete can read.
-- (Roles are set by an administrator; users cannot change app_metadata.)
create function public.is_team_member() returns boolean
language sql stable
set search_path = ''
as $$
  select coalesce((auth.jwt() -> 'app_metadata' ->> 'role') in ('coach', 'athlete'), false)
$$;

create policy team_read on public.athletes for select to authenticated using (public.is_team_member());
create policy team_read on public.cmj_sessions for select to authenticated using (public.is_team_member());
create policy team_read on public.cmj_jumps for select to authenticated using (public.is_team_member());
create policy team_read on public.checkins for select to authenticated using (public.is_team_member());
create policy team_read on public.training_sessions for select to authenticated using (public.is_team_member());
create policy team_read on public.whoop_records for select to authenticated using (public.is_team_member());
create policy team_read on public.coach_decisions for select to authenticated using (public.is_team_member());
create policy team_read on public.device_events for select to authenticated using (public.is_team_member());
-- devices, whoop_tokens, whoop_events: no policies (service role only).

revoke all on all tables in schema public from anon;
grant select on public.published_cmj_daily to anon;
grant select on public.published_cmj_daily to authenticated;

-- ---------------------------------------------------------------------------
-- Storage: private bucket for raw IMU windows (HSR1 files)
-- ---------------------------------------------------------------------------
insert into storage.buckets (id, name, public)
values ('raw-imu', 'raw-imu', false)
on conflict (id) do nothing;

-- ---------------------------------------------------------------------------
-- Right to erasure: removes every row for one athlete (service role only)
-- ---------------------------------------------------------------------------
create function public.erase_athlete(p_code text) returns void
language plpgsql security definer
set search_path = ''
as $$
declare
  v_id uuid;
begin
  select id into v_id from public.athletes where code = p_code;
  if v_id is null then
    raise exception 'unknown athlete %', p_code;
  end if;
  delete from public.coach_decisions where athlete_id = v_id;
  delete from public.whoop_records where athlete_id = v_id;
  delete from public.whoop_tokens where athlete_id = v_id;
  delete from public.training_sessions where athlete_id = v_id;
  delete from public.checkins where athlete_id = v_id;
  delete from public.cmj_sessions where athlete_id = v_id;  -- jumps cascade
  update public.devices set athlete_id = null where athlete_id = v_id;
  delete from public.athletes where id = v_id;
end;
$$;
revoke all on function public.erase_athlete(text) from public, anon, authenticated;
