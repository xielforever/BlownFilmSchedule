"""Phase 2 — audit §4 P1 closed-loop tests (planner)."""

from src.diagnostics import evaluate_machine_fit
from src.models import BlownFilmMachineModel, ProductionOrderModel, RecipeLayer
from src.order_screening import screen_order, screen_orders
from src.scheduler import SetupCalculator
from src.setup_matrices import SetupMatricesManager
from src.snapshotting import PROCESS_FIELDS, build_process_snapshot
from src.solver_domain import (
    SchedulingDomainContext,
    apply_material_reservations,
    recipe_version_screening_code,
)


def _order(**kwargs) -> ProductionOrderModel:
    base = dict(
        order_id="ORD-1",
        product_type="Film-A",
        target_width=500,
        target_thickness=40,
        total_quantity_kg=1000,
        cleanroom_req="Class_10K",
        customer_class="STANDARD",
        order_class="NORMAL",
        corona_req=False,
        core_size_inch=3,
        due_date_mins=5000,
        recipe_materials=["G1"],
        recipe_version_id="RV-REL",
    )
    base.update(kwargs)
    return ProductionOrderModel(**base)


def _machine(**kwargs) -> BlownFilmMachineModel:
    base = dict(
        machine_id="BF-01",
        name="BF-01",
        cleanroom_level="Class_10K",
        layer_structure=5,
        die_diameter_mm=300,
        min_width=200,
        max_width=1500,
        min_thickness=20,
        max_thickness=120,
        hourly_output_kg=500,
        max_slitting_lanes=4,
        corona_capable=True,
        capability_data_loaded=True,
    )
    base.update(kwargs)
    return BlownFilmMachineModel(**base)


def test_p1_01_draft_recipe_version_blocks_commercial_medical_screening():
    order = _order(recipe_version_id="RV-DRAFT", recipe_version_status="DRAFT")
    context = SchedulingDomainContext(
        recipe_version_status_by_id={"RV-DRAFT": "DRAFT"},
        grade_qualification={"G1": "APPROVED"},
    )
    assert recipe_version_screening_code(order, context) == "recipe_version_not_approved"
    item = screen_order(order, [_machine()], product_exists=True, domain_context=context)
    assert item["screening_status"] == "blocked"
    assert item["code"] == "recipe_version_not_approved"


def test_p1_01_missing_recipe_version_blocks_not_fall_through():
    order = _order(recipe_version_id=None)
    context = SchedulingDomainContext(
        recipe_version_status_by_id={"RV-REL": "RELEASED"},
        grade_qualification={"G1": "APPROVED"},
    )
    assert recipe_version_screening_code(order, context) == "missing_recipe_version"
    item = screen_order(order, [_machine()], product_exists=True, domain_context=context)
    assert item["code"] == "missing_recipe_version"
    assert item["screening_status"] == "blocked"


def test_p1_01_process_snapshot_hash_changes_when_recipe_version_status_changes():
    rows_a = [
        {
            "product_type": "Film-A",
            "layer": "A",
            "material_grade": "G1",
            "ratio_pct": 100.0,
            "recipe_version_id": "RV-1",
            "recipe_version_status": "RELEASED",
        }
    ]
    rows_b = [{**rows_a[0], "recipe_version_status": "DRAFT"}]
    snap_a = build_process_snapshot(rows_a)
    snap_b = build_process_snapshot(rows_b)
    assert "recipe_version_status" in PROCESS_FIELDS
    assert snap_a["hash"] != snap_b["hash"]


def test_p1_08_quality_capability_missing_blocks_machine():
    order = _order(quality_capability_req="BARRIER_OTR")
    machine = _machine(feature_keys_eligible=["WVTR"], corona_capable=False)
    fit = evaluate_machine_fit(order, machine, domain_context=SchedulingDomainContext())
    assert not fit.eligible
    assert any(i.code == "eligibility.quality_capability_missing" for i in fit.issues)


def test_p1_06_required_machine_feature_enforced_beyond_corona_column():
    order = _order(required_machine_features=["INLINE_SLIT"])
    machine = _machine(feature_keys_eligible=[], corona_capable=True)
    fit = evaluate_machine_fit(order, machine)
    assert not fit.eligible
    assert any(i.code == "eligibility.machine_feature_missing" for i in fit.issues)


def test_p1_07_same_grade_without_lot_uses_same_material_time():
    mgr = SetupMatricesManager()
    mgr.same_material_time = 30
    mgr.lot_change_time = 75
    assert mgr.get_material_switch_time("G1", "G1") == 30
    assert mgr.get_material_switch_time("G1", "G1", from_lot=None, to_lot=None) == 30


def test_p1_07_different_lots_add_lot_change_setup_time():
    mgr = SetupMatricesManager()
    mgr.same_material_time = 30
    mgr.lot_change_time = 75
    calc = SetupCalculator(mgr)
    machine = _machine(initial_material_lanes=["G1"], initial_width=500, initial_thickness=40)
    prev = _order(order_id="P", material_lot_ids=["LOT-A"])
    nxt = _order(order_id="N", material_lot_ids=["LOT-B"])
    setup = calc.calculate_setup_time(prev, nxt, machine)
    assert setup == 75


def test_p1_05_die_supported_max_width_blocks_before_die_change_setup():
    order = _order(target_width=1300)
    machine = _machine(max_width=1500, die_supported_max_width=1200)
    fit = evaluate_machine_fit(order, machine)
    assert not fit.eligible
    assert any(i.code == "eligibility.die_width_unreachable" for i in fit.issues)
    mgr = SetupMatricesManager()
    mgr.die_change_time = 999
    calc = SetupCalculator(mgr)
    setup = calc.calculate_setup_time(None, order, machine)
    assert setup < 999


def test_p1_10_scrap_included_in_material_reservation_shortage():
    mgr = SetupMatricesManager()
    mgr.scrap_defaults_enabled = True
    calc = SetupCalculator(
        mgr,
        scrap_weights={
            "material_change": 25.0,
            "same_material": 5.0,
            "width_change": 15.0,
            "thickness_change": 10.0,
        },
    )
    machine = _machine(
        initial_material_lanes=["G1"],
        initial_width=400,
        recipe_standard_rates_kg_h={"RV-REL": 500.0},
    )
    context = SchedulingDomainContext(
        released_inventory_kg={"G1": 1005.0},
        grade_qualification={"G1": "APPROVED"},
    )
    order_a = _order(
        order_id="A",
        due_date_mins=50_000,
        total_quantity_kg=500,
        target_width=500,
        recipe_materials=["G1"],
        recipe_layers=[RecipeLayer(1, "A", "G1", 100.0)],
        recipe_version_id="RV-REL",
        recipe_version_status="RELEASED",
    )
    order_b = _order(
        order_id="B",
        due_date_mins=50_100,
        total_quantity_kg=500,
        target_width=500,
        recipe_materials=["G1"],
        recipe_layers=[RecipeLayer(1, "A", "G1", 100.0)],
        recipe_version_id="RV-REL",
        recipe_version_status="RELEASED",
    )
    shortages = apply_material_reservations(
        [order_a, order_b],
        context,
        machines=[machine],
        setup_calc=calc,
    )
    shortage_ids = {row.order_id for row in shortages}
    assert "B" in shortage_ids
    screened = screen_orders(
        [order_a, order_b],
        [machine],
        domain_context=context,
        material_shortage_order_ids=shortage_ids,
    )
    by_id = {item["order_id"]: item for item in screened["items"]}
    assert by_id["A"]["screening_status"] in {"ready", "risk"}
    assert by_id["B"]["code"] == "material_shortage"