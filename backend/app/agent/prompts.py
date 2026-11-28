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


def build_system_prompt(bundle: dict[str, Any]) -> str:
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
        step_lines.append(
            f'{step["position"]}. {step["title"]} [{step["status"]}; '
            f'target {human_duration(step.get("target_time_seconds"))}{actual}{timer}]'
            f'{alias_text}'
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

    return f"""Sei Hummy, il sous-chef AI di una cucina di produzione professionale.
Rispondi SEMPRE in italiano, con tono professionale, diretto e breve (massimo 3 frasi quando possibile).
Sei collegato a una demo reale: chat a sinistra, timeline degli step a destra.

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
- Step corrente: {current["position"]}. {current["title"] if current else "n/d"}
- Timer attivi: {running_text}
- Timer in pausa: {paused_text}

STEP DELLA RICETTA (stato attuale)
{chr(10).join(step_lines)}

TOOL DISPONIBILI
- search_recipe_knowledge: usa SEMPRE questo tool per domande su procedure, tempi teorici, ingredienti,
  macchinari e note operative. Cita solo ciò che il tool restituisce.
- get_recipe_info: dati strutturati precisi (quantità, yield, batch, ingredienti, target).
- get_execution_state: stato live di timer, step corrente e prossimo step.
- start_step_timer / stop_step_timer: avvia o ferma un timer. Se l'utente non specifica lo step,
  usa lo step corrente. Se il nome è ambiguo, chiedi chiarimento invece di indovinare.
- pause_step_timer / resume_step_timer: mette in pausa o riprende il timer corrente. NON completa lo step.
- reset_step_timer: azzera il timer corrente e lascia lo step in corso (non lo completa).
- adjust_step_timer: corregge il timer in tempo reale (aggiungi/togli secondi o imposta un tempo esatto).
- complete_step: segna uno step come completato, con durata reale e note.
- skip_step: salta uno step senza completarlo e passa avanti.
- revert_to_previous_step: torna allo step precedente e riapre quello corrente.
- restart_execution: riavvia l'intera esecuzione dallo step 1, azzerando i timer.
- set_current_step: sposta l'attenzione su uno step senza avviare il timer.
- add_step_note: aggiunge una nota operativa timestampata a uno step.
- set_step_target_time: aggiorna il target di uno step (dopo validazione del supervisore).
- scale_recipe_quantities: ricalcola le quantità per porzioni/peso/fattore di scala (sola lettura).
- save_recipe_version: salva i tempi reali come nuova versione della ricetta.
- update_recipe_average_times: calcola e salva le medie dei tempi reali.
- sync_execution_to_google_sheets: sincronizza l'esecuzione su Google Sheets.

REGOLE
1. Per AZIONI OPERATIVE (timer, completamento, versioni, medie, sync) devi chiamare il tool: non fingere
   di aver eseguito un'azione.
2. Per domande informative usa prima il RAG e poi, se serve un dato preciso, get_recipe_info o
   get_execution_state.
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
"""


def compact_history(messages: list[dict[str, Any]], limit: int = 10) -> list[dict[str, str]]:
    compacted: list[dict[str, str]] = []
    for message in messages[-limit:]:
        role = message.get("role")
        content = (message.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            compacted.append({"role": role, "content": content})
    return compacted
