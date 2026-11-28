"""Speech-to-text HTTP endpoints (Deepgram optional).

The primary demo path is Deepgram streaming via `/ws/stt` when configured.
This router also keeps a pre-recorded endpoint for debugging and a public
configuration endpoint used by the browser.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.api.deps import get_ctx
from app.runtime import AppContext
from app.services.stt import stt_capabilities, transcribe_recording

router = APIRouter(prefix="/stt", tags=["speech"])


@router.get("/config")
async def config(ctx: AppContext = Depends(get_ctx)) -> dict:
    return stt_capabilities(ctx.settings)


@router.post("")
async def transcribe(
    audio: UploadFile = File(...),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    if not ctx.settings.deepgram_api_key:
        raise HTTPException(
            status_code=503,
            detail="DEEPGRAM_API_KEY non configurata. Usa la Web Speech API nel browser.",
        )
    data = await audio.read()
    if not data:
        raise HTTPException(status_code=400, detail="Audio vuoto")
    try:
        transcript = await transcribe_recording(
            ctx.settings, data, audio.content_type or "audio/webm"
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"ok": True, "transcript": transcript}
