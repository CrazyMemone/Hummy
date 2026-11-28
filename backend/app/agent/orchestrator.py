"""Agent orchestrator: context, tool-calling loop, persistence and realtime."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from app.agent.fallback import run_fallback
from app.agent.prompts import build_system_prompt, compact_history
from app.agent.tools import TOOL_SCHEMAS, ToolOutcome, execute_tool
from app.runtime import AppContext
from app.services.bundle import build_execution_bundle
from app.services.execution_ops import set_agent_state
from app.services.llm import LLMError
from app.utils import iso

logger = logging.getLogger(__name__)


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
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": build_system_prompt(bundle)},
        *history,
        {"role": "user", "content": text.strip()},
    ]

    trace: list[ToolOutcome] = []
    tools_used: list[str] = []
    engine = "opencode-go"
    meta_extra: dict[str, Any] = {}
    content: str | None = None
    used_llm = False

    if ctx.settings.opencode_configured:
        used_llm = True
        try:
            for iteration in range(ctx.settings.agent_max_tool_iterations):
                response = await ctx.llm.chat(
                    messages,
                    tools=TOOL_SCHEMAS,
                    session_id=execution_id,
                    max_tokens=800,
                )
                message = response["message"]
                meta_extra = {
                    "model": response.get("model"),
                    "usage": response.get("usage"),
                    "llm_latency_ms": response.get("latency_ms"),
                }
                tool_calls = message.get("tool_calls") or []
                if not tool_calls:
                    content = (message.get("content") or "").strip() or None
                    break

                messages.append(_assistant_llm_message(message))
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
                            ctx, execution_id, "executing", detail=f"Esecuzione tool: {name}"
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
                        await set_agent_state(ctx, execution_id, "thinking", detail="Elaborazione del risultato")

                    trace.append(outcome)
                    tools_used.append(outcome.name)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.get("id") or f"call_{len(messages)}",
                            "content": outcome.as_tool_message(),
                        }
                    )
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
    else:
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
    await set_agent_state(ctx, execution_id, "responding")
    assistant_message = await persist_message(
        ctx,
        execution_id=execution_id,
        role="assistant",
        content=content,
        tool_used=", ".join(dict.fromkeys(tools_used)) or None,
    )
    await set_agent_state(ctx, execution_id, "idle")

    fresh_bundle = await build_execution_bundle(ctx, execution_id)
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
            "source": source,
            "tools_used": list(dict.fromkeys(tools_used)),
        },
        "bundle": fresh_bundle,
    }
