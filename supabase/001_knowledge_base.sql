begin;

create schema if not exists extensions;
create extension if not exists vector with schema extensions;

create table if not exists public.alumnx_kb_chunks (
    version text not null,
    chunk_id text not null,
    embedding_model text not null,
    heading text not null,
    source text not null,
    page integer not null check (page > 0),
    content text not null,
    embedding extensions.vector(768) not null,
    primary key (version, chunk_id)
);

create table if not exists public.alumnx_kb_active (
    singleton boolean primary key default true check (singleton),
    version text not null,
    embedding_model text not null
);

alter table public.alumnx_kb_chunks enable row level security;
alter table public.alumnx_kb_active enable row level security;
revoke all on public.alumnx_kb_chunks, public.alumnx_kb_active
from public, anon, authenticated;

create or replace function public.alumnx_kb_ready(model text)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
    select exists (
        select 1 from public.alumnx_kb_active a
        join public.alumnx_kb_chunks c using (version, embedding_model)
        where a.embedding_model = model
    );
$$;

create or replace function public.alumnx_match_passages(
    query_embedding extensions.vector,
    model text
)
returns table (
    chunk_id text, heading text, source text, page integer, version text, content text
)
language sql
stable
security definer
set search_path = ''
as $$
    select c.chunk_id, c.heading, c.source, c.page, c.version, c.content
    from public.alumnx_kb_chunks c
    join public.alumnx_kb_active a using (version, embedding_model)
    where a.embedding_model = model
      and extensions.vector_dims(query_embedding) = 768
    order by c.embedding operator(extensions.<=>) query_embedding, c.chunk_id
    limit 4;
$$;

revoke all on function public.alumnx_kb_ready(text) from public;
revoke all on function public.alumnx_match_passages(extensions.vector, text) from public;
grant execute on function public.alumnx_kb_ready(text) to anon, authenticated;
grant execute on function public.alumnx_match_passages(extensions.vector, text) to anon, authenticated;

notify pgrst, 'reload schema';
commit;
