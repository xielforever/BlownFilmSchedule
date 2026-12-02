"""Pure checks for planner closed-loop real-DB regression."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, List, Optional, Tuple

from src.diagnostics import evaluate_machine_fit
from src.models import BlownFilmMachineModel, ProductionOrderModel
from src.order_screening import screen_order
from src.rolling_stability import ReferenceAssignment
from src.scheduler import AdvancedMedicalAPS
from src.setup_matrices import SetupMatricesManager
from src.solver_domain import (
    MEDICAL_BLOCKING_QUALIFICATIONS,
    SchedulingDomainContext,
    recipe_materials_for_product,
)

STANDARD_MED_LDPE = "Standard_Med_LDPE"
BLOCKED_MEDICAL_CODES = frozenset({"medical_grade_excluded", "grade_unknown"})


def check_missing_recipe_no_fallback(
    recipes_map: Dict[str, List[str]],
    product_type: str,
    machines: List[BlownFilmMachineModel],
    *,
    domain_context: Optional[SchedulingDomainContext] = None,
) -> Tuple[bool, str]:
    """Product with no recipe must screen as missing_recipe without synthetic LDPE."""
    mats = recipe_materials_for_product(recipes_map, product_type)
    if mats:
        return False, f"expected no recipe for {product_type}, got {mats}"
    if STANDARD_MED_LDPE in mats:
        return False, "Standard_Med_LDPE fallback present in recipe map"

    order = ProductionOrderModel(
        order_id="REGRESSION-MISSING-RECIPE",
        product_type=product_type,
        target_width=500,
        target_thickness=40,
        total_quantity_kg=100,
        cleanroom_req="Class_10K",
        customer_class="STANDARD",
        order_class="NORMAL",
        corona_req=False,
        core_size_inch=3,
        due_date_mins=5000,
        recipe_materials=[],
    )
    item = screen_order(
        order,
        machines,
        product_exists=True,
        domain_context=domain_context or SchedulingDomainContext(),
    )
    if item.get("code") != "missing_recipe":
        return False, f"expected missing_recipe, got {item.get('code')}"
    if order.recipe_materials:
        return False, f"recipe_materials must stay empty, got {order.recipe_materials}"
    if STANDARD_MED_LDPE in order.recipe_materials:
        return False, "Standard_Med_LDPE appeared on order recipe_materials"
    return True, "missing_recipe with empty recipe_materials"


def check_commercial_medical_grade_blocked(
    machines: List[BlownFilmMachineModel],
    material_grade: str,
    qualification_status: str,
    *,
    domain_context: Optional[SchedulingDomainContext] = None,
    extra_grades: Optional[List[str]] = None,
) -> Tuple[bool, str]:
    qual = str(qualification_status or "").strip().upper()
    if qual not in MEDICAL_BLOCKING_QUALIFICATIONS:
        return False, f"qualification {qual} is not EXCLUDED_MEDICAL or UNKNOWN"

    grades = [material_grade] + [g for g in (extra_grades or []) if g != material_grade]
    grade_map = {g: "APPROVED" for g in grades}
    grade_map[material_grade] = qual
    ctx = domain_context or SchedulingDomainContext(grade_qualification=grade_map)
    if not ctx.grade_qualification.get(material_grade):
        ctx.grade_qualification[material_grade] = qual

    order = ProductionOrderModel(
        order_id="REGRESSION-MEDICAL-GRADE",
        product_type="Film-A",
        target_width=500,
        target_thickness=40,
        total_quantity_kg=100,
        cleanroom_req="Class_10K",
        customer_class="STANDARD",
        order_class="NORMAL",
        corona_req=False,
        core_size_inch=3,
        due_date_mins=5000,
        recipe_materials=grades,
        recipe_version_id="RV-REGRESSION",
        recipe_version_status="RELEASED",
    )
    item = screen_order(order, machines, product_exists=True, domain_context=ctx)
    if item.get("screening_status") != "blocked":
        return False, f"expected blocked screening, got {item.get('screening_status')}"
    if item.get("code") not in BLOCKED_MEDICAL_CODES:
        return False, f"expected medical block code, got {item.get('code')}"
    return True, f"blocked with {item.get('code')}"


def _stability_cost_for_order(result, order_id: str) -> int:
    metrics = result.stability_metrics or {}
    machine_metric = int(metrics.get("machine_change") or 0)
    if machine_metric > 0:
        return machine_metric
    for diag in result.diagnostics or []:
        if getattr(diag, "code", None) != "stability.reference_deviation":
            continue
        if getattr(diag, "entity_id", None) != order_id:
            continue
        for ev in getattr(diag, "evidence", ()) or []:
            if getattr(ev, "metric", None) == "stability_cost_contribution":
                return int(ev.actual or 0)
    return int(metrics.get("total") or 0)


def check_rolling_stability_reference_machine(
    orders: List[ProductionOrderModel],
    machines: List[BlownFilmMachineModel],
    reference_assignments: List[ReferenceAssignment],
    *,
    setup_mgr: Optional[SetupMatricesManager] = None,
    solver_time_limit_seconds: float = 30.0,
    high_machine_change_penalty: int = 1_000_000,
) -> Tuple[bool, str]:
    """Low penalty: machine change yields stability cost; high penalty: keep reference machine."""
    if len(machines) < 2:
        return False, "need at least two machines"
    if not orders or not reference_assignments:
        return False, "orders and reference assignments required"

    mgr = setup_mgr or SetupMatricesManager.empty_rules()
    profile = {"time_limit_seconds": solver_time_limit_seconds, "random_seed": 42}
    ref_order_id = reference_assignments[0].order_id

    low = AdvancedMedicalAPS(
        mgr,
        rolling_stability_policy={
            "enabled": True,
            "machine_change_penalty": 0,
            "start_shift_penalty_per_min": 0,
        },
        solver_profile_policy=profile,
    )
    low_result = low.run(
        orders,
        machines,
        reference_assignments=reference_assignments,
        planning_anchor_mins=0,
    )
    if low_result.status not in {"OPTIMAL", "FEASIBLE"}:
        return False, f"low-penalty solve not feasible: {low_result.status}"

    ref_machine = reference_assignments[0].machine_id
    task_low = next((t for t in low_result.tasks if t.order.order_id == ref_order_id), None)
    if not task_low:
        return False, f"order {ref_order_id} missing from low-penalty schedule"

    changed_machine = task_low.machine.machine_id != ref_machine
    stability_cost = _stability_cost_for_order(low_result, ref_order_id)
    machine_changes = int((low_result.stability_metrics or {}).get("machine_change_count") or 0)
    if not changed_machine:
        return False, f"low penalty expected machine change from reference {ref_machine}"
    if stability_cost <= 0 and machine_changes <= 0:
        return False, "expected positive stability cost when reference machine deviates"

    high = AdvancedMedicalAPS(
        mgr,
        rolling_stability_policy={
            "enabled": True,
            "machine_change_penalty": high_machine_change_penalty,
            "start_shift_penalty_per_min": 0,
        },
        solver_profile_policy=profile,
    )
    high_result = high.run(
        orders,
        machines,
        reference_assignments=reference_assignments,
        planning_anchor_mins=0,
    )
    if high_result.status not in {"OPTIMAL", "FEASIBLE"}:
        return False, f"high-penalty solve not feasible: {high_result.status}"

    task_high = next((t for t in high_result.tasks if t.order.order_id == ref_order_id), None)
    if not task_high:
        return False, f"order {ref_order_id} missing from high-penalty schedule"
    if task_high.machine.machine_id != ref_machine:
        return False, (
            f"high penalty expected reference machine {ref_machine}, "
            f"got {task_high.machine.machine_id}"
        )

    return True, (
        f"low_penalty cost={stability_cost}, "
        f"high_penalty kept {ref_machine}"
    )


_SYNTHETIC_REGRESSION_MATERIALS = ["G1", "G2", "G3"]
_PROBE_WIDTHS = (400, 500, 600, 800, 1000)
_PROBE_THICKNESSES = (30, 40, 50, 60)
_PROBE_LAYER_COUNTS = (1, 2, 3)
_PROBE_CLEANROOMS = ("Class_100K", "Class_10K")
_STABILITY_RATE_MULTIPLIERS = (2.0, 3.0, 5.0, 10.0)


def _regression_machine_candidates(
    machines: List[BlownFilmMachineModel],
) -> List[BlownFilmMachineModel]:
    loaded = [m for m in machines if getattr(m, "capability_data_loaded", True)]
    if len(loaded) >= 2:
        return loaded
    return list(machines)


def _regression_grade_context(
    materials: List[str],
    domain_context: Optional[SchedulingDomainContext],
) -> SchedulingDomainContext:
    grade_map = {g: "APPROVED" for g in materials}
    if domain_context:
        grade_map = {**dict(domain_context.grade_qualification), **grade_map}
        return replace(
            domain_context,
            grade_qualification=grade_map,
            medical_capability_strict=False,
        )
    return SchedulingDomainContext(
        grade_qualification=grade_map,
        medical_capability_strict=False,
    )


def _material_candidates(recipe_materials: Optional[List[str]]) -> List[List[str]]:
    if not recipe_materials:
        return [_SYNTHETIC_REGRESSION_MATERIALS.copy()]
    raw = list(recipe_materials)
    out: List[List[str]] = []
    for n in _PROBE_LAYER_COUNTS:
        if n <= len(raw):
            out.append(raw[:n])
    if not out:
        out.append(raw[:1])
    if _SYNTHETIC_REGRESSION_MATERIALS not in out:
        out.append(_SYNTHETIC_REGRESSION_MATERIALS.copy())
    return out


def _eligible_for_probe(
    candidates: List[BlownFilmMachineModel],
    probe: ProductionOrderModel,
    fit_context: SchedulingDomainContext,
) -> List[BlownFilmMachineModel]:
    return [
        m
        for m in candidates
        if evaluate_machine_fit(probe, m, domain_context=fit_context).eligible
    ]


def _search_regression_probe(
    candidates: List[BlownFilmMachineModel],
    *,
    product_type: str,
    recipe_version_id: str,
    recipe_materials: Optional[List[str]],
    domain_context: Optional[SchedulingDomainContext],
) -> Tuple[ProductionOrderModel, List[BlownFilmMachineModel], SchedulingDomainContext] | None:
    best: Tuple[ProductionOrderModel, List[BlownFilmMachineModel], SchedulingDomainContext] | None = None
    best_count = 0

    product_types = [product_type]
    if product_type != "Film-A":
        product_types.append("Film-A")
    version_ids: List[Optional[str]] = [None]
    if recipe_version_id:
        version_ids.append(recipe_version_id)

    for probe_product in product_types:
        for mats in _material_candidates(recipe_materials):
            fit_context = _regression_grade_context(mats, domain_context)
            for version_id in version_ids:
                for cleanroom in _PROBE_CLEANROOMS:
                    for width in _PROBE_WIDTHS:
                        for thickness in _PROBE_THICKNESSES:
                            probe = ProductionOrderModel(
                                order_id="REGRESSION-PROBE",
                                product_type=probe_product,
                                target_width=width,
                                target_thickness=thickness,
                                total_quantity_kg=120,
                                cleanroom_req=cleanroom,
                                customer_class="STANDARD",
                                order_class="NORMAL",
                                corona_req=False,
                                core_size_inch=3,
                                due_date_mins=20_000,
                                recipe_materials=list(mats),
                                recipe_version_id=version_id,
                            )
                            eligible = _eligible_for_probe(candidates, probe, fit_context)
                            if len(eligible) >= 2 and len(eligible) > best_count:
                                best = (probe, eligible, fit_context)
                                best_count = len(eligible)

    return best


def _build_pair_scenario(
    probe: ProductionOrderModel,
    m1: BlownFilmMachineModel,
    m2_base: BlownFilmMachineModel,
    recipe_version_id: str,
    rate_multiplier: float,
) -> Tuple[List[ProductionOrderModel], List[BlownFilmMachineModel], List[ReferenceAssignment]]:
    rate = max(float(m1.hourly_output_kg or 120) * rate_multiplier, 240.0)
    rates = dict(m2_base.recipe_standard_rates_kg_h or {})
    rates[recipe_version_id] = rate
    m2 = replace(
        m2_base,
        hourly_output_kg=int(rate),
        recipe_standard_rates_kg_h=rates,
    )
    m1_adj = replace(
        m1,
        recipe_standard_rates_kg_h={
            **(m1.recipe_standard_rates_kg_h or {}),
            recipe_version_id: float(m1.hourly_output_kg or 120),
        },
    )
    order_a = replace(probe, order_id="REGRESSION-STAB-A", due_date_mins=8_000)
    order_b = replace(probe, order_id="REGRESSION-STAB-B", due_date_mins=12_000)
    refs = [
        ReferenceAssignment(
            order_id=order_a.order_id,
            machine_id=m1_adj.machine_id,
            start_mins=500,
            sequence_index=1,
        )
    ]
    return [order_a, order_b], [m1_adj, m2], refs


def build_stability_scenario_from_machines(
    machines: List[BlownFilmMachineModel],
    *,
    product_type: str = "Film-A",
    recipe_materials: Optional[List[str]] = None,
    recipe_version_id: str = "RV-REGRESSION",
    domain_context: Optional[SchedulingDomainContext] = None,
    setup_mgr: Optional[SetupMatricesManager] = None,
    solver_time_limit_seconds: float = 20.0,
) -> Tuple[List[ProductionOrderModel], List[BlownFilmMachineModel], List[ReferenceAssignment]] | None:
    """Derive a two-machine stability scenario using in-memory rate tweaks only."""
    candidates = _regression_machine_candidates(machines)
    if len(candidates) < 2:
        return None

    search = _search_regression_probe(
        candidates,
        product_type=product_type,
        recipe_version_id=recipe_version_id,
        recipe_materials=recipe_materials,
        domain_context=domain_context,
    )
    if search is None:
        return None
    probe, eligible, _fit_context = search

    pair_attempts: List[Tuple[BlownFilmMachineModel, BlownFilmMachineModel, float]] = []
    for i, m1 in enumerate(eligible):
        for m2 in eligible[i + 1 :]:
            for mult in _STABILITY_RATE_MULTIPLIERS:
                pair_attempts.append((m1, m2, mult))

    for m1, m2_base, mult in pair_attempts:
        scenario = _build_pair_scenario(probe, m1, m2_base, recipe_version_id, mult)
        if setup_mgr is None:
            return scenario
        orders, stab_machines, refs = scenario
        passed, _detail = check_rolling_stability_reference_machine(
            orders,
            stab_machines,
            refs,
            setup_mgr=setup_mgr,
            solver_time_limit_seconds=solver_time_limit_seconds,
        )
        if passed:
            return scenario

    if setup_mgr is None and pair_attempts:
        m1, m2_base, mult = pair_attempts[0]
        return _build_pair_scenario(probe, m1, m2_base, recipe_version_id, mult)
    return None


def format_check_line(name: str, passed: bool, detail: str) -> str:
    status = "PASS" if passed else "FAIL"
    return f"[{status}] {name}: {detail}"