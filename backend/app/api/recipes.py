"""Recipe read endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_ctx
from app.errors import NotFoundError
from app.runtime import AppContext

router = APIRouter(prefix="/recipes", tags=["recipes"])


@router.get("")
async def list_recipes(ctx: AppContext = Depends(get_ctx)) -> dict:
    recipes = await ctx.db.select("recipes", order="name.asc")
    result = []
    for recipe in recipes:
        steps = await ctx.db.select(
            "steps", columns="id,target_time_seconds", filters=[("recipe_id", "eq." + recipe["id"])]
        )
        result.append(
            {
                **recipe,
                "step_count": len(steps),
                "estimated_seconds": sum(int(step.get("target_time_seconds") or 0) for step in steps),
            }
        )
    return {"recipes": result}


@router.get("/{recipe_id}")
async def get_recipe(recipe_id: str, ctx: AppContext = Depends(get_ctx)) -> dict:
    recipe = await ctx.db.first("recipes", filters=[("id", "eq." + recipe_id)])
    if not recipe:
        raise NotFoundError("Ricetta non trovata")
    steps = await ctx.db.select(
        "steps", filters=[("recipe_id", "eq." + recipe_id)], order="position.asc"
    )
    step_ids = [step["id"] for step in steps]
    substeps = (
        await ctx.db.select(
            "substeps",
            filters=[("step_id", "in.(" + ",".join(step_ids) + ")")],
            order="position.asc",
        )
        if step_ids
        else []
    )
    ingredients = await ctx.db.select(
        "ingredients", filters=[("recipe_id", "eq." + recipe_id)], order="quantity_g.desc"
    )
    versions = await ctx.db.select(
        "recipe_versions",
        filters=[("recipe_id", "eq." + recipe_id)],
        order="created_at.desc",
    )
    averages = await ctx.db.select(
        "recipe_step_averages", filters=[("recipe_id", "eq." + recipe_id)]
    )
    return {
        "recipe": recipe,
        "steps": steps,
        "substeps": substeps,
        "ingredients": ingredients,
        "versions": versions,
        "averages": averages,
    }
