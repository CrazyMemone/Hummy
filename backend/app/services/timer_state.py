"""Event-sourced timer state shared by the bundle builder and operations."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.utils import iso, parse_iso, utcnow

TIMER_ACTIVE_EVENTS = {"started", "resumed"}
TIMER_PAUSED_EVENTS = {"paused"}


def event_substep_id(event: dict[str, Any]) -> str | None:
    """Substep a cui appartiene un evento timer (None = timer di step)."""

    payload = event.get("payload") or {}
    value = payload.get("substep_id")
    return str(value) if value else None


def split_events(
    events: list[dict[str, Any]] | None,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Separa gli eventi di step da quelli dei singoli substep.

    I timer dei substep riusano `timer_events` (stesso step_execution_id) con
    `payload.substep_id`: nessuna colonna nuova e i delete per step/esecuzione
    continuano a pulire tutto.
    """

    step_level: list[dict[str, Any]] = []
    by_substep: dict[str, list[dict[str, Any]]] = {}
    for event in events or []:
        substep_id = event_substep_id(event)
        if substep_id:
            by_substep.setdefault(substep_id, []).append(event)
        else:
            step_level.append(event)
    return step_level, by_substep


def substep_outcome(events: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Stato finale di un substep: completed/skipped con durata, se fermato."""

    ordered = sorted(events or [], key=lambda event: event.get("occurred_at") or "")
    if not ordered or ordered[-1].get("event_type") != "stopped":
        return {"done": False}
    payload = ordered[-1].get("payload") or {}
    return {
        "done": True,
        "skipped": bool(payload.get("skipped")),
        "duration_seconds": int(payload.get("duration_seconds") or 0),
        "ended_at": ordered[-1].get("occurred_at"),
    }


def compute_timer_state(
    events: list[dict[str, Any]] | None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute elapsed/running/paused state from `timer_events`.

    Supported events:
      started, resumed, paused, reset, adjusted, stopped

    `adjusted` payload carries `delta_seconds` (positive or negative). The
    elapsed time is clamped at zero. A running timer adds the current interval;
    a paused timer keeps the accumulated elapsed.
    """

    now = now or utcnow()
    ordered = sorted(
        events or [],
        key=lambda event: event.get("occurred_at") or "",
    )

    elapsed = 0.0
    running = False
    paused = False
    run_start: datetime | None = None
    first_start: datetime | None = None
    paused_at: datetime | None = None
    last_event_type: str | None = None

    for event in ordered:
        occurred = parse_iso(event.get("occurred_at")) or now
        event_type = event.get("event_type")
        payload = event.get("payload") or {}
        last_event_type = event_type

        if event_type in TIMER_ACTIVE_EVENTS:
            if payload.get("reset"):
                elapsed = 0.0
                running = True
                paused = False
                run_start = occurred
                first_start = occurred
                paused_at = None
            elif "adjust_delta_seconds" in payload:
                if running and run_start:
                    elapsed += max(0.0, (occurred - run_start).total_seconds())
                run_start = occurred
                elapsed = max(
                    0.0, elapsed + float(payload.get("adjust_delta_seconds") or 0)
                )
            elif not running:
                running = True
                paused = False
                run_start = occurred
                if first_start is None:
                    first_start = occurred
                paused_at = None
        elif event_type in TIMER_PAUSED_EVENTS:
            if running and run_start:
                elapsed += max(0.0, (occurred - run_start).total_seconds())
            running = False
            paused = True
            run_start = None
            paused_at = occurred
            if payload.get("reset"):
                elapsed = 0.0
            elif "adjust_delta_seconds" in payload:
                elapsed = max(
                    0.0, elapsed + float(payload.get("adjust_delta_seconds") or 0)
                )
        elif event_type == "stopped":
            if running and run_start:
                elapsed += max(0.0, (occurred - run_start).total_seconds())
            running = False
            paused = False
            run_start = None
        elif event_type == "reset":
            # Legacy/forward-compatible event type; the live demo schema only
            # accepts started/paused/resumed/stopped, so new rows use markers.
            elapsed = 0.0
            if running:
                run_start = occurred
            paused_at = None if running else occurred
        elif event_type == "adjusted":
            if running and run_start:
                elapsed += max(0.0, (occurred - run_start).total_seconds())
                run_start = occurred
            delta = float(payload.get("delta_seconds") or 0)
            elapsed = max(0.0, elapsed + delta)

    live_elapsed = elapsed
    if running and run_start:
        live_elapsed += max(0.0, (now - run_start).total_seconds())

    return {
        "exists": last_event_type is not None,
        "running": running,
        "paused": paused,
        "elapsed_seconds": int(round(live_elapsed)),
        "base_elapsed_seconds": int(round(elapsed)),
        "started_at": iso(first_start) if first_start else None,
        "paused_at": iso(paused_at) if paused_at else None,
        "last_event_type": last_event_type,
    }
