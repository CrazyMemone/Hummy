"""Agent tool schemas and execution layer."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from app.agent.prompts import aliases_for
from app.errors import HummyError
from app.runtime import AppContext
from app.services import execution_ops
from app.services.bundle import build_execution_bundle, substep_times
from app.services.rag import RAGService
from app.utils import human_duration

logger = logging.getLogger(__name__)


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_recipe_knowledge",
            "description": (
                "Semantic search over the recipe knowledge base (verbose steps, synthetic steps, BOM). "
                "Use this for procedure, timing, ingredient, machinery and operational-note questions."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Natural-language search query, e.g. 'quanto dura la cottura del riso'."},
                    "recipe_id": {"type": "string", "description": "Recipe UUID; defaults to the current execution recipe."},
                    "step_id": {"type": "string", "description": "Optional step UUID to restrict retrieval."},
                    "mode": {"type": "string", "enum": ["verbose", "synthetic", "both"], "default": "both"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_recipe_info",
            "description": "Read precise structured recipe data: yield, portion, batch, ingredients and step targets.",
            "parameters": {
                "type": "object",
                "properties": {
                    "recipe_id": {"type": "string"},
                    "include_steps": {"type": "boolean", "default": True},
                    "include_ingredients": {"type": "boolean", "default": True},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_execution_state",
            "description": "Read the live execution state: current step, next step, running timers and progress.",
            "parameters": {
                "type": "object",
                "properties": {"execution_id": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_optimized_plan",
            "description": (
                "Sous-chef planner: optimized schedule of the remaining steps/substeps given recipe dependencies, "
                "available cooks and machinery. Use it for 'cosa faccio ora?', 'cosa posso fare mentre cuoce?', "
                "'quando finiamo?', 'come recupero tempo?'."
            ),
            "parameters": {
                "type": "object",
                "properties": {"execution_id": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_step_timer",
            "description": (
                "Start the timer of the next substep of a step (substeps run in recipe order; the step time is the "
                "sum of its substeps). If no step is specified, use the current step. Several steps may run in "
                "parallel, e.g. rinse lentils while rice is pressure cooking."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer", "description": "1-based step position."},
                    "step_title": {"type": "string", "description": "Step title or Italian alias, e.g. 'curry' or 'riso'."},
                    "substep_position": {"type": "integer", "description": "1-based substep position inside the step. Omit to use the active substep (or the next one to do)."},
                    "substep_id": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stop_step_timer",
            "description": (
                "Stop the active (or paused) substep of a step, save its real duration (end - start) and update "
                "its average times. When the last substep is stopped the step is completed with the sum of the substeps."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                    "substep_position": {"type": "integer", "description": "1-based substep position inside the step. Omit to use the active substep (or the next one to do)."},
                    "substep_id": {"type": "string"},
                    "notes": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pause_step_timer",
            "description": "Pause the current timer without completing the step. The elapsed time is frozen until resume.",
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                    "substep_position": {"type": "integer", "description": "1-based substep position inside the step. Omit to use the active substep (or the next one to do)."},
                    "substep_id": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "resume_step_timer",
            "description": "Resume a paused timer for a step, continuing from the frozen elapsed time.",
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                    "substep_position": {"type": "integer", "description": "1-based substep position inside the step. Omit to use the active substep (or the next one to do)."},
                    "substep_id": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reset_step_timer",
            "description": (
                "Reset the current timer to zero without completing the step. If it was running it restarts "
                "from zero; if it was paused it stays paused at zero."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                    "substep_position": {"type": "integer", "description": "1-based substep position inside the step. Omit to use the active substep (or the next one to do)."},
                    "substep_id": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "adjust_step_timer",
            "description": (
                "Correct the active timer in real time: add/subtract seconds or set an exact elapsed time. "
                "Use positive delta to add time, negative to subtract. This does not complete the step."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                    "substep_position": {"type": "integer", "description": "1-based substep position inside the step. Omit to use the active substep (or the next one to do)."},
                    "substep_id": {"type": "string"},
                    "delta_seconds": {"type": "integer", "description": "Seconds to add (positive) or subtract (negative)."},
                    "set_elapsed_seconds": {"type": "integer", "description": "Set the exact elapsed seconds, e.g. 720 for 12 minutes."},
                    "reason": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_step",
            "description": "Mark a step as completed without an active timer, saving the actual duration and optional notes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                    "actual_duration_seconds": {"type": "integer"},
                    "notes": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_current_step",
            "description": "Move the timeline focus to another step without starting its timer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "revert_to_previous_step",
            "description": (
                "Go back to the previous recipe step: the current step returns to pending and the previous "
                "step is reopened as current. Useful to undo an accidental completion or advance."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string", "description": "Optional anchor step; defaults to the current step."},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "skip_step",
            "description": "Skip a step without marking it completed, then move the execution forward.",
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                    "reason": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "restart_execution",
            "description": (
                "Restart the whole current execution from step 1: clears timer events, reopens every step, "
                "sets step 1 as current and optionally assigns a new lot code. Keeps the recipe and chat."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "new_lotto": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_step_note",
            "description": "Append an operational note to a step execution (timestamped). Use for deviations, quality checks or handover notes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["note"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_step_target_time",
            "description": "Update the target duration of a recipe step after a supervisor validates a new standard time.",
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "step_position": {"type": "integer"},
                    "step_title": {"type": "string"},
                    "target_time_seconds": {"type": "integer"},
                    "target_minutes": {"type": "number", "description": "Alternative to seconds, e.g. 12.5."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "scale_recipe_quantities",
            "description": (
                "Scale ingredient quantities for a different number of portions, target yield or scale factor. "
                "Read-only: useful for 'quanta farina serve per 20 porzioni?'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "recipe_id": {"type": "string"},
                    "target_portions": {"type": "number"},
                    "target_yield_g": {"type": "number"},
                    "scale_factor": {"type": "number"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_recipe_version",
            "description": "Save the real times of this execution as a new recipe version.",
            "parameters": {
                "type": "object",
                "properties": {
                    "execution_id": {"type": "string"},
                    "version_label": {"type": "string"},
                    "source": {"type": "string", "enum": ["voice", "manual", "agent"], "default": "agent"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_recipe_average_times",
            "description": "Compute average real durations from completed executions and save them per step.",
            "parameters": {
                "type": "object",
                "properties": {
                    "recipe_id": {"type": "string"},
                    "execution_id": {"type": "string"},
                    "apply_to_targets": {
                        "type": "boolean",
                        "default": False,
                        "description": "Also update the recipe target times with the computed averages.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sync_execution_to_google_sheets",
            "description": "Append this execution and its step timings to the configured Google Sheet.",
            "parameters": {
                "type": "object",
                "properties": {"execution_id": {"type": "string"}},
            },
        },
    },
]


@dataclass
class ToolOutcome:
    name: str
    ok: bool
    summary: str
    result: dict[str, Any] = field(default_factory=dict)
    duration_ms: int = 0
    args: dict[str, Any] = field(default_factory=dict)

    def as_trace(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ok": self.ok,
            "summary": self.summary,
            "duration_ms": self.duration_ms,
            "args": self.args,
        }

    def as_tool_message(self) -> str:
        payload = json.dumps(self.result, ensure_ascii=False, default=str)
        return payload[:8000]


async def _default_recipe_id(ctx: AppContext, execution_id: str | None) -> str:
    execution = await execution_ops.load_execution(ctx, execution_id)
    return execution["recipe_id"]


async def _tool_search_recipe_knowledge(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    recipe_id = args.get("recipe_id") or await _default_recipe_id(ctx, execution_id)
    service = RAGService(ctx)
    try:
        result = await service.search(
            args.get("query", ""),
            recipe_id=recipe_id,
            step_id=args.get("step_id"),
            mode=args.get("mode") or "both",
            limit=5,
        )
    finally:
        await service.close()
    chunks = [
        {
            "score": item["similarity"],
            "entity_type": item["entity_type"],
            "position": (item.get("metadata") or {}).get("position"),
            "content": item["content"],
        }
        for item in result["results"]
    ]
    return {
        "ok": True,
        "engine": result["engine"],
        "context": RAGService.format_context(result["results"]),
        "chunks": chunks,
    }


async def _tool_get_recipe_info(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    execution = await execution_ops.load_execution(ctx, execution_id)
    recipe_id = args.get("recipe_id") or execution["recipe_id"]
    recipe = await ctx.db.first("recipes", filters=[("id", "eq." + recipe_id)])
    if not recipe:
        raise HummyError("Ricetta non trovata")
    payload: dict[str, Any] = {
        "recipe": {
            "id": recipe["id"],
            "code": recipe.get("cooki_recipe_id"),
            "name": recipe.get("name"),
            "description": recipe.get("description"),
            "yield_g": recipe.get("default_yield_g"),
            "portion_g": recipe.get("default_portion_g"),
        }
    }
    if args.get("include_ingredients", True):
        ingredients = await ctx.db.select(
            "ingredients", filters=[("recipe_id", "eq." + recipe_id)], order="quantity_g.desc"
        )
        payload["ingredients"] = [
            {
                "name": item["name"],
                "quantity_g": item.get("quantity_g"),
                "percentage": item.get("percentage"),
                "note": item.get("note"),
            }
            for item in ingredients
        ]
    if args.get("include_steps", True):
        steps = await execution_ops.load_steps(ctx, recipe_id)
        averages = await ctx.db.select(
            "recipe_step_averages", filters=[("recipe_id", "eq." + recipe_id)]
        )
        average_by_step = {row["step_id"]: row for row in averages}
        substeps_by_step: dict[str, list[dict[str, Any]]] = {}
        if steps:
            all_subs = await ctx.db.select(
                "substeps",
                filters=[("step_id", "in.(" + ",".join(step["id"] for step in steps) + ")")],
                order="position.asc",
            )
            for sub in all_subs:
                substeps_by_step.setdefault(sub["step_id"], []).append(sub)
        payload["steps"] = [
            {
                "position": step["position"],
                "title": step["title"],
                "aliases": aliases_for(step["position"]),
                "target_seconds": step.get("target_time_seconds"),
                "machinery": step.get("machinery"),
                "description_synthetic": step.get("description_synthetic"),
                "description_verbose": step.get("description_verbose"),
                "average_seconds": (average_by_step.get(step["id"]) or {}).get(
                    "average_duration_seconds"
                ),
                "depends_on_steps": step.get("depends_on"),
                "substeps": [
                    {
                        "position": sub["position"],
                        "description": sub.get("description"),
                        "machinery": sub.get("machinery"),
                        **substep_times(sub),
                    }
                    for sub in substeps_by_step.get(step["id"], [])
                ],
            }
            for step in steps
        ]
    return {"ok": True, **payload}


async def _tool_get_execution_state(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    bundle = await build_execution_bundle(
        ctx, args.get("execution_id") or execution_id, include_messages=False
    )
    current = next(
        (step for step in bundle["steps"] if step["id"] == bundle["execution"].get("current_step_id")),
        None,
    )
    pending = [step for step in bundle["steps"] if step["status"] not in ("completed", "skipped")]
    next_step = next((step for step in pending if step["id"] != (current or {}).get("id")), None)
    def timer_payload(step: dict[str, Any]) -> dict[str, Any]:
        return {
            "position": step["position"],
            "title": step["title"],
            "elapsed_seconds": step["timer"]["elapsed_seconds"],
            "target_seconds": step["timer"]["target_seconds"],
            "paused": step["timer"].get("paused", False),
        }

    running = [timer_payload(step) for step in bundle["steps"] if step["timer"]["running"]]
    paused = [
        timer_payload(step)
        for step in bundle["steps"]
        if step["timer"].get("paused") and not step["timer"]["running"]
    ]
    return {
        "ok": True,
        "execution_id": bundle["execution"]["id"],
        "lotto": bundle["execution"].get("lotto"),
        "status": bundle["execution"].get("status"),
        "current_step": (
            {
                "id": current["id"],
                "position": current["position"],
                "title": current["title"],
                "status": current["status"],
                "target_seconds": current["target_time_seconds"],
                "timer": current["timer"],
            }
            if current
            else None
        ),
        "next_step": (
            {"position": next_step["position"], "title": next_step["title"]}
            if next_step
            else None
        ),
        "running_timers": running,
        "paused_timers": paused,
        "active_substeps": [
            {
                "step": f'{step["position"]}. {step["title"]}',
                "substep": sub["position"],
                "description": sub["description"],
                "status": sub["status"],
                "elapsed_seconds": sub["timer"]["elapsed_seconds"],
                "estimate_seconds": sub["estimate"]["total_seconds"],
            }
            for step in bundle["steps"]
            for sub in step.get("substeps") or []
            if sub["status"] in ("running", "paused")
        ],
        "current_step_substeps": [
            {
                "position": sub["position"],
                "description": sub["description"],
                "status": sub["status"],
                "estimate": sub["estimate"],
                "actual_seconds": sub.get("actual_duration_seconds"),
            }
            for sub in (current or {}).get("substeps") or []
        ],
        "plan_summary": bundle["plan"]["summary"],
        "stats": bundle["stats"],
    }


async def _tool_get_optimized_plan(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    bundle = await build_execution_bundle(
        ctx, args.get("execution_id") or execution_id, include_messages=False
    )
    plan = bundle["plan"]
    return {
        "ok": True,
        "message": plan["summary"],
        "summary": plan["summary"],
        "operators": plan["operators"],
        "finish_in_seconds": plan["makespan_seconds"],
        "sequential_seconds": plan["sequential_seconds"],
        "saving_seconds": plan["saving_seconds"],
        "now": plan["now"],
        "while_waiting": plan["while_waiting"],
        "next_tasks": [
            {
                "step": f'{t["step_position"]}. {t["step_title"]}',
                "substep": t["substep_position"],
                "description": t["description"],
                "start_in_seconds": t["start_seconds"],
                "duration_seconds": t["total_seconds"],
                "human_seconds": t["human_seconds"],
                "machine_seconds": t["machine_seconds"],
                "operator": t["operator"],
                "state": t["state"],
            }
            for t in plan["tasks"][:12]
        ],
    }


async def _tool_start_timer(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    result = await execution_ops.start_step_timer(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
        substep_id=args.get("substep_id"),
        substep_position=args.get("substep_position"),
    )
    return result


async def _tool_stop_timer(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.stop_step_timer(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
        substep_id=args.get("substep_id"),
        substep_position=args.get("substep_position"),
        notes=args.get("notes"),
    )


async def _tool_pause_timer(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.pause_step_timer(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
        substep_id=args.get("substep_id"),
        substep_position=args.get("substep_position"),
    )


async def _tool_resume_timer(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.resume_step_timer(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
        substep_id=args.get("substep_id"),
        substep_position=args.get("substep_position"),
    )


async def _tool_reset_timer(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.reset_step_timer(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
        substep_id=args.get("substep_id"),
        substep_position=args.get("substep_position"),
    )


async def _tool_adjust_timer(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.adjust_step_timer(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
        substep_id=args.get("substep_id"),
        substep_position=args.get("substep_position"),
        delta_seconds=args.get("delta_seconds"),
        set_elapsed_seconds=args.get("set_elapsed_seconds"),
        reason=args.get("reason"),
    )


async def _tool_complete_step(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.complete_step(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
        actual_duration_seconds=args.get("actual_duration_seconds"),
        notes=args.get("notes"),
    )


async def _tool_revert_step(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.revert_to_previous_step(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
    )


async def _tool_skip_step(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.skip_step(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
        reason=args.get("reason"),
    )


async def _tool_restart_execution(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.restart_execution(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        new_lotto=args.get("new_lotto"),
    )


async def _tool_add_step_note(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.add_step_note(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
        note=args.get("note") or "",
    )


async def _tool_set_step_target(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    seconds = args.get("target_time_seconds")
    minutes = args.get("target_minutes")
    if seconds is None and minutes is not None:
        seconds = int(float(minutes) * 60)
    return await execution_ops.set_step_target_time(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
        target_time_seconds=int(seconds or 0),
    )


async def _tool_scale_recipe(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.scale_recipe_quantities(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        recipe_id=args.get("recipe_id"),
        target_portions=args.get("target_portions"),
        target_yield_g=args.get("target_yield_g"),
        scale_factor=args.get("scale_factor"),
    )


async def _tool_set_current_step(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.set_current_step(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        step_id=args.get("step_id"),
        step_position=args.get("step_position"),
        step_title=args.get("step_title"),
    )


async def _tool_save_version(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.save_recipe_version(
        ctx,
        execution_id=args.get("execution_id") or execution_id,
        version_label=args.get("version_label"),
        source=args.get("source") or "agent",
    )


async def _tool_update_averages(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.update_recipe_averages(
        ctx,
        recipe_id=args.get("recipe_id"),
        execution_id=args.get("execution_id") or execution_id,
        apply_to_targets=bool(args.get("apply_to_targets")),
    )


async def _tool_sync_sheets(
    ctx: AppContext, args: dict[str, Any], execution_id: str | None
) -> dict[str, Any]:
    return await execution_ops.sync_execution_to_sheets(
        ctx, execution_id=args.get("execution_id") or execution_id
    )


TOOL_HANDLERS: dict[str, Callable[[AppContext, dict[str, Any], str | None], Awaitable[dict[str, Any]]]] = {
    "search_recipe_knowledge": _tool_search_recipe_knowledge,
    "get_recipe_info": _tool_get_recipe_info,
    "get_execution_state": _tool_get_execution_state,
    "get_optimized_plan": _tool_get_optimized_plan,
    "start_step_timer": _tool_start_timer,
    "stop_step_timer": _tool_stop_timer,
    "pause_step_timer": _tool_pause_timer,
    "resume_step_timer": _tool_resume_timer,
    "reset_step_timer": _tool_reset_timer,
    "adjust_step_timer": _tool_adjust_timer,
    "complete_step": _tool_complete_step,
    "revert_to_previous_step": _tool_revert_step,
    "skip_step": _tool_skip_step,
    "restart_execution": _tool_restart_execution,
    "add_step_note": _tool_add_step_note,
    "set_step_target_time": _tool_set_step_target,
    "scale_recipe_quantities": _tool_scale_recipe,
    "set_current_step": _tool_set_current_step,
    "save_recipe_version": _tool_save_version,
    "update_recipe_average_times": _tool_update_averages,
    "sync_execution_to_google_sheets": _tool_sync_sheets,
}


def _summarise(name: str, result: dict[str, Any]) -> str:
    if not result.get("ok", True):
        return f"Errore: {result.get('error') or result.get('message') or 'operazione non riuscita'}"
    if name == "search_recipe_knowledge":
        count = len(result.get("chunks") or [])
        return f"{count} chunk recuperati · {result.get('engine', 'rag')}"
    if name == "get_recipe_info":
        return "Dati ricetta caricati"
    if name == "get_execution_state":
        current = result.get("current_step") or {}
        return f'Stato letto · step {current.get("position", "?")}'
    if name == "get_optimized_plan":
        return f'Piano ottimizzato · fine tra {human_duration(result.get("finish_in_seconds"))}'
    if name == "start_step_timer":
        return result.get("message", "Timer avviato")
    if name == "stop_step_timer":
        return f'Substep fermato · {human_duration(result.get("duration_seconds"))}'
    if name == "pause_step_timer":
        return result.get("message", "Timer in pausa")
    if name == "resume_step_timer":
        return result.get("message", "Timer ripreso")
    if name == "reset_step_timer":
        return result.get("message", "Timer azzerato")
    if name == "adjust_step_timer":
        return result.get("message", "Timer corretto")
    if name == "complete_step":
        return result.get("message", "Step completato")
    if name == "revert_to_previous_step":
        return result.get("message", "Step precedente ripristinato")
    if name == "skip_step":
        return result.get("message", "Step saltato")
    if name == "restart_execution":
        return result.get("message", "Esecuzione riavviata")
    if name == "add_step_note":
        return result.get("message", "Nota aggiunta")
    if name == "set_step_target_time":
        return result.get("message", "Target aggiornato")
    if name == "scale_recipe_quantities":
        return result.get("message", "Quantità ricalcolate")
    if name == "set_current_step":
        return result.get("message", "Step corrente aggiornato")
    if name == "save_recipe_version":
        return result.get("message", "Versione salvata")
    if name == "update_recipe_average_times":
        return result.get("message", "Medie aggiornate")
    if name == "sync_execution_to_google_sheets":
        return result.get("message", "Sincronizzazione completata")
    return result.get("message", name)


async def execute_tool(
    ctx: AppContext,
    name: str,
    args: dict[str, Any],
    *,
    execution_id: str | None,
) -> ToolOutcome:
    started = time.perf_counter()
    handler = TOOL_HANDLERS.get(name)
    if not handler:
        return ToolOutcome(
            name=name,
            ok=False,
            summary=f"Tool sconosciuto: {name}",
            result={"ok": False, "error": f"Tool sconosciuto: {name}"},
            duration_ms=int((time.perf_counter() - started) * 1000),
            args=args,
        )
    try:
        result = await handler(ctx, args or {}, execution_id)
        ok = bool(result.get("ok", True))
        return ToolOutcome(
            name=name,
            ok=ok,
            summary=_summarise(name, result),
            result=result,
            duration_ms=int((time.perf_counter() - started) * 1000),
            args=args or {},
        )
    except HummyError as exc:
        logger.info("Tool %s rejected: %s", name, exc.message)
        return ToolOutcome(
            name=name,
            ok=False,
            summary=f"Errore: {exc.message}",
            result={"ok": False, "error": exc.message},
            duration_ms=int((time.perf_counter() - started) * 1000),
            args=args or {},
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("Tool %s failed", name)
        return ToolOutcome(
            name=name,
            ok=False,
            summary=f"Errore interno in {name}",
            result={"ok": False, "error": str(exc)[:500]},
            duration_ms=int((time.perf_counter() - started) * 1000),
            args=args or {},
        )
