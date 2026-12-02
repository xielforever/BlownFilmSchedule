"""Planner-facing read models for domain gates, publish blockers, and rolling stability."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

GATE_BLOCKER_CODES = frozenset(
    {
        "missing_recipe",
        "missing_product",
        "medical_grade_excluded",
        "grade_unknown",
        "material_shortage",
        "no_eligible_machine",
        "missing_recipe_version",
        "recipe_version_not_approved",
    }
)

PUBLISH_BLOCKER_LEVELS = frozenset({"publish_blocker", "invalid"})

LEARNED_RATES_DEFAULT = {
    "adopt_enabled": False,
    "observation_api_path": "/api/learned-stats/rate-observations",
    "note": "学习速率观测可录入，但默认不参与排程时长；采纳需在求解域显式开启 adopt_learned_rates。",
}


def _evidence_lookup(evidence: Iterable[dict[str, Any]] | None) -> dict[str, Any]:
    lookup: dict[str, Any] = {}
    for item in evidence or []:
        if not isinstance(item, dict):
            continue
        metric = item.get("metric")
        if metric:
            lookup[str(metric)] = item.get("actual")
    return lookup


def _gate_blocker_row(
    *,
    order_id: str,
    code: str,
    root_cause: str,
    source: str,
    severity: str = "critical",
    evidence: Iterable[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "order_id": order_id,
        "code": code,
        "severity": severity,
        "root_cause": root_cause,
        "source": source,
        "evidence": list(evidence or []),
    }


def gate_blockers_from_screening(preplan_screening: dict[str, Any] | None) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    for row in (preplan_screening or {}).get("items") or []:
        if not isinstance(row, dict):
            continue
        if row.get("screening_status") != "blocked":
            continue
        code = str(row.get("code") or "")
        if code not in GATE_BLOCKER_CODES and not code.startswith("grade_") and not code.startswith("medical_"):
            continue
        order_id = str(row.get("order_id") or "")
        if not order_id:
            continue
        blockers.append(
            _gate_blocker_row(
                order_id=order_id,
                code=code,
                root_cause=str(row.get("root_cause") or ""),
                source="preplan_screening",
                severity=str(row.get("severity") or "critical"),
                evidence=row.get("evidence"),
            )
        )
    return blockers


def gate_blockers_from_diagnostics(diagnostics: Iterable[dict[str, Any]] | None) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    for item in diagnostics or []:
        if not isinstance(item, dict):
            continue
        if item.get("entity_type") != "order":
            continue
        code = str(item.get("code") or "")
        if code not in GATE_BLOCKER_CODES and not code.startswith("grade_") and not code.startswith("medical_"):
            if item.get("category") != "eligibility":
                continue
        blockers.append(
            _gate_blocker_row(
                order_id=str(item.get("entity_id") or ""),
                code=code,
                root_cause=str(item.get("root_cause") or ""),
                source="schedule_diagnostics",
                severity=str(item.get("severity") or "critical"),
                evidence=item.get("evidence"),
            )
        )
    return [row for row in blockers if row["order_id"]]


def publish_blockers_from_diagnostics(diagnostics: Iterable[dict[str, Any]] | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in diagnostics or []:
        if not isinstance(item, dict):
            continue
        level = str(item.get("level") or "")
        severity = str(item.get("severity") or "")
        if level not in PUBLISH_BLOCKER_LEVELS and severity != "critical":
            continue
        if level == "" and item.get("category") not in {"material", "validation", "maintenance"}:
            continue
        rows.append(
            {
                "order_id": item.get("entity_id") if item.get("entity_type") == "order" else None,
                "entity_type": item.get("entity_type"),
                "entity_id": item.get("entity_id"),
                "code": item.get("code"),
                "level": level or ("publish_blocker" if severity == "critical" else "warning"),
                "root_cause": item.get("root_cause"),
                "category": item.get("category"),
            }
        )
    return rows


def stability_deviation_rows(diagnostics: Iterable[dict[str, Any]] | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in diagnostics or []:
        if not isinstance(item, dict):
            continue
        if item.get("code") != "stability.reference_deviation":
            continue
        evidence = _evidence_lookup(item.get("evidence"))
        rows.append(
            {
                "order_id": item.get("entity_id"),
                "from_machine_id": evidence.get("reference_machine_id"),
                "to_machine_id": evidence.get("scheduled_machine_id"),
                "start_shift_mins": evidence.get("start_shift_mins"),
                "stability_cost_contribution": evidence.get("stability_cost_contribution"),
                "reference_start_mins": evidence.get("reference_start_mins"),
                "scheduled_start_mins": evidence.get("scheduled_start_mins"),
                "root_cause": item.get("root_cause"),
            }
        )
    return rows


def _dedupe_gate_blockers(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, Any]] = []
    for row in items:
        key = (row.get("order_id") or "", row.get("code") or "")
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def stability_metrics_from_solver_metrics(solver_metrics: dict[str, Any] | None) -> dict[str, Any]:
    metrics = (solver_metrics or {}).get("stability")
    if isinstance(metrics, dict):
        return dict(metrics)
    return {}


def build_planner_insights(
    *,
    diagnostics: Iterable[dict[str, Any]] | None,
    preplan_screening: dict[str, Any] | None = None,
    solver_metrics: dict[str, Any] | None = None,
    rolling_stability_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    diag_list = [item for item in (diagnostics or []) if isinstance(item, dict)]
    gate_blockers = _dedupe_gate_blockers(
        gate_blockers_from_screening(preplan_screening) + gate_blockers_from_diagnostics(diag_list)
    )
    gate_blockers.sort(key=lambda row: (row.get("code") or "", row.get("order_id") or ""))
    stability_deviations = stability_deviation_rows(diag_list)
    return {
        "gate_blockers": gate_blockers,
        "publish_blockers": publish_blockers_from_diagnostics(diag_list),
        "stability_deviations": stability_deviations,
        "stability_metrics": stability_metrics_from_solver_metrics(solver_metrics),
        "learned_rates": dict(LEARNED_RATES_DEFAULT),
        "rolling_stability": dict(rolling_stability_policy or {}),
    }