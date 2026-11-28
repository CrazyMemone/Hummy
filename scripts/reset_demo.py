"""Reset the live demo to a pitch-ready state.

Usage:
    python scripts/reset_demo.py
    python scripts/reset_demo.py --execution-id <uuid> --api http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ripristina la demo Hummy")
    parser.add_argument("--api", default=os.environ.get("HUMMY_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--execution-id", default=os.environ.get("DEFAULT_EXECUTION_ID"))
    args = parser.parse_args()

    api = args.api.rstrip("/")
    try:
        if not args.execution_id:
            bootstrap = httpx.get(f"{api}/api/bootstrap", timeout=20)
            bootstrap.raise_for_status()
            args.execution_id = bootstrap.json()["bundle"]["execution"]["id"]

        response = httpx.post(
            f"{api}/api/demo/reset",
            json={"execution_id": args.execution_id},
            timeout=60,
        )
        response.raise_for_status()
        bundle = response.json()["bundle"]
        stats = bundle["stats"]
        current = next(
            (step for step in bundle["steps"] if step["id"] == bundle["execution"]["current_step_id"]),
            None,
        )
        print("Demo ripristinata.")
        print(f"  Ricetta:  {bundle['recipe']['cooki_recipe_id']} - {bundle['recipe']['name']}")
        print(f"  Lotto:    {bundle['execution']['lotto']}")
        print(f"  Step:     {stats['completed_steps']}/{stats['total_steps']} completati")
        print(
            "  Corrente: "
            + (f"{current['position']}. {current['title']}" if current else "n/d")
        )
        print(f"  Messaggi: {len(bundle['messages'])}")
    except httpx.HTTPError as exc:
        print(f"Impossibile contattare il backend su {api}: {exc}", file=sys.stderr)
        print("Avvia FastAPI con: cd backend && python -m uvicorn app.main:app --port 8000", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
