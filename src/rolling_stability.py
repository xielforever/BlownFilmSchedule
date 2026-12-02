"""Wave 4 rolling stability — reference assignments and policy defaults."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from src.models import BlownFilmMachineModel, ProductionOrderModel

if TYPE_CHECKING:
    from src.scheduler import ScheduleResult

# Primary cost model: machine_change_penalty per deviating task plus
# start_shift_penalty_per_min * |start delta| (documented in wave4 plan).
ROLLING_STABILITY_DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "reference_run_id": None,
    "machine_change_penalty": 10_000,
    "start_shift_penalty_per_min": 100,
    "sequence_change_penalty": 0,
}


@dataclass(frozen=True)
class ReferenceAssignment:
    """Published future task baseline for stability costing."""

    order_id: str
    machine_id: str
    start_mins: int
    sequence_index: int = 0


def normalize_rolling_stability_policy(policy: Optional[Dict]) -> Dict[str, Any]:
    policy = policy or {}
    ref_run = policy.get("reference_run_id")
    return {
        "enabled": bool(policy.get("enabled", ROLLING_STABILITY_DEFAULTS["enabled"])),
        "reference_run_id": None if ref_run in (None, "", 0) else int(ref_run),
        "machine_change_penalty": max(
            0,
            int(policy.get("machine_change_penalty", ROLLING_STABILITY_DEFAULTS["machine_change_penalty"])),
        ),
        "start_shift_penalty_per_min": max(
            0,
            int(
                policy.get(
                    "start_shift_penalty_per_min",
                    ROLLING_STABILITY_DEFAULTS["start_shift_penalty_per_min"],
                )
            ),
        ),
        "sequence_change_penalty": max(
            0,
            int(policy.get("sequence_change_penalty", ROLLING_STABILITY_DEFAULTS["sequence_change_penalty"])),
        ),
    }


def rolling_stability_from_settings(settings: dict) -> Dict[str, Any]:
    return normalize_rolling_stability_policy(
        {
            "enabled": settings.get("rolling_stability_enabled"),
            "reference_run_id": settings.get("rolling_stability_reference_run_id"),
            "machine_change_penalty": settings.get("rolling_stability_machine_change_penalty"),
            "start_shift_penalty_per_min": settings.get("rolling_stability_start_shift_penalty_per_min"),
            "sequence_change_penalty": settings.get("rolling_stability_sequence_change_penalty"),
        }
    )


def filter_reference_assignments(
    references: List[ReferenceAssignment],
    *,
    planning_anchor_mins: int,
) -> List[ReferenceAssignment]:
    """Only published-future tasks after planning anchor (scenario §10-13)."""
    return [
        ref
        for ref in references
        if int(ref.start_mins) > int(planning_anchor_mins)
    ]


def measure_stability_cost(
    result: "ScheduleResult",
    references: List[ReferenceAssignment],
    machines: List[BlownFilmMachineModel],
    policy: Dict[str, Any],
) -> Dict[str, int]:
    machine_penalty = int(policy.get("machine_change_penalty") or 0)
    start_penalty = int(policy.get("start_shift_penalty_per_min") or 0)
    by_order = {task.order.order_id: task for task in result.tasks}
    machine_changes = 0
    start_shift_mins = 0
    sequence_changes = 0
    ref_by_id = {ref.order_id: ref for ref in references}

    for order_id, ref in ref_by_id.items():
        task = by_order.get(order_id)
        if not task:
            continue
        if task.machine.machine_id != ref.machine_id:
            machine_changes += 1
        start_shift_mins += abs(int(task.start_mins) - int(ref.start_mins))
        if int(task.sequence_index) != int(ref.sequence_index):
            sequence_changes += 1

    machine_cost = machine_changes * machine_penalty
    start_cost = start_shift_mins * start_penalty
    sequence_cost = sequence_changes * int(policy.get("sequence_change_penalty") or 0)
    total = machine_cost + start_cost + sequence_cost
    return {
        "total": total,
        "machine_change": machine_cost,
        "start_shift": start_cost,
        "sequence_change": sequence_cost,
        "machine_change_count": machine_changes,
        "start_shift_mins": start_shift_mins,
        "sequence_change_count": sequence_changes,
    }


def load_reference_assignments_from_tasks(
    tasks: List[Dict[str, Any]],
    *,
    planning_anchor_mins: int = 0,
) -> List[ReferenceAssignment]:
    refs: List[ReferenceAssignment] = []
    for row in tasks or []:
        order_id = str(row.get("order_id") or row.get("orderId") or "")
        machine_id = str(row.get("machine_id") or row.get("machineId") or "")
        if not order_id or not machine_id:
            continue
        start_mins = int(row.get("start_mins") or row.get("startMins") or 0)
        if start_mins <= planning_anchor_mins:
            continue
        refs.append(
            ReferenceAssignment(
                order_id=order_id,
                machine_id=machine_id,
                start_mins=start_mins,
                sequence_index=int(row.get("sequence_index") or row.get("sequenceIndex") or 0),
            )
        )
    return refs


def references_for_orders(
    references: List[ReferenceAssignment],
    orders: List[ProductionOrderModel],
) -> List[ReferenceAssignment]:
    order_ids = {order.order_id for order in orders}
    return [ref for ref in references if ref.order_id in order_ids]


def resolve_reference_run_id(db, settings: dict) -> Optional[int]:
    policy = rolling_stability_from_settings(settings)
    if not policy.get("enabled"):
        return None
    explicit = policy.get("reference_run_id")
    if explicit:
        return int(explicit)
    cur = db.cursor()
    cur.execute(
        """
        SELECT run_id
        FROM schedule_runs
        WHERE lifecycle_status = 'PUBLISHED' AND is_active = TRUE
        ORDER BY run_id DESC
        LIMIT 1
        """
    )
    row = cur.fetchone()
    return int(row["run_id"]) if row else None


def load_reference_schedule_tasks(
    db,
    run_id: Optional[int],
    *,
    planning_anchor_mins: int = 0,
) -> List[ReferenceAssignment]:
    if not run_id:
        return []
    cur = db.cursor()
    cur.execute(
        """
        SELECT st.order_id, st.machine_id, st.start_mins, st.sequence_index
        FROM scheduled_tasks st
        JOIN schedule_runs sr ON sr.run_id = st.run_id
        WHERE st.run_id = %s
          AND sr.lifecycle_status IN ('PUBLISHED', 'CONFIRMED')
        ORDER BY st.start_mins, st.sequence_index
        """,
        (int(run_id),),
    )
    rows = cur.fetchall() or []
    return load_reference_assignments_from_tasks(
        [dict(row) for row in rows],
        planning_anchor_mins=planning_anchor_mins,
    )