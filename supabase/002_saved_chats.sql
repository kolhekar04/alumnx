begin;

create table if not exists public.alumnx_saved_chats (
    id uuid primary key default gen_random_uuid(),
    owner_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
    saved_at timestamptz not null default now(),
    messages jsonb not null check (
        jsonb_typeof(messages) = 'array' and jsonb_array_length(messages) between 1 and 500
        and octet_length(messages::text) <= 1000000
    )
);

alter table public.alumnx_saved_chats enable row level security;
revoke all on public.alumnx_saved_chats from public, anon, authenticated;
grant select, delete on public.alumnx_saved_chats to authenticated;
grant insert (messages) on public.alumnx_saved_chats to authenticated;

drop policy if exists alumnx_read_own on public.alumnx_saved_chats;
create policy alumnx_read_own on public.alumnx_saved_chats
    for select to authenticated using ((select auth.uid()) = owner_id);

drop policy if exists alumnx_save_own on public.alumnx_saved_chats;
create policy alumnx_save_own on public.alumnx_saved_chats
    for insert to authenticated with check ((select auth.uid()) = owner_id);

drop policy if exists alumnx_delete_own on public.alumnx_saved_chats;
create policy alumnx_delete_own on public.alumnx_saved_chats
    for delete to authenticated using ((select auth.uid()) = owner_id);

create index if not exists alumnx_chat_owner_time
    on public.alumnx_saved_chats(owner_id, saved_at desc);

notify pgrst, 'reload schema';
commit;
