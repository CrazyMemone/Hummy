"""Hummy — Sous-chef AI demo backend.

FastAPI + agent loop + Supabase (public schema) + pgvector RAG.
Run from the backend directory:
    uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.demo import router as demo_router
from app.api.executions import router as executions_router
from app.api.health import router as health_router
from app.api.recipes import router as recipes_router
from app.api.sheets import router as sheets_router
from app.api.steps import router as steps_router
from app.api.stt import router as stt_router
from app.api.timers import router as timers_router
from app.api.ws import router as ws_router
from app.config import settings
from app.db import SupabaseError, SupabaseRest
from app.errors import HummyError
from app.realtime import hub
from app.runtime import AppContext
from app.services.llm import LLMClient
from app.utils import iso


def configure_logging() -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    logger = logging.getLogger("hummy")
    if not settings.supabase_configured:
        raise RuntimeError(
            "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY mancanti. Copia .env.example in .env."
        )
    db = SupabaseRest(settings.supabase_url, settings.supabase_service_role_key)
    llm = LLMClient(settings)
    app.state.ctx = AppContext(settings=settings, db=db, hub=hub, llm=llm)
    logger.info("Hummy backend ready | model=%s | supabase=%s", settings.opencode_model, settings.supabase_url)
    try:
        yield
    finally:
        await llm.close()
        await db.close()
        await hub.close_all()


app = FastAPI(
    title="Hummy Sous-chef AI",
    description="Demo agent for professional kitchens: RAG, tool calling, live recipe timeline.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HummyError)
async def hummy_error_handler(_: Request, exc: HummyError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "error": exc.message, "type": exc.__class__.__name__},
    )


@app.exception_handler(SupabaseError)
async def supabase_error_handler(_: Request, exc: SupabaseError) -> JSONResponse:
    logging.getLogger("hummy.db").error("Supabase error: %s", exc)
    return JSONResponse(
        status_code=502,
        content={"ok": False, "error": "Errore database Supabase", "detail": exc.message[:300]},
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logging.getLogger("hummy").exception("Unhandled error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"ok": False, "error": "Errore interno del backend", "detail": str(exc)[:300]},
    )


app.include_router(health_router, prefix="/api")
app.include_router(recipes_router, prefix="/api")
app.include_router(executions_router, prefix="/api")
app.include_router(timers_router, prefix="/api")
app.include_router(steps_router, prefix="/api")
app.include_router(sheets_router, prefix="/api")
app.include_router(demo_router, prefix="/api")
app.include_router(stt_router, prefix="/api")
app.include_router(ws_router)


@app.get("/")
async def root() -> dict:
    return {
        "name": "Hummy Sous-chef AI",
        "status": "ok",
        "time": iso(),
        "docs": "/docs",
        "health": "/api/health",
        "websocket": "/ws/executions/{execution_id}",
    }
