-- ============================================================================
-- Hummy — Supabase public schema (PostgreSQL + pgvector)
-- ============================================================================
-- Apply this migration once in the Supabase SQL editor (or with `supabase db push`).
-- The backend uses the service_role key server-side; the browser never talks to
-- Postgres directly. RLS is enabled at the bottom and can be adapted for auth.
-- ============================================================================

create extension if not exists vector;

-- ---------------------------------------------------------------------------
-- 1. Knowledge base & recipe book
-- ---------------------------------------------------------------------------
create table if not exists public.recipes (
  id uuid primary key default gen_random_uuid(),
  cooki_recipe_id text unique,
  name text not null,
  slug text unique,
  description text,
  default_yield_g numeric,
  default_portion_g numeric,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.recipe_versions (
  id uuid primary key default gen_random_uuid(),
  recipe_id uuid not null references public.recipes(id) on delete cascade,
  version_label text not null,
  verbose_content text,
  synthetic_content text,
  normalized_json jsonb not null default '{}'::jsonb,
  source text default 'cooki',            -- cooki | voice | manual | agent
  approval_status text default 'draft',   -- draft | approved | rejected
  is_active boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists recipe_versions_recipe_idx on public.recipe_versions(recipe_id);

-- Keep only the newest active version per recipe before enforcing uniqueness.
with ranked as (
  select id, row_number() over (partition by recipe_id order by created_at desc, id desc) as rn
  from public.recipe_versions
  where is_active
)
update public.recipe_versions
set is_active = false
where id in (select id from ranked where rn > 1);

create unique index if not exists recipe_versions_one_active_idx
  on public.recipe_versions(recipe_id) where is_active;

create table if not exists public.steps (
  id uuid primary key default gen_random_uuid(),
  recipe_id uuid not null references public.recipes(id) on delete cascade,
  position integer not null,
  title text not null,
  description_verbose text,
  description_synthetic text,
  target_time_seconds integer,
  timer_required boolean not null default false,
  machinery text,
  yield_g numeric,
  created_at timestamptz not null default now(),
  unique (recipe_id, position)
);
create index if not exists steps_recipe_idx on public.steps(recipe_id, position);

create table if not exists public.substeps (
  id uuid primary key default gen_random_uuid(),
  step_id uuid not null references public.steps(id) on delete cascade,
  position integer not null,
  description text,
  ideal_time_seconds integer,
  weight_g numeric,
  resource_mode text default 'human',      -- human | machine | both
  machinery text,
  created_at timestamptz not null default now(),
  unique (step_id, position)
);

create table if not exists public.ingredients (
  id uuid primary key default gen_random_uuid(),
  recipe_id uuid not null references public.recipes(id) on delete cascade,
  name text not null,
  quantity_g numeric,
  percentage numeric,
  note text,
  created_at timestamptz not null default now()
);
create index if not exists ingredients_recipe_idx on public.ingredients(recipe_id);

-- ---------------------------------------------------------------------------
-- 2. Live execution & realtime
-- ---------------------------------------------------------------------------
create table if not exists public.executions (
  id uuid primary key default gen_random_uuid(),
  recipe_id uuid not null references public.recipes(id) on delete cascade,
  recipe_version_id uuid references public.recipe_versions(id),
  lotto text,
  batch_size_total numeric,
  actual_yield_g numeric,
  actual_portions_count integer,
  average_portion_g numeric,
  machinery_used text,
  status text not null default 'active',   -- active | completed | cancelled
  current_step_id uuid references public.steps(id),
  agent_state text not null default 'idle',
  started_at timestamptz not null default now(),
  frozen_at timestamptz,
  shipped_at timestamptz,
  completed_at timestamptz
);
create index if not exists executions_recipe_idx on public.executions(recipe_id, started_at desc);
create index if not exists executions_status_idx on public.executions(status);

create table if not exists public.step_executions (
  id uuid primary key default gen_random_uuid(),
  execution_id uuid not null references public.executions(id) on delete cascade,
  step_id uuid not null references public.steps(id) on delete cascade,
  assigned_chef text,
  status text not null default 'pending',  -- pending | current | completed | skipped | error
  started_at timestamptz,
  ended_at timestamptz,
  actual_duration_seconds integer,
  notes text,
  created_at timestamptz not null default now(),
  unique (execution_id, step_id)
);
create index if not exists step_executions_execution_idx on public.step_executions(execution_id);

create table if not exists public.timer_events (
  id uuid primary key default gen_random_uuid(),
  execution_id uuid not null references public.executions(id) on delete cascade,
  step_execution_id uuid references public.step_executions(id) on delete cascade,
  event_type text not null,                -- started | paused | resumed | stopped
  occurred_at timestamptz not null default now(),
  payload jsonb not null default '{}'::jsonb
);
create index if not exists timer_events_execution_idx on public.timer_events(execution_id, occurred_at);

create table if not exists public.chat_messages (
  id uuid primary key default gen_random_uuid(),
  execution_id uuid not null references public.executions(id) on delete cascade,
  role text not null,                      -- user | assistant | system
  content text not null,
  tool_used text,
  created_at timestamptz not null default now()
);
create index if not exists chat_messages_execution_idx on public.chat_messages(execution_id, created_at);

create table if not exists public.sheets_sync_runs (
  id uuid primary key default gen_random_uuid(),
  execution_id uuid not null references public.executions(id) on delete cascade,
  status text not null,
  spreadsheet_id text,
  range text,
  error text,
  synced_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- 3. RAG & historical metrics
-- ---------------------------------------------------------------------------
create table if not exists public.embeddings (
  id uuid primary key default gen_random_uuid(),
  entity_type text not null,               -- recipe_overview | step | ingredients_bom | equipment | note
  entity_id uuid,
  recipe_id uuid references public.recipes(id) on delete cascade,
  content text not null,
  metadata jsonb not null default '{}'::jsonb,
  embedding vector(1536),
  created_at timestamptz not null default now()
);
create index if not exists embeddings_recipe_idx on public.embeddings(recipe_id, entity_type);
create index if not exists embeddings_vector_idx
  on public.embeddings using hnsw (embedding vector_cosine_ops);

create table if not exists public.recipe_step_averages (
  id uuid primary key default gen_random_uuid(),
  recipe_id uuid not null references public.recipes(id) on delete cascade,
  step_id uuid not null references public.steps(id) on delete cascade,
  average_duration_seconds numeric,
  sample_count integer not null default 0,
  updated_at timestamptz not null default now(),
  unique (recipe_id, step_id)
);

-- ---------------------------------------------------------------------------
-- 4. RAG retrieval function used by FastAPI (pgvector cosine distance)
-- ---------------------------------------------------------------------------
create or replace function public.match_embeddings(
  query_embedding vector(1536),
  match_recipe_id uuid default null,
  match_entity_type text default null,
  match_count integer default 5
)
returns table (
  id uuid,
  entity_type text,
  entity_id uuid,
  recipe_id uuid,
  content text,
  metadata jsonb,
  similarity double precision
)
language sql
stable
as $$
  select
    e.id,
    e.entity_type,
    e.entity_id,
    e.recipe_id,
    e.content,
    e.metadata,
    1 - (e.embedding <=> query_embedding) as similarity
  from public.embeddings e
  where (match_recipe_id is null or e.recipe_id = match_recipe_id)
    and (match_entity_type is null or e.entity_type = match_entity_type)
    and e.embedding is not null
  order by e.embedding <=> query_embedding
  limit greatest(match_count, 1);
$$;

-- ---------------------------------------------------------------------------
-- 5. Housekeeping: updated_at trigger
-- ---------------------------------------------------------------------------
create or replace function public.touch_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists recipes_touch_updated_at on public.recipes;
create trigger recipes_touch_updated_at
before update on public.recipes
for each row execute function public.touch_updated_at();

-- ---------------------------------------------------------------------------
-- 6. Supabase Realtime publication (optional: the demo uses FastAPI WebSockets)
-- ---------------------------------------------------------------------------
do $$
begin
  alter publication supabase_realtime add table public.executions;
exception when others then null;
end $$;
do $$
begin
  alter publication supabase_realtime add table public.step_executions;
exception when others then null;
end $$;
do $$
begin
  alter publication supabase_realtime add table public.chat_messages;
exception when others then null;
end $$;
do $$
begin
  alter publication supabase_realtime add table public.timer_events;
exception when others then null;
end $$;

-- ---------------------------------------------------------------------------
-- 7. Row Level Security
-- ---------------------------------------------------------------------------
-- The demo backend uses the service_role key (bypasses RLS). Enable RLS so the
-- public anon key cannot read/write the kitchen data if it is ever exposed.
alter table public.recipes enable row level security;
alter table public.recipe_versions enable row level security;
alter table public.steps enable row level security;
alter table public.substeps enable row level security;
alter table public.ingredients enable row level security;
alter table public.executions enable row level security;
alter table public.step_executions enable row level security;
alter table public.timer_events enable row level security;
alter table public.chat_messages enable row level security;
alter table public.sheets_sync_runs enable row level security;
alter table public.embeddings enable row level security;
alter table public.recipe_step_averages enable row level security;

-- Optional read-only policies for an authenticated demo viewer:
-- create policy "authenticated read recipes" on public.recipes
--   for select to authenticated using (true);
