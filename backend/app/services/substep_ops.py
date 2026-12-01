"""Timer per substep e aggiornamento delle medie.

Regole
* I substep di uno step si eseguono nell'ordine della ricetta: si può avviare
  solo il primo substep non ancora fatto.
* Uno step può avere un solo substep attivo (in corso o in pausa) alla volta,
  ma più step possono lavorare in parallelo (es. riso in cottura mentre si
  sciacquano le lenticchie).
* Fermare un substep salva la durata reale (fine - avvio, al netto di pause e
  correzioni) e aggiorna la media del substep: totale, uomo e macchina.
* Quando l'ultimo substep è fatto, lo step si completa con durata = somma dei
  substep e l'esecuzione avanza.

Gli eventi riusano `timer_events` con `payload.substep_id` (vedi timer_state).
"""

from __future__ import annotations

import logging
from typing import Any

from app.db import SupabaseError
from app.errors import OperationError
from app.runtime import AppContext
from app.services import execution_ops as ops
from app.services.bundle import build_execution_bundle, substep_times
from app.services.planner import short_duration
from app.services.timer_state import compute_timer_state, split_events, substep_outcome
from app.utils import iso

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Lettura stato
# ---------------------------------------------------------------------------
async def load_substeps(ctx: AppContext, step_id: str) -> list[dict[str, Any]]:
    return await ctx.db.select(
        "substeps", filters=[("step_id", "eq." + step_id)], order="position.asc"
    )


def resolve_substep(
    substeps: list[dict[str, Any]],
    *,
    substep_id: str | None = None,
    substep_position: int | None = None,
) -> dict[str, Any] | None:
    if substep_id:
        found = next((s for s in substeps if str(s["id"]) == str(substep_id)), None)
        if not found:
            raise OperationError(f"Substep {substep_id} non trovato in questo step")
        return found
    if substep_position is not None:
        found = next(
            (s for s in substeps if int(s["position"]) == int(substep_position)), None
        )
        if not found:
            raise OperationError(
                f"Substep {substep_position} non trovato: lo step ha {len(substeps)} substep"
            )
        return found
    return None


async def _states(
    ctx: AppContext, step_exec_id: str, substeps: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    events = await ops.timer_events(ctx, step_exec_id)
    _, by_substep = split_events(events)
    states: dict[str, dict[str, Any]] = {}
    for sub in substeps:
        sub_events = by_substep.get(str(sub["id"]), [])
        timer = compute_timer_state(sub_events)
        outcome = substep_outcome(sub_events)
        states[str(sub["id"])] = {"timer": timer, "outcome": outcome}
    return states


def _is_done(states: dict[str, dict[str, Any]], sub: dict[str, Any]) -> bool:
    return bool(states[str(sub["id"])]["outcome"]["done"])


def _active(
    states: dict[str, dict[str, Any]], substeps: list[dict[str, Any]]
) -> dict[str, Any] | None:
    for sub in substeps:
        state = states[str(sub["id"])]
        if state["outcome"]["done"]:
            continue
        if state["timer"]["running"] or state["timer"]["paused"]:
            return sub
    return None


def _label(step: dict[str, Any], sub: dict[str, Any], total: int) -> str:
    return (
        f'substep {sub["position"]}/{total} "{sub.get("description") or step["title"]}" '
        f'dello step {step["position"]} "{step["title"]}"'
    )


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _times_text(sub: dict[str, Any]) -> str:
    est = substep_times(sub)["estimate"]
    source = "media" if est["source"] == "media" else "base"
    return (
        f'stima {short_duration(est["total_seconds"])}, {source}: uomo '
        f'{short_duration(est["human_seconds"])}, macchina {short_duration(est["machine_seconds"])}'
    )


async def _event(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    step: dict[str, Any],
    step_exec: dict[str, Any],
    sub: dict[str, Any],
    event_type: str,
    payload: dict[str, Any],
    occurred_at: str | None = None,
) -> None:
    await ops._insert_timer_event(
        ctx,
        execution_id=execution["id"],
        step_execution_id=step_exec["id"],
        event_type=event_type,
        occurred_at=occurred_at,
        payload={
            "substep_id": str(sub["id"]),
            "substep_position": sub["position"],
            "step_position": step["position"],
            **payload,
        },
    )


async def _broadcast_timer(
    ctx: AppContext,
    execution: dict[str, Any],
    step: dict[str, Any],
    sub: dict[str, Any],
    event_type: str,
    **extra: Any,
) -> None:
    await ctx.hub.broadcast(
        execution["id"],
        {
            "type": event_type,
            "execution_id": execution["id"],
            "step_id": step["id"],
            "step_position": step["position"],
            "substep_id": str(sub["id"]),
            "substep_position": sub["position"],
            **extra,
        },
    )


# ---------------------------------------------------------------------------
# Sous-chef: suggerimento dal piano ottimizzato
# ---------------------------------------------------------------------------
async def sous_chef_hint(
    ctx: AppContext,
    execution_id: str,
    *,
    focus_substep_id: str | None = None,
) -> tuple[str, dict[str, Any] | None]:
    """Frase breve con cosa fare adesso / mentre una macchina lavora."""

    try:
        bundle = await build_execution_bundle(ctx, execution_id, include_messages=False)
    except Exception as exc:  # pragma: no cover - il suggerimento non deve rompere l'azione
        logger.warning("Piano non disponibile: %s", exc)
        return "", None
    plan = bundle.get("plan") or {}
    parts: list[str] = []

    waiting = [
        item
        for item in plan.get("while_waiting") or []
        if not focus_substep_id or item["waiting_on"].get("substep_id") == focus_substep_id
    ]
    for item in waiting[:1]:
        meanwhile = item.get("do_meanwhile") or []
        if meanwhile:
            parts.append(
                f'Mentre la macchina lavora ({short_duration(item["waiting_on"]["remaining_seconds"])}) '
                "puoi: "
                + "; ".join(
                    m["label"]
                    + (f' ({m["operator"]})' if m.get("operator") else "")
                    + (f' tra {short_duration(m["start_seconds"])}' if m.get("start_seconds") else "")
                    for m in meanwhile[:2]
                )
                + "."
            )

    now_actions = [
        task
        for task in plan.get("now") or []
        if task.get("substep_id") != focus_substep_id
    ]
    if now_actions and not parts:
        parts.append(
            "Sous-chef: avvia ora "
            + "; ".join(
                f'step {t["step_position"]}.{t["substep_position"]} "{t["description"]}"'
                + (f' ({t["operator"]})' if t.get("operator") else "")
                if t.get("substep_position")
                else f'step {t["step_position"]} "{t["step_title"]}"'
                for t in now_actions[:2]
            )
            + "."
        )
    if plan.get("makespan_seconds"):
        saving = plan.get("saving_seconds") or 0
        parts.append(
            f'Fine stimata tra {short_duration(plan["makespan_seconds"])}'
            + (f", {short_duration(saving)} risparmiati col piano ottimizzato." if saving else ".")
        )
    return " ".join(parts), plan


# ---------------------------------------------------------------------------
# Medie
# ---------------------------------------------------------------------------
async def record_sample(
    ctx: AppContext, sub: dict[str, Any], duration_seconds: int
) -> dict[str, Any] | None:
    """Aggiorna la media mobile del substep con un nuovo tempo reale.

    Il cronometro misura il tempo totale (fine - avvio). Uomo e macchina sono
    ripartiti in proporzione ai tempi base del substep (es. una cottura in
    pressione con uomo 0 aggiorna solo il tempo macchina).
    """

    if duration_seconds <= 0:
        return None
    times = substep_times(sub)
    base = times["base"]
    total_base = base["total_seconds"] or 0
    if total_base > 0:
        human_ratio = min(1.0, base["human_seconds"] / total_base)
        machine_ratio = min(1.0, base["machine_seconds"] / total_base)
    else:
        mode = (sub.get("resource_mode") or "human").lower()
        human_ratio = 0.0 if mode == "machine" else 1.0
        machine_ratio = 0.0 if mode == "human" else 1.0
    sample = {
        "total": float(duration_seconds),
        "human": duration_seconds * human_ratio,
        "machine": duration_seconds * machine_ratio,
    }
    n = int(sub.get("sample_count") or 0)
    previous = times["average"] or {}

    def mean(key: str, prev_key: str) -> float:
        old = previous.get(prev_key)
        if n <= 0 or old is None:
            return sample[key]
        return (float(old) * n + sample[key]) / (n + 1)

    payload = {
        "avg_total_seconds": round(mean("total", "total_seconds"), 1),
        "avg_human_seconds": round(mean("human", "human_seconds"), 1),
        "avg_machine_seconds": round(mean("machine", "machine_seconds"), 1),
        "sample_count": n + 1,
    }
    try:
        await ctx.db.update("substeps", payload, filters=[("id", "eq." + str(sub["id"]))])
    except SupabaseError as exc:
        logger.warning(
            "Media substep non salvata (applica supabase/migrations/002_*.sql): %s", exc
        )
        return None
    return payload


# ---------------------------------------------------------------------------
# Operazioni
# ---------------------------------------------------------------------------
async def start(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    step: dict[str, Any],
    substeps: list[dict[str, Any]],
    substep_id: str | None = None,
    substep_position: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    step_exec = await ops.ensure_step_execution(ctx, execution["id"], step)
    if step_exec.get("status") in ("completed", "skipped"):
        raise OperationError(f'Lo step "{step["title"]}" è già {step_exec["status"]}.')
    states = await _states(ctx, step_exec["id"], substeps)
    target = resolve_substep(substeps, substep_id=substep_id, substep_position=substep_position)
    active = _active(states, substeps)
    total = len(substeps)

    if active:
        if target is None or str(target["id"]) == str(active["id"]):
            timer = states[str(active["id"])]["timer"]
            if timer["running"]:
                return {
                    "ok": True,
                    "already_running": True,
                    "message": (
                        f"Il {_label(step, active, total)} è già in corso da "
                        f'{short_duration(timer["elapsed_seconds"])}.'
                    ),
                    "step": step,
                    "substep": active,
                    "elapsed_seconds": timer["elapsed_seconds"],
                }
            return await resume(
                ctx,
                execution=execution,
                steps=steps,
                step=step,
                substeps=substeps,
                substep_id=str(active["id"]),
                source=source,
            )
        state_word = "in corso" if states[str(active["id"])]["timer"]["running"] else "in pausa"
        raise OperationError(
            f'Il substep {active["position"]} "{active.get("description")}" è ancora {state_word}: '
            f'fermalo prima di avviare il substep {target["position"]}.'
        )

    if target is None:
        target = next((s for s in substeps if not _is_done(states, s)), None)
        if target is None:
            return await _complete_step(
                ctx,
                execution=execution,
                steps=steps,
                step=step,
                step_exec=step_exec,
                substeps=substeps,
                states=states,
                source=source,
            )
    if _is_done(states, target):
        raise OperationError(
            f'Il substep {target["position"]} "{target.get("description")}" è già completato.'
        )
    earlier = [
        s for s in substeps if int(s["position"]) < int(target["position"]) and not _is_done(states, s)
    ]
    if earlier:
        first = earlier[0]
        raise OperationError(
            "Seguiamo l'ordine della ricetta: prima va fatto il substep "
            f'{first["position"]} "{first.get("description")}".'
        )

    await ops._clear_other_ready_currents(ctx, execution, steps, keep_step_id=step["id"])
    started_at = iso()
    est = substep_times(target)["estimate"]
    await _event(
        ctx,
        execution=execution,
        step=step,
        step_exec=step_exec,
        sub=target,
        event_type="started",
        occurred_at=started_at,
        payload={"target_time_seconds": est["total_seconds"], "source": source},
    )
    await ctx.db.update(
        "step_executions",
        {
            "status": "current",
            "started_at": step_exec.get("started_at") or started_at,
            "ended_at": None,
            "actual_duration_seconds": None,
        },
        filters=[("id", "eq." + step_exec["id"])],
    )
    await ops._update_execution_current(ctx, execution["id"], step["id"])
    await ops._broadcast_step(ctx, execution["id"], step, "current")
    await _broadcast_timer(
        ctx,
        execution,
        step,
        target,
        "timer_started",
        started_at=started_at,
        target_time_seconds=est["total_seconds"],
    )
    hint, plan = await sous_chef_hint(ctx, execution["id"], focus_substep_id=str(target["id"]))
    message = f"Avviato il {_label(step, target, total)}: {_times_text(target)}."
    if hint:
        message += " " + hint
    return {
        "ok": True,
        "message": message,
        "step": step,
        "substep": target,
        "step_execution_id": step_exec["id"],
        "started_at": started_at,
        "target_time_seconds": est["total_seconds"],
        "elapsed_seconds": 0,
        "plan_summary": (plan or {}).get("summary"),
    }


async def _require_active(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    step: dict[str, Any],
    substeps: list[dict[str, Any]],
    substep_id: str | None,
    substep_position: int | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, dict[str, Any]]]:
    step_exec = await ops.get_step_execution(ctx, execution["id"], step["id"])
    if not step_exec:
        raise OperationError(f'Lo step "{step["title"]}" non è ancora stato avviato.')
    states = await _states(ctx, step_exec["id"], substeps)
    target = resolve_substep(substeps, substep_id=substep_id, substep_position=substep_position)
    if target is None:
        target = _active(states, substeps)
    if target is None:
        nxt = next((s for s in substeps if not _is_done(states, s)), None)
        hint = (
            f' Il prossimo è il substep {nxt["position"]} "{nxt.get("description")}".'
            if nxt
            else ""
        )
        raise OperationError(
            f'Nessun substep in corso nello step {step["position"]} "{step["title"]}".{hint}'
        )
    return step_exec, target, states[str(target["id"])], states


async def pause(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    step: dict[str, Any],
    substeps: list[dict[str, Any]],
    substep_id: str | None = None,
    substep_position: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    step_exec, sub, state, _ = await _require_active(
        ctx,
        execution=execution,
        step=step,
        substeps=substeps,
        substep_id=substep_id,
        substep_position=substep_position,
    )
    timer = state["timer"]
    total = len(substeps)
    if not timer["running"]:
        if timer["paused"]:
            return {
                "ok": True,
                "already_paused": True,
                "message": f'Il {_label(step, sub, total)} è già in pausa a {short_duration(timer["elapsed_seconds"])}.',
                "step": step,
                "substep": sub,
            }
        raise OperationError(f"Il {_label(step, sub, total)} non è in corso.")
    paused_at = iso()
    await _event(
        ctx,
        execution=execution,
        step=step,
        step_exec=step_exec,
        sub=sub,
        event_type="paused",
        occurred_at=paused_at,
        payload={"elapsed_seconds": timer["elapsed_seconds"], "source": source},
    )
    await _broadcast_timer(
        ctx, execution, step, sub, "timer_paused",
        elapsed_seconds=timer["elapsed_seconds"], paused_at=paused_at,
    )
    return {
        "ok": True,
        "message": (
            f'{_cap(_label(step, sub, total))} in pausa a '
            f'{short_duration(timer["elapsed_seconds"])}. Il substep resta aperto.'
        ),
        "step": step,
        "substep": sub,
        "elapsed_seconds": timer["elapsed_seconds"],
    }


async def resume(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    step: dict[str, Any],
    substeps: list[dict[str, Any]],
    substep_id: str | None = None,
    substep_position: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    step_exec = await ops.ensure_step_execution(ctx, execution["id"], step)
    states = await _states(ctx, step_exec["id"], substeps)
    target = resolve_substep(substeps, substep_id=substep_id, substep_position=substep_position)
    if target is None:
        target = _active(states, substeps)
    if target is None or not states[str(target["id"])]["timer"]["paused"]:
        if target is not None and states[str(target["id"])]["timer"]["running"]:
            return {
                "ok": True,
                "already_running": True,
                "message": f"Il {_label(step, target, len(substeps))} è già in corso.",
                "step": step,
                "substep": target,
            }
        # Niente da riprendere: avvia il prossimo substep.
        return await start(
            ctx,
            execution=execution,
            steps=steps,
            step=step,
            substeps=substeps,
            substep_id=str(target["id"]) if target else None,
            source=source,
        )
    timer = states[str(target["id"])]["timer"]
    await ops._clear_other_ready_currents(ctx, execution, steps, keep_step_id=step["id"])
    resumed_at = iso()
    await _event(
        ctx,
        execution=execution,
        step=step,
        step_exec=step_exec,
        sub=target,
        event_type="resumed",
        occurred_at=resumed_at,
        payload={"elapsed_seconds": timer["elapsed_seconds"], "source": source},
    )
    await ctx.db.update(
        "step_executions",
        {"status": "current", "ended_at": None},
        filters=[("id", "eq." + step_exec["id"])],
    )
    await ops._update_execution_current(ctx, execution["id"], step["id"])
    await ops._broadcast_step(ctx, execution["id"], step, "current")
    await _broadcast_timer(
        ctx, execution, step, target, "timer_resumed",
        elapsed_seconds=timer["elapsed_seconds"], resumed_at=resumed_at,
    )
    return {
        "ok": True,
        "message": (
            f'{_cap(_label(step, target, len(substeps)))} ripreso da '
            f'{short_duration(timer["elapsed_seconds"])}.'
        ),
        "step": step,
        "substep": target,
        "elapsed_seconds": timer["elapsed_seconds"],
    }


async def reset(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    step: dict[str, Any],
    substeps: list[dict[str, Any]],
    substep_id: str | None = None,
    substep_position: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    step_exec, sub, state, _ = await _require_active(
        ctx,
        execution=execution,
        step=step,
        substeps=substeps,
        substep_id=substep_id,
        substep_position=substep_position,
    )
    timer = state["timer"]
    if not (timer["running"] or timer["paused"]):
        raise OperationError(f'Il {_label(step, sub, len(substeps))} non è attivo.')
    reset_at = iso()
    await _event(
        ctx,
        execution=execution,
        step=step,
        step_exec=step_exec,
        sub=sub,
        # Stesso marker dei timer di step: lo schema accetta solo
        # started/paused/resumed/stopped.
        event_type="started" if timer["running"] else "paused",
        occurred_at=reset_at,
        payload={"reset": True, "previous_elapsed_seconds": timer["elapsed_seconds"], "source": source},
    )
    await _broadcast_timer(
        ctx, execution, step, sub, "timer_reset",
        running=timer["running"], paused=timer["paused"],
        previous_elapsed_seconds=timer["elapsed_seconds"], reset_at=reset_at,
    )
    mode = "ripartito da zero" if timer["running"] else "in pausa a zero"
    return {
        "ok": True,
        "message": f'{_cap(_label(step, sub, len(substeps)))} azzerato e {mode}. Non è stato completato.',
        "step": step,
        "substep": sub,
        "elapsed_seconds": 0,
    }


async def adjust(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    step: dict[str, Any],
    substeps: list[dict[str, Any]],
    substep_id: str | None = None,
    substep_position: int | None = None,
    delta_seconds: int | None = None,
    set_elapsed_seconds: int | None = None,
    reason: str | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    step_exec, sub, state, _ = await _require_active(
        ctx,
        execution=execution,
        step=step,
        substeps=substeps,
        substep_id=substep_id,
        substep_position=substep_position,
    )
    timer = state["timer"]
    if not (timer["running"] or timer["paused"]):
        raise OperationError(f'Il {_label(step, sub, len(substeps))} non è attivo.')
    current = timer["elapsed_seconds"]
    if set_elapsed_seconds is not None:
        delta = max(0, int(set_elapsed_seconds)) - current
    else:
        delta = int(delta_seconds or 0)
    if delta == 0:
        return {
            "ok": True,
            "message": f"Nessuna modifica: il substep è già a {short_duration(current)}.",
            "step": step,
            "substep": sub,
            "elapsed_seconds": current,
        }
    new_elapsed = max(0, current + delta)
    actual_delta = new_elapsed - current
    adjusted_at = iso()
    await _event(
        ctx,
        execution=execution,
        step=step,
        step_exec=step_exec,
        sub=sub,
        event_type="resumed" if timer["running"] else "paused",
        occurred_at=adjusted_at,
        payload={
            "adjust_delta_seconds": actual_delta,
            "delta_seconds": actual_delta,
            "previous_elapsed_seconds": current,
            "reason": reason or "",
            "source": source,
        },
    )
    await _broadcast_timer(
        ctx, execution, step, sub, "timer_adjusted",
        elapsed_seconds=new_elapsed, delta_seconds=actual_delta, adjusted_at=adjusted_at,
    )
    direction = "aumentato" if actual_delta > 0 else "ridotto"
    return {
        "ok": True,
        "message": (
            f'{_cap(_label(step, sub, len(substeps)))} {direction} di '
            f'{short_duration(abs(actual_delta))}: ora è a {short_duration(new_elapsed)}.'
        ),
        "step": step,
        "substep": sub,
        "elapsed_seconds": new_elapsed,
        "delta_seconds": actual_delta,
    }


async def stop(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    step: dict[str, Any],
    substeps: list[dict[str, Any]],
    substep_id: str | None = None,
    substep_position: int | None = None,
    notes: str | None = None,
    skipped: bool = False,
    source: str = "agent",
) -> dict[str, Any]:
    step_exec, sub, state, states = await _require_active(
        ctx,
        execution=execution,
        step=step,
        substeps=substeps,
        substep_id=substep_id,
        substep_position=substep_position,
    )
    if state["outcome"]["done"]:
        raise OperationError(f'Il substep {sub["position"]} "{sub.get("description")}" è già completato.')
    timer = state["timer"]
    if not timer["exists"] and not skipped:
        raise OperationError(
            f'Il substep {sub["position"]} "{sub.get("description")}" non è stato avviato.'
        )
    duration = timer["elapsed_seconds"]
    ended_at = iso()
    await _event(
        ctx,
        execution=execution,
        step=step,
        step_exec=step_exec,
        sub=sub,
        event_type="stopped",
        occurred_at=ended_at,
        payload={
            "duration_seconds": duration,
            "skipped": skipped,
            "was_paused": timer["paused"],
            "source": source,
        },
    )
    states[str(sub["id"])]["outcome"] = {
        "done": True,
        "skipped": skipped,
        "duration_seconds": duration,
    }
    total = len(substeps)
    average = None if skipped else await record_sample(ctx, sub, duration)
    await _broadcast_timer(
        ctx, execution, step, sub, "timer_stopped",
        duration_seconds=duration, ended_at=ended_at, skipped=skipped,
    )

    verb = "saltato" if skipped else f"completato in {short_duration(duration)}"
    message = f"{_cap(_label(step, sub, total))} {verb}."
    if average:
        message += (
            f' Media aggiornata: {short_duration(average["avg_total_seconds"])} '
            + ("su 1 esecuzione." if average["sample_count"] == 1 else f'su {average["sample_count"]} esecuzioni.')
        )

    remaining = [s for s in substeps if not _is_done(states, s)]
    if remaining:
        nxt = remaining[0]
        message += (
            f' Prossimo: substep {nxt["position"]}/{total} "{nxt.get("description")}" '
            f"— {_times_text(nxt)}. Avvialo quando sei pronto."
        )
        if notes:
            await ops.add_step_note(
                ctx, execution_id=execution["id"], step_id=step["id"], note=notes
            )
        hint, _ = await sous_chef_hint(ctx, execution["id"])
        if hint:
            message += " " + hint
        return {
            "ok": True,
            "message": message,
            "step": step,
            "substep": sub,
            "duration_seconds": duration,
            "average": average,
            "next_substep": nxt,
            "step_completed": False,
        }

    result = await _complete_step(
        ctx,
        execution=execution,
        steps=steps,
        step=step,
        step_exec=step_exec,
        substeps=substeps,
        states=states,
        notes=notes,
        source=source,
    )
    result["message"] = message + " " + result["message"]
    result["substep"] = sub
    result["average"] = average
    return result


async def _complete_step(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    step: dict[str, Any],
    step_exec: dict[str, Any],
    substeps: list[dict[str, Any]],
    states: dict[str, dict[str, Any]],
    notes: str | None = None,
    actual_duration_seconds: int | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    """Chiude lo step: durata = somma dei substep cronometrati."""

    measured = sum(
        int(states[str(s["id"])]["outcome"].get("duration_seconds") or 0)
        for s in substeps
        if states[str(s["id"])]["outcome"].get("done")
        and not states[str(s["id"])]["outcome"].get("skipped")
    )
    untimed = [
        s
        for s in substeps
        if not states[str(s["id"])]["outcome"].get("done")
    ]
    estimated_rest = sum(substep_times(s)["estimate"]["total_seconds"] for s in untimed)
    if actual_duration_seconds is not None:
        duration = int(actual_duration_seconds)
        detail = "durata indicata dall'operatore"
    elif untimed:
        duration = measured + estimated_rest
        detail = (
            f"{short_duration(measured)} cronometrati + {short_duration(estimated_rest)} stimati "
            f"per {len(untimed)} substep non cronometrati"
        )
    else:
        duration = measured
        detail = "somma dei substep"
    payload: dict[str, Any] = {
        "status": "completed",
        "ended_at": iso(),
        "actual_duration_seconds": duration,
    }
    if notes:
        existing = (step_exec.get("notes") or "").strip()
        payload["notes"] = f"{existing} | {notes}".strip(" |")
    await ctx.db.update("step_executions", payload, filters=[("id", "eq." + step_exec["id"])])
    await ops._broadcast_step(ctx, execution["id"], step, "completed")
    next_step = await ops._advance_execution(ctx, execution, steps, step["position"])
    if next_step:
        next_label = f' Prossimo step: {next_step["position"]}. {next_step["title"]}.'
    else:
        next_label = " Esecuzione completata."
    hint, _ = await sous_chef_hint(ctx, execution["id"]) if next_step else ("", None)
    message = (
        f'Step {step["position"]} "{step["title"]}" completato: totale '
        f"{short_duration(duration)} ({detail}).{next_label}"
    )
    if hint:
        message += " " + hint
    return {
        "ok": True,
        "message": message,
        "step": step,
        "duration_seconds": duration,
        "next_step": next_step,
        "step_completed": True,
        "execution_completed": next_step is None,
    }


async def complete_step(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    steps: list[dict[str, Any]],
    step: dict[str, Any],
    substeps: list[dict[str, Any]],
    actual_duration_seconds: int | None = None,
    notes: str | None = None,
    source: str = "agent",
) -> dict[str, Any]:
    """Completa lo step: chiude il substep attivo e segna fatto il resto."""

    step_exec = await ops.ensure_step_execution(ctx, execution["id"], step)
    if step_exec.get("status") in ("completed", "skipped"):
        raise OperationError(f'Lo step "{step["title"]}" è già {step_exec["status"]}.')
    states = await _states(ctx, step_exec["id"], substeps)
    active = _active(states, substeps)
    if active:
        remaining_after = [
            s for s in substeps if not _is_done(states, s) and str(s["id"]) != str(active["id"])
        ]
        if not remaining_after:
            return await stop(
                ctx,
                execution=execution,
                steps=steps,
                step=step,
                substeps=substeps,
                substep_id=str(active["id"]),
                notes=notes,
                source=source,
            )
        timer = states[str(active["id"])]["timer"]
        await _event(
            ctx,
            execution=execution,
            step=step,
            step_exec=step_exec,
            sub=active,
            event_type="stopped",
            payload={"duration_seconds": timer["elapsed_seconds"], "source": source},
        )
        states[str(active["id"])]["outcome"] = {
            "done": True,
            "skipped": False,
            "duration_seconds": timer["elapsed_seconds"],
        }
        await record_sample(ctx, active, timer["elapsed_seconds"])
    return await _complete_step(
        ctx,
        execution=execution,
        steps=steps,
        step=step,
        step_exec=step_exec,
        substeps=substeps,
        states=states,
        notes=notes,
        actual_duration_seconds=actual_duration_seconds,
        source=source,
    )


async def close_active_for_skip(
    ctx: AppContext,
    *,
    execution: dict[str, Any],
    step: dict[str, Any],
    step_exec: dict[str, Any],
    substeps: list[dict[str, Any]],
    source: str = "agent",
) -> int:
    """Chiude come 'saltato' il substep attivo; ritorna i secondi cronometrati."""

    states = await _states(ctx, step_exec["id"], substeps)
    active = _active(states, substeps)
    if active:
        timer = states[str(active["id"])]["timer"]
        await _event(
            ctx,
            execution=execution,
            step=step,
            step_exec=step_exec,
            sub=active,
            event_type="stopped",
            payload={"duration_seconds": timer["elapsed_seconds"], "skipped": True, "source": source},
        )
    return sum(
        int(state["outcome"].get("duration_seconds") or 0)
        for state in states.values()
        if state["outcome"].get("done") and not state["outcome"].get("skipped")
    )


async def step_activity(ctx: AppContext, step_exec_id: str) -> dict[str, bool]:
    """True se lo step ha un timer (di step o di substep) in corso o in pausa."""

    events = await ops.timer_events(ctx, step_exec_id)
    step_events, by_substep = split_events(events)
    running = paused = False
    for group in [step_events, *by_substep.values()]:
        if not group:
            continue
        if substep_outcome(group)["done"] and group is not step_events:
            continue
        state = compute_timer_state(group)
        running = running or state["running"]
        paused = paused or state["paused"]
    return {"running": running, "paused": paused}
