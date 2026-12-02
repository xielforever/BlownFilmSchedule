"""Wave 4 audit §10 scenario 13 — published future task stability."""

from src.learned_stats import LearnedStatsStore, RateObservation, SOURCE_LEARNED
from src.models import BlownFilmMachineModel, ProductionOrderModel
from src.rolling_stability import ReferenceAssignment, ROLLING_STABILITY_DEFAULTS
from src.scheduler import AdvancedMedicalAPS
from src.setup_matrices import SetupMatricesManager
from src.solver_domain import SchedulingDomainContext


def _order(**kwargs) -> ProductionOrderModel:
    base = dict(
        order_id="ORD-A",
        product_type="Film-A",
        target_width=500,
        target_thickness=40,
        total_quantity_kg=120,
        cleanroom_req="Class_10K",
        customer_class="STANDARD",
        order_class="NORMAL",
        corona_req=False,
        core_size_inch=3,
        due_date_mins=20_000,
        order_date_mins=0,
        material_available_mins=0,
        recipe_materials=["G1", "G2", "G3"],
        recipe_version_id="RV-A",
    )
    base.update(kwargs)
    return ProductionOrderModel(**base)


def _machine(**kwargs) -> BlownFilmMachineModel:
    base = dict(
        machine_id="M1",
        name="M1",
        cleanroom_level="Class_10K",
        layer_structure=5,
        die_diameter_mm=300,
        min_width=200,
        max_width=1500,
        min_thickness=20,
        max_thickness=120,
        hourly_output_kg=120,
        max_slitting_lanes=4,
        corona_capable=True,
        process_route="UPWARD_AIR",
        process_routes_eligible=["UPWARD_AIR"],
        capability_data_loaded=True,
        recipe_standard_rates_kg_h={"RV-A": 120.0},
    )
    base.update(kwargs)
    return BlownFilmMachineModel(**base)


def _two_machine_scenario():
    m1 = _machine(machine_id="M1", recipe_standard_rates_kg_h={"RV-A": 120.0})
    m2 = _machine(
        machine_id="M2",
        recipe_standard_rates_kg_h={"RV-A": 240.0},
        hourly_output_kg=240,
    )
    order_a = _order(order_id="ORD-A", due_date_mins=8_000)
    order_b = _order(order_id="ORD-B", due_date_mins=12_000)
    refs = [
        ReferenceAssignment(
            order_id="ORD-A",
            machine_id="M1",
            start_mins=500,
            sequence_index=1,
        )
    ]
    return order_a, order_b, m1, m2, refs


def test_scenario_13_high_penalty_keeps_reference_machine():
    order_a, order_b, m1, m2, refs = _two_machine_scenario()
    mgr = SetupMatricesManager.empty_rules()
    aps = AdvancedMedicalAPS(
        mgr,
        rolling_stability_policy={
            "enabled": True,
            "machine_change_penalty": 1_000_000,
            "start_shift_penalty_per_min": 0,
        },
        solver_profile_policy={"time_limit_seconds": 30.0, "random_seed": 42},
    )
    result = aps.run(
        [order_a, order_b],
        [m1, m2],
        reference_assignments=refs,
        planning_anchor_mins=0,
    )
    assert result.status in {"OPTIMAL", "FEASIBLE"}
    task_a = next(task for task in result.tasks if task.order.order_id == "ORD-A")
    assert task_a.machine.machine_id == "M1"
    assert result.stability_metrics["total"] == 0


def test_scenario_13_low_penalty_or_disabled_allows_machine_change_with_cost():
    order_a, order_b, m1, m2, refs = _two_machine_scenario()
    mgr = SetupMatricesManager.empty_rules()

    low = AdvancedMedicalAPS(
        mgr,
        rolling_stability_policy={
            "enabled": True,
            "machine_change_penalty": 0,
            "start_shift_penalty_per_min": 0,
        },
        solver_profile_policy={"time_limit_seconds": 30.0, "random_seed": 42},
    )
    low_result = low.run(
        [order_a, order_b],
        [m1, m2],
        reference_assignments=refs,
        planning_anchor_mins=0,
    )
    assert low_result.status in {"OPTIMAL", "FEASIBLE"}
    task_low = next(task for task in low_result.tasks if task.order.order_id == "ORD-A")
    assert task_low.machine.machine_id == "M2"
    assert low_result.stability_metrics["machine_change_count"] == 1

    disabled = AdvancedMedicalAPS(mgr, rolling_stability_policy={"enabled": False})
    disabled_result = disabled.run(
        [order_a, order_b],
        [m1, m2],
        reference_assignments=refs,
        planning_anchor_mins=0,
    )
    assert disabled_result.stability_metrics["total"] == 0
    assert disabled_result.phase3_score == 0


def test_sensitivity_machine_penalty_monotonic():
    order_a, order_b, m1, m2, refs = _two_machine_scenario()
    mgr = SetupMatricesManager.empty_rules()
    profile = {"time_limit_seconds": 30.0, "random_seed": 42}

    zero = AdvancedMedicalAPS(
        mgr,
        rolling_stability_policy={"enabled": True, "machine_change_penalty": 0, "start_shift_penalty_per_min": 0},
        solver_profile_policy=profile,
    )
    high = AdvancedMedicalAPS(
        mgr,
        rolling_stability_policy={"enabled": True, "machine_change_penalty": 1_000_000, "start_shift_penalty_per_min": 0},
        solver_profile_policy=profile,
    )

    r0 = zero.run([order_a, order_b], [m1, m2], reference_assignments=refs, planning_anchor_mins=0)
    r1 = high.run([order_a, order_b], [m1, m2], reference_assignments=refs, planning_anchor_mins=0)

    task0 = next(t for t in r0.tasks if t.order.order_id == "ORD-A")
    task1 = next(t for t in r1.tasks if t.order.order_id == "ORD-A")
    assert task0.machine.machine_id == "M2"
    assert task1.machine.machine_id == "M1"
    assert r0.stability_metrics["machine_change_count"] > r1.stability_metrics["machine_change_count"]


def test_reference_deviation_diagnostic_on_machine_change():
    order_a, order_b, m1, m2, refs = _two_machine_scenario()
    mgr = SetupMatricesManager.empty_rules()
    aps = AdvancedMedicalAPS(
        mgr,
        rolling_stability_policy={
            "enabled": True,
            "machine_change_penalty": 0,
            "start_shift_penalty_per_min": 0,
        },
        solver_profile_policy={"time_limit_seconds": 30.0, "random_seed": 42},
    )
    result = aps.run(
        [order_a, order_b],
        [m1, m2],
        reference_assignments=refs,
        planning_anchor_mins=0,
    )
    dev = [
        d for d in result.diagnostics if getattr(d, "code", None) == "stability.reference_deviation"
    ]
    assert dev, "expected stability.reference_deviation diagnostic"
    ord_a = next(d for d in dev if d.entity_id == "ORD-A")
    metrics = {e.metric: e.actual for e in ord_a.evidence}
    assert metrics.get("reference_machine_id") == "M1"
    assert metrics.get("scheduled_machine_id") == "M2"
    assert int(metrics.get("stability_cost_contribution") or 0) >= 0


def test_learned_rate_does_not_change_duration_without_adopt_flag():
    order = _order(total_quantity_kg=600)
    machine = _machine(recipe_standard_rates_kg_h={"RV-A": 100.0})
    baseline = machine.calculate_duration(order, SchedulingDomainContext(legacy_hourly_rate_allowed=False))

    store = LearnedStatsStore()
    store.put_rate(
        RateObservation(
            machine_id="M1",
            recipe_version_id="RV-A",
            observed_rate_kg_h=300.0,
            confidence=0.95,
            source_type=SOURCE_LEARNED,
        )
    )
    with_learned = SchedulingDomainContext(
        legacy_hourly_rate_allowed=False,
        learned_stats=store,
        adopt_learned_rates=False,
    )
    assert machine.calculate_duration(order, with_learned) == baseline

    adopted = SchedulingDomainContext(
        legacy_hourly_rate_allowed=False,
        learned_stats=store,
        adopt_learned_rates=True,
    )
    assert machine.calculate_duration(order, adopted) == 120
    assert machine.calculate_duration(order, adopted) != baseline


def test_policy_defaults_disabled():
    assert ROLLING_STABILITY_DEFAULTS["enabled"] is False