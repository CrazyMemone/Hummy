"""Operational services: timers, step completion, versions, averages and sync.

Every mutation writes to Supabase first, then emits a realtime event. The agent
tools and the manual fallback buttons both call these functions, so the demo has
one single source of business logic.

Timers are event-sourced in `timer_events` (started, paused, resumed, reset,
adjusted, stopped), which makes pause/resume and live corrections possible
without adding columns to the existing Supabase schema.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import timedelta
from typing import Any

from app.agent.prompts import aliases_for
from app.errors import NotFoundError, OperationError
from app.runtime import AppContext
from app.services.bundle import build_execution_bundle
from app.services.timer_state import compute_timer_state, split_events, substep_outcome
from app.utils import human_duration, iso, utcnow

logger = logging.getLogger(__name__)


async def load_execution(ctx: AppContext, execution_id: str | None) -> dict[str, Any]:
    execution_id = execution_id or ctx.settings.default_execution_id
    if execution_id:
        execution = await ctx.db.first("executions", filters=[("id", "eq." + execution_id)])
    else:
        execution = await ctx.db.first(
            "executions", filters=[("status", "eq.active")], order="started_at.desc"
        )
    if not execution:
        raise NotFoundError("Esecuzione non trovata")
    return execution


async def load_steps(ctx: AppContext, recipe_id: str) -> list[dict[str, Any]]:
    return await ctx.db.select(
        "steps", filters=[("recipe_id", "eq." + recipe_id)], order="position.asc"
    )


async def get_step_execution(
    ctx: AppContext, execution_id: str, step_id: str
) -> dict[str, Any] | None:
    return await ctx.db.first(
        "step_executions",
        filters=[("execution_id", "eq." + execution_id), ("step_id", "eq." + step_id)],
        order="created_at.desc",
    )


async def ensure_step_execution(
    ctx: AppContext, execution_id: str, step: dict[str, Any], *, chef: str | None = None
) -> dict[str, Any]:
    existing = await get_step_execution(ctx, execution_id, step["id"])
    if existing:
        return existing
    rows = await ctx.db.insert(
        "step_executions",
        {
            "execution_id": execution_id,
            "step_id": step["id"],
            "assigned_chef": chef or "Chef 1",
            "status": "pending",
        },
    )
    return rows[0]


def _normalise(value: str) -> str:
    return " ".join(value.lower().strip().split())


async def resolve_step(
    ctx: AppContext,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    *,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    fallback_to_current: bool = True,
) -> dict[str, Any]:
    if step_id:
        for step in steps:
            if step["id"] == step_id:
                return step
        raise OperationError(f"Step id {step_id} non trovato in questa ricetta")
    if step_position is not None:
        for step in steps:
            if int(step["position"]) == int(step_position):
                return step
        raise OperationError(f"Step {step_position} non trovato")
    if step_title:
        needle = _normalise(step_title)
        scored: list[tuple[int, dict[str, Any]]] = []
        for step in steps:
            title = _normalise(step["title"])
            aliases = [_normalise(alias) for alias in aliases_for(step["position"])]
            score = 0
            if title == needle:
                score = 100
            elif needle in aliases:
                score = 90
            elif needle in title or title in needle:
                score = 60
            elif any(needle in alias or alias in needle for alias in aliases):
                score = 45
            if not score:
                continue
            # Prefer the step the operator is already looking at when the voice
            # command is genuinely ambiguous ("questo step", "il timer").
            if step["id"] == execution.get("current_step_id"):
                score += 5
            scored.append((score, step))

        if scored:
            best_score = max(score for score, _ in scored)
            matches = [step for score, step in scored if score == best_score]
            if len(matches) == 1:
                return matches[0]
            options = ", ".join(f'{s["position"]}. {s["title"]}' for s in matches)
            raise OperationError(f"Più step corrispondono a '{step_title}': {options}")

        raise OperationError(
            f"Nessuno step corrisponde a '{step_title}'. Step disponibili: "
            + ", ".join(f'{s["position"]}. {s["title"]}' for s in steps)
        )
    if fallback_to_current and execution.get("current_step_id"):
        for step in steps:
            if step["id"] == execution["current_step_id"]:
                return step
    raise OperationError("Specifica quale step: indica un nome o una posizione.")


async def timer_events(ctx: AppContext, step_execution_id: str) -> list[dict[str, Any]]:
    return await ctx.db.select(
        "timer_events",
        filters=[("step_execution_id", "eq." + step_execution_id)],
        order="occurred_at.asc",
    )


async def timer_state(ctx: AppContext, step_execution_id: str) -> dict[str, Any]:
    """Stato del timer *di step* (gli eventi dei substep sono esclusi)."""

    step_events, _ = split_events(await timer_events(ctx, step_execution_id))
    return compute_timer_state(step_events)


async def _substeps_of(ctx: AppContext, step: dict[str, Any]) -> list[dict[str, Any]]:
    from app.services import substep_ops

    return await substep_ops.load_substeps(ctx, step["id"])


async def is_timer_running(ctx: AppContext, step_execution_id: str) -> bool:
    return bool((await timer_state(ctx, step_execution_id))["running"])


async def _insert_timer_event(
    ctx: AppContext,
    *,
    execution_id: str,
    step_execution_id: str,
    event_type: str,
    payload: dict[str, Any] | None = None,
    occurred_at: str | None = None,
) -> dict[str, Any]:
    rows = await ctx.db.insert(
        "timer_events",
        {
            "execution_id": execution_id,
            "step_execution_id": step_execution_id,
            "event_type": event_type,
            "occurred_at": occurred_at or iso(),
            "payload": payload or {},
        },
    )
    return rows[0]


async def set_agent_state(
    ctx: AppContext,
    execution_id: str,
    state: str,
    *,
    detail: str | None = None,
    persist: bool = True,
) -> None:
    if persist:
        try:
            await ctx.db.update(
                "executions", {"agent_state": state}, filters=[("id", "eq." + execution_id)]
            )
        except Exception as exc:  # pragma: no cover - realtime should never break a command
            logger.warning("Could not persist agent state: %s", exc)
    await ctx.hub.broadcast(
        execution_id,
        {"type": "agent_status", "status": state, "detail": detail, "at": iso()},
    )


async def _broadcast_step(ctx: AppContext, execution_id: str, step: dict[str, Any], status: str) -> None:
    await ctx.hub.broadcast(
        execution_id,
        {
            "type": "step_updated",
            "execution_id": execution_id,
            "step_id": step["id"],
            "position": step["position"],
            "title": step["title"],
            "status": status,
        },
    )


async def _update_execution_current(
    ctx: AppContext, execution_id: str, step_id: str, *, status: str = "active"
) -> None:
    await ctx.db.update(
        "executions",
        {"current_step_id": step_id, "status": status, "completed_at": None},
        filters=[("id", "eq." + execution_id)],
    )


def _events_have_active_work(events: list[dict[str, Any]]) -> bool:
    step_events, by_substep = split_events(events)
    for group in [step_events, *by_substep.values()]:
        if not group:
            continue
        if group is not step_events and substep_outcome(group)["done"]:
            continue
        state = compute_timer_state(group)
        if state["running"] or state["paused"]:
            return True
    return False


async def _clear_other_ready_currents(
    ctx: AppContext,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    *,
    keep_step_id: str,
) -> None:
    step_execs, events = await asyncio.gather(
        ctx.db.select(
            "step_executions",
            filters=[("execution_id", "eq." + execution["id"])],
            order="created_at.asc",
        ),
        ctx.db.select(
            "timer_events",
            filters=[("execution_id", "eq." + execution["id"])],
            order="occurred_at.asc",
        ),
    )
    exec_by_step = {row["step_id"]: row for row in step_execs}
    events_by_exec: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        if event.get("step_execution_id"):
            events_by_exec[event["step_execution_id"]].append(event)

    for other in steps:
        if other["id"] == keep_step_id:
            continue
        other_exec = exec_by_step.get(other["id"])
        if not other_exec or other_exec.get("status") != "current":
            continue
        other_events = events_by_exec.get(other_exec["id"], [])
        if _events_have_active_work(other_events):
            continue
        # Uno step con substep già fatti resta aperto (lavoro in parallelo).
        if any((event.get("payload") or {}).get("substep_id") for event in other_events):
            continue
        await ctx.db.update(
            "step_executions", {"status": "pending"}, filters=[("id", "eq." + other_exec["id"])]
        )
        await _broadcast_step(ctx, execution["id"], other, "pending")


async def start_step_timer(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    substep_id: str | None = None,
    substep_position: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    substeps = await _substeps_of(ctx, step)
    if substeps:
        from app.services import substep_ops

        return await substep_ops.start(
            ctx, execution=execution, steps=steps, step=step, substeps=substeps,
            substep_id=substep_id, substep_position=substep_position, source=source,
        )
    step_exec = await ensure_step_execution(ctx, execution["id"], step)
    if step_exec.get("status") in ("completed", "skipped"):
        raise OperationError(f'Lo step "{step["title"]}" è già {step_exec["status"]}.')
    state = await timer_state(ctx, step_exec["id"])

    if state["running"]:
        return {
            "ok": True,
            "already_running": True,
            "message": (
                f'Il timer di "{step["title"]}" è già attivo da '
                f'{human_duration(state["elapsed_seconds"])}.'
            ),
            "step": step,
            "elapsed_seconds": state["elapsed_seconds"],
            "started_at": state["started_at"],
            "target_time_seconds": step.get("target_time_seconds"),
            "timer_state": state,
        }

    if state["paused"]:
        return await resume_step_timer(
            ctx,
            execution_id=execution["id"],
            step_id=step["id"],
            source=source,
        )

    await _clear_other_ready_currents(ctx, execution, steps, keep_step_id=step["id"])

    # A previous run that was stopped but not completed (e.g. skip/revert edge
    # cases) must not keep accumulating time on a new start.
    if state["exists"] and state["last_event_type"] == "stopped":
        await _insert_timer_event(
            ctx,
            execution_id=execution["id"],
            step_execution_id=step_exec["id"],
            event_type="reset",
            payload={"previous_elapsed_seconds": state["elapsed_seconds"], "source": source},
        )

    started_at = iso()
    await _insert_timer_event(
        ctx,
        execution_id=execution["id"],
        step_execution_id=step_exec["id"],
        event_type="started",
        occurred_at=started_at,
        payload={
            "target_time_seconds": step.get("target_time_seconds"),
            "step_position": step["position"],
            "source": source,
        },
    )
    await ctx.db.update(
        "step_executions",
        {"status": "current", "started_at": started_at, "ended_at": None, "actual_duration_seconds": None},
        filters=[("id", "eq." + step_exec["id"])],
    )
    await _update_execution_current(ctx, execution["id"], step["id"])
    await _broadcast_step(ctx, execution["id"], step, "current")
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "timer_started",
            "execution_id": execution["id"],
            "step_id": step["id"],
            "step_position": step["position"],
            "started_at": started_at,
            "target_time_seconds": step.get("target_time_seconds"),
        },
    )
    return {
        "ok": True,
        "message": (
            f'Timer avviato per lo step {step["position"]} "{step["title"]}". '
            f'Tempo target: {human_duration(step.get("target_time_seconds"))}.'
        ),
        "step": step,
        "step_execution_id": step_exec["id"],
        "started_at": started_at,
        "target_time_seconds": step.get("target_time_seconds"),
        "elapsed_seconds": 0,
        "timer_state": {**state, "running": True, "paused": False, "elapsed_seconds": 0},
    }


async def pause_step_timer(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    substep_id: str | None = None,
    substep_position: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    substeps = await _substeps_of(ctx, step)
    if substeps:
        from app.services import substep_ops

        return await substep_ops.pause(
            ctx, execution=execution, steps=steps, step=step, substeps=substeps,
            substep_id=substep_id, substep_position=substep_position, source=source,
        )
    step_exec = await get_step_execution(ctx, execution["id"], step["id"])
    if not step_exec:
        raise OperationError(f'Lo step "{step["title"]}" non è ancora stato avviato.')
    state = await timer_state(ctx, step_exec["id"])
    if not state["running"]:
        if state["paused"]:
            return {
                "ok": True,
                "already_paused": True,
                "message": (
                    f'Il timer di "{step["title"]}" è già in pausa a '
                    f'{human_duration(state["elapsed_seconds"])}.'
                ),
                "step": step,
                "elapsed_seconds": state["elapsed_seconds"],
                "timer_state": state,
            }
        raise OperationError(f'Il timer di "{step["title"]}" non è attivo.')

    paused_at = iso()
    await _insert_timer_event(
        ctx,
        execution_id=execution["id"],
        step_execution_id=step_exec["id"],
        event_type="paused",
        occurred_at=paused_at,
        payload={"elapsed_seconds": state["elapsed_seconds"], "source": source},
    )
    await ctx.db.update(
        "step_executions",
        {"status": "current", "ended_at": None},
        filters=[("id", "eq." + step_exec["id"])],
    )
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "timer_paused",
            "execution_id": execution["id"],
            "step_id": step["id"],
            "step_position": step["position"],
            "elapsed_seconds": state["elapsed_seconds"],
            "paused_at": paused_at,
        },
    )
    return {
        "ok": True,
        "message": (
            f'Timer dello step {step["position"]} "{step["title"]}" in pausa a '
            f'{human_duration(state["elapsed_seconds"])}. Lo step resta in corso.'
        ),
        "step": step,
        "elapsed_seconds": state["elapsed_seconds"],
        "paused_at": paused_at,
        "timer_state": {**state, "running": False, "paused": True},
    }


async def resume_step_timer(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    substep_id: str | None = None,
    substep_position: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    substeps = await _substeps_of(ctx, step)
    if substeps:
        from app.services import substep_ops

        return await substep_ops.resume(
            ctx, execution=execution, steps=steps, step=step, substeps=substeps,
            substep_id=substep_id, substep_position=substep_position, source=source,
        )
    step_exec = await ensure_step_execution(ctx, execution["id"], step)
    if step_exec.get("status") in ("completed", "skipped"):
        raise OperationError(f'Lo step "{step["title"]}" è già {step_exec["status"]}.')
    state = await timer_state(ctx, step_exec["id"])
    if state["running"]:
        return {
            "ok": True,
            "already_running": True,
            "message": (
                f'Il timer di "{step["title"]}" è già attivo da '
                f'{human_duration(state["elapsed_seconds"])}.'
            ),
            "step": step,
            "timer_state": state,
        }
    if not state["paused"]:
        return await start_step_timer(
            ctx,
            execution_id=execution["id"],
            step_id=step["id"],
            source=source,
        )

    await _clear_other_ready_currents(ctx, execution, steps, keep_step_id=step["id"])
    resumed_at = iso()
    await _insert_timer_event(
        ctx,
        execution_id=execution["id"],
        step_execution_id=step_exec["id"],
        event_type="resumed",
        occurred_at=resumed_at,
        payload={"elapsed_seconds": state["elapsed_seconds"], "source": source},
    )
    await ctx.db.update(
        "step_executions",
        {"status": "current", "started_at": resumed_at, "ended_at": None},
        filters=[("id", "eq." + step_exec["id"])],
    )
    await _update_execution_current(ctx, execution["id"], step["id"])
    await _broadcast_step(ctx, execution["id"], step, "current")
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "timer_resumed",
            "execution_id": execution["id"],
            "step_id": step["id"],
            "step_position": step["position"],
            "elapsed_seconds": state["elapsed_seconds"],
            "resumed_at": resumed_at,
        },
    )
    return {
        "ok": True,
        "message": (
            f'Timer dello step {step["position"]} "{step["title"]}" ripreso da '
            f'{human_duration(state["elapsed_seconds"])}.'
        ),
        "step": step,
        "elapsed_seconds": state["elapsed_seconds"],
        "timer_state": {**state, "running": True, "paused": False},
    }


async def reset_step_timer(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    substep_id: str | None = None,
    substep_position: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    substeps = await _substeps_of(ctx, step)
    if substeps:
        from app.services import substep_ops

        return await substep_ops.reset(
            ctx, execution=execution, steps=steps, step=step, substeps=substeps,
            substep_id=substep_id, substep_position=substep_position, source=source,
        )
    step_exec = await ensure_step_execution(ctx, execution["id"], step)
    if step_exec.get("status") in ("completed", "skipped"):
        raise OperationError(f'Lo step "{step["title"]}" è già {step_exec["status"]}.')
    state = await timer_state(ctx, step_exec["id"])
    reset_at = iso()
    # The live R04 schema constrains timer_events.event_type to
    # started/paused/resumed/stopped. The reset marker keeps compatibility.
    if state["running"]:
        await _insert_timer_event(
            ctx,
            execution_id=execution["id"],
            step_execution_id=step_exec["id"],
            event_type="started",
            occurred_at=reset_at,
            payload={
                "reset": True,
                "previous_elapsed_seconds": state["elapsed_seconds"],
                "source": source,
            },
        )
    elif state["paused"]:
        await _insert_timer_event(
            ctx,
            execution_id=execution["id"],
            step_execution_id=step_exec["id"],
            event_type="paused",
            occurred_at=reset_at,
            payload={
                "reset": True,
                "previous_elapsed_seconds": state["elapsed_seconds"],
                "source": source,
            },
        )
    await ctx.db.update(
        "step_executions",
        {
            "status": "current",
            "started_at": reset_at if state["running"] else None,
            "ended_at": None,
            "actual_duration_seconds": None,
        },
        filters=[("id", "eq." + step_exec["id"])],
    )
    await _update_execution_current(ctx, execution["id"], step["id"])
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "timer_reset",
            "execution_id": execution["id"],
            "step_id": step["id"],
            "step_position": step["position"],
            "running": state["running"],
            "paused": state["paused"],
            "previous_elapsed_seconds": state["elapsed_seconds"],
            "reset_at": reset_at,
        },
    )
    await _broadcast_step(ctx, execution["id"], step, "current")
    if state["paused"]:
        mode = "in pausa"
    elif state["running"]:
        mode = "ripartito da zero"
    else:
        mode = "a zero"
    return {
        "ok": True,
        "message": (
            f'Timer dello step {step["position"]} "{step["title"]}" azzerato e {mode}. '
            "Lo step resta in corso e non è stato completato."
        ),
        "step": step,
        "elapsed_seconds": 0,
        "running": state["running"],
        "paused": state["paused"],
        "timer_state": {
            **state,
            "running": state["running"],
            "paused": state["paused"],
            "elapsed_seconds": 0,
            "base_elapsed_seconds": 0,
        },
    }


async def adjust_step_timer(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    delta_seconds: int | None = None,
    set_elapsed_seconds: int | None = None,
    reason: str | None = None,
    substep_id: str | None = None,
    substep_position: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    substeps = await _substeps_of(ctx, step)
    if substeps:
        from app.services import substep_ops

        return await substep_ops.adjust(
            ctx, execution=execution, steps=steps, step=step, substeps=substeps,
            substep_id=substep_id, substep_position=substep_position,
            delta_seconds=delta_seconds, set_elapsed_seconds=set_elapsed_seconds,
            reason=reason, source=source,
        )
    step_exec = await get_step_execution(ctx, execution["id"], step["id"])
    if not step_exec:
        raise OperationError(f'Avvia prima il timer dello step "{step["title"]}".')
    state = await timer_state(ctx, step_exec["id"])
    if not state["exists"] or (not state["running"] and not state["paused"]):
        raise OperationError(f'Il timer di "{step["title"]}" non è attivo.')

    current = state["elapsed_seconds"]
    if set_elapsed_seconds is not None:
        target = max(0, int(set_elapsed_seconds))
        delta = target - current
    else:
        delta = int(delta_seconds or 0)
    if delta == 0:
        return {
            "ok": True,
            "message": f'Nessuna modifica: il timer è già a {human_duration(current)}.',
            "step": step,
            "elapsed_seconds": current,
            "timer_state": state,
        }

    new_elapsed = max(0, current + delta)
    actual_delta = new_elapsed - current
    adjusted_at = iso()
    await _insert_timer_event(
        ctx,
        execution_id=execution["id"],
        step_execution_id=step_exec["id"],
        # See reset_step_timer: use an allowed event type plus a payload marker.
        event_type="resumed" if state["running"] else "paused",
        occurred_at=adjusted_at,
        payload={
            "adjust_delta_seconds": actual_delta,
            "delta_seconds": actual_delta,
            "previous_elapsed_seconds": current,
            "reason": reason or "",
            "source": source,
        },
    )
    if state["running"]:
        await ctx.db.update(
            "step_executions",
            {"status": "current", "started_at": adjusted_at, "ended_at": None},
            filters=[("id", "eq." + step_exec["id"])],
        )
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "timer_adjusted",
            "execution_id": execution["id"],
            "step_id": step["id"],
            "step_position": step["position"],
            "elapsed_seconds": new_elapsed,
            "delta_seconds": actual_delta,
            "adjusted_at": adjusted_at,
        },
    )
    direction = "aumentato" if actual_delta > 0 else "ridotto"
    return {
        "ok": True,
        "message": (
            f'Timer dello step {step["position"]} "{step["title"]}" {direction} di '
            f'{human_duration(abs(actual_delta))}: ora è a {human_duration(new_elapsed)}.'
        ),
        "step": step,
        "elapsed_seconds": new_elapsed,
        "delta_seconds": actual_delta,
        "timer_state": {**state, "elapsed_seconds": new_elapsed},
    }


async def _advance_execution(
    ctx: AppContext,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    from_position: int,
) -> dict[str, Any] | None:
    step_execs = await ctx.db.select(
        "step_executions",
        filters=[("execution_id", "eq." + execution["id"])],
        order="created_at.asc",
    )
    exec_by_step = {row["step_id"]: row for row in step_execs}
    statuses: dict[str, str] = {
        step["id"]: (exec_by_step.get(step["id"]) or {}).get("status") or "pending"
        for step in steps
    }

    candidates = [
        step
        for step in steps
        if int(step["position"]) > int(from_position)
        and statuses.get(step["id"]) not in ("completed", "skipped")
    ]
    if not candidates:
        candidates = [
            step
            for step in steps
            if statuses.get(step["id"]) not in ("completed", "skipped")
        ]

    if not candidates:
        await ctx.db.update(
            "executions",
            {"status": "completed", "completed_at": iso(), "agent_state": "idle"},
            filters=[("id", "eq." + execution["id"])],
        )
        await ctx.hub.broadcast(
            execution["id"],
            {"type": "execution_completed", "execution_id": execution["id"], "at": iso()},
        )
        return None

    # Preferisci uno step le cui dipendenze (steps.depends_on) sono già chiuse:
    # è quello che la ricetta permette davvero di iniziare adesso.
    position_status = {
        int(step["position"]): statuses.get(step["id"]) for step in steps
    }

    def deps_ready(step: dict[str, Any]) -> bool:
        deps = step.get("depends_on")
        if deps is None:
            deps = [int(step["position"]) - 1] if int(step["position"]) > 1 else []
        return all(
            position_status.get(int(dep)) in ("completed", "skipped", None) for dep in deps
        )

    ready = [step for step in candidates if deps_ready(step)]
    next_step = min(ready or candidates, key=lambda item: int(item["position"]))
    next_exec = exec_by_step.get(next_step["id"]) or await ensure_step_execution(
        ctx, execution["id"], next_step
    )
    if next_exec.get("status") != "current":
        await ctx.db.update(
            "step_executions",
            {"status": "current", "started_at": None, "ended_at": None},
            filters=[("id", "eq." + next_exec["id"])],
        )
        await _broadcast_step(ctx, execution["id"], next_step, "current")
    await _update_execution_current(ctx, execution["id"], next_step["id"])
    return next_step


async def stop_step_timer(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    notes: str | None = None,
    substep_id: str | None = None,
    substep_position: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    substeps = await _substeps_of(ctx, step)
    if substeps:
        from app.services import substep_ops

        return await substep_ops.stop(
            ctx, execution=execution, steps=steps, step=step, substeps=substeps,
            substep_id=substep_id, substep_position=substep_position,
            notes=notes, source=source,
        )
    step_exec = await get_step_execution(ctx, execution["id"], step["id"])
    if not step_exec:
        raise OperationError(f'Lo step "{step["title"]}" non è ancora stato avviato.')
    if step_exec.get("status") in ("completed", "skipped"):
        raise OperationError(f'Lo step "{step["title"]}" è già {step_exec["status"]}.')
    state = await timer_state(ctx, step_exec["id"])
    if not state["exists"]:
        raise OperationError(f'Il timer di "{step["title"]}" non è attivo.')

    duration = state["elapsed_seconds"]
    ended_at = iso()
    await _insert_timer_event(
        ctx,
        execution_id=execution["id"],
        step_execution_id=step_exec["id"],
        event_type="stopped",
        occurred_at=ended_at,
        payload={"duration_seconds": duration, "source": source, "was_paused": state["paused"]},
    )
    payload: dict[str, Any] = {
        "status": "completed",
        "ended_at": ended_at,
        "actual_duration_seconds": duration,
    }
    if notes:
        payload["notes"] = notes
    await ctx.db.update("step_executions", payload, filters=[("id", "eq." + step_exec["id"])])
    await _broadcast_step(ctx, execution["id"], step, "completed")
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "timer_stopped",
            "execution_id": execution["id"],
            "step_id": step["id"],
            "step_position": step["position"],
            "duration_seconds": duration,
            "ended_at": ended_at,
        },
    )

    next_step = await _advance_execution(ctx, execution, steps, step["position"])
    next_label = f' Prossimo step: {next_step["position"]}. {next_step["title"]}.' if next_step else " Esecuzione completata."
    return {
        "ok": True,
        "message": (
            f'Step {step["position"]} "{step["title"]}" completato in {human_duration(duration)}.'
            + next_label
        ),
        "step": step,
        "duration_seconds": duration,
        "next_step": next_step,
        "execution_completed": next_step is None,
    }


async def complete_step(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    actual_duration_seconds: int | None = None,
    notes: str | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    substeps = await _substeps_of(ctx, step)
    if substeps:
        from app.services import substep_ops

        return await substep_ops.complete_step(
            ctx, execution=execution, steps=steps, step=step, substeps=substeps,
            actual_duration_seconds=actual_duration_seconds, notes=notes, source=source,
        )
    step_exec = await ensure_step_execution(ctx, execution["id"], step)
    if step_exec.get("status") in ("completed", "skipped"):
        raise OperationError(f'Lo step "{step["title"]}" è già {step_exec["status"]}.')
    state = await timer_state(ctx, step_exec["id"])
    if state["exists"] and (state["running"] or state["paused"] or state["elapsed_seconds"] > 0):
        return await stop_step_timer(
            ctx,
            execution_id=execution["id"],
            step_id=step["id"],
            notes=notes,
            source=source,
        )

    duration = actual_duration_seconds
    if duration is None:
        duration = int(step.get("target_time_seconds") or 0)

    payload: dict[str, Any] = {
        "status": "completed",
        "ended_at": iso(),
        "actual_duration_seconds": int(duration or 0),
    }
    if notes:
        payload["notes"] = notes
    await ctx.db.update("step_executions", payload, filters=[("id", "eq." + step_exec["id"])])
    await _broadcast_step(ctx, execution["id"], step, "completed")
    next_step = await _advance_execution(ctx, execution, steps, step["position"])
    next_label = f' Prossimo step: {next_step["position"]}. {next_step["title"]}.' if next_step else " Esecuzione completata."
    return {
        "ok": True,
        "message": (
            f'Step {step["position"]} "{step["title"]}" segnato come completato '
            f'({human_duration(duration)}).' + next_label
        ),
        "step": step,
        "duration_seconds": duration,
        "next_step": next_step,
        "execution_completed": next_step is None,
    }


async def skip_step(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    reason: str | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    step_exec = await ensure_step_execution(ctx, execution["id"], step)
    if step_exec.get("status") in ("completed", "skipped"):
        raise OperationError(f'Lo step "{step["title"]}" è già {step_exec["status"]}.')
    state = await timer_state(ctx, step_exec["id"])
    substeps = await _substeps_of(ctx, step)
    if substeps:
        from app.services import substep_ops

        measured = await substep_ops.close_active_for_skip(
            ctx,
            execution=execution,
            step=step,
            step_exec=step_exec,
            substeps=substeps,
            source=source,
        )
        state = {**state, "exists": measured > 0, "elapsed_seconds": measured}
    ended_at = iso()
    if state["exists"] and not substeps:
        await _insert_timer_event(
            ctx,
            execution_id=execution["id"],
            step_execution_id=step_exec["id"],
            event_type="stopped",
            occurred_at=ended_at,
            payload={"duration_seconds": state["elapsed_seconds"], "skipped": True, "source": source},
        )
    payload: dict[str, Any] = {
        "status": "skipped",
        "ended_at": ended_at,
        "actual_duration_seconds": state["elapsed_seconds"] if state["exists"] else 0,
    }
    if reason:
        existing = step_exec.get("notes") or ""
        payload["notes"] = f"{existing} | SKIP: {reason}".strip(" |")
    await ctx.db.update("step_executions", payload, filters=[("id", "eq." + step_exec["id"])])
    await _broadcast_step(ctx, execution["id"], step, "skipped")
    next_step = await _advance_execution(ctx, execution, steps, step["position"])
    next_label = f' Prossimo step: {next_step["position"]}. {next_step["title"]}.' if next_step else " Esecuzione completata."
    return {
        "ok": True,
        "message": f'Step {step["position"]} "{step["title"]}" saltato.' + next_label,
        "step": step,
        "next_step": next_step,
        "execution_completed": next_step is None,
    }


async def set_current_step(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    target_exec = await ensure_step_execution(ctx, execution["id"], step)
    if target_exec.get("status") in ("completed", "skipped"):
        raise OperationError(f'Lo step "{step["title"]}" è già {target_exec["status"]}.')
    await _clear_other_ready_currents(ctx, execution, steps, keep_step_id=step["id"])
    if target_exec.get("status") != "current":
        await ctx.db.update(
            "step_executions",
            {"status": "current", "started_at": None, "ended_at": None},
            filters=[("id", "eq." + target_exec["id"])],
        )
    await _update_execution_current(ctx, execution["id"], step["id"])
    await _broadcast_step(ctx, execution["id"], step, "current")
    return {
        "ok": True,
        "message": f'Ora lo step corrente è {step["position"]}. "{step["title"]}".',
        "step": step,
    }


async def revert_to_previous_step(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    if step_id or step_position is not None or step_title:
        anchor = await resolve_step(
            ctx,
            execution,
            steps,
            step_id=step_id,
            step_position=step_position,
            step_title=step_title,
        )
    else:
        anchor = next(
            (step for step in steps if step["id"] == execution.get("current_step_id")),
            steps[0] if steps else None,
        )
    if not anchor:
        raise OperationError("Nessuno step corrente da ripristinare.")
    previous = next(
        (
            step
            for step in sorted(steps, key=lambda item: int(item["position"]), reverse=True)
            if int(step["position"]) < int(anchor["position"])
        ),
        None,
    )
    if not previous:
        raise OperationError(f'Lo step {anchor["position"]} è il primo: non c\'è uno step precedente.')

    anchor_exec = await ensure_step_execution(ctx, execution["id"], anchor)
    previous_exec = await ensure_step_execution(ctx, execution["id"], previous)
    for step_exec in (anchor_exec, previous_exec):
        await ctx.db.delete("timer_events", filters=[("step_execution_id", "eq." + step_exec["id"])])

    await ctx.db.update(
        "step_executions",
        {
            "status": "pending",
            "started_at": None,
            "ended_at": None,
            "actual_duration_seconds": None,
        },
        filters=[("id", "eq." + anchor_exec["id"])],
    )
    await ctx.db.update(
        "step_executions",
        {
            "status": "current",
            "started_at": None,
            "ended_at": None,
            "actual_duration_seconds": None,
        },
        filters=[("id", "eq." + previous_exec["id"])],
    )
    await _update_execution_current(ctx, execution["id"], previous["id"])
    await _broadcast_step(ctx, execution["id"], anchor, "pending")
    await _broadcast_step(ctx, execution["id"], previous, "current")
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "execution_reverted",
            "execution_id": execution["id"],
            "from_step": {"position": anchor["position"], "title": anchor["title"]},
            "to_step": {"position": previous["position"], "title": previous["title"]},
        },
    )
    return {
        "ok": True,
        "message": (
            f'Tornato allo step {previous["position"]} "{previous["title"]}". '
            f'Lo step {anchor["position"]} "{anchor["title"]}" è di nuovo in attesa.'
        ),
        "from_step": anchor,
        "to_step": previous,
    }


async def restart_execution(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    new_lotto: str | None = None,
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    if not steps:
        raise OperationError("La ricetta non ha step da riavviare.")

    await ctx.db.delete("timer_events", filters=[("execution_id", "eq." + execution["id"])])
    for step in steps:
        step_exec = await ensure_step_execution(ctx, execution["id"], step)
        await ctx.db.update(
            "step_executions",
            {
                "status": "pending",
                "started_at": None,
                "ended_at": None,
                "actual_duration_seconds": None,
                "notes": None,
            },
            filters=[("id", "eq." + step_exec["id"])],
        )

    first = steps[0]
    update: dict[str, Any] = {
        "current_step_id": first["id"],
        "status": "active",
        "agent_state": "idle",
        "started_at": iso(),
        "completed_at": None,
    }
    if new_lotto:
        update["lotto"] = new_lotto
    await ctx.db.update("executions", update, filters=[("id", "eq." + execution["id"])])
    await _broadcast_step(ctx, execution["id"], first, "current")
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "execution_restarted",
            "execution_id": execution["id"],
            "lotto": new_lotto or execution.get("lotto"),
            "first_step": {"position": first["position"], "title": first["title"]},
        },
    )
    return {
        "ok": True,
        "message": (
            f'Esecuzione riavviata da zero: step 1 "{first["title"]}" pronto. '
            + (f'Nuovo lotto: {new_lotto}.' if new_lotto else "")
        ),
        "first_step": first,
        "lotto": new_lotto or execution.get("lotto"),
    }


async def add_step_note(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    note: str,
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    step_exec = await ensure_step_execution(ctx, execution["id"], step)
    existing = (step_exec.get("notes") or "").strip()
    stamped = f"[{utcnow().strftime('%H:%M')}] {note.strip()}"
    new_note = f"{existing} | {stamped}" if existing else stamped
    await ctx.db.update(
        "step_executions", {"notes": new_note}, filters=[("id", "eq." + step_exec["id"])]
    )
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "step_note_added",
            "execution_id": execution["id"],
            "step_id": step["id"],
            "note": stamped,
        },
    )
    return {
        "ok": True,
        "message": f'Nota aggiunta allo step {step["position"]} "{step["title"]}": {note.strip()}',
        "step": step,
        "notes": new_note,
    }


async def set_step_target_time(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    step_id: str | None = None,
    step_position: int | None = None,
    step_title: str | None = None,
    target_time_seconds: int,
) -> dict[str, Any]:
    if target_time_seconds <= 0:
        raise OperationError("Il tempo target deve essere maggiore di zero.")
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step = await resolve_step(
        ctx,
        execution,
        steps,
        step_id=step_id,
        step_position=step_position,
        step_title=step_title,
    )
    substeps = await _substeps_of(ctx, step)
    if substeps:
        # Tempo step = somma substep: il nuovo target viene ripartito sui substep
        # in proporzione ai loro tempi base (uomo e macchina inclusi).
        from app.services.bundle import substep_times

        bases = [substep_times(sub)["base"] for sub in substeps]
        current_total = sum(base["total_seconds"] for base in bases) or len(substeps)
        factor = int(target_time_seconds) / current_total
        assigned = 0
        for index, (sub, base) in enumerate(zip(substeps, bases)):
            if index == len(substeps) - 1:
                new_total = int(target_time_seconds) - assigned
            else:
                new_total = int(round((base["total_seconds"] or 1) * factor))
                assigned += new_total
            update: dict[str, Any] = {"ideal_time_seconds": max(0, new_total)}
            if "human_time_seconds" in sub:
                update["human_time_seconds"] = min(
                    update["ideal_time_seconds"], int(round(base["human_seconds"] * factor))
                )
                update["machine_time_seconds"] = min(
                    update["ideal_time_seconds"], int(round(base["machine_seconds"] * factor))
                )
            await ctx.db.update("substeps", update, filters=[("id", "eq." + str(sub["id"]))])
    await ctx.db.update(
        "steps",
        {"target_time_seconds": int(target_time_seconds)},
        filters=[("id", "eq." + step["id"])],
    )
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "step_target_updated",
            "execution_id": execution["id"],
            "step_id": step["id"],
            "target_time_seconds": int(target_time_seconds),
        },
    )
    return {
        "ok": True,
        "message": (
            f'Target dello step {step["position"]} "{step["title"]}" aggiornato a '
            f'{human_duration(target_time_seconds)}'
            + (
                f", ripartito in proporzione sui {len(substeps)} substep."
                if substeps
                else "."
            )
        ),
        "step": {**step, "target_time_seconds": int(target_time_seconds)},
    }


async def scale_recipe_quantities(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    recipe_id: str | None = None,
    target_portions: float | None = None,
    target_yield_g: float | None = None,
    scale_factor: float | None = None,
) -> dict[str, Any]:
    if not recipe_id:
        execution = await load_execution(ctx, execution_id)
        recipe_id = execution["recipe_id"]
    recipe = await ctx.db.first("recipes", filters=[("id", "eq." + recipe_id)])
    if not recipe:
        raise NotFoundError("Ricetta non trovata")
    ingredients = await ctx.db.select(
        "ingredients", filters=[("recipe_id", "eq." + recipe_id)], order="quantity_g.desc"
    )
    default_yield = float(recipe.get("default_yield_g") or 0)
    portion = float(recipe.get("default_portion_g") or 0)

    if target_portions is not None:
        if target_portions <= 0:
            raise OperationError("Il numero di porzioni deve essere maggiore di zero.")
        if not portion:
            raise OperationError("La ricetta non ha un peso porzione configurato.")
        scaled_yield = target_portions * portion
        portions = target_portions
    elif target_yield_g is not None:
        if target_yield_g <= 0:
            raise OperationError("Il peso target deve essere maggiore di zero.")
        scaled_yield = target_yield_g
        portions = scaled_yield / portion if portion else None
    elif scale_factor is not None:
        if scale_factor <= 0:
            raise OperationError("Il fattore di scala deve essere maggiore di zero.")
        scaled_yield = default_yield * scale_factor
        portions = scaled_yield / portion if portion else None
    else:
        raise OperationError("Indica porzioni, peso target o fattore di scala.")

    factor = scaled_yield / default_yield if default_yield else 0
    scaled = [
        {
            "name": item["name"],
            "quantity_g": round(float(item.get("quantity_g") or 0) * factor, 2),
            "original_quantity_g": item.get("quantity_g"),
            "percentage": item.get("percentage"),
        }
        for item in ingredients
    ]
    if portions:
        portions_text = (
            f"{portions:.0f}" if float(portions).is_integer() else f"{portions:.1f}"
        )
        message = f"Scalato per {portions_text} porzioni ({scaled_yield:.0f} g, fattore {factor:.2f})."
    else:
        message = f"Ricetta scalata ({scaled_yield:.0f} g, fattore {factor:.2f})."
    return {
        "ok": True,
        "message": message,
        "recipe": {
            "code": recipe.get("cooki_recipe_id"),
            "name": recipe.get("name"),
            "default_yield_g": default_yield,
            "portion_g": portion,
        },
        "target_yield_g": round(scaled_yield, 2),
        "target_portions": round(portions, 2) if portions else None,
        "scale_factor": round(factor, 4),
        "ingredients": scaled,
    }


async def save_recipe_version(
    ctx: AppContext,
    *,
    execution_id: str | None = None,
    version_label: str | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    steps = await load_steps(ctx, execution["recipe_id"])
    step_execs = await ctx.db.select(
        "step_executions", filters=[("execution_id", "eq." + execution["id"])]
    )
    exec_by_step = {row["step_id"]: row for row in step_execs}
    versions = await ctx.db.select(
        "recipe_versions",
        filters=[("recipe_id", "eq." + execution["recipe_id"])],
        order="created_at.desc",
    )
    label = version_label or f"v{len(versions) + 1}-{utcnow().strftime('%Y%m%d-%H%M')}"

    verbose_lines: list[str] = []
    synthetic_lines: list[str] = []
    normalized_steps: list[dict[str, Any]] = []
    for step in steps:
        step_exec = exec_by_step.get(step["id"], {})
        actual = step_exec.get("actual_duration_seconds")
        timer = actual if actual is not None else step.get("target_time_seconds")
        verbose_lines.append(
            f'Step {step["position"]} - {step["title"]} ({human_duration(timer)}): '
            f'{step.get("description_verbose") or ""}'
        )
        synthetic_lines.append(
            f'{step["position"]}. {step["title"]} ({human_duration(timer)}): '
            f'{step.get("description_synthetic") or ""}'
        )
        from app.services.bundle import substep_times

        substeps = await _substeps_of(ctx, step)
        normalized_steps.append(
            {
                "step_id": step["id"],
                "position": step["position"],
                "target_time_seconds": step.get("target_time_seconds"),
                "actual_duration_seconds": actual,
                "status": step_exec.get("status", "pending"),
                "substeps": [
                    {
                        "substep_id": sub["id"],
                        "position": sub["position"],
                        "description": sub.get("description"),
                        **{f"base_{k}": v for k, v in substep_times(sub)["base"].items()},
                        "average": substep_times(sub)["average"],
                    }
                    for sub in substeps
                ],
            }
        )

    payload = {
        "recipe_id": execution["recipe_id"],
        "version_label": label,
        "verbose_content": "\n\n".join(verbose_lines),
        "synthetic_content": "\n".join(synthetic_lines),
        "normalized_json": {
            "generated_from_execution": execution["id"],
            "requested_source": source,
            "lotto": execution.get("lotto"),
            "batch_size_total": execution.get("batch_size_total"),
            "steps": normalized_steps,
        },
        # The existing Supabase schema constrains source to 'cooki' and
        # approval_status to approved/rejected/proposed. The real origin is kept
        # in normalized_json.requested_source for traceability.
        "source": "cooki",
        "approval_status": "proposed",
        "is_active": True,
    }
    await ctx.db.update(
        "recipe_versions",
        {"is_active": False},
        filters=[("recipe_id", "eq." + execution["recipe_id"]), ("is_active", "eq.true")],
    )
    rows = await ctx.db.insert("recipe_versions", payload)
    version = rows[0]
    await ctx.db.update(
        "executions", {"recipe_version_id": version["id"]}, filters=[("id", "eq." + execution["id"])]
    )
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "recipe_version_saved",
            "execution_id": execution["id"],
            "version_id": version["id"],
            "version_label": label,
        },
    )
    return {
        "ok": True,
        "message": (
            f'Nuova versione "{label}" salvata con i tempi reali dell\'esecuzione '
            "(stato: proposta, in attesa di approvazione)."
        ),
        "version": version,
        "step_count": len(steps),
    }


async def update_recipe_averages(
    ctx: AppContext,
    *,
    recipe_id: str | None = None,
    execution_id: str | None = None,
    apply_to_targets: bool = False,
) -> dict[str, Any]:
    """Medie dei tempi reali.

    * Substep: la media (totale, uomo, macchina) si aggiorna da sola a ogni
      substep fermato; qui viene riepilogata.
    * Step con substep: media step = somma delle medie dei substep (o del tempo
      base per i substep senza campioni).
    * Step senza substep: media delle durate reali delle esecuzioni (come prima).
    * apply_to_targets: le medie diventano i nuovi tempi base dei substep e il
      target di ogni step torna a essere la somma dei suoi substep.
    """

    from app.services.bundle import substep_times

    if not recipe_id:
        execution = await load_execution(ctx, execution_id)
        recipe_id = execution["recipe_id"]
    executions = await ctx.db.select("executions", columns="id", filters=[("recipe_id", "eq." + recipe_id)])
    execution_ids = [row["id"] for row in executions]
    if not execution_ids:
        raise OperationError("Nessuna esecuzione disponibile per calcolare le medie")

    steps = await ctx.db.select("steps", filters=[("recipe_id", "eq." + recipe_id)], order="position.asc")
    step_by_id = {step["id"]: step for step in steps}
    all_substeps: list[dict[str, Any]] = []
    if steps:
        all_substeps = await ctx.db.select(
            "substeps",
            filters=[("step_id", "in.(" + ",".join(step["id"] for step in steps) + ")")],
            order="position.asc",
        )
    substeps_by_step: dict[str, list[dict[str, Any]]] = {}
    for sub in all_substeps:
        substeps_by_step.setdefault(sub["step_id"], []).append(sub)

    step_execs = await ctx.db.select(
        "step_executions",
        columns="step_id,actual_duration_seconds,status",
        filters=[("execution_id", "in.(" + ",".join(execution_ids) + ")")],
    )
    grouped: dict[str, list[int]] = {}
    for row in step_execs:
        if row.get("status") == "completed" and row.get("actual_duration_seconds") is not None:
            grouped.setdefault(row["step_id"], []).append(int(row["actual_duration_seconds"]))

    rows_to_insert: list[dict[str, Any]] = []
    substep_details: list[dict[str, Any]] = []
    for step in steps:
        subs = substeps_by_step.get(step["id"], [])
        if subs:
            times = [substep_times(sub) for sub in subs]
            sampled = [t for t in times if t["average"]]
            if not sampled:
                continue
            total = sum(t["estimate"]["total_seconds"] for t in times)
            rows_to_insert.append(
                {
                    "recipe_id": recipe_id,
                    "step_id": step["id"],
                    "average_duration_seconds": total,
                    "sample_count": min(t["average"]["samples"] for t in sampled),
                }
            )
            for sub, t in zip(subs, times):
                if t["average"]:
                    substep_details.append(
                        {
                            "step_position": step["position"],
                            "substep_position": sub["position"],
                            "description": sub.get("description"),
                            "average_total_seconds": t["average"]["total_seconds"],
                            "average_human_seconds": t["average"]["human_seconds"],
                            "average_machine_seconds": t["average"]["machine_seconds"],
                            "samples": t["average"]["samples"],
                        }
                    )
        elif step["id"] in grouped:
            samples = grouped[step["id"]]
            rows_to_insert.append(
                {
                    "recipe_id": recipe_id,
                    "step_id": step["id"],
                    "average_duration_seconds": round(sum(samples) / len(samples)),
                    "sample_count": len(samples),
                }
            )
    if not rows_to_insert:
        raise OperationError(
            "Non ci sono ancora tempi reali: avvia e ferma almeno un substep per creare le medie"
        )

    await ctx.db.delete("recipe_step_averages", filters=[("recipe_id", "eq." + recipe_id)])
    inserted = await ctx.db.insert("recipe_step_averages", rows_to_insert)

    if apply_to_targets:
        for step in steps:
            subs = substeps_by_step.get(step["id"], [])
            if subs:
                new_total = 0
                for sub in subs:
                    average = substep_times(sub)["average"]
                    if average:
                        await ctx.db.update(
                            "substeps",
                            {
                                "ideal_time_seconds": int(average["total_seconds"]),
                                "human_time_seconds": int(average["human_seconds"]),
                                "machine_time_seconds": int(average["machine_seconds"]),
                            },
                            filters=[("id", "eq." + str(sub["id"]))],
                        )
                        new_total += int(average["total_seconds"])
                    else:
                        new_total += int(sub.get("ideal_time_seconds") or 0)
                await ctx.db.update(
                    "steps",
                    {"target_time_seconds": new_total},
                    filters=[("id", "eq." + step["id"])],
                )
            else:
                row = next((r for r in rows_to_insert if r["step_id"] == step["id"]), None)
                if row:
                    await ctx.db.update(
                        "steps",
                        {"target_time_seconds": row["average_duration_seconds"]},
                        filters=[("id", "eq." + step["id"])],
                    )

    details = []
    for row in rows_to_insert:
        step = step_by_id.get(row["step_id"], {})
        details.append(
            {
                "step_id": row["step_id"],
                "position": step.get("position"),
                "title": step.get("title"),
                "average_seconds": row["average_duration_seconds"],
                "samples": row["sample_count"],
            }
        )
    await ctx.hub.broadcast(
        (execution_id or (await load_execution(ctx, None))["id"]),
        {"type": "averages_updated", "recipe_id": recipe_id, "count": len(inserted)},
    )
    return {
        "ok": True,
        "message": (
            f"Medie aggiornate per {len(inserted)} step ({len(substep_details)} substep con tempi reali)"
            + (
                ": i tempi base dei substep ora sono le medie e il totale di ogni step è la loro somma."
                if apply_to_targets
                else "."
            )
        ),
        "averages": details,
        "substep_averages": substep_details,
    }


async def sync_execution_to_sheets(
    ctx: AppContext, *, execution_id: str | None = None
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    bundle = await build_execution_bundle(ctx, execution["id"], include_messages=False)
    from app.services.sheets import sync_bundle_to_sheets

    result = await sync_bundle_to_sheets(ctx.settings, bundle)
    rows = await ctx.db.insert(
        "sheets_sync_runs",
        {
            "execution_id": execution["id"],
            "status": result["status"],
            "spreadsheet_id": result.get("spreadsheet_id"),
            "range": result.get("range"),
            "error": result.get("error"),
            "synced_at": iso(),
        },
    )
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": "sheet_sync_completed",
            "execution_id": execution["id"],
            "status": result["status"],
            "detail": result.get("message"),
            "synced_at": iso(),
        },
    )
    run = rows[0] if rows else None
    return {
        "ok": result["status"] in ("ok", "simulated"),
        "status": result["status"],
        "message": result["message"],
        "run": run,
    }


async def reset_demo_execution(
    ctx: AppContext, *, execution_id: str | None = None
) -> dict[str, Any]:
    execution = await load_execution(ctx, execution_id)
    recipe = await ctx.db.first("recipes", filters=[("id", "eq." + execution["recipe_id"])])
    steps = await load_steps(ctx, execution["recipe_id"])
    historic = {
        1: (3540, "Pesatura 176,15 kg completata"),
        2: (2280, "Riso nero cotto in pressione 18 min"),
        3: (2640, "Lenticchie cotte in parallelo in doppia brasiera 50+50 L"),
    }
    current_position = 4

    for step in steps:
        step_exec = await ensure_step_execution(ctx, execution["id"], step)
        position = int(step["position"])
        if position in historic:
            duration, notes = historic[position]
            await ctx.db.update(
                "step_executions",
                {
                    "status": "completed",
                    "started_at": None,
                    "ended_at": iso(),
                    "actual_duration_seconds": duration,
                    "notes": notes,
                },
                filters=[("id", "eq." + step_exec["id"])],
            )
        elif position == current_position:
            await ctx.db.update(
                "step_executions",
                {
                    "status": "current",
                    "started_at": None,
                    "ended_at": None,
                    "actual_duration_seconds": None,
                    "notes": None,
                },
                filters=[("id", "eq." + step_exec["id"])],
            )
        else:
            await ctx.db.update(
                "step_executions",
                {
                    "status": "pending",
                    "started_at": None,
                    "ended_at": None,
                    "actual_duration_seconds": None,
                    "notes": None,
                },
                filters=[("id", "eq." + step_exec["id"])],
            )

    await ctx.db.delete("timer_events", filters=[("execution_id", "eq." + execution["id"])])
    await ctx.db.delete("chat_messages", filters=[("execution_id", "eq." + execution["id"])])
    await ctx.db.delete("sheets_sync_runs", filters=[("execution_id", "eq." + execution["id"])])
    await ctx.db.delete("recipe_step_averages", filters=[("recipe_id", "eq." + execution["recipe_id"])])

    # Restore the approved seed version *before* deleting demo versions, otherwise
    # executions.recipe_version_id keeps a foreign-key reference to them.
    versions = await ctx.db.select(
        "recipe_versions",
        filters=[("recipe_id", "eq." + execution["recipe_id"])],
        order="created_at.asc",
    )
    approved = next((row for row in versions if row.get("approval_status") == "approved"), None)
    if approved:
        await ctx.db.update(
            "recipe_versions",
            {"is_active": False},
            filters=[("recipe_id", "eq." + execution["recipe_id"])],
        )
        await ctx.db.update(
            "recipe_versions", {"is_active": True}, filters=[("id", "eq." + approved["id"])]
        )
        await ctx.db.update(
            "executions",
            {"recipe_version_id": approved["id"]},
            filters=[("id", "eq." + execution["id"])],
        )
        # Restore the standard target times captured in the approved version so
        # demo experiments (set_step_target_time / averages) don't leak into the
        # next pitch.
        normalized = approved.get("normalized_json") or {}
        for item in normalized.get("steps") or []:
            step_id = item.get("step_id")
            target = item.get("target_time_seconds")
            if step_id and target:
                await ctx.db.update(
                    "steps",
                    {"target_time_seconds": int(target)},
                    filters=[("id", "eq." + step_id)],
                )
        # Tempi standard dei substep (salvati dalla migration 002).
        for item in normalized.get("substeps") or []:
            substep_id = item.get("substep_id")
            if not substep_id:
                continue
            restore = {
                key: item.get(key)
                for key in ("ideal_time_seconds", "human_time_seconds", "machine_time_seconds")
                if item.get(key) is not None
            }
            if restore:
                try:
                    await ctx.db.update(
                        "substeps", restore, filters=[("id", "eq." + str(substep_id))]
                    )
                except Exception as exc:  # pragma: no cover - migration non applicata
                    logger.warning("Ripristino substep non riuscito: %s", exc)

    # Medie dei substep azzerate e tempo step = somma dei substep.
    for step in steps:
        substeps = await _substeps_of(ctx, step)
        if not substeps:
            continue
        if "sample_count" in substeps[0]:
            await ctx.db.update(
                "substeps",
                {
                    "avg_total_seconds": None,
                    "avg_human_seconds": None,
                    "avg_machine_seconds": None,
                    "sample_count": 0,
                },
                filters=[("step_id", "eq." + step["id"])],
            )
        total = sum(int(sub.get("ideal_time_seconds") or 0) for sub in substeps)
        if total > 0:
            await ctx.db.update(
                "steps", {"target_time_seconds": total}, filters=[("id", "eq." + step["id"])]
            )
    await ctx.db.delete(
        "recipe_versions",
        filters=[("recipe_id", "eq." + execution["recipe_id"]), ("approval_status", "eq.proposed")],
    )

    current_step = next((s for s in steps if int(s["position"]) == current_position), steps[0])
    await ctx.db.update(
        "executions",
        {
            "current_step_id": current_step["id"],
            "recipe_version_id": (approved or {}).get("id", execution.get("recipe_version_id")),
            "status": "active",
            "agent_state": "idle",
            "completed_at": None,
            "lotto": ctx.settings.demo_lotto,
            "started_at": iso(utcnow() - timedelta(hours=2, minutes=15)),
        },
        filters=[("id", "eq." + execution["id"])],
    )
    recipe_label = f'{recipe.get("cooki_recipe_id", "R04")} - {recipe.get("name", "GRAIN SALAD")}' if recipe else "R04"
    await ctx.db.insert(
        "chat_messages",
        {
            "execution_id": execution["id"],
            "role": "assistant",
            "content": (
                f'Lotto {execution.get("lotto")} ({recipe_label}) avviato. '
                f'Pesatura, riso nero e lenticchie completati dai due chef. '
                f'Step {current_position} ({current_step["title"]}) pronto: chiedimi un tempo, '
                "avvia un timer o sincronizza i dati."
            ),
        },
    )
    await ctx.hub.broadcast(
        execution["id"], {"type": "demo_reset", "execution_id": execution["id"], "at": iso()}
    )
    return await build_execution_bundle(ctx, execution["id"])
