"""Health and configuration visibility for the demo."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_ctx
from app.runtime import AppContext
from app.services.stt import stt_capabilities
from app.utils import iso

router = APIRouter(tags=["system"])


@router.get("/health")
async def health(ctx: AppContext = Depends(get_ctx)) -> dict:
    return {
        "status": "ok",
        "time": iso(),
        "supabase": {
            "configured": ctx.settings.supabase_configured,
            "url": ctx.settings.supabase_url,
        },
        "agent": {
            "provider": "opencode-go",
            "configured": ctx.settings.opencode_configured,
            "model": ctx.settings.opencode_model,
            "embedding_model": ctx.settings.opencode_embedding_model,
        },
        "google_sheets": {
            "configured": bool(
                ctx.settings.google_spreadsheet_id and ctx.settings.google_service_account_file
            )
        },
        "stt": {
            "deepgram_configured": bool(ctx.settings.deepgram_api_key),
            **stt_capabilities(ctx.settings),
        },
        "defaults": {
            "recipe_id": ctx.settings.default_recipe_id,
            "execution_id": ctx.settings.default_execution_id,
        },
    }
