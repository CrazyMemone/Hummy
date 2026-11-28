"""Google Sheets sync endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.agent.orchestrator import persist_message
from app.api.deps import get_ctx
from app.runtime import AppContext
from app.schemas import SyncRequest
from app.services import execution_ops
from app.services.bundle import build_execution_bundle

router = APIRouter(prefix="/sheets", tags=["sheets"])


@router.post("/sync")
async def sync_sheets(payload: SyncRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    execution = await execution_ops.load_execution(ctx, payload.execution_id)
    result = await execution_ops.sync_execution_to_sheets(ctx, execution_id=execution["id"])
    await persist_message(
        ctx,
        execution_id=execution["id"],
        role="assistant",
        content=result["message"],
        tool_used="manual:sync_execution_to_google_sheets",
    )
    bundle = await build_execution_bundle(ctx, execution["id"])
    return {**result, "bundle": bundle}
