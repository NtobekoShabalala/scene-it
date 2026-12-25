-- The three sample clips of the website, for anyone to watch. Nobody can add, change or remove a file through the app:
-- there is no rule that allows it.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('clips', 'clips', true, 2000000, array['video/mp4'])
on conflict (id) do nothing;
