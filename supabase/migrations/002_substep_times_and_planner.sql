-- ============================================================================
-- Hummy — 002: tempi per substep (uomo / macchina / totale), medie e dipendenze
-- ============================================================================
-- Da eseguire UNA volta nello SQL Editor di Supabase, dopo 001_public_schema.sql.
-- Solo modifiche additive: nessuna colonna o tabella esistente viene rimossa.
--
-- Modello dei tempi
--   substeps.ideal_time_seconds   tempo TOTALE base del substep (già esistente)
--   substeps.human_time_seconds   tempo di lavoro dell'operatore
--   substeps.machine_time_seconds tempo di lavoro del macchinario
--   substeps.avg_*                medie aggiornate a ogni substep completato
--   tempo step = somma dei tempi totali dei suoi substep
--
-- Dipendenze
--   steps.depends_on  posizioni degli step che devono essere finiti prima di
--                     iniziare questo step (NULL = step precedente).
-- ============================================================================

alter table public.substeps add column if not exists human_time_seconds integer;
alter table public.substeps add column if not exists machine_time_seconds integer;
alter table public.substeps add column if not exists avg_total_seconds numeric;
alter table public.substeps add column if not exists avg_human_seconds numeric;
alter table public.substeps add column if not exists avg_machine_seconds numeric;
alter table public.substeps add column if not exists sample_count integer not null default 0;

alter table public.steps add column if not exists depends_on integer[];

-- ---------------------------------------------------------------------------
-- 1. Tempi uomo/macchina per i substep esistenti (derivati da resource_mode)
-- ---------------------------------------------------------------------------
update public.substeps
set human_time_seconds = case coalesce(resource_mode, 'human')
                           when 'machine' then 0
                           else coalesce(ideal_time_seconds, 0)
                         end
where human_time_seconds is null;

update public.substeps
set machine_time_seconds = case coalesce(resource_mode, 'human')
                             when 'human' then 0
                             else coalesce(ideal_time_seconds, 0)
                           end
where machine_time_seconds is null;

-- ---------------------------------------------------------------------------
-- 2. R04 — substep mancanti (step 1, 6, 7, 8 non ne avevano)
-- ---------------------------------------------------------------------------
insert into public.substeps (
  step_id, position, description, ideal_time_seconds, weight_g,
  resource_mode, machinery, human_time_seconds, machine_time_seconds
)
select s.id, 1, v.description, v.total_s, s.yield_g, v.mode, s.machinery, v.human_s, v.machine_s
from public.steps s
join public.recipes r on r.id = s.recipe_id and r.cooki_recipe_id = 'R04'
join (
  values
    (1, 'Weighing of all ingredients',                      3600,  'human',   3600,  0),
    (6, 'Portioning 140 g rice + 220 g curry per tray',     18000, 'human',   18000, 0),
    (7, 'Blast chilling of portions to -18°C',              12000, 'machine', 0,     12000),
    (8, 'Unloading chiller & flow-pack packaging',          6000,  'both',    6000,  6000)
) as v(position, description, total_s, mode, human_s, machine_s)
  on v.position = s.position
where not exists (select 1 from public.substeps x where x.step_id = s.id);

-- ---------------------------------------------------------------------------
-- 3. R04 — dipendenze reali tra gli step (dalla procedura della ricetta)
--    1 pesatura → 2 riso, 3 lenticchie, 4 curry (in parallelo)
--    5 unione lenticchie+curry ← 3, 4
--    6 porzionamento ← 2, 5 → 7 abbattimento → 8 confezionamento
-- ---------------------------------------------------------------------------
update public.steps s
set depends_on = v.deps
from public.recipes r,
     (values
        (1, '{}'::integer[]),
        (2, '{1}'::integer[]),
        (3, '{1}'::integer[]),
        (4, '{1}'::integer[]),
        (5, '{3,4}'::integer[]),
        (6, '{2,5}'::integer[]),
        (7, '{6}'::integer[]),
        (8, '{7}'::integer[])
     ) as v(position, deps)
where r.id = s.recipe_id
  and r.cooki_recipe_id = 'R04'
  and s.position = v.position;

-- ---------------------------------------------------------------------------
-- 4. Tempo totale step = somma dei tempi totali dei substep
-- ---------------------------------------------------------------------------
update public.steps s
set target_time_seconds = t.total
from (
  select step_id, sum(coalesce(ideal_time_seconds, 0))::integer as total
  from public.substeps
  group by step_id
) t
where t.step_id = s.id
  and t.total > 0;

-- ---------------------------------------------------------------------------
-- 5. Salva i tempi standard dei substep nella versione approvata, così il
--    reset demo può ripristinarli anche dopo "applica le medie".
-- ---------------------------------------------------------------------------
update public.recipe_versions v
set normalized_json = coalesce(v.normalized_json, '{}'::jsonb) || jsonb_build_object(
  'substeps',
  (
    select coalesce(jsonb_agg(jsonb_build_object(
      'substep_id', ss.id,
      'step_id', ss.step_id,
      'position', ss.position,
      'ideal_time_seconds', ss.ideal_time_seconds,
      'human_time_seconds', ss.human_time_seconds,
      'machine_time_seconds', ss.machine_time_seconds
    ) order by st.position, ss.position), '[]'::jsonb)
    from public.substeps ss
    join public.steps st on st.id = ss.step_id
    where st.recipe_id = v.recipe_id
  )
)
where v.approval_status = 'approved';
