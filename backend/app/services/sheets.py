"""Google Sheets sync with graceful demo-mode simulation."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from app.config import Settings
from app.utils import human_duration, iso

logger = logging.getLogger(__name__)


def _execution_row(bundle: dict[str, Any]) -> list[Any]:
    recipe = bundle["recipe"]
    execution = bundle["execution"]
    version = bundle.get("version") or {}
    steps = bundle["steps"]
    step_summary = " | ".join(
        f'{step["position"]}. {step["title"]}: '
        f'{human_duration(step.get("actual_duration_seconds") or step.get("target_time_seconds"))} '
        f'({step["status"]})'
        for step in steps
    )
    notes = " | ".join(
        f'{step["position"]}. {step["notes"]}' for step in steps if step.get("notes")
    )
    return [
        iso(),
        recipe.get("cooki_recipe_id") or "",
        recipe.get("name") or "",
        version.get("version_label") or "",
        execution.get("lotto") or "",
        execution.get("batch_size_total") or "",
        execution.get("machinery_used") or "",
        execution.get("status") or "",
        bundle.get("stats", {}).get("progress_pct", 0),
        step_summary,
        notes,
    ]


def _append_with_service_account(settings: Settings, row: list[Any]) -> None:
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    credentials = service_account.Credentials.from_service_account_file(
        settings.google_service_account_file,
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    service = build("sheets", "v4", credentials=credentials, cache_discovery=False)
    service.spreadsheets().values().append(
        spreadsheetId=settings.google_spreadsheet_id,
        range=settings.google_sheet_range,
        valueInputOption="USER_ENTERED",
        insertDataOption="INSERT_ROWS",
        body={"values": [row]},
    ).execute()


async def sync_bundle_to_sheets(settings: Settings, bundle: dict[str, Any]) -> dict[str, Any]:
    row = _execution_row(bundle)
    configured = bool(
        settings.google_spreadsheet_id
        and settings.google_service_account_file
        and Path(settings.google_service_account_file).exists()
    )
    if not configured:
        return {
            # The live demo table allows only ok/error; the simulated flag and
            # message preserve the distinction for the UI.
            "status": "ok",
            "simulated": True,
            "message": (
                "Sincronizzazione completata in modalità demo: dati preparati per Google Sheets. "
                "Configura GOOGLE_SERVICE_ACCOUNT_FILE e GOOGLE_SPREADSHEET_ID per la scrittura reale."
            ),
            "spreadsheet_id": settings.google_spreadsheet_id or "demo-spreadsheet",
            "range": settings.google_sheet_range,
            "row": row,
        }
    try:
        await asyncio.to_thread(_append_with_service_account, settings, row)
        return {
            "status": "ok",
            "message": "Esecuzione sincronizzata su Google Sheets.",
            "spreadsheet_id": settings.google_spreadsheet_id,
            "range": settings.google_sheet_range,
            "row": row,
        }
    except Exception as exc:  # pragma: no cover - depends on external credentials
        logger.exception("Google Sheets sync failed")
        return {
            "status": "error",
            "message": f"Sincronizzazione Google Sheets fallita: {exc}",
            "spreadsheet_id": settings.google_spreadsheet_id,
            "range": settings.google_sheet_range,
            "error": str(exc)[:500],
        }
