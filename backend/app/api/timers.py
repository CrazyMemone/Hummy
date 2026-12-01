"""Manual timer fallback endpoints used by the dashboard buttons."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.agent.orchestrator import persist_message
from app.api.deps import get_ctx
from app.runtime import AppContext
from app.schemas import TimerAdjustRequest, TimerStartRequest, TimerStopRequest
from app.services import execution_ops
from app.services.bundle import build_execution_bundle

router = APIRouter(prefix="/timers", tags=["timers"])


async def _respond(
    ctx: AppContext,
    execution_id: str,
    result: dict[str, Any],
    tool_name: str,
) -> dict[str, Any]:
    await persist_message(
        ctx,
        execution_id=execution_id,
        role="assistant",
        content=result["message"],
        tool_used=f"manual:{tool_name}",
    )
    bundle = await build_execution_bundle(ctx, execution_id)
    return {**result, "bundle": bundle}


@router.post("/start")
async def start_timer(payload: TimerStartRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.start_step_timer(
        ctx,
        execution_id=execution["id"],
        step_id=payload.step_id,
        step_position=payload.step_position,
        step_title=payload.step_title,
        substep_id=payload.substep_id,
        substep_position=payload.substep_position,
        source="manual",
    )
    return await _respond(ctx, execution["id"], result, "start_step_timer")


@router.post("/stop")
async def stop_timer(payload: TimerStopRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.stop_step_timer(
        ctx,
        execution_id=execution["id"],
        step_id=payload.step_id,
        step_position=payload.step_position,
        step_title=payload.step_title,
        substep_id=payload.substep_id,
        substep_position=payload.substep_position,
        notes=payload.notes,
        source="manual",
    )
    return await _respond(ctx, execution["id"], result, "stop_step_timer")


@router.post("/pause")
async def pause_timer(payload: TimerStartRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.pause_step_timer(
        ctx,
        execution_id=execution["id"],
        step_id=payload.step_id,
        step_position=payload.step_position,
        step_title=payload.step_title,
        substep_id=payload.substep_id,
        substep_position=payload.substep_position,
        source="manual",
    )
    return await _respond(ctx, execution["id"], result, "pause_step_timer")


@router.post("/resume")
async def resume_timer(payload: TimerStartRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.resume_step_timer(
        ctx,
        execution_id=execution["id"],
        step_id=payload.step_id,
        step_position=payload.step_position,
        step_title=payload.step_title,
        substep_id=payload.substep_id,
        substep_position=payload.substep_position,
        source="manual",
    )
    return await _respond(ctx, execution["id"], result, "resume_step_timer")


@router.post("/reset")
async def reset_timer(payload: TimerStartRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.reset_step_timer(
        ctx,
        execution_id=execution["id"],
        step_id=payload.step_id,
        step_position=payload.step_position,
        step_title=payload.step_title,
        substep_id=payload.substep_id,
        substep_position=payload.substep_position,
        source="manual",
    )
    return await _respond(ctx, execution["id"], result, "reset_step_timer")


@router.post("/adjust")
async def adjust_timer(payload: TimerAdjustRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.adjust_step_timer(
        ctx,
        execution_id=execution["id"],
        step_id=payload.step_id,
        step_position=payload.step_position,
        step_title=payload.step_title,
        substep_id=payload.substep_id,
        substep_position=payload.substep_position,
        delta_seconds=payload.delta_seconds,
        set_elapsed_seconds=payload.set_elapsed_seconds,
        reason=payload.reason or "Correzione manuale da dashboard",
        source="manual",
    )
    return await _respond(ctx, execution["id"], result, "adjust_step_timer")
