-- What an account keeps: the Watchlist, the playlists and the History, as one document for each person.
-- Everyone can see and change only their own.

create table public.libraries (
  owner uuid primary key default auth.uid() references auth.users (id) on delete cascade,
  -- Goes up by one with every save, so two devices can't write over each other without noticing.
  version integer not null default 1 check (version > 0),
  -- Room for thousands of films, and a limit so one account can't fill the whole database.
  data jsonb not null check (jsonb_typeof(data) = 'object' and octet_length(data::text) < 200000),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.libraries enable row level security;
revoke all on public.libraries from anon, authenticated;
grant select, insert, update, delete on public.libraries to authenticated;

create policy "People see their own library" on public.libraries
  for select to authenticated using ((select auth.uid()) = owner);
create policy "People add a library of their own" on public.libraries
  for insert to authenticated with check ((select auth.uid()) = owner);
create policy "People change their own library" on public.libraries
  for update to authenticated using ((select auth.uid()) = owner) with check ((select auth.uid()) = owner);
create policy "People delete their own library" on public.libraries
  for delete to authenticated using ((select auth.uid()) = owner);

-- Keeps the time of the last change.
create function public.libraries_before() returns trigger
  language plpgsql set search_path = '' as $$
begin
  new.updated_at := now();
  return new;
end $$;
revoke execute on function public.libraries_before() from public, anon, authenticated;
create trigger libraries_before before update on public.libraries
  for each row execute function public.libraries_before();

-- Deletes whoever asks for it, and with them everything they own.
create function public.delete_my_account() returns void
  language sql security definer set search_path = '' as $$
  delete from auth.users where id = (select auth.uid());
$$;
revoke execute on function public.delete_my_account() from public, anon;
grant execute on function public.delete_my_account() to authenticated;
