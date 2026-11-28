"""Shared runtime objects stored on the FastAPI app state."""

from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings
from app.db import SupabaseRest
from app.realtime import ConnectionManager
from app.services.llm import LLMClient


@dataclass
class AppContext:
    settings: Settings
    db: SupabaseRest
    hub: ConnectionManager
    llm: LLMClient
