"""Manual step actions: revert, skip, note and target time."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.agent.orchestrator import persist_message
from app.api.deps import get_ctx
from app.errors import OperationError
from app.runtime import AppContext
from app.schemas import StepActionRequest, StepNoteRequest, StepTargetRequest
from app.services import execution_ops
from app.services.bundle import build_execution_bundle

router = APIRouter(prefix="/steps", tags=["steps"])


async def _respond(
    ctx: AppContext, execution_id: str, result: dict[str, Any], tool_name: str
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


@router.post("/revert")
async def revert_step(payload: StepActionRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.revert_to_previous_step(
        ctx,
        execution_id=execution["id"],
        step_id=payload.step_id,
        step_position=payload.step_position,
        step_title=payload.step_title,
    )
    return await _respond(ctx, execution["id"], result, "revert_to_previous_step")


@router.post("/skip")
async def skip_step(payload: StepActionRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.skip_step(
        ctx,
        execution_id=execution["id"],
        step_id=payload.step_id,
        step_position=payload.step_position,
        step_title=payload.step_title,
        reason=payload.reason,
        source="manual",
    )
    return await _respond(ctx, execution["id"], result, "skip_step")


@router.post("/note")
async def add_note(payload: StepNoteRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.add_step_note(
        ctx,
        execution_id=execution["id"],
        step_id=payload.step_id,
        step_position=payload.step_position,
        step_title=payload.step_title,
        note=payload.note,
    )
    return await _respond(ctx, execution["id"], result, "add_step_note")


@router.post("/target")
async def set_target(payload: StepTargetRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    seconds = payload.target_time_seconds
    if seconds is None and payload.target_minutes is not None:
        seconds = int(round(payload.target_minutes * 60))
    if not seconds:
        raise OperationError("Indica target_time_seconds o target_minutes.")
    result = await execution_ops.set_step_target_time(
        ctx,
        execution_id=execution["id"],
        step_id=payload.step_id,
        step_position=payload.step_position,
        step_title=payload.step_title,
        target_time_seconds=int(seconds),
    )
    return await _respond(ctx, execution["id"], result, "set_step_target_time")
