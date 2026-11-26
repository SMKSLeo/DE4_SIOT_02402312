-- Smoke test: inserts a small synthetic data set and checks constraints,
-- views and the erase function. Every check raises on failure.
insert into public.athletes (code) values ('A01');
insert into public.devices (id, athlete_id, token_sha256)
select 'hs-node-01', id, repeat('a', 64) from public.athletes where code = 'A01';

insert into public.cmj_sessions (id, athlete_id, device_id, started_at, time_source, odr_measured_hz)
select '1b4e28ba-2fa1-41d2-883f-0016d3cca427', id, 'hs-node-01', '2026-11-28 17:30:00+00', 'ntp', 799.4
from public.athletes where code = 'A01';

insert into public.cmj_jumps (session_id, idx, flight_ms, height_cm, flags) values
  ('1b4e28ba-2fa1-41d2-883f-0016d3cca427', 1, 650.0, 51.8, 0),
  ('1b4e28ba-2fa1-41d2-883f-0016d3cca427', 2, 660.0, 53.4, 0),
  ('1b4e28ba-2fa1-41d2-883f-0016d3cca427', 3, 640.0, 50.2, 512);  -- voided

do $$
declare r record;
begin
  select * into r from public.cmj_session_summary;
  if r.n_jumps <> 3 or r.n_valid <> 2 then raise exception 'summary counts wrong: % %', r.n_jumps, r.n_valid; end if;
  if abs(r.mean_cm - 52.6) > 0.01 then raise exception 'summary mean wrong: %', r.mean_cm; end if;
  if r.day <> date '2026-11-28' then raise exception 'summary day wrong: %', r.day; end if;
  select * into r from public.published_cmj_daily;
  if r.athlete <> 'A01' or r.jumps <> 2 or r.mean_height_cm <> 52.6 then
    raise exception 'published view wrong: % % %', r.athlete, r.jumps, r.mean_height_cm;
  end if;
end $$;

-- Video labels for the same jumps -> paired view
insert into public.cmj_jumps (session_id, source, idx, flight_ms, height_cm) values
  ('1b4e28ba-2fa1-41d2-883f-0016d3cca427', 'video', 1, 645.0, 51.0),
  ('1b4e28ba-2fa1-41d2-883f-0016d3cca427', 'video', 2, 655.0, 52.6);
do $$ begin
  if (select count(*) from public.jump_pairs where node_cm is not null) <> 2 then raise exception 'jump_pairs wrong'; end if;
  if (select n_jumps from public.cmj_session_summary) <> 3 then raise exception 'video rows leaked into node summary'; end if;
end $$;

-- Constraint checks: each statement must fail.
do $$ begin
  begin
    insert into public.checkins (athlete_id, day, sleep, stress, fatigue, soreness, sharpness)
    select id, '2026-11-28', 0, 2, 2, 2, 3 from public.athletes where code = 'A01';
    raise exception 'score 0 accepted';
  exception when check_violation then null;
  end;
  begin
    insert into public.cmj_jumps (session_id, idx, flight_ms, height_cm)
    values ('1b4e28ba-2fa1-41d2-883f-0016d3cca427', 1, 650.0, 51.8);
    raise exception 'duplicate jump index accepted';
  exception when unique_violation then null;
  end;
  begin
    insert into public.devices (id, token_sha256) values ('Bad Id', repeat('a', 64));
    raise exception 'bad device id accepted';
  exception when check_violation then null;
  end;
end $$;

insert into public.training_sessions (athlete_id, day, kind, intent, srpe, duration_min)
select id, '2026-11-27', 'gym', 'strength', 7, 80 from public.athletes where code = 'A01';
do $$ begin
  if (select load_au from public.training_sessions limit 1) <> 560 then raise exception 'load_au wrong'; end if;
end $$;

-- WHOOP: one-time 8-character OAuth state, and the refresh lease.
insert into public.whoop_oauth_states (state, athlete_id, expires_at)
select 'Ab3dE5gH', id, now() + interval '10 minutes' from public.athletes where code = 'A01';
do $$ begin
  begin
    insert into public.whoop_oauth_states (state, athlete_id, expires_at)
    select 'A01.1795.sig', id, now() from public.athletes where code = 'A01';
    raise exception 'state that is not 8 alphanumerics accepted';
  exception when check_violation then null;
  end;
end $$;
insert into public.whoop_tokens (athlete_id, whoop_user_id, access_token, refresh_token, expires_at)
select id, 12345, 'access', 'refresh', now() from public.athletes where code = 'A01';
do $$
declare v uuid;
begin
  select id into v from public.athletes where code = 'A01';
  if not public.claim_whoop_refresh(v, 30) then raise exception 'first refresh claim failed'; end if;
  if public.claim_whoop_refresh(v, 30) then raise exception 'second claim succeeded while the lease is held'; end if;
  update public.whoop_tokens set refresh_lock_until = now() - interval '1 second' where athlete_id = v;
  if not public.claim_whoop_refresh(v, 30) then raise exception 'expired lease could not be reclaimed'; end if;
end $$;

-- RLS: a signed-in user without a team role sees nothing; a coach sees rows.
set role authenticated;
select set_config('request.jwt.claims', '{"app_metadata": {"role": "viewer"}}', false);
do $$ begin
  if (select count(*) from public.cmj_jumps) <> 0 then raise exception 'RLS leak to non-team user'; end if;
end $$;
select set_config('request.jwt.claims', '{"app_metadata": {"role": "coach"}}', false);
do $$ begin
  if (select count(*) from public.cmj_jumps) <> 5 then raise exception 'coach cannot read jumps'; end if;
end $$;
reset role;

-- anon: only the published view.
set role anon;
do $$ begin
  begin
    perform 1 from public.checkins;
    raise exception 'anon can read checkins';
  exception when insufficient_privilege then null;
  end;
  if (select count(*) from public.published_cmj_daily) <> 1 then raise exception 'anon cannot read published view'; end if;
  begin
    perform 1 from public.whoop_oauth_states;
    raise exception 'anon can read OAuth states';
  exception when insufficient_privilege then null;
  end;
  begin
    perform public.claim_whoop_refresh(gen_random_uuid(), 30);
    raise exception 'anon can call claim_whoop_refresh';
  exception when insufficient_privilege then null;
  end;
end $$;
reset role;
set role authenticated;
select set_config('request.jwt.claims', '{"app_metadata": {"role": "coach"}}', false);
do $$ begin
  begin
    perform 1 from public.whoop_oauth_states;
    raise exception 'signed-in users can read OAuth states';
  exception when insufficient_privilege then null;
  end;
end $$;
reset role;

select public.erase_athlete('A01');
do $$ begin
  if exists (select 1 from public.cmj_jumps) or exists (select 1 from public.athletes)
     or exists (select 1 from public.whoop_tokens) or exists (select 1 from public.whoop_oauth_states) then
    raise exception 'erase_athlete left data behind';
  end if;
end $$;

select 'smoke test passed' as result;
