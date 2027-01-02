begin;
alter table public.alumnx_saved_chats add column if not exists title text
    check (title is null or (title = btrim(title) and char_length(title) between 1 and 80));

grant update (title) on public.alumnx_saved_chats to authenticated;
drop policy if exists alumnx_rename_own on public.alumnx_saved_chats;
create policy alumnx_rename_own on public.alumnx_saved_chats
    for update to authenticated using ((select auth.uid()) = owner_id)
    with check ((select auth.uid()) = owner_id);
notify pgrst, 'reload schema';
commit;
