"""Application configuration for the Hummy demo backend."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Settings loaded from the repository .env and backend/.env."""

    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Supabase (public schema, service role is used only server-side)
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_anon_key: str = ""

    # OpenCode Go (OpenAI-compatible gateway)
    opencode_api_key: str = ""
    opencode_base_url: str = "https://opencode.ai/inference/go"
    opencode_model: str = "deepseek-v4.1-flash"
    opencode_embedding_model: str = "text-embedding-3-small"
    opencode_session_prefix: str = "hummy-demo"
    opencode_reasoning_effort: str = "low"
    # Enable only after `match_embeddings` is applied in Supabase; otherwise
    # the backend uses cosine over the same pgvector values in Python.
    rag_use_pgvector_rpc: bool = False

    # Demo defaults
    default_recipe_id: str | None = None
    default_execution_id: str | None = None
    demo_recipe_code: str = "R04"
    demo_lotto: str = "LOT-R04-2026-01"

    # Sous-chef planner: numero di cuochi disponibili in linea.
    kitchen_operators: int = Field(default=2, ge=1, le=12)

    # Speech to text. `auto` uses Deepgram when configured, otherwise the
    # browser Web Speech API. Can be forced to `deepgram` or `webspeech`.
    stt_provider: str = "auto"
    deepgram_api_key: str | None = None
    deepgram_model: str = "nova-2"
    deepgram_language: str = "it"
    deepgram_sample_rate: int = 16000
    deepgram_endpointing_ms: int = 300
    deepgram_stream_url: str = "wss://api.deepgram.com/v1/listen"
    deepgram_rest_url: str = "https://api.deepgram.com"

    # Google Sheets (optional; the demo falls back to a simulated sync)
    google_spreadsheet_id: str | None = None
    google_service_account_file: str | None = None
    google_sheet_range: str = "ExecutionLog!A:Z"

    # HTTP
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    log_level: str = "INFO"
    agent_max_tool_iterations: int = Field(default=6, ge=1, le=12)
    agent_temperature: float = Field(default=0.15, ge=0, le=1)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def opencode_configured(self) -> bool:
        return bool(self.opencode_api_key)


settings = Settings()
