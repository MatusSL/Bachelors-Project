create table if not exists public.sessions (
    id            uuid primary key default gen_random_uuid(),
    user_id       uuid not null references auth.users (id) on delete cascade,
    title         text not null default '',
    app_type      text,
    completed     boolean not null default false,
    json_schema   jsonb,
    domain_rules  text,
    hints_map     jsonb,
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now()
);

create table if not exists public.messages (
    id          uuid primary key default gen_random_uuid(),
    session_id  uuid not null references public.sessions (id) on delete cascade,
    role        text not null,
    content     text not null,
    created_at  timestamptz not null default now()
);

alter table public.sessions add column if not exists domain_rules text;
alter table public.sessions add column if not exists hints_map jsonb;

create index if not exists sessions_user_id_updated_at_idx
    on public.sessions (user_id, updated_at desc);

create index if not exists messages_session_id_created_at_idx
    on public.messages (session_id, created_at);

alter table public.sessions enable row level security;
alter table public.messages enable row level security;
