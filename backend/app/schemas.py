"""Pydantic request/response schemas for the demo API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class CommandRequest(BaseModel):
    execution_id: str | None = None
    text: str = Field(min_length=1, max_length=1200)
    source: Literal["voice", "text", "pedal"] = "text"
    client_message_id: str | None = None


class TimerStartRequest(BaseModel):
    execution_id: str | None = None
    step_id: str | None = None
    step_position: int | None = None
    step_title: str | None = None
    # Opzionali: se assenti si usa il substep attivo o il prossimo da fare.
    substep_id: str | None = None
    substep_position: int | None = None


class TimerStopRequest(TimerStartRequest):
    notes: str | None = None


class TimerAdjustRequest(TimerStartRequest):
    delta_seconds: int | None = None
    set_elapsed_seconds: int | None = None
    reason: str | None = None


class StepActionRequest(TimerStartRequest):
    reason: str | None = None


class StepNoteRequest(TimerStartRequest):
    note: str = Field(min_length=1, max_length=600)


class StepTargetRequest(TimerStartRequest):
    target_time_seconds: int | None = None
    target_minutes: float | None = None


class RestartRequest(BaseModel):
    execution_id: str | None = None
    new_lotto: str | None = None


class SyncRequest(BaseModel):
    execution_id: str | None = None


class ResetRequest(BaseModel):
    execution_id: str | None = None


class ToolTrace(BaseModel):
    name: str
    ok: bool
    summary: str
    duration_ms: int
    args: dict[str, Any] = Field(default_factory=dict)


class CommandResponse(BaseModel):
    ok: bool
    execution_id: str
    message: dict[str, Any] | None = None
    tool_trace: list[ToolTrace] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)
    bundle: dict[str, Any] | None = None
