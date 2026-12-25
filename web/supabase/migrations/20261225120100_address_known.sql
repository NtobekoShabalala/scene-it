-- Whoever makes an account hears that their address has one already while they type it, and not after they have filled
-- in everything. Making the account would tell them the same, so this gives nothing away that could not be found out
-- before. The limits below keep anybody from going through a list of addresses.
create schema if not exists private;
revoke all on schema private from public, anon, authenticated;

-- Who asked lately, as a scrambled network address. What is older than ten minutes goes with the next question.
create table private.address_checks (who text not null, at timestamptz not null default now());
create index address_checks_at on private.address_checks (at);
alter table private.address_checks enable row level security;

-- True for an address that was confirmed, whichever way its owner signs in. Nothing at all once too many were asked for:
-- the app then finds out when the account is made.
create function public.address_known(address text) returns boolean
language plpgsql volatile security definer set search_path = ''
as $$
declare
  headers json := nullif(current_setting('request.headers', true), '')::json;
  ip text := coalesce(headers ->> 'cf-connecting-ip', trim(split_part(headers ->> 'x-forwarded-for', ',', 1)), '');
  caller text;
begin
  if address is null or length(address) > 320 or position('@' in address) < 2 then return false; end if;
  -- One home or office has a whole range of the long kind of network address, which begins with the same four parts.
  if position(':' in ip) > 0 then ip := regexp_replace(ip, '^((?:[^:]*:){4}).*$', '\1'); end if;
  caller := encode(sha256(convert_to(ip || current_date::text, 'UTF8')), 'hex');
  delete from private.address_checks where at < now() - interval '10 minutes';
  if (select count(*) from private.address_checks where who = caller) >= 40
    or (select count(*) from private.address_checks) >= 1000 then return null; end if;
  insert into private.address_checks (who) values (caller);
  return exists (select 1 from auth.users u where u.email = lower(trim(address)) and u.email_confirmed_at is not null);
end;
$$;
revoke all on function public.address_known(text) from public;
grant execute on function public.address_known(text) to anon, authenticated;
