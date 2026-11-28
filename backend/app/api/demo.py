"""Demo reset: restores the R04 execution to a pitch-ready state."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.agent.orchestrator import persist_message
from app.api.deps import get_ctx
from app.runtime import AppContext
from app.schemas import ResetRequest, RestartRequest
from app.services import execution_ops
from app.services.bundle import build_execution_bundle
from app.services.execution_ops import reset_demo_execution

router = APIRouter(prefix="/demo", tags=["demo"])


@router.post("/reset")
async def reset_demo(payload: ResetRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    bundle = await reset_demo_execution(ctx, execution_id=payload.execution_id)
    return {"ok": True, "bundle": bundle}


@router.post("/restart")
async def restart_demo(payload: RestartRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.restart_execution(
        ctx, execution_id=execution["id"], new_lotto=payload.new_lotto
    )
    await persist_message(
        ctx,
        execution_id=execution["id"],
        role="assistant",
        content=result["message"],
        tool_used="manual:restart_execution",
    )
    bundle = await build_execution_bundle(ctx, execution["id"])
    return {**result, "bundle": bundle}
