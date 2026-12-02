"""Build the execution bundle consumed by the Next.js dashboard."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

from app.errors import NotFoundError
from app.runtime import AppContext
from app.services.planner import build_plan
from app.services.timer_state import compute_timer_state, split_events, substep_outcome
from app.utils import iso, seconds_since, utcnow


def _int_or_none(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def substep_times(sub: dict[str, Any]) -> dict[str, Any]:
    """Tempi base, medie e stima (media se disponibile, altrimenti base).

    Funziona anche se la migration 002 non è ancora applicata: in quel caso
    uomo/macchina sono derivati da `resource_mode`.
    """

    total = _int_or_none(sub.get("ideal_time_seconds")) or 0
    mode = (sub.get("resource_mode") or "human").lower()
    human = _int_or_none(sub.get("human_time_seconds"))
    machine = _int_or_none(sub.get("machine_time_seconds"))
    if human is None:
        human = 0 if mode == "machine" else total
    if machine is None:
        machine = 0 if mode == "human" else total
    base = {"total_seconds": total, "human_seconds": human, "machine_seconds": machine}

    samples = _int_or_none(sub.get("sample_count")) or 0
    avg_total = _int_or_none(sub.get("avg_total_seconds"))
    average = None
    if samples > 0 and avg_total is not None:
        average = {
            "total_seconds": avg_total,
            "human_seconds": _int_or_none(sub.get("avg_human_seconds")) or 0,
            "machine_seconds": _int_or_none(sub.get("avg_machine_seconds")) or 0,
            "samples": samples,
        }
    estimate = dict(average or base)
    estimate.pop("samples", None)
    estimate["source"] = "media" if average else "base"
    return {"base": base, "average": average, "estimate": estimate}


def _decorate_substep(
    sub: dict[str, Any],
    events: list[dict[str, Any]],
    *,
    step_status: str,
    now: Any,
) -> dict[str, Any]:
    times = substep_times(sub)
    state = compute_timer_state(events, now=now)
    outcome = substep_outcome(events)
    if outcome["done"]:
        status = "skipped" if outcome["skipped"] else "completed"
    elif state["running"]:
        status = "running"
    elif state["paused"]:
        status = "paused"
    elif step_status in ("completed", "skipped"):
        # Step chiuso senza cronometrare questo substep.
        status = step_status
    else:
        status = "pending"
    active = status in ("running", "paused")
    return {
        "id": sub["id"],
        "position": sub["position"],
        "description": sub.get("description"),
        "ideal_time_seconds": sub.get("ideal_time_seconds"),
        "weight_g": sub.get("weight_g"),
        "resource_mode": sub.get("resource_mode"),
        "machinery": sub.get("machinery"),
        "base": times["base"],
        "average": times["average"],
        "estimate": times["estimate"],
        "status": status,
        "actual_duration_seconds": outcome.get("duration_seconds") if outcome["done"] else None,
        "ended_at": outcome.get("ended_at"),
        "timer": {
            "running": state["running"],
            "paused": state["paused"] and not state["running"],
            "started_at": state["started_at"],
            "paused_at": state["paused_at"],
            "elapsed_seconds": state["elapsed_seconds"] if active else 0,
            "base_elapsed_seconds": state["base_elapsed_seconds"] if active else 0,
            "target_seconds": times["estimate"]["total_seconds"],
            "last_event_type": state["last_event_type"],
            "exists": state["exists"],
        },
    }


def _aggregate_step_timer(
    substeps: list[dict[str, Any]], target: int | None
) -> dict[str, Any]:
    """Timer dello step = somma dei substep (fatti + quello attivo)."""

    running = next((s for s in substeps if s["timer"]["running"]), None)
    paused = next((s for s in substeps if s["timer"]["paused"]), None)
    active = running or paused
    elapsed = sum(
        int(s.get("actual_duration_seconds") or 0)
        for s in substeps
        if s["status"] == "completed"
    ) + (active["timer"]["elapsed_seconds"] if active else 0)
    base_elapsed = sum(
        int(s.get("actual_duration_seconds") or 0)
        for s in substeps
        if s["status"] == "completed"
    ) + (active["timer"]["base_elapsed_seconds"] if active else 0)
    starts = [s["timer"]["started_at"] for s in substeps if s["timer"]["started_at"]]
    return {
        "running": bool(running),
        "paused": bool(paused) and not running,
        "started_at": min(starts) if starts else None,
        "paused_at": paused["timer"]["paused_at"] if paused and not running else None,
        "elapsed_seconds": elapsed,
        "base_elapsed_seconds": base_elapsed,
        "target_seconds": target,
        "last_event_type": (active or {}).get("timer", {}).get("last_event_type"),
        "exists": any(s["timer"]["exists"] for s in substeps),
        "active_substep_id": active["id"] if active else None,
    }


async def build_execution_bundle(
    ctx: AppContext,
    execution_id: str | None = None,
    *,
    include_messages: bool = True,
) -> dict[str, Any]:
    execution_id = execution_id or ctx.settings.default_execution_id
    if not execution_id:
        execution = await ctx.db.first(
            "executions",
            filters=[("status", "eq.active")],
            order="started_at.desc",
        )
        if not execution:
            raise NotFoundError("Nessuna esecuzione attiva trovata")
        execution_id = execution["id"]
    else:
        execution = await ctx.db.first("executions", filters=[("id", "eq." + execution_id)])
        if not execution:
            raise NotFoundError(f"Esecuzione {execution_id} non trovata")

    recipe_id = execution["recipe_id"]
    recipe_task = ctx.db.first("recipes", filters=[("id", "eq." + recipe_id)])
    version_task = (
        ctx.db.first(
            "recipe_versions",
            filters=[("id", "eq." + execution["recipe_version_id"])],
        )
        if execution.get("recipe_version_id")
        else asyncio.sleep(0, result=None)
    )
    steps_task = ctx.db.select(
        "steps",
        filters=[("recipe_id", "eq." + recipe_id)],
        order="position.asc",
    )
    step_executions_task = ctx.db.select(
        "step_executions",
        filters=[("execution_id", "eq." + execution["id"])],
        order="created_at.asc",
    )
    ingredients_task = ctx.db.select(
        "ingredients",
        filters=[("recipe_id", "eq." + recipe_id)],
        order="quantity_g.desc",
    )
    averages_task = ctx.db.select(
        "recipe_step_averages",
        filters=[("recipe_id", "eq." + recipe_id)],
    )
    events_task = ctx.db.select(
        "timer_events",
        filters=[("execution_id", "eq." + execution["id"])],
        order="occurred_at.asc",
    )
    messages_task = (
        ctx.db.select(
            "chat_messages",
            filters=[("execution_id", "eq." + execution["id"])],
            order="created_at.desc",
            limit=50,
        )
        if include_messages
        else asyncio.sleep(0, result=[])
    )
    sync_task = ctx.db.select(
        "sheets_sync_runs",
        filters=[("execution_id", "eq." + execution["id"])],
        order="synced_at.desc",
        limit=1,
    )

    (
        recipe,
        version,
        steps,
        step_executions,
        ingredients,
        averages,
        events,
        recent_messages,
        sync_runs,
    ) = await asyncio.gather(
        recipe_task,
        version_task,
        steps_task,
        step_executions_task,
        ingredients_task,
        averages_task,
        events_task,
        messages_task,
        sync_task,
    )
    if not recipe:
        raise NotFoundError("Ricetta dell'esecuzione non trovata")

    step_ids = [step["id"] for step in steps]
    substeps: list[dict[str, Any]] = []
    if step_ids:
        substeps = await ctx.db.select(
            "substeps",
            filters=[("step_id", "in.(" + ",".join(step_ids) + ")")],
            order="position.asc",
        )

    step_exec_by_step: dict[str, dict[str, Any]] = {}
    for row in step_executions:
        step_exec_by_step[row["step_id"]] = row

    substeps_by_step: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for substep in substeps:
        substeps_by_step[substep["step_id"]].append(substep)

    averages_by_step = {row["step_id"]: row for row in averages}

    events_by_step_exec: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        if event.get("step_execution_id"):
            events_by_step_exec[event["step_execution_id"]].append(event)

    messages: list[dict[str, Any]] = list(reversed(recent_messages))

    now = utcnow()
    current_step_id = execution.get("current_step_id")
    decorated_steps: list[dict[str, Any]] = []
    for step in steps:
        step_exec = step_exec_by_step.get(step["id"], {})
        status = step_exec.get("status") or "pending"
        if step["id"] == current_step_id and status == "pending":
            status = "current"

        step_events, events_by_substep = split_events(
            events_by_step_exec.get(step_exec.get("id") or "", [])
        )
        raw_substeps = substeps_by_step.get(step["id"], [])
        decorated_subs = [
            _decorate_substep(
                sub,
                events_by_substep.get(str(sub["id"]), []),
                step_status=status,
                now=now,
            )
            for sub in raw_substeps
        ]

        average = averages_by_step.get(step["id"])
        average_seconds = (average or {}).get("average_duration_seconds")
        average_samples = (average or {}).get("sample_count", 0)

        if decorated_subs:
            # Tempo totale step = somma dei tempi totali dei substep.
            target = sum(s["base"]["total_seconds"] for s in decorated_subs)
            estimated = sum(s["estimate"]["total_seconds"] for s in decorated_subs)
            human_total = sum(s["estimate"]["human_seconds"] for s in decorated_subs)
            machine_total = sum(s["estimate"]["machine_seconds"] for s in decorated_subs)
            sub_samples = [s["average"]["samples"] for s in decorated_subs if s["average"]]
            if sub_samples:
                average_seconds = estimated
                average_samples = min(sub_samples)
            timer = _aggregate_step_timer(decorated_subs, estimated)
            next_sub = next(
                (s for s in decorated_subs if s["status"] == "pending"), None
            )
        else:
            target = step.get("target_time_seconds")
            estimated = int(average_seconds or target or 0) if average_seconds else target
            human_total = int(target or 0)
            machine_total = 0
            timer_state = compute_timer_state(step_events, now=now)
            timer = {
                "running": timer_state["running"],
                "paused": timer_state["paused"],
                "started_at": timer_state["started_at"],
                "paused_at": timer_state["paused_at"],
                "elapsed_seconds": timer_state["elapsed_seconds"],
                "base_elapsed_seconds": timer_state["base_elapsed_seconds"],
                "target_seconds": target,
                "last_event_type": timer_state["last_event_type"],
                "exists": timer_state["exists"],
                "active_substep_id": None,
            }
            next_sub = None

        depends_on = step.get("depends_on")
        decorated_steps.append(
            {
                "id": step["id"],
                "position": step["position"],
                "title": step["title"],
                "description_verbose": step.get("description_verbose"),
                "description_synthetic": step.get("description_synthetic"),
                "target_time_seconds": target,
                "estimated_time_seconds": estimated,
                "human_time_seconds": human_total,
                "machine_time_seconds": machine_total,
                "depends_on": [int(p) for p in depends_on] if depends_on is not None else None,
                "timer_required": step.get("timer_required", False),
                "machinery": step.get("machinery"),
                "yield_g": step.get("yield_g"),
                "status": status,
                "assigned_chef": step_exec.get("assigned_chef"),
                "started_at": step_exec.get("started_at"),
                "ended_at": step_exec.get("ended_at"),
                "actual_duration_seconds": step_exec.get("actual_duration_seconds"),
                "notes": step_exec.get("notes"),
                "step_execution_id": step_exec.get("id"),
                "timer": timer,
                "average_duration_seconds": average_seconds,
                "average_sample_count": average_samples,
                "active_substep_id": timer.get("active_substep_id"),
                "next_substep_id": next_sub["id"] if next_sub else None,
                "substeps": decorated_subs,
            }
        )

    total_steps = len(decorated_steps)
    completed = sum(1 for step in decorated_steps if step["status"] == "completed")
    skipped = sum(1 for step in decorated_steps if step["status"] == "skipped")
    current = next((step for step in decorated_steps if step["id"] == current_step_id), None)
    if current is None:
        current = next((step for step in decorated_steps if step["status"] == "current"), None)

    plan = build_plan(decorated_steps, operators=ctx.settings.kitchen_operators)
    estimated_total = sum(int(step.get("target_time_seconds") or 0) for step in decorated_steps)
    estimated_remaining = int(plan["makespan_seconds"])
    elapsed_seconds = seconds_since(execution.get("started_at"), now=now)

    return {
        "execution": execution,
        "recipe": recipe,
        "version": version,
        "steps": decorated_steps,
        "ingredients": ingredients,
        "averages": averages,
        "messages": messages,
        "sync": sync_runs[0] if sync_runs else None,
        "stats": {
            "total_steps": total_steps,
            "completed_steps": completed,
            "skipped_steps": skipped,
            "remaining_steps": max(0, total_steps - completed - skipped),
            "progress_pct": round((completed / total_steps) * 100) if total_steps else 0,
            "current_position": (current or {}).get("position"),
            "estimated_total_seconds": estimated_total,
            "estimated_remaining_seconds": estimated_remaining,
            "sequential_remaining_seconds": int(plan["sequential_seconds"]),
            "optimized_saving_seconds": int(plan["saving_seconds"]),
            "elapsed_seconds": elapsed_seconds,
        },
        "plan": plan,
        "server_time": iso(now),
    }
