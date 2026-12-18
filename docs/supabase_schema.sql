-- SereneAI (Driftline) — Supabase Postgres Schema
-- Mode: Chat-Only (RAG = OFF; pgvector / documents / chunks intentionally omitted per docs/SPEC.md)

create table if not exists sessions (
  id uuid primary key default gen_random_uuid(),
  anon_user_id text not null,
  title text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists idx_sessions_anon_user on sessions (anon_user_id, updated_at desc);

create table if not exists messages (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references sessions(id) on delete cascade,
  anon_user_id text not null,
  role text not null check (role in ('user', 'assistant')),
  content text not null,
  sources jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists idx_messages_session on messages (session_id, created_at asc);

create table if not exists check_ins (
  id uuid primary key default gen_random_uuid(),
  anon_user_id text not null,
  mood_score int not null check (mood_score between 1 and 5),
  energy_score int not null check (energy_score between 1 and 5),
  sleep_hours numeric(4,1) not null default 7.0,
  journal_text text not null,
  drift_level text not null check (drift_level in ('steady', 'mild_strain', 'elevated_drift')),
  detected_triggers jsonb not null default '[]'::jsonb,
  crisis_override boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists idx_checkins_anon_user on check_ins (anon_user_id, created_at asc);

-- Row Level Security: enable RLS and deny all direct access from anon & authenticated roles.
-- Backend accesses tables exclusively via service_role key (which bypasses RLS).
alter table sessions enable row level security;
alter table messages enable row level security;
alter table check_ins enable row level security;

drop policy if exists "deny_all_sessions_anon" on sessions;
create policy "deny_all_sessions_anon" on sessions for all to anon using (false) with check (false);

drop policy if exists "deny_all_sessions_authenticated" on sessions;
create policy "deny_all_sessions_authenticated" on sessions for all to authenticated using (false) with check (false);

drop policy if exists "deny_all_messages_anon" on messages;
create policy "deny_all_messages_anon" on messages for all to anon using (false) with check (false);

drop policy if exists "deny_all_messages_authenticated" on messages;
create policy "deny_all_messages_authenticated" on messages for all to authenticated using (false) with check (false);

drop policy if exists "deny_all_check_ins_anon" on check_ins;
create policy "deny_all_check_ins_anon" on check_ins for all to anon using (false) with check (false);

drop policy if exists "deny_all_check_ins_authenticated" on check_ins;
create policy "deny_all_check_ins_authenticated" on check_ins for all to authenticated using (false) with check (false);
