"""Rebuild the R04 knowledge base with real OpenCode Go embeddings.

Usage (from the repository root):
    python scripts/rebuild_knowledge_base.py

The script talks to Supabase through the public REST API, so it needs only
SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY and OPENCODE_API_KEY in .env.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
OPENCODE_KEY = os.environ["OPENCODE_API_KEY"]
BASE_URL = os.environ.get("OPENCODE_BASE_URL", "https://opencode.ai/inference/go").rstrip("/")
if BASE_URL.endswith("/v1"):
    BASE_URL = BASE_URL[: -len("/v1")]
EMBEDDING_MODEL = os.environ.get("OPENCODE_EMBEDDING_MODEL", "text-embedding-3-small")
RECIPE_CODE = os.environ.get("DEMO_RECIPE_CODE", "R04")

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
}

ALIASES = {
    1: "pesatura, pesare gli ingredienti, weighing",
    2: "riso, riso nero, cottura del riso, rice",
    3: "lenticchie, lenticchie nere, lentils",
    4: "curry, verdure, zucca, porri, brasiera",
    5: "mescolare, unione lenticchie e curry, mixing",
    6: "porzionamento, porzioni, vaschette, portioning",
    7: "abbattimento, abbattere, blast chiller, freddo",
    8: "confezionamento, packaging, flow-pack",
}


def get(path: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    response = httpx.get(
        f"{SUPABASE_URL}/rest/v1/{path}", params=params, headers=HEADERS, timeout=30
    )
    response.raise_for_status()
    return response.json()


def post(path: str, payload: Any) -> list[dict[str, Any]]:
    response = httpx.post(
        f"{SUPABASE_URL}/rest/v1/{path}",
        json=payload,
        headers={**HEADERS, "Prefer": "return=representation"},
        timeout=60,
    )
    response.raise_for_status()
    return response.json() if response.content else []


def delete(path: str, params: dict[str, Any]) -> None:
    response = httpx.delete(
        f"{SUPABASE_URL}/rest/v1/{path}", params=params, headers=HEADERS, timeout=30
    )
    response.raise_for_status()


def embed(texts: list[str]) -> list[list[float]]:
    response = httpx.post(
        f"{BASE_URL}/openai/v1/embeddings",
        json={"model": EMBEDDING_MODEL, "input": texts, "encoding_format": "float"},
        headers={
            "Authorization": f"Bearer {OPENCODE_KEY}",
            "Content-Type": "application/json",
            "User-Agent": "hummy-kb-builder/1.0",
        },
        timeout=120,
    )
    response.raise_for_status()
    rows = sorted(response.json()["data"], key=lambda row: row["index"])
    return [row["embedding"] for row in rows]


def build_chunks(recipe: dict[str, Any], version: dict[str, Any] | None, steps: list[dict[str, Any]], ingredients: list[dict[str, Any]]) -> list[dict[str, Any]]:
    code = recipe.get("cooki_recipe_id") or "R04"
    name = recipe.get("name") or "Recipe"
    chunks: list[dict[str, Any]] = []

    bom_text = " | ".join(
        f'{item["name"]} {float(item.get("quantity_g") or 0):.2f} g ({item.get("percentage")}%)'
        for item in ingredients
    )
    overview = (
        f"Ricetta {code} {name}. Status ACTIVE. BOM/batch size {float(recipe.get('default_yield_g') or 0):.2f} g di resa, "
        f"porzione standard {recipe.get('default_portion_g')} g. "
        f"Descrizione: {recipe.get('description') or ''}. "
        f"Distinta base: {bom_text}."
    )
    chunks.append(
        {
            "entity_type": "recipe_overview",
            "entity_id": recipe["id"],
            "recipe_id": recipe["id"],
            "content": overview,
            "metadata": {"recipe_code": code, "mode": "both", "kind": "overview"},
        }
    )

    for step in steps:
        position = int(step["position"])
        target_min = (step.get("target_time_seconds") or 0) / 60
        alias = ALIASES.get(position, "")
        for mode, field in (("verbose", "description_verbose"), ("synthetic", "description_synthetic")):
            content = (
                f"Ricetta {code} {name}. Step {position}: {step['title']}. "
                f"Macchinario: {step.get('machinery') or 'n/d'}. "
                f"Tempo target: {target_min:g} minuti. Alias operativi: {alias}. "
                f"Istruzioni ({mode}): {step.get(field) or ''}"
            )
            chunks.append(
                {
                    "entity_type": "step",
                    "entity_id": step["id"],
                    "recipe_id": recipe["id"],
                    "content": content,
                    "metadata": {
                        "recipe_code": code,
                        "step_id": step["id"],
                        "position": position,
                        "mode": mode,
                        "machinery": step.get("machinery"),
                        "target_time_seconds": step.get("target_time_seconds"),
                    },
                }
            )

    if ingredients:
        chunks.append(
            {
                "entity_type": "ingredients_bom",
                "entity_id": recipe["id"],
                "recipe_id": recipe["id"],
                "content": (
                    f"Ricetta {code} {name}. Distinta base completa: {bom_text}. "
                    "Porzionamento: 140 g di riso nero + 220 g di curry = 360 g per porzione "
                    "(il foglio AVG PORTION WEIGHT indica 350 g, da confermare). "
                    "PACKS/BATCH: 503."
                ),
                "metadata": {"recipe_code": code, "mode": "both", "kind": "bom"},
            }
        )

    machinery = sorted({step.get("machinery") for step in steps if step.get("machinery")})
    if machinery:
        chunks.append(
            {
                "entity_type": "equipment",
                "entity_id": recipe["id"],
                "recipe_id": recipe["id"],
                "content": (
                    f"Ricetta {code} {name}. Macchinari usati: " + ", ".join(machinery) + ". "
                    "Step associati: "
                    + "; ".join(
                        f'{step["position"]}. {step["title"]} ({step.get("machinery")})'
                        for step in steps
                    )
                ),
                "metadata": {"recipe_code": code, "mode": "both", "kind": "equipment"},
            }
        )

    if version and version.get("synthetic_content"):
        chunks.append(
            {
                "entity_type": "recipe_version",
                "entity_id": version["id"],
                "recipe_id": recipe["id"],
                "content": (
                    f"Ricetta {code} {name}, versione {version.get('version_label')}. "
                    f"Procedura sintetica: {version['synthetic_content']}"
                ),
                "metadata": {
                    "recipe_code": code,
                    "mode": "synthetic",
                    "kind": "version",
                    "version_label": version.get("version_label"),
                },
            }
        )
    return chunks


def main() -> None:
    recipes = get("recipes", {"select": "*", "cooki_recipe_id": f"eq.{RECIPE_CODE}"})
    if not recipes:
        print(f"Nessuna ricetta {RECIPE_CODE} trovata. Esegui prima scripts/seed_recipes.py")
        sys.exit(1)
    recipe = recipes[0]
    recipe_id = recipe["id"]
    steps = get("steps", {"select": "*", "recipe_id": f"eq.{recipe_id}", "order": "position.asc"})
    ingredients = get(
        "ingredients", {"select": "*", "recipe_id": f"eq.{recipe_id}", "order": "quantity_g.desc"}
    )
    versions = get(
        "recipe_versions",
        {
            "select": "*",
            "recipe_id": f"eq.{recipe_id}",
            "is_active": "eq.true",
            "order": "created_at.desc",
            "limit": "1",
        },
    )
    version = versions[0] if versions else None

    chunks = build_chunks(recipe, version, steps, ingredients)
    print(f"Ricetta {RECIPE_CODE}: {len(steps)} step, {len(ingredients)} ingredienti, {len(chunks)} chunk")

    delete("embeddings", {"recipe_id": f"eq.{recipe_id}"})

    embedded = 0
    for offset in range(0, len(chunks), 16):
        batch = chunks[offset : offset + 16]
        vectors = embed([chunk["content"] for chunk in batch])
        rows = [{**chunk, "embedding": vector} for chunk, vector in zip(batch, vectors)]
        post("embeddings", rows)
        embedded += len(rows)
        print(f"  embeddings {embedded}/{len(chunks)}")
        time.sleep(0.2)

    print("Knowledge base pronta.")


if __name__ == "__main__":
    main()
