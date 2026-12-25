-- How much the matcher that is online worked each day, so that it stops well before its free host's limit.
-- Only the matcher can use this: it has a key, and what is kept here is the key's fingerprint.
create table public.matcher_days (
  day date primary key,
  scans integer not null default 0,
  seconds real not null default 0
);

create table public.matcher_limits (
  only_row boolean primary key default true check (only_row),
  key_sha256 text not null,
  scans_a_day integer not null,
  seconds_a_day real not null
);

-- No rules for either table: nobody can read or change them through the app.
alter table public.matcher_days enable row level security;
alter table public.matcher_limits enable row level security;
revoke all on public.matcher_days, public.matcher_limits from public, anon, authenticated;

insert into public.matcher_limits (key_sha256, scans_a_day, seconds_a_day)
values ('cfab86ebab880b90aa430367542ee7d0959a9141277c5fd7b45be5e953f0100a', 100, 240);

-- Asks for one scan. It counts as `expected` seconds until finish_scan says what it took.
create function public.start_scan(key text, expected real) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  limits public.matcher_limits;
  today date := (now() at time zone 'utc')::date;
begin
  select * into strict limits from public.matcher_limits;
  if encode(sha256(convert_to(key, 'UTF8')), 'hex') <> limits.key_sha256 or expected not between 0 and 60 then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  insert into public.matcher_days (day) values (today) on conflict (day) do nothing;
  update public.matcher_days set scans = scans + 1, seconds = seconds + expected
  where day = today and scans < limits.scans_a_day and seconds + expected <= limits.seconds_a_day;
  return found;
end $$;

create function public.finish_scan(key text, expected real, took real) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if encode(sha256(convert_to(key, 'UTF8')), 'hex') <> (select key_sha256 from public.matcher_limits)
    or expected not between 0 and 60 or took not between 0 and 600 then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  update public.matcher_days set seconds = greatest(0, seconds - expected + took)
  where day = (now() at time zone 'utc')::date;
end $$;

revoke all on function public.start_scan(text, real), public.finish_scan(text, real, real) from public, authenticated;
grant execute on function public.start_scan(text, real), public.finish_scan(text, real, real) to anon;
