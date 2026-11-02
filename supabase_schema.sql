create table if not exists public.game_state (
    account_id text primary key,
    state jsonb not null,
    updated_at timestamptz not null default now()
);

alter table public.game_state enable row level security;
revoke all on table public.game_state from anon, authenticated;
grant all on table public.game_state to service_role;
