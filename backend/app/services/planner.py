"""Sous-chef planner: ottimizza l'ordine di step e substep rimanenti.

Il problema è uno scheduling con vincoli (RCPSP semplificato):

* **Precedenze della ricetta**
  - i substep di uno step si eseguono in sequenza (ordine della ricetta);
  - il primo substep di uno step parte solo quando tutti gli step indicati in
    ``depends_on`` sono finiti (``None`` = step precedente).
* **Operatori**: ``operators`` cuochi. Un substep occupa un operatore solo per il
  suo tempo uomo (all'inizio del substep). Un substep a macchina con tempo uomo
  0 lascia il cuoco libero: è qui che si recupera il tempo morto.
* **Macchinari**: ogni macchinario serve uno step alla volta e resta occupato
  dall'inizio del primo substep alla fine dell'ultimo (la brasiera con il riso
  dentro non può essere usata per il curry finché non è scaricata e pulita).

Algoritmo: *list scheduling* a eventi discreti con priorità sul **cammino
critico** (durata residua più lunga fino alla fine della ricetta). È un'euristica
classica, veloce (millisecondi) e spiegabile all'operatore: a ogni istante si
avvia, tra i lavori possibili, quello che allunga di più la produzione se
ritardato.

Il modulo è puro (nessun I/O) e lavora sugli step "decorati" del bundle.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


DONE_STATUSES = {"completed", "skipped"}


def short_duration(seconds: Any) -> str:
    """Durata leggibile a voce: '14 min', '1h 20m', '45s'."""

    seconds = max(0, int(round(float(seconds or 0))))
    if seconds >= 3600:
        hours, rest = divmod(seconds, 3600)
        minutes = round(rest / 60)
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    if seconds >= 60:
        return f"{round(seconds / 60)} min"
    if seconds == 0:
        return "0 min"
    return f"{seconds}s"


@dataclass
class _Task:
    key: str
    step_id: str
    step_position: int
    step_title: str
    substep_id: str | None
    substep_position: int | None
    description: str
    total: int
    human: int
    machine: int
    machinery: list[str]
    active: bool = False  # già avviato (in corso o in pausa)
    paused: bool = False
    preds: list[str] = field(default_factory=list)
    succs: list[str] = field(default_factory=list)
    first_in_step: bool = False
    last_in_step: bool = False
    rank: int = 0
    start: int | None = None
    end: int | None = None
    operator: str | None = None


def _num(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(round(float(value)))
    except (TypeError, ValueError):
        return default


def _machine_keys(*names: Any) -> list[str]:
    keys: list[str] = []
    for name in names:
        if not name:
            continue
        key = " ".join(str(name).lower().split())
        if key and key not in keys:
            keys.append(key)
    return keys


def _step_dependencies(step: dict[str, Any], positions: list[int]) -> list[int]:
    deps = step.get("depends_on")
    if deps is None:
        previous = [p for p in positions if p < int(step["position"])]
        return [max(previous)] if previous else []
    return [int(p) for p in deps]


def _build_tasks(steps: list[dict[str, Any]]) -> tuple[dict[str, _Task], dict[str, list[str]]]:
    tasks: dict[str, _Task] = {}
    tasks_by_step: dict[str, list[str]] = {}
    for step in steps:
        if step.get("status") in DONE_STATUSES:
            continue
        step_machines = _machine_keys(step.get("machinery"))
        substeps = step.get("substeps") or []
        keys: list[str] = []
        if substeps:
            for sub in substeps:
                if sub.get("status") in DONE_STATUSES:
                    continue
                est = sub.get("estimate") or {}
                total = max(0, _num(est.get("total_seconds"), _num(sub.get("ideal_time_seconds"))))
                human = min(total, max(0, _num(est.get("human_seconds"))))
                machine = min(total, max(0, _num(est.get("machine_seconds"))))
                timer = sub.get("timer") or {}
                active = bool(timer.get("running") or timer.get("paused"))
                elapsed = _num(timer.get("elapsed_seconds")) if active else 0
                if active:
                    # Il lavoro uomo si considera concentrato all'inizio del substep.
                    human = max(0, human - elapsed)
                    machine = max(0, machine - elapsed)
                    total = max(0, total - elapsed)
                key = f'{step["id"]}:{sub["id"]}'
                tasks[key] = _Task(
                    key=key,
                    step_id=step["id"],
                    step_position=int(step["position"]),
                    step_title=step["title"],
                    substep_id=sub["id"],
                    substep_position=int(sub["position"]),
                    description=sub.get("description") or step["title"],
                    total=total,
                    human=human,
                    machine=machine,
                    machinery=_machine_keys(sub.get("machinery")) or step_machines,
                    active=active,
                    paused=bool(timer.get("paused")) and not timer.get("running"),
                )
                keys.append(key)
        else:
            timer = step.get("timer") or {}
            active = bool(timer.get("running") or timer.get("paused"))
            total = _num(step.get("estimated_time_seconds"), _num(step.get("target_time_seconds")))
            if active:
                total = max(0, total - _num(timer.get("elapsed_seconds")))
            key = f'{step["id"]}:step'
            tasks[key] = _Task(
                key=key,
                step_id=step["id"],
                step_position=int(step["position"]),
                step_title=step["title"],
                substep_id=None,
                substep_position=None,
                description=step["title"],
                total=total,
                human=total,
                machine=0,
                machinery=step_machines,
                active=active,
                paused=bool(timer.get("paused")) and not timer.get("running"),
            )
            keys.append(key)
        if keys:
            tasks[keys[0]].first_in_step = True
            tasks[keys[-1]].last_in_step = True
            for previous, current in zip(keys, keys[1:]):
                tasks[current].preds.append(previous)
                tasks[previous].succs.append(current)
            tasks_by_step[step["id"]] = keys
    return tasks, tasks_by_step


def _link_steps(
    steps: list[dict[str, Any]],
    tasks: dict[str, _Task],
    tasks_by_step: dict[str, list[str]],
) -> None:
    by_position = {int(step["position"]): step for step in steps}
    positions = sorted(by_position)
    for step in steps:
        keys = tasks_by_step.get(step["id"])
        if not keys:
            continue
        first = tasks[keys[0]]
        if first.active or any(tasks[k].active for k in keys):
            continue  # già partito: le dipendenze erano soddisfatte
        # Se lo step ha già substep completati è partito: niente vincolo.
        if any(
            sub.get("status") in DONE_STATUSES for sub in (step.get("substeps") or [])
        ):
            continue
        for dep_position in _step_dependencies(step, positions):
            dep = by_position.get(dep_position)
            if not dep:
                continue
            dep_keys = tasks_by_step.get(dep["id"])
            if not dep_keys:
                continue  # dipendenza già completata
            last = tasks[dep_keys[-1]]
            first.preds.append(last.key)
            last.succs.append(first.key)


def _compute_ranks(tasks: dict[str, _Task]) -> None:
    memo: dict[str, int] = {}

    def rank(key: str, stack: frozenset[str]) -> int:
        if key in memo:
            return memo[key]
        if key in stack:  # ciclo nei dati: interrompi
            return tasks[key].total
        task = tasks[key]
        tail = max((rank(s, stack | {key}) for s in task.succs), default=0)
        memo[key] = task.total + tail
        return memo[key]

    for key in tasks:
        tasks[key].rank = rank(key, frozenset())


def build_plan(steps: list[dict[str, Any]], *, operators: int = 2) -> dict[str, Any]:
    """Pianifica i substep rimanenti. Tempi in secondi relativi ad *adesso*."""

    operators = max(1, int(operators or 1))
    tasks, tasks_by_step = _build_tasks(steps)
    _link_steps(steps, tasks, tasks_by_step)
    _compute_ranks(tasks)

    op_names = [f"Chef {i + 1}" for i in range(operators)]
    op_free: dict[str, int] = {name: 0 for name in op_names}
    machine_holder: dict[str, str | None] = {}
    machine_free: dict[str, int] = {}
    step_started: set[str] = set()
    step_operator: dict[str, str] = {}

    def take_operator(task: _Task, at: int) -> str | None:
        free = [name for name in op_names if op_free[name] <= at]
        if not free:
            return None
        preferred = step_operator.get(task.step_id)
        return preferred if preferred in free else free[0]

    def place(task: _Task, at: int, operator: str | None) -> None:
        task.start = at
        task.end = at + task.total
        task.operator = operator
        if operator and task.human > 0:
            op_free[operator] = at + task.human
            step_operator[task.step_id] = operator
        if task.first_in_step or task.step_id not in step_started:
            step_started.add(task.step_id)
            for machine in _step_machines(task.step_id):
                machine_holder[machine] = task.step_id
                machine_free[machine] = 10**9
        if task.last_in_step:
            for machine in _step_machines(task.step_id):
                if machine_holder.get(machine) == task.step_id:
                    machine_free[machine] = task.end

    def _step_machines(step_id: str) -> list[str]:
        machines: list[str] = []
        for key in tasks_by_step.get(step_id, []):
            for machine in tasks[key].machinery:
                if machine not in machines:
                    machines.append(machine)
        return machines

    def machines_available(task: _Task, at: int) -> bool:
        if task.step_id in step_started:
            return True
        for machine in _step_machines(task.step_id):
            holder = machine_holder.get(machine)
            if holder and holder != task.step_id and machine_free.get(machine, 0) > at:
                return False
        return True

    # 1. I substep già avviati occupano subito operatore e macchinari.
    for task in sorted((t for t in tasks.values() if t.active), key=lambda t: -t.rank):
        operator = take_operator(task, 0) if task.human > 0 else None
        if task.human > 0 and operator is None:
            # più lavori manuali in corso che operatori: non bloccare il piano
            operator = min(op_names, key=lambda name: op_free[name])
            task.human = 0
        place(task, 0, operator)
    for step_id, keys in tasks_by_step.items():
        # Uno step con substep già fatti tiene il macchinario anche se ora è fermo.
        if step_id in step_started:
            continue
        step = next((s for s in steps if s["id"] == step_id), {})
        if any(sub.get("status") in DONE_STATUSES for sub in step.get("substeps") or []):
            step_started.add(step_id)
            for machine in _step_machines(step_id):
                machine_holder[machine] = step_id
                machine_free[machine] = 10**9
            last = tasks[keys[-1]]
            if last.end is not None:
                for machine in _step_machines(step_id):
                    machine_free[machine] = last.end

    # 2. Simulazione a eventi.
    now = 0
    guard = 0
    while any(t.start is None for t in tasks.values()) and guard < 10_000:
        guard += 1
        ready = [
            t
            for t in tasks.values()
            if t.start is None
            and all(tasks[p].end is not None and tasks[p].end <= now for p in t.preds)
        ]
        ready.sort(key=lambda t: (-t.rank, t.step_position, t.substep_position or 0))
        for task in ready:
            if not machines_available(task, now):
                continue
            operator = None
            if task.human > 0:
                operator = take_operator(task, now)
                if operator is None:
                    continue
            place(task, now, operator)
            # aggiorna liberazione macchinari dello step se è l'ultimo
        candidates = [t.end for t in tasks.values() if t.end is not None and t.end > now]
        candidates += [v for v in op_free.values() if v > now]
        candidates += [v for v in machine_free.values() if now < v < 10**9]
        if not candidates:
            break
        now = min(candidates)

    # Task non piazzabili (dati incoerenti): accodali in sequenza.
    tail = max((t.end or 0 for t in tasks.values()), default=0)
    for task in sorted(tasks.values(), key=lambda t: (t.step_position, t.substep_position or 0)):
        if task.start is None:
            task.start = tail
            task.end = tail + task.total
            tail = task.end

    ordered = sorted(
        tasks.values(),
        key=lambda t: (t.start or 0, t.step_position, t.substep_position or 0),
    )
    makespan = max((t.end or 0 for t in ordered), default=0)
    sequential = sum(t.total for t in tasks.values())

    plan_tasks = [
        {
            "step_id": t.step_id,
            "step_position": t.step_position,
            "step_title": t.step_title,
            "substep_id": t.substep_id,
            "substep_position": t.substep_position,
            "description": t.description,
            "start_seconds": t.start,
            "end_seconds": t.end,
            "human_seconds": t.human,
            "machine_seconds": t.machine,
            "total_seconds": t.total,
            "operator": t.operator,
            "machinery": t.machinery,
            "state": "paused" if t.paused else ("running" if t.active else "planned"),
            "critical_path_seconds": t.rank,
        }
        for t in ordered
    ]

    now_actions = [
        task for task in plan_tasks if task["state"] == "planned" and task["start_seconds"] == 0
    ]
    waiting = _waiting_suggestions(plan_tasks)
    step_windows: dict[str, dict[str, int]] = {}
    for task in plan_tasks:
        window = step_windows.setdefault(
            task["step_id"], {"start_seconds": task["start_seconds"], "end_seconds": task["end_seconds"]}
        )
        window["start_seconds"] = min(window["start_seconds"], task["start_seconds"])
        window["end_seconds"] = max(window["end_seconds"], task["end_seconds"])

    return {
        "operators": op_names,
        "makespan_seconds": makespan,
        "sequential_seconds": sequential,
        "saving_seconds": max(0, sequential - makespan),
        "tasks": plan_tasks,
        "now": now_actions,
        "while_waiting": waiting,
        "step_windows": step_windows,
        "summary": _summary_text(now_actions, waiting, makespan, sequential),
        "algorithm": "list-scheduling su cammino critico (operatori + macchinari + dipendenze)",
    }


def _label(task: dict[str, Any]) -> str:
    if task.get("substep_position"):
        return (
            f'step {task["step_position"]}.{task["substep_position"]} '
            f'"{task["description"]}"'
        )
    return f'step {task["step_position"]} "{task["step_title"]}"'


def _waiting_suggestions(plan_tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per ogni lavoro a macchina in corso: cosa fare nel frattempo."""

    suggestions: list[dict[str, Any]] = []
    for task in plan_tasks:
        if task["state"] == "planned" or task["machine_seconds"] <= 0:
            continue
        if task["human_seconds"] > 0:
            continue  # l'operatore è impegnato comunque
        window_end = task["end_seconds"]
        fill = [
            other
            for other in plan_tasks
            if other is not task
            and other["state"] == "planned"
            and other["human_seconds"] > 0
            and other["start_seconds"] < window_end
            and other["step_id"] != task["step_id"]
        ]
        suggestions.append(
            {
                "waiting_on": {
                    "step_id": task["step_id"],
                    "substep_id": task["substep_id"],
                    "label": _label(task),
                    "remaining_seconds": task["total_seconds"],
                },
                "do_meanwhile": [
                    {
                        "step_id": other["step_id"],
                        "substep_id": other["substep_id"],
                        "label": _label(other),
                        "start_seconds": other["start_seconds"],
                        "operator": other["operator"],
                    }
                    for other in fill[:3]
                ],
            }
        )
    return suggestions


def _summary_text(
    now_actions: list[dict[str, Any]],
    waiting: list[dict[str, Any]],
    makespan: int,
    sequential: int,
) -> str:
    if not makespan and not now_actions:
        return "Tutti gli step sono completati."
    parts: list[str] = []
    if now_actions:
        parts.append(
            "Adesso: "
            + "; ".join(
                f'{_label(t)}{" (" + t["operator"] + ")" if t.get("operator") else ""}'
                for t in now_actions[:3]
            )
            + "."
        )
    for item in waiting[:2]:
        meanwhile = item["do_meanwhile"]
        if meanwhile:
            parts.append(
                f'Mentre {item["waiting_on"]["label"]} lavora '
                f'(ancora {short_duration(item["waiting_on"]["remaining_seconds"])}), '
                + ", ".join(
                    f'{m["label"]}'
                    + (f' tra {short_duration(m["start_seconds"])}' if m["start_seconds"] else "")
                    for m in meanwhile
                )
                + "."
            )
        else:
            parts.append(
                f'{item["waiting_on"]["label"]} lavora da solo per '
                f'{short_duration(item["waiting_on"]["remaining_seconds"])}: nessun altro lavoro '
                "è ancora sbloccato dalla ricetta."
            )
    saving = max(0, sequential - makespan)
    parts.append(
        f"Fine stimata tra {short_duration(makespan)}"
        + (f" (risparmio {short_duration(saving)} rispetto all'esecuzione in sequenza)." if saving else ".")
    )
    return " ".join(parts)
