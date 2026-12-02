"""System prompts and dynamic execution context for the sous-chef agent."""

from __future__ import annotations

from typing import Any

from app.utils import human_duration, iso

# Italian aliases make voice commands much more reliable when the knowledge
# base uses English step titles.
STEP_ALIASES: dict[int, list[str]] = {
    1: ["pesatura", "pesare", "ingredienti", "weighing"],
    2: ["riso", "riso nero", "cottura riso", "rice"],
    3: ["lenticchie", "lentils"],
    4: ["curry", "verdura", "zucca", "porri", "brasiera"],
    5: ["miscelare", "mescolare", "unione", "mixing"],
    6: ["porzionamento", "porzioni", "vaschette", "portioning"],
    7: ["abbattimento", "abbattere", "freddo", "chiller", "blast"],
    8: ["confezionamento", "packaging", "flow-pack", "imballaggio"],
}


def aliases_for(position: int | str) -> list[str]:
    try:
        return STEP_ALIASES.get(int(position), [])
    except (TypeError, ValueError):
        return []


INFO_TOOL_NAMES = {
    "search_recipe_knowledge",
    "get_recipe_info",
    "get_execution_state",
    "get_optimized_plan",
    "scale_recipe_quantities",
}


def build_system_prompt(bundle: dict[str, Any], *, info_mode: bool = False) -> str:
    execution = bundle["execution"]
    recipe = bundle["recipe"]
    version = bundle.get("version") or {}
    steps = bundle["steps"]
    stats = bundle["stats"]
    current = next(
        (step for step in steps if step["id"] == execution.get("current_step_id")), None
    )
    running = [step for step in steps if step.get("timer", {}).get("running")]
    paused = [
        step
        for step in steps
        if step.get("timer", {}).get("paused") and not step.get("timer", {}).get("running")
    ]

    step_lines = []
    for step in steps:
        aliases = aliases_for(step["position"])
        alias_text = f' — alias: {", ".join(aliases)}' if aliases else ""
        actual = (
            f', reale {human_duration(step["actual_duration_seconds"])}'
            if step.get("actual_duration_seconds") is not None
            else ""
        )
        timer = ""
        if step.get("timer", {}).get("running"):
            timer = f', timer attivo a {human_duration(step["timer"]["elapsed_seconds"])}'
        elif step.get("timer", {}).get("paused"):
            timer = f', timer in pausa a {human_duration(step["timer"]["elapsed_seconds"])}'
        deps = step.get("depends_on")
        deps_text = (
            f'; dopo step {", ".join(str(d) for d in deps)}' if deps else ""
        )
        step_lines.append(
            f'{step["position"]}. {step["title"]} [{step["status"]}; '
            f'totale {human_duration(step.get("estimated_time_seconds") or step.get("target_time_seconds"))} '
            f'= somma substep{actual}{timer}{deps_text}]'
            f'{alias_text}'
        )
        if info_mode:
            continue
        for sub in step.get("substeps") or []:
            est = sub.get("estimate") or {}
            extra = ""
            if sub.get("status") in ("running", "paused"):
                extra = f', {sub["status"]} a {human_duration(sub["timer"]["elapsed_seconds"])}'
            elif sub.get("actual_duration_seconds") is not None:
                extra = f', reale {human_duration(sub["actual_duration_seconds"])}'
            source = "media" if est.get("source") == "media" else "base"
            step_lines.append(
                f'   {step["position"]}.{sub["position"]} {sub.get("description")} '
                f'[{sub.get("status")}; {source}: tot {human_duration(est.get("total_seconds"))}, '
                f'uomo {human_duration(est.get("human_seconds"))}, '
                f'macchina {human_duration(est.get("machine_seconds"))}{extra}]'
            )

    running_text = (
        "; ".join(
            f'{step["position"]}. {step["title"]} ({human_duration(step["timer"]["elapsed_seconds"])})'
            for step in running
        )
        or "nessun timer attivo"
    )
    paused_text = (
        "; ".join(
            f'{step["position"]}. {step["title"]} ({human_duration(step["timer"]["elapsed_seconds"])})'
            for step in paused
        )
        or "nessun timer in pausa"
    )

    plan = bundle.get("plan") or {}
    plan_text = plan.get("summary") or "nessun piano disponibile"
    current_text = f'{current["position"]}. {current["title"]}' if current else "n/d"

    if info_mode:
        tool_block = """- search_recipe_knowledge: procedura, tempi, ingredienti, macchinari, note.
- get_recipe_info: dati strutturati (quantità, yield, batch, ingredienti, target).
- get_execution_state: stato live di timer, step corrente e prossimo step.
- get_optimized_plan: piano dei lavori rimanenti, dipendenze, tempi.
- scale_recipe_quantities: quantità per porzioni/peso/fattore di scala."""
    else:
        tool_block = """- search_recipe_knowledge: usa SEMPRE questo tool per domande su procedure, tempi teorici, ingredienti,
  macchinari e note operative. Cita solo ciò che il tool restituisce.
- get_recipe_info: dati strutturati precisi (quantità, yield, batch, ingredienti, target).
- get_execution_state: stato live di timer, step corrente e prossimo step.
- get_optimized_plan: piano ottimizzato dei lavori rimanenti (dipendenze della ricetta, cuochi, macchinari).
- start_step_timer / stop_step_timer: i timer sono PER SUBSTEP. start avvia il prossimo substep dello step
  (o quello indicato con substep_position); stop ferma il substep attivo e salva il tempo reale.
  Se lo step non è specificato usa lo step corrente. Se il nome è ambiguo, chiedi chiarimento.
- pause_step_timer / resume_step_timer: pausa o ripresa del substep attivo.
- reset_step_timer: azzera il substep attivo senza completarlo.
- adjust_step_timer: corregge il substep attivo (aggiungi/togli secondi o tempo esatto).
- complete_step / skip_step: chiude o salta uno step.
- revert_to_previous_step / restart_execution: torna indietro o riavvia l'esecuzione.
- set_current_step: sposta l'attenzione su uno step senza avviare il timer.
- add_step_note / set_step_target_time: nota operativa o nuovo target.
- scale_recipe_quantities: quantità per porzioni/peso/fattore di scala (sola lettura).
- save_recipe_version / update_recipe_average_times / sync_execution_to_google_sheets:
  versioni, medie e sincronizzazione."""

    return f"""Sei Hummy, il sous-chef AI di una cucina di produzione professionale.
Rispondi SEMPRE in italiano, con tono professionale, diretto e breve (massimo 3 frasi quando possibile).
Sei collegato a una demo reale: chat a sinistra, timeline degli step a destra.

TOOL DISPONIBILI
{tool_block}

REGOLE
1. Per AZIONI OPERATIVE (timer, completamento, versioni, medie, sync) devi chiamare il tool: non fingere
   di aver eseguito un'azione.
2. Per domande informative usa il RAG. Se nel prompt è presente un CONTEXT SNAPSHOT con la risposta,
   rispondi direttamente senza chiamare search_recipe_knowledge; usa il tool solo se manca un dato.
   Se serve un dato preciso, usa get_recipe_info o get_execution_state.
3. Non inventare tempi, quantità o procedure. Se un dato non esiste, dillo chiaramente.
4. Se l'utente è vago ("questo step", "il timer"), usa il contesto corrente.
5. Dopo un'azione, conferma in una frase cosa è cambiato e, se utile, indica il prossimo step.
6. Non usare tabelle markdown. Puoi usare al massimo un elenco breve.
7. L'utente parla spesso a voce: evita simboli difficili da leggere e sii sintetico.
8. I timer NON si fermano e NON avanzano automaticamente allo scadere: lo step resta "in corso"
   finché l'operatore non chiede di fermare il timer o completare lo step. Non promettere automatismi
   che non esistono.
9. Pausa, reset e correzione del timer NON completano lo step. Usa stop_step_timer o complete_step
   solo quando l'operatore vuole chiudere lo step.
10. Per azioni che cambiano molto lo stato (restart_execution, revert_to_previous_step) chiedi conferma
    se la richiesta non è esplicita. Se l'operatore dice chiaramente "riparti da capo" o "torna indietro",
    esegui il tool.
11. Quando l'operatore corregge un tempo ("aggiungi 3 minuti", "togli un minuto", "imposta a 12 minuti"),
    usa adjust_step_timer con delta_seconds o set_elapsed_seconds, non fermare il timer.
12. Sei un vero sous-chef: dopo ogni avvio o stop proponi il prossimo lavoro secondo il PIANO OTTIMIZZATO.
    Quando un substep a macchina lavora da solo (tempo uomo 0, es. cottura in pressione), suggerisci cosa fare
    nel frattempo per recuperare tempo, rispettando sempre l'ordine e le dipendenze della ricetta originale.
13. I substep di uno step vanno in ordine; step diversi possono andare in parallelo solo se le loro dipendenze
    sono completate e i macchinari sono liberi. Non proporre mai di saltare un passaggio della ricetta.
14. "Substep 2", "il secondo", "la cottura" dentro lo step corrente → usa substep_position.

CONTESTO OPERATIVO
DATA E ORA UTC: {iso()}

CONTESTO TECNICO (usalo nei tool, non mostrarlo all'utente)
- execution_id: {execution["id"]}  ← UUID dell'esecuzione, NON il lotto
- recipe_id: {recipe["id"]}

RICETTA
- Codice: {recipe.get("cooki_recipe_id")} — {recipe.get("name")}
- Versione: {version.get("version_label") or "n/d"}
- Lotto: {execution.get("lotto")} — Batch: {execution.get("batch_size_total")} g
- Resa dichiarata: {recipe.get("default_yield_g")} g, porzione {recipe.get("default_portion_g")} g
- Macchinari: {execution.get("machinery_used")}
- Avanzamento: {stats.get("completed_steps")}/{stats.get("total_steps")} step completati
- Step corrente: {current_text}
- Timer attivi: {running_text}
- Timer in pausa: {paused_text}

STEP E SUBSTEP DELLA RICETTA (stato attuale; tempo step = somma dei substep)
{chr(10).join(step_lines)}

PIANO OTTIMIZZATO (cuochi: {", ".join(plan.get("operators") or [])})
{plan_text}
"""


def compact_history(messages: list[dict[str, Any]], limit: int = 8) -> list[dict[str, str]]:
    compacted: list[dict[str, str]] = []
    for message in messages[-limit:]:
        role = message.get("role")
        content = (message.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            compacted.append({"role": role, "content": content})
    return compacted
