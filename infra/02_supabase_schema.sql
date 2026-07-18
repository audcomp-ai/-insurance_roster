-- Phase 0 — Supabase schema for the insurance roster.
-- Apply in the Supabase SQL editor (or `supabase db push`) on a project created in
-- a CANADIAN region. Region cannot be changed after project creation — verify the
-- project region is Canadian BEFORE running this.
--
-- agent_runs = Audcomp standard + roster additions (routed_by, confidence,
-- human_review_flag, pii_masked). RLS isolates rows by client_id.

create extension if not exists "pgcrypto";

create table if not exists agent_runs (
  id uuid default gen_random_uuid() primary key,
  agent_id text not null,
  client_id text not null,
  trigger_type text,
  trigger_data jsonb,
  prompt_sent text,          -- MUST be PII-masked before write
  claude_response text,      -- MUST be PII-masked before write
  action_taken text,
  status text check (status in ('success','failure','partial')),
  error_message text,
  tokens_used integer,
  duration_ms integer,
  routed_by text,            -- Wilfred's routing decision
  confidence numeric,
  human_review_flag boolean default false,
  pii_masked boolean default false,
  created_at timestamptz default now()
);

create index if not exists agent_runs_client_idx  on agent_runs (client_id);
create index if not exists agent_runs_agent_idx   on agent_runs (agent_id);
create index if not exists agent_runs_created_idx on agent_runs (created_at desc);

-- ---- Row Level Security: deny by default, isolate by client_id ---------------
alter table agent_runs enable row level security;
alter table agent_runs force row level security;   -- applies even to table owner

-- client_id is read from the request JWT claim 'client_id'. No claim => no rows.
-- The dashboard/front-end must authenticate with a per-client token carrying this
-- claim. The service role key (which bypasses RLS) NEVER leaves the backend.

drop policy if exists client_isolation_select on agent_runs;
create policy client_isolation_select on agent_runs
  for select using (
    client_id = (current_setting('request.jwt.claims', true)::json ->> 'client_id')
  );

drop policy if exists client_isolation_insert on agent_runs;
create policy client_isolation_insert on agent_runs
  for insert with check (
    client_id = (current_setting('request.jwt.claims', true)::json ->> 'client_id')
  );

-- No update/delete policies => update/delete denied for non-service roles.

-- ---- Tenant isolation self-test (run manually, expect the SELECT to return 0) --
-- select set_config('request.jwt.claims', '{"client_id":"client_a"}', true);
-- insert into agent_runs (agent_id, client_id, status) values ('marcus','client_a','success');
-- select set_config('request.jwt.claims', '{"client_id":"client_b"}', true);
-- select count(*) from agent_runs;   -- MUST be 0. If not, RLS is not enforcing.
