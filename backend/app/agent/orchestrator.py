"""Agent orchestrator: context, tool-calling loop, persistence and realtime."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from app.agent.fallback import run_fallback
from app.agent.prompts import INFO_TOOL_NAMES, build_system_prompt, compact_history
from app.agent.tools import TOOL_SCHEMAS, ToolOutcome, execute_tool
from app.runtime import AppContext
from app.services.bundle import build_execution_bundle
from app.services.execution_ops import set_agent_state
from app.services.llm import LLMError
from app.services.rag import RAGService, search_knowledge
from app.utils import iso

logger = logging.getLogger(__name__)

ACTION_RE = re.compile(
    r"\b(avvia|avviare|start|inizia|iniziare|ferma|fermare|stop|termina|pausa|sospendi|"
    r"riprendi|azzera|resetta|aggiungi|togli|aumenta|riduci|imposta|porta|salva|sincronizza|"
    r"completa|salta|torna|ricomincia|riavvia|annota|scala|metti)\b",
    re.IGNORECASE,
)
INFO_RE = re.compile(
    r"\b(quanto|quanta|quanti|quando|come|cosa|quale|quali|dove|perche|perché|"
    r"procedura|tempo|tempi|durata|ingredient|grammi|porzion|lotto|batch|resa|macchinari?)\b",
    re.IGNORECASE,
)
FAST_ACTION_RE = re.compile(
    r"^\s*(avvia|avviare|start|inizia|iniziare|ferma|fermare|stop|termina|pausa|sospendi|"
    r"metti|riprendi|azzera|resetta|aggiungi|togli|aumenta|riduci|imposta|porta|salva|"
    r"sincronizza|completa|salta|torna|ricomincia|riavvia|annota|scala|ho completato|ho finito)\b",
    re.IGNORECASE,
)
MUTATING_TOOLS = {
    "start_step_timer",
    "stop_step_timer",
    "pause_step_timer",
    "resume_step_timer",
    "reset_step_timer",
    "adjust_step_timer",
    "complete_step",
    "skip_step",
    "revert_to_previous_step",
    "restart_execution",
    "add_step_note",
    "set_current_step",
    "set_step_target_time",
    "save_recipe_version",
    "update_recipe_average_times",
    "sync_execution_to_google_sheets",
}


def _pre_retrieval_context(text: str) -> bool:
    return bool(INFO_RE.search(text) and not ACTION_RE.search(text))


async def persist_message(
    ctx: AppContext,
    *,
    execution_id: str,
    role: str,
    content: str,
    tool_used: str | None = None,
) -> dict[str, Any]:
    rows = await ctx.db.insert(
        "chat_messages",
        {
            "execution_id": execution_id,
            "role": role,
            "content": content,
            "tool_used": tool_used,
        },
    )
    message = rows[0]
    await ctx.hub.broadcast(
        execution_id,
        {"type": "chat_message", "execution_id": execution_id, "message": message},
    )
    return message


def _assistant_llm_message(message: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "role": "assistant",
        "content": message.get("content"),
    }
    if message.get("tool_calls"):
        payload["tool_calls"] = message["tool_calls"]
    return payload


def _fallback_content_from_trace(trace: list[ToolOutcome]) -> str:
    if not trace:
        return "Non sono riuscito a completare la richiesta. Riprova."
    failures = [item for item in trace if not item.ok]
    successes = [item for item in trace if item.ok]
    parts: list[str] = []
    if successes:
        parts.append(" ".join(item.summary for item in successes))
    if failures:
        parts.append("Non ho potuto completare: " + "; ".join(item.summary for item in failures))
    return " ".join(parts)


async def handle_command(
    ctx: AppContext,
    *,
    execution_id: str | None,
    text: str,
    source: str = "text",
) -> dict[str, Any]:
    started = time.perf_counter()
    bundle = await build_execution_bundle(ctx, execution_id)
    execution_id = bundle["execution"]["id"]

    user_message = await persist_message(
        ctx, execution_id=execution_id, role="user", content=text.strip()
    )
    await set_agent_state(ctx, execution_id, "thinking")

    history = compact_history(bundle.get("messages", []))
    info_mode = _pre_retrieval_context(text)
    system_prompt = build_system_prompt(bundle, info_mode=info_mode)
    meta_extra: dict[str, Any] = {}

    # For purely informational questions, retrieve once up front and let the
    # model answer in a single call. This removes one LLM round trip while
    # keeping the grounding and citations in the system prompt.
    if info_mode:
        try:
            rag_result = await search_knowledge(
                ctx,
                query=text,
                recipe_id=bundle["recipe"]["id"],
                limit=3,
            )
            if rag_result.get("results"):
                system_prompt += (
                    "\n\nCONTEXT SNAPSHOT (già recuperato dalla knowledge base)\n"
                    + RAGService.format_context(rag_result["results"])
                    + "\nSe questo contesto contiene già la risposta, rispondi direttamente senza "
                    "chiamare search_recipe_knowledge. Usa il tool solo se manca un dato."
                )
                meta_extra["pre_retrieval"] = True
        except Exception as exc:  # noqa: BLE001 - retrieval is an optimization
            logger.warning("Pre-retrieval skipped: %s", exc)

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": text.strip()},
    ]

    trace: list[ToolOutcome] = []
    tools_used: list[str] = []
    engine = "opencode-go"
    content: str | None = None
    used_llm = False
    turn_tools = (
        [
            schema
            for schema in TOOL_SCHEMAS
            if schema["function"]["name"] in INFO_TOOL_NAMES
        ]
        if info_mode
        else TOOL_SCHEMAS
    )

    # Fast path: explicit imperative commands are routed deterministically.
    # The LLM is still used for questions, ambiguity, confirmation and
    # multi-step reasoning. This keeps timer interactions snappy.
    if FAST_ACTION_RE.search(text) and "?" not in text and len(text) <= 220:
        fast = await run_fallback(
            ctx,
            bundle,
            text,
            source=source,
            reason="fast_action",
        )
        if fast.get("tools_used"):
            content = fast["content"]
            trace = [
                ToolOutcome(
                    name=item["name"],
                    ok=item["ok"],
                    summary=item["summary"],
                    result={},
                    duration_ms=item.get("duration_ms", 0),
                    args=item.get("args", {}),
                )
                for item in fast.get("tool_trace", [])
            ]
            tools_used = list(fast.get("tools_used", []))
            engine = "fast-action"
            meta_extra["fast_action"] = True

    if content is None and ctx.settings.opencode_configured:
        used_llm = True
        try:
            for iteration in range(ctx.settings.agent_max_tool_iterations):
                response = await ctx.llm.chat(
                    messages,
                    tools=turn_tools,
                    session_id=execution_id,
                    max_tokens=800,
                )
                message = response["message"]
                meta_extra.update(
                    {
                        "model": response.get("model"),
                        "usage": response.get("usage"),
                        "llm_latency_ms": response.get("latency_ms"),
                    }
                )
                tool_calls = message.get("tool_calls") or []
                if not tool_calls:
                    content = (message.get("content") or "").strip() or None
                    break

                messages.append(_assistant_llm_message(message))
                batch_trace: list[ToolOutcome] = []
                for call in tool_calls:
                    function = call.get("function") or {}
                    name = function.get("name") or ""
                    try:
                        args = json.loads(function.get("arguments") or "{}")
                        if not isinstance(args, dict):
                            raise ValueError("arguments is not an object")
                    except Exception:
                        args = {}
                        outcome = ToolOutcome(
                            name=name,
                            ok=False,
                            summary="Argomenti del tool non validi",
                            result={"ok": False, "error": "Argomenti del tool non validi"},
                            args={},
                        )
                    else:
                        await set_agent_state(
                            ctx,
                            execution_id,
                            "executing",
                            detail=f"Esecuzione tool: {name}",
                            persist=False,
                        )
                        await ctx.hub.broadcast(
                            execution_id,
                            {
                                "type": "tool_started",
                                "execution_id": execution_id,
                                "name": name,
                                "args": args,
                                "at": iso(),
                            },
                        )
                        outcome = await execute_tool(
                            ctx, name, args, execution_id=execution_id
                        )
                        await ctx.hub.broadcast(
                            execution_id,
                            {
                                "type": "tool_finished",
                                "execution_id": execution_id,
                                "name": name,
                                "ok": outcome.ok,
                                "summary": outcome.summary,
                                "duration_ms": outcome.duration_ms,
                                "at": iso(),
                            },
                        )
                        await set_agent_state(
                            ctx,
                            execution_id,
                            "thinking",
                            detail="Elaborazione del risultato",
                            persist=False,
                        )

                    trace.append(outcome)
                    batch_trace.append(outcome)
                    tools_used.append(outcome.name)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.get("id") or f"call_{len(messages)}",
                            "content": outcome.as_tool_message(),
                        }
                    )

                # Explicit operational commands already have a user-facing
                # confirmation in the tool result. Return it immediately instead
                # of paying for a second LLM round trip.
                if (
                    iteration == 0
                    and batch_trace
                    and all(outcome.ok for outcome in batch_trace)
                    and all(outcome.name in MUTATING_TOOLS for outcome in batch_trace)
                    and ACTION_RE.search(text)
                ):
                    content = "\n".join(
                        (outcome.result.get("message") or outcome.summary).strip()
                        for outcome in batch_trace
                    )
                    meta_extra["fast_tool_response"] = True
                    break
            else:
                content = _fallback_content_from_trace(trace)
                meta_extra["max_iterations_reached"] = True

            if not content:
                content = _fallback_content_from_trace(trace)
        except (LLMError, Exception) as exc:  # noqa: BLE001 - fallback is intentional
            logger.warning("LLM path failed, switching to deterministic fallback: %s", exc)
            engine = "fallback"
            meta_extra["fallback_reason"] = str(exc)[:300]
            content = None
    elif content is None:
        meta_extra["fallback_reason"] = "OPENCODE_API_KEY non configurata"

    if engine == "fallback" or content is None:
        engine = "fallback" if engine == "fallback" else engine
        fallback = await run_fallback(
            ctx,
            bundle,
            text,
            source=source,
            reason=meta_extra.get("fallback_reason"),
        )
        content = fallback["content"]
        trace = [
            ToolOutcome(
                name=item["name"],
                ok=item["ok"],
                summary=item["summary"],
                result={},
                duration_ms=item.get("duration_ms", 0),
                args=item.get("args", {}),
            )
            for item in fallback.get("tool_trace", [])
        ] + trace
        tools_used = list(dict.fromkeys(tools_used + fallback.get("tools_used", [])))
        engine = "fallback"

    content = (content or "Fatto.").strip()
    await set_agent_state(ctx, execution_id, "responding", persist=False)
    assistant_message = await persist_message(
        ctx,
        execution_id=execution_id,
        role="assistant",
        content=content,
        tool_used=", ".join(dict.fromkeys(tools_used)) or None,
    )
    await set_agent_state(ctx, execution_id, "idle")

    # Only rebuild the full execution bundle when a tool actually changed the
    # production state. For read-only questions the client keeps its current
    # bundle and just merges the two new chat messages, saving a round trip.
    state_changed = any(name in MUTATING_TOOLS for name in tools_used)
    fresh_bundle = (
        await build_execution_bundle(ctx, execution_id) if state_changed else None
    )
    return {
        "ok": True,
        "execution_id": execution_id,
        "message": assistant_message,
        "user_message": user_message,
        "tool_trace": [item.as_trace() for item in trace],
        "meta": {
            "engine": engine,
            "model": meta_extra.get("model") or (ctx.settings.opencode_model if used_llm else None),
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "usage": meta_extra.get("usage"),
            "llm_latency_ms": meta_extra.get("llm_latency_ms"),
            "fallback_reason": meta_extra.get("fallback_reason"),
            "fast_tool_response": meta_extra.get("fast_tool_response", False),
            "pre_retrieval": meta_extra.get("pre_retrieval", False),
            "source": source,
            "tools_used": list(dict.fromkeys(tools_used)),
        },
        "bundle": fresh_bundle,
    }
