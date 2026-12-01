"""Execution, bootstrap and chat-command endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.agent.orchestrator import handle_command
from app.api.deps import get_ctx
from app.errors import NotFoundError
from app.runtime import AppContext
from app.schemas import CommandRequest, CommandResponse
from app.services.bundle import build_execution_bundle
from app.services.stt import stt_capabilities

router = APIRouter(tags=["executions"])


@router.get("/bootstrap")
async def bootstrap(ctx: AppContext = Depends(get_ctx)) -> dict:
    executions = await ctx.db.select("executions", order="started_at.desc", limit=10)
    if not executions:
        raise NotFoundError("Nessuna esecuzione disponibile. Esegui scripts/seed_recipes.py")
    preferred = ctx.settings.default_execution_id
    execution_id = preferred if any(row["id"] == preferred for row in executions) else executions[0]["id"]
    bundle = await build_execution_bundle(ctx, execution_id)
    return {
        "bundle": bundle,
        "executions": executions,
        "capabilities": {
            "stt": stt_capabilities(ctx.settings),
            "agent": {
                "provider": "opencode-go",
                "model": ctx.settings.opencode_model,
                "configured": ctx.settings.opencode_configured,
            },
        },
    }


@router.get("/executions")
async def list_executions(ctx: AppContext = Depends(get_ctx)) -> dict:
    executions = await ctx.db.select("executions", order="started_at.desc", limit=30)
    return {"executions": executions}


@router.get("/executions/{execution_id}")
async def get_execution(execution_id: str, ctx: AppContext = Depends(get_ctx)) -> dict:
    return await build_execution_bundle(ctx, execution_id)


@router.get("/executions/{execution_id}/plan")
async def get_plan(execution_id: str, ctx: AppContext = Depends(get_ctx)) -> dict:
    """Piano ottimizzato (sous-chef) per i substep rimanenti."""

    bundle = await build_execution_bundle(ctx, execution_id, include_messages=False)
    return bundle["plan"]


@router.post("/commands", response_model=CommandResponse)
async def post_command(payload: CommandRequest, ctx: AppContext = Depends(get_ctx)) -> dict:
    result = await handle_command(
        ctx,
        execution_id=payload.execution_id,
        text=payload.text,
        source=payload.source,
    )
    return result
