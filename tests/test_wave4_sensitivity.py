"""Wave 4 Should — §10-7 rate noise and §10-1 missing recipe × rolling stability."""

from __future__ import annotations

import random

from src.learned_stats import LearnedStatsStore, RateObservation, SOURCE_LEARNED
from src.models import BlownFilmMachineModel, ProductionOrderModel
from src.order_screening import screen_order
from src.rolling_stability import ReferenceAssignment
from src.scheduler import AdvancedMedicalAPS
from src.setup_matrices import SetupMatricesManager
from src.solver_domain import SchedulingDomainContext, recipe_materials_for_product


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


RATE_NOISE_FRACTION = 0.10
RATE_NOISE_SEED = 42
NOISE_TRIALS = 8


def _perturb_standard_rates(
    base_rates: dict[str, float],
    rng: random.Random,
) -> dict[str, float]:
    perturbed: dict[str, float] = {}
    for recipe_id, rate in base_rates.items():
        direction = 1.0 if rng.random() >= 0.5 else -1.0
        perturbed[recipe_id] = rate * (1.0 + direction * RATE_NOISE_FRACTION)
    return perturbed


def test_rate_noise_learned_observation_ignored_without_adopt():
    """Learned rate (audit §10-7 adjunct) must not move duration unless adopt_learned_rates."""
    order = _order(total_quantity_kg=600)
    machine = _machine(recipe_standard_rates_kg_h={"RV-A": 100.0})
    context_std = SchedulingDomainContext(legacy_hourly_rate_allowed=False)
    baseline = machine.calculate_duration(order, context_std)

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
    noisy = SchedulingDomainContext(
        legacy_hourly_rate_allowed=False,
        learned_stats=store,
        adopt_learned_rates=False,
    )
    assert machine.calculate_duration(order, noisy) == baseline

    adopted = SchedulingDomainContext(
        legacy_hourly_rate_allowed=False,
        learned_stats=store,
        adopt_learned_rates=True,
    )
    adopted_duration = machine.calculate_duration(order, adopted)
    assert adopted_duration == 120
    assert adopted_duration < baseline


def test_rate_noise_perturbed_standard_rates_move_duration_monotone():
    """±10 % standard_rate_kg_h shifts duration in the expected direction (faster rate → shorter run)."""
    order = _order(total_quantity_kg=600)
    base_rate = 200.0
    machine = _machine(recipe_standard_rates_kg_h={"RV-A": base_rate})
    context = SchedulingDomainContext(legacy_hourly_rate_allowed=False)
    baseline = machine.calculate_duration(order, context)

    faster_machine = _machine(recipe_standard_rates_kg_h={"RV-A": base_rate * (1.0 + RATE_NOISE_FRACTION)})
    slower_machine = _machine(recipe_standard_rates_kg_h={"RV-A": base_rate * (1.0 - RATE_NOISE_FRACTION)})

    assert faster_machine.calculate_duration(order, context) < baseline
    assert slower_machine.calculate_duration(order, context) > baseline


def test_rate_noise_two_machine_solver_keeps_high_capacity_assignment():
    """§10-7: ±10 % rate noise (fixed seed) must not flip winner to the slow machine."""
    order = _order(order_id="ORD-RATE", total_quantity_kg=480, due_date_mins=6_000)
    slow_base = {"RV-A": 120.0}
    fast_base = {"RV-A": 240.0}

    mgr = SetupMatricesManager.empty_rules()
    profile = {"time_limit_seconds": 30.0, "random_seed": RATE_NOISE_SEED}
    aps = AdvancedMedicalAPS(
        mgr,
        rolling_stability_policy={"enabled": False},
        solver_profile_policy=profile,
    )

    baseline_slow = _machine(machine_id="M1", recipe_standard_rates_kg_h=dict(slow_base), hourly_output_kg=120)
    baseline_fast = _machine(
        machine_id="M2",
        recipe_standard_rates_kg_h=dict(fast_base),
        hourly_output_kg=240,
    )
    base_result = aps.run([order], [baseline_slow, baseline_fast], planning_anchor_mins=0)
    assert base_result.status in {"OPTIMAL", "FEASIBLE"}
    base_machine = base_result.tasks[0].machine.machine_id
    assert base_machine == "M2"

    rng = random.Random(RATE_NOISE_SEED)
    for _ in range(NOISE_TRIALS):
        slow_rates = _perturb_standard_rates(slow_base, rng)
        fast_rates = _perturb_standard_rates(fast_base, rng)
        assert slow_rates["RV-A"] < fast_rates["RV-A"], "noise must keep fast machine strictly faster"
        m_slow = _machine(machine_id="M1", recipe_standard_rates_kg_h=slow_rates, hourly_output_kg=120)
        m_fast = _machine(machine_id="M2", recipe_standard_rates_kg_h=fast_rates, hourly_output_kg=240)
        noisy = aps.run([order], [m_slow, m_fast], planning_anchor_mins=0)
        assert noisy.status in {"OPTIMAL", "FEASIBLE"}
        assert noisy.tasks[0].machine.machine_id == base_machine == "M2"


def test_rate_noise_high_stability_does_not_resurrect_infeasible_allocation():
    """High stability penalty must not place orders that fail hard recipe-rate feasibility."""
    order = _order(
        order_id="ORD-HARD",
        recipe_version_id="RV-MISSING",
        total_quantity_kg=100,
    )
    machine = _machine(
        recipe_standard_rates_kg_h={},
        hourly_output_kg=0,
    )
    context = SchedulingDomainContext(legacy_hourly_rate_allowed=False)
    assert machine.calculate_duration(order, context) == 0

    mgr = SetupMatricesManager.empty_rules()
    aps = AdvancedMedicalAPS(
        mgr,
        rolling_stability_policy={
            "enabled": True,
            "machine_change_penalty": 1_000_000,
            "start_shift_penalty_per_min": 0,
        },
        solver_profile_policy={"time_limit_seconds": 30.0, "random_seed": RATE_NOISE_SEED},
    )
    refs = [
        ReferenceAssignment(
            order_id=order.order_id,
            machine_id="M1",
            start_mins=100,
            sequence_index=0,
        )
    ]
    result = aps.run(
        [order],
        [machine],
        reference_assignments=refs,
        domain_context=context,
        planning_anchor_mins=0,
    )
    assert result.status not in {"OPTIMAL", "FEASIBLE"}
    assert result.blocked_order_count >= 1 or not result.tasks


def test_missing_recipe_stays_blocked_with_rolling_stability_enabled():
    """§10-1 × stability: empty recipe stays blocked; solver must not fabricate recipe layers."""
    missing = _order(
        order_id="ORD-NO-RECIPE",
        product_type="Unknown-X",
        recipe_materials=[],
        recipe_version_id=None,
    )
    healthy = _order(order_id="ORD-OK", due_date_mins=8_000)
    m1 = _machine(machine_id="M1")
    m2 = _machine(machine_id="M2", recipe_standard_rates_kg_h={"RV-A": 200.0}, hourly_output_kg=200)

    assert recipe_materials_for_product({}, "Unknown-X") == []
    screened = screen_order(missing, [m1, m2], product_exists=True)
    assert screened["screening_status"] == "blocked"
    assert screened["code"] == "missing_recipe"

    mgr = SetupMatricesManager.empty_rules()
    aps = AdvancedMedicalAPS(
        mgr,
        rolling_stability_policy={
            "enabled": True,
            "machine_change_penalty": 1_000_000,
            "start_shift_penalty_per_min": 0,
        },
        solver_profile_policy={"time_limit_seconds": 30.0, "random_seed": RATE_NOISE_SEED},
    )
    refs = [
        ReferenceAssignment(
            order_id=healthy.order_id,
            machine_id="M1",
            start_mins=200,
            sequence_index=1,
        )
    ]
    result = aps.run(
        [missing, healthy],
        [m1, m2],
        reference_assignments=refs,
        planning_anchor_mins=0,
    )
    assert result.status in {"OPTIMAL", "FEASIBLE", "PARTIAL"}
    assert result.blocked_order_count == 1
    scheduled_ids = {task.order.order_id for task in result.tasks}
    assert "ORD-NO-RECIPE" not in scheduled_ids
    assert missing.recipe_materials == []
    assert any(task.order.order_id == "ORD-OK" for task in result.tasks)