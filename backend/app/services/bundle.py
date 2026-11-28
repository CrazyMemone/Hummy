"""Build the execution bundle consumed by the Next.js dashboard."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.errors import NotFoundError
from app.runtime import AppContext
from app.services.timer_state import compute_timer_state
from app.utils import iso, seconds_since, utcnow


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

    recipe = await ctx.db.first("recipes", filters=[("id", "eq." + execution["recipe_id"])])
    if not recipe:
        raise NotFoundError("Ricetta dell'esecuzione non trovata")

    version = None
    if execution.get("recipe_version_id"):
        version = await ctx.db.first(
            "recipe_versions",
            filters=[("id", "eq." + execution["recipe_version_id"])],
        )

    steps = await ctx.db.select(
        "steps",
        filters=[("recipe_id", "eq." + recipe["id"])],
        order="position.asc",
    )
    step_ids = [step["id"] for step in steps]

    step_executions = await ctx.db.select(
        "step_executions",
        filters=[("execution_id", "eq." + execution["id"])],
        order="created_at.asc",
    )
    step_exec_by_step: dict[str, dict[str, Any]] = {}
    for row in step_executions:
        step_exec_by_step[row["step_id"]] = row

    substeps: list[dict[str, Any]] = []
    if step_ids:
        substeps = await ctx.db.select(
            "substeps",
            filters=[("step_id", "in.(" + ",".join(step_ids) + ")")],
            order="position.asc",
        )
    substeps_by_step: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for substep in substeps:
        substeps_by_step[substep["step_id"]].append(substep)

    ingredients = await ctx.db.select(
        "ingredients",
        filters=[("recipe_id", "eq." + recipe["id"])],
        order="quantity_g.desc",
    )
    averages = await ctx.db.select(
        "recipe_step_averages",
        filters=[("recipe_id", "eq." + recipe["id"])],
    )
    averages_by_step = {row["step_id"]: row for row in averages}

    events = await ctx.db.select(
        "timer_events",
        filters=[("execution_id", "eq." + execution["id"])],
        order="occurred_at.asc",
    )
    events_by_step_exec: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        if event.get("step_execution_id"):
            events_by_step_exec[event["step_execution_id"]].append(event)

    messages: list[dict[str, Any]] = []
    if include_messages:
        recent = await ctx.db.select(
            "chat_messages",
            filters=[("execution_id", "eq." + execution["id"])],
            order="created_at.desc",
            limit=60,
        )
        messages = list(reversed(recent))

    sync_runs = await ctx.db.select(
        "sheets_sync_runs",
        filters=[("execution_id", "eq." + execution["id"])],
        order="synced_at.desc",
        limit=1,
    )

    now = utcnow()
    current_step_id = execution.get("current_step_id")
    decorated_steps: list[dict[str, Any]] = []
    for step in steps:
        step_exec = step_exec_by_step.get(step["id"], {})
        status = step_exec.get("status") or "pending"
        if step["id"] == current_step_id and status == "pending":
            status = "current"

        target = step.get("target_time_seconds")
        timer_state = compute_timer_state(
            events_by_step_exec.get(step_exec.get("id") or "", []),
            now=now,
        )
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
        }

        average = averages_by_step.get(step["id"])
        decorated_steps.append(
            {
                "id": step["id"],
                "position": step["position"],
                "title": step["title"],
                "description_verbose": step.get("description_verbose"),
                "description_synthetic": step.get("description_synthetic"),
                "target_time_seconds": target,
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
                "average_duration_seconds": (average or {}).get("average_duration_seconds"),
                "average_sample_count": (average or {}).get("sample_count", 0),
                "substeps": [
                    {
                        "id": sub["id"],
                        "position": sub["position"],
                        "description": sub["description"],
                        "ideal_time_seconds": sub.get("ideal_time_seconds"),
                        "weight_g": sub.get("weight_g"),
                        "resource_mode": sub.get("resource_mode"),
                        "machinery": sub.get("machinery"),
                    }
                    for sub in substeps_by_step.get(step["id"], [])
                ],
            }
        )

    total_steps = len(decorated_steps)
    completed = sum(1 for step in decorated_steps if step["status"] == "completed")
    skipped = sum(1 for step in decorated_steps if step["status"] == "skipped")
    current = next((step for step in decorated_steps if step["id"] == current_step_id), None)
    if current is None:
        current = next((step for step in decorated_steps if step["status"] == "current"), None)

    estimated_total = sum(int(step.get("target_time_seconds") or 0) for step in decorated_steps)
    estimated_remaining = sum(
        int(step.get("target_time_seconds") or 0)
        for step in decorated_steps
        if step["status"] not in ("completed", "skipped")
    )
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
            "elapsed_seconds": elapsed_seconds,
        },
        "server_time": iso(now),
    }
