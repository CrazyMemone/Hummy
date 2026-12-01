"""Deterministic fallback intent router.

Investor demos must never show a raw model error. If OpenCode Go is slow or
unavailable, this router still handles the seven demo flows using the same
business services as the agent tools.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from app.agent.prompts import aliases_for
from app.agent.tools import ToolOutcome, execute_tool
from app.runtime import AppContext
from app.services.rag import RAGService
from app.utils import human_duration


def _fold(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.lower())
    value = "".join(char for char in value if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", value).strip()


ITALIAN_NUMBERS = {
    "uno": 1,
    "due": 2,
    "tre": 3,
    "quattro": 4,
    "cinque": 5,
    "sei": 6,
    "sette": 7,
    "otto": 8,
    "nove": 9,
    "dieci": 10,
}


def _find_step(text: str, steps: list[dict[str, Any]], current_step_id: str | None) -> dict[str, Any] | None:
    folded = _fold(text)
    if any(phrase in folded for phrase in ("questo step", "step corrente", "current step")):
        return next((step for step in steps if step["id"] == current_step_id), None)

    position_match = re.search(r"\b(?:step|passo)\s*(\d+)\b", folded)
    if position_match:
        position = int(position_match.group(1))
        found = next((step for step in steps if int(step["position"]) == position), None)
        if found:
            return found
    for word, position in ITALIAN_NUMBERS.items():
        if re.search(rf"\b(?:step|passo)\s+{word}\b", folded):
            found = next((step for step in steps if int(step["position"]) == position), None)
            if found:
                return found

    best: tuple[int, dict[str, Any]] | None = None
    for step in steps:
        candidates = [step["title"], *aliases_for(step["position"])]
        score = 0
        for candidate in candidates:
            needle = _fold(candidate)
            if needle and needle in folded:
                score = max(score, len(needle))
        if score and (best is None or score > best[0]):
            best = (score, step)
    return best[1] if best else None


ORDINALS = {"primo": 1, "prima": 1, "secondo": 2, "seconda": 2, "terzo": 3, "terza": 3, "quarto": 4, "quarta": 4}


def _find_substep_position(folded: str) -> int | None:
    match = re.search(r"\b(?:sub ?step|substep|sottostep|sotto step|sotto-step)\s*(\d+)\b", folded)
    if match:
        return int(match.group(1))
    for word, value in {**ITALIAN_NUMBERS, **ORDINALS}.items():
        if re.search(rf"\b(?:sub ?step|substep|sottostep|sotto step)\s+{word}\b", folded) or re.search(
            rf"\b{word}\s+(?:sub ?step|substep|sottostep|sotto step)\b", folded
        ):
            return value
    return None


def _find_ingredient(text: str, ingredients: list[dict[str, Any]]) -> dict[str, Any] | None:
    folded = _fold(text)
    matches = [
        ingredient
        for ingredient in ingredients
        if _fold(ingredient.get("name", "")) in folded
    ]
    if matches:
        return max(matches, key=lambda item: len(item.get("name", "")))
    return None


NUMBER_WORDS = {
    "zero": 0,
    "uno": 1,
    "una": 1,
    "due": 2,
    "tre": 3,
    "quattro": 4,
    "cinque": 5,
    "sei": 6,
    "sette": 7,
    "otto": 8,
    "nove": 9,
    "dieci": 10,
    "quindici": 15,
    "venti": 20,
    "trenta": 30,
    "quaranta": 40,
    "cinquanta": 50,
    "sessanta": 60,
}

NUMBER_PATTERN = r"(\d+(?:[.,]\d+)?|" + "|".join(NUMBER_WORDS) + r")"
UNIT_PATTERN = r"(ore|ora|h|minuti|minuto|min|secondi|secondo|sec|s)"


def _number_value(value: str) -> float:
    lowered = value.lower()
    if lowered in NUMBER_WORDS:
        return float(NUMBER_WORDS[lowered])
    return float(value.replace(",", "."))


def _unit_seconds(value: str, unit: str) -> int:
    number = _number_value(value)
    if unit.startswith(("ora", "ore", "h")):
        return int(round(number * 3600))
    if unit.startswith(("min", "m")):
        return int(round(number * 60))
    return int(round(number))


def _parse_adjustment(folded: str) -> tuple[dict[str, Any] | None, str | None]:
    exact = re.search(
        rf"\b(?:imposta|porta|metti|setta|regola)\b.*?\b(?:a|su)\s*{NUMBER_PATTERN}\s*{UNIT_PATTERN}\b",
        folded,
    )
    if exact:
        return {"set_elapsed_seconds": _unit_seconds(exact.group(1), exact.group(2))}, None

    delta = re.search(
        rf"\b(aggiungi|aumenta|add|togli|riduci|meno|rimuovi|subtract)\b.*?{NUMBER_PATTERN}\s*{UNIT_PATTERN}\b",
        folded,
    )
    if delta:
        sign = -1 if delta.group(1) in ("togli", "riduci", "meno", "rimuovi", "subtract") else 1
        return {"delta_seconds": sign * _unit_seconds(delta.group(2), delta.group(3))}, None

    trailing = re.search(
        rf"\b{NUMBER_PATTERN}\s*{UNIT_PATTERN}\s*(in piu|di piu|in meno|di meno)\b",
        folded,
    )
    if trailing:
        sign = -1 if "meno" in trailing.group(3) else 1
        return {"delta_seconds": sign * _unit_seconds(trailing.group(1), trailing.group(2))}, None
    return None, None


def _parse_target_seconds(folded: str) -> int | None:
    matches = re.findall(rf"{NUMBER_PATTERN}\s*{UNIT_PATTERN}", folded)
    if not matches:
        return None
    value, unit_value = matches[-1]
    return _unit_seconds(value, unit_value)


async def run_fallback(
    ctx: AppContext,
    bundle: dict[str, Any],
    text: str,
    *,
    source: str = "text",
    reason: str | None = None,
) -> dict[str, Any]:
    execution = bundle["execution"]
    execution_id = execution["id"]
    steps = bundle["steps"]
    ingredients = bundle.get("ingredients") or []
    folded = _fold(text)
    current_step = next(
        (step for step in steps if step["id"] == execution.get("current_step_id")), None
    )
    # "sub step 2" non deve essere letto come "step 2".
    step_text = re.sub(
        r"\b(?:sub ?step|substep|sottostep|sotto[ -]step)\s*\w+", " ", text, flags=re.IGNORECASE
    )
    step = _find_step(step_text, steps, execution.get("current_step_id"))

    substep_position = _find_substep_position(folded)

    async def call(name: str, args: dict[str, Any]) -> ToolOutcome:
        if substep_position and name in {
            "start_step_timer",
            "stop_step_timer",
            "pause_step_timer",
            "resume_step_timer",
            "reset_step_timer",
            "adjust_step_timer",
        }:
            args = {**args, "substep_position": substep_position}
        return await execute_tool(ctx, name, args, execution_id=execution_id)

    # --- Actions -----------------------------------------------------------
    if re.search(r"\b(riparti|ricomincia|riavvia|restart)\b", folded) and re.search(
        r"\b(da capo|da zero|esecuzione|ricetta|produzione|tutto|lotto)\b", folded
    ):
        outcome = await call("restart_execution", {})
        return _finish(outcome, source, reason, bundle=bundle)

    if re.search(
        r"\b(torna indietro|torna allo step precedente|step precedente|indietro di uno|annulla.*step|revert)\b",
        folded,
    ):
        outcome = await call("revert_to_previous_step", {})
        return _finish(outcome, source, reason, bundle=bundle)

    if re.search(
        r"(cosa (faccio|posso fare|devo fare|facciamo)|mentre (cuoce|aspetto|lavora|va)|\bpiano\b|ottimizz|"
        r"quando fini|prossim[oa] (cosa|lavoro|azione|mossa)|recuper|tempo morto|in parallelo)",
        folded,
    ):
        outcome = await call("get_optimized_plan", {})
        return _finish(outcome, source, reason)

    if re.search(r"\b(pausa|pausare|sospendi|sospendere|metti in pausa|hold)\b", folded):
        args = {"step_position": step["position"]} if step else {}
        outcome = await call("pause_step_timer", args)
        return _finish(outcome, source, reason)

    if re.search(r"\b(riprendi|riprendere|continua|continuare|resume|rimetti in marcia)\b", folded):
        args = {"step_position": step["position"]} if step else {}
        outcome = await call("resume_step_timer", args)
        return _finish(outcome, source, reason)

    if re.search(r"\b(azzera|azzerare|resetta|resettare|reset|metti a zero|riavvia)\b", folded) and (
        "timer" in folded or "tempo" in folded or "conteggio" in folded or step
    ):
        args = {"step_position": step["position"]} if step else {}
        outcome = await call("reset_step_timer", args)
        return _finish(outcome, source, reason)

    if "target" in folded and step:
        target_seconds = _parse_target_seconds(folded)
        if target_seconds:
            outcome = await call(
                "set_step_target_time",
                {"step_position": step["position"], "target_time_seconds": target_seconds},
            )
            return _finish(outcome, source, reason)

    adjustment, _ = _parse_adjustment(folded)
    if adjustment and ("timer" in folded or "tempo" in folded or step):
        args = {"step_position": step["position"]} if step else {}
        outcome = await call("adjust_step_timer", {**args, **adjustment, "reason": text})
        return _finish(outcome, source, reason)

    portions = re.search(r"\bper\s+(\d+(?:[.,]\d+)?)\s+porzion", folded)
    if portions:
        outcome = await call(
            "scale_recipe_quantities",
            {"target_portions": float(portions.group(1).replace(",", "."))},
        )
        return _finish(outcome, source, reason)

    if re.search(r"\b(annota|nota|scrivi una nota|aggiungi una nota)\b", folded):
        match = re.search(
            r"(?:annota|nota|scrivi una nota|aggiungi una nota)(?:\s+che)?\s+(.+)",
            text,
            re.IGNORECASE,
        )
        note = match.group(1).strip() if match else text
        args = {"note": note}
        if step:
            args["step_position"] = step["position"]
        outcome = await call("add_step_note", args)
        return _finish(outcome, source, reason)

    if re.search(r"\b(salta|skippa|skip)\b", folded):
        args = {"reason": text}
        if step:
            args["step_position"] = step["position"]
        outcome = await call("skip_step", args)
        return _finish(outcome, source, reason, bundle=bundle)

    if re.search(r"\b(sincronizza|sincronizzare|google sheet|foglio google|sheets)\b", folded):
        outcome = await call("sync_execution_to_google_sheets", {})
        return _finish(outcome, source, reason)

    if re.search(r"\b(media|medie|average|tempo medio)\b", folded):
        outcome = await call("update_recipe_average_times", {"apply_to_targets": False})
        return _finish(outcome, source, reason)

    if re.search(r"\b(nuova versione|salva.*versione|salva.*tempi|versiona)\b", folded):
        outcome = await call("save_recipe_version", {"source": source})
        return _finish(outcome, source, reason)

    if re.search(r"\b(ferma|fermare|stop|termina|interrompi|chiudi)\b", folded) and (
        "timer" in folded or step or "step" in folded
    ):
        args = {"step_position": step["position"]} if step else {}
        outcome = await call("stop_step_timer", args)
        return _finish(outcome, source, reason, bundle=bundle)

    if (
        re.search(r"\b(avvia|avviare|start|inizia|fai partire|attiva)\b", folded)
        or "timer" in folded
    ) and not re.search(r"\b(quanto|quando|durata|tempo|manca)\b", folded):
        args = {"step_position": step["position"]} if step else {}
        outcome = await call("start_step_timer", args)
        return _finish(outcome, source, reason)

    if re.search(r"\b(completato|completare|ho finito|finito|segna.*completat|step fatto)\b", folded):
        args = {"step_position": step["position"]} if step else {}
        outcome = await call("complete_step", args)
        return _finish(outcome, source, reason, bundle=bundle)

    if re.search(r"\b(passa|vai|spostati|posizionati)\b.*\bstep\b", folded) and step:
        outcome = await call("set_current_step", {"step_position": step["position"]})
        return _finish(outcome, source, reason)

    # --- Informational answers --------------------------------------------
    if re.search(r"\b(ingredient|quantita|grammi|quanto .*serve|dose|dosi|porzion)\b", folded):
        ingredient = _find_ingredient(text, ingredients)
        if ingredient:
            if step and step["position"] == 6:
                content = (
                    "Per il porzionamento: 140 g di riso nero e 220 g di curry per vaschetta, "
                    "360 g totali per porzione."
                )
            else:
                content = (
                    f'{ingredient["name"]}: {float(ingredient.get("quantity_g") or 0):,.2f} g '
                    f'nel batch da {float(execution.get("batch_size_total") or 0):,.0f} g '
                    f'({ingredient.get("percentage")}% della ricetta).'
                ).replace(",", "X").replace(".", ",").replace("X", ".")
            return _text_result(content, source, reason)
        if step:
            content = (
                f'Lo step {step["position"]} "{step["title"]}" usa: '
                f'{step.get("description_synthetic")}.'
            )
            return _text_result(content, source, reason)

    if step and re.search(r"\b(quanto|durata|tempo|minuti|target|manca)\b", folded):
        target = step.get("target_time_seconds") or 0
        actual = step.get("actual_duration_seconds")
        extra = f' Tempo reale registrato: {human_duration(actual)}.' if actual else ""
        timer = ""
        if step.get("timer", {}).get("running"):
            timer = f' Timer attivo a {human_duration(step["timer"]["elapsed_seconds"])}.'
        elif step.get("timer", {}).get("paused"):
            timer = f' Timer in pausa a {human_duration(step["timer"]["elapsed_seconds"])}.'
        return _text_result(
            f'Lo step {step["position"]} "{step["title"]}" ha un tempo target di '
            f"{human_duration(target)}.{extra}{timer}",
            source,
            reason,
        )

    if step and re.search(r"\b(cosa faccio|procedura|come|dopo|istruzioni|spiegami)\b", folded):
        description = step.get("description_verbose") or step.get("description_synthetic")
        return _text_result(
            f'Step {step["position"]} "{step["title"]}": {description}',
            source,
            reason,
        )

    # Last resort: lexical/semantic RAG
    rag = RAGService(ctx)
    try:
        result = await rag.search(text, recipe_id=execution["recipe_id"], limit=3)
    finally:
        await rag.close()
    top = (result.get("results") or [None])[0]
    if top and top.get("similarity", 0) > 0:
        content = (top.get("content") or "").strip()
        if len(content) > 600:
            content = content[:600].rsplit(" ", 1)[0] + "…"
        return _text_result(content, source, reason, tools=["search_recipe_knowledge"])

    if current_step:
        content = (
            f'Non ho trovato questo dato nella knowledge base. Lo step corrente è '
            f'{current_step["position"]}. {current_step["title"]}: '
            f'{current_step.get("description_synthetic")}.'
        )
    else:
        content = "Non ho trovato questo dato nella knowledge base della ricetta."
    return _text_result(content, source, reason, tools=["search_recipe_knowledge"])


def _finish(
    outcome: ToolOutcome,
    source: str,
    reason: str | None,
    *,
    bundle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    content = outcome.result.get("message") if outcome.ok else outcome.result.get("error")
    if not content:
        content = outcome.summary
    return {
        "content": content,
        "tool_trace": [outcome.as_trace()],
        "tools_used": [outcome.name],
        "engine": "fallback",
        "fallback_reason": reason,
        "needs_refresh": bool(bundle) or outcome.name in {
            "start_step_timer",
            "stop_step_timer",
            "complete_step",
            "set_current_step",
            "save_recipe_version",
            "update_recipe_average_times",
            "sync_execution_to_google_sheets",
        },
    }


def _text_result(
    content: str,
    source: str,
    reason: str | None,
    *,
    tools: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "content": content,
        "tool_trace": [],
        "tools_used": tools or [],
        "engine": "fallback",
        "fallback_reason": reason,
        "needs_refresh": False,
    }
