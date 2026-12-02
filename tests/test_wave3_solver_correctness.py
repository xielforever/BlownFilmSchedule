"""Wave 3 deterministic domain scenarios (audit §10 subset)."""

import inspect

import api.routers.schedule as schedule_router
from src.data_ingestion import BlownFilmDataIngestionPipeline
from src.diagnostics import evaluate_machine_fit
from src.models import BlownFilmMachineModel, ForbiddenWindow, ProductionOrderModel, RecipeLayer
from src.order_screening import screen_order, screen_orders
from src.scheduler import AdvancedMedicalAPS, ScheduledTask, SetupCalculator
from src.setup_matrices import SetupMatricesManager
from src.hard_gate_provenance import provenance_for_screening_code
from src.publish_domain_gates import screening_blocker_validation_items
from src.solver_domain import (
    EMPTY_LAYER_SLOT,
    SchedulingDomainContext,
    apply_material_reservations,
    gross_material_demand_kg,
    recipe_materials_for_product,
)
from src.snapshotting import ORDER_SNAPSHOT_FIELDS, build_order_snapshot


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
        order_date_mins=0,
        material_available_mins=0,
        recipe_materials=["G1", "G2", "G3"],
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
        process_route="UPWARD_AIR",
        process_routes_eligible=["UPWARD_AIR"],
        capability_data_loaded=True,
    )
    base.update(kwargs)
    return BlownFilmMachineModel(**base)


def test_unknown_product_type_does_not_fallback_to_standard_med_ldpe():
    recipes = {"Known": ["Gr-A"]}
    assert recipe_materials_for_product(recipes, "Unknown-X") == []

    pipeline = BlownFilmDataIngestionPipeline()
    import io
    import pandas as pd

    order_df = pd.DataFrame(
        [[
            "O-MISS",
            "Unknown-X",
            500,
            40,
            1000,
            "Class_10K",
            "2026-05-17 08:00",
            "2026-05-20 08:00",
            "STANDARD",
            "NORMAL",
            "NO",
            3,
        ]],
        columns=list(range(12)),
    )
    orders = pipeline._parse_orders(order_df, recipes)
    assert orders[0].recipe_materials == []
    blocked = screen_order(orders[0], [_machine()], product_exists=False)
    assert blocked["code"] in {"missing_product", "missing_recipe"}


def test_missing_recipe_blocks_screening():
    order = _order(recipe_materials=[], product_type="MISSING")
    item = screen_order(order, [_machine()], product_exists=True)
    assert item["screening_status"] == "blocked"
    assert item["code"] == "missing_recipe"


def test_excluded_medical_grade_blocks_commercial_order():
    context = SchedulingDomainContext(
        grade_qualification={"G1": "EXCLUDED_MEDICAL", "G2": "APPROVED", "G3": "APPROVED"},
    )
    item = screen_order(_order(), [_machine()], domain_context=context)
    assert item["code"] == "medical_grade_excluded"


def test_trial_only_grade_blocks_commercial_medical():
    context = SchedulingDomainContext(
        grade_qualification={
            "G1": "TECHNICAL_TRIAL_ONLY",
            "G2": "APPROVED",
            "G3": "APPROVED",
        },
    )
    item = screen_order(_order(), [_machine()], domain_context=context)
    assert item["code"] == "medical_grade_trial_only"


def test_water_quench_on_upward_air_machine_blocked():
    order = _order(process_route="DOWNWARD_WATER_QUENCH")
    machine = _machine(process_route="UPWARD_AIR", process_routes_eligible=["UPWARD_AIR"])
    fit = evaluate_machine_fit(
        order,
        machine,
        domain_context=SchedulingDomainContext(
            recipe_process_route_by_product={"Film-A": "DOWNWARD_WATER_QUENCH"},
        ),
    )
    assert not fit.eligible
    assert any(issue.code == "eligibility.process_route_mismatch" for issue in fit.issues)


def test_three_to_five_layer_setup_includes_empty_transitions():
    mgr = SetupMatricesManager()
    mgr.same_material_time = 0
    mgr.missing_material_switch_fallback_mins = 0
    mgr.material_switch_matrix[("A", "A")] = 10
    mgr.material_switch_matrix[(EMPTY_LAYER_SLOT, "D")] = 55
    mgr.material_switch_matrix[(EMPTY_LAYER_SLOT, "E")] = 45
    calc = SetupCalculator(mgr)

    prev = _order(
        order_id="O3",
        recipe_materials=["A", "B", "C"],
    )
    nxt = _order(
        order_id="O5",
        recipe_materials=["A", "B", "C", "D", "E"],
    )
    machine = _machine(layer_structure=5)
    setup = calc.calculate_setup_time(prev, nxt, machine)
    assert setup == 55


def test_five_to_three_layer_setup_includes_deactivation():
    mgr = SetupMatricesManager()
    mgr.same_material_time = 0
    mgr.missing_material_switch_fallback_mins = 0
    mgr.material_switch_matrix[("A", "A")] = 10
    mgr.material_switch_matrix[("D", EMPTY_LAYER_SLOT)] = 70
    mgr.material_switch_matrix[("E", EMPTY_LAYER_SLOT)] = 50
    calc = SetupCalculator(mgr)

    prev = _order(order_id="O5", recipe_materials=["A", "B", "C", "D", "E"])
    nxt = _order(order_id="O3", recipe_materials=["A", "B", "C"])
    machine = _machine(layer_structure=5)
    setup = calc.calculate_setup_time(prev, nxt, machine)
    assert setup == 70


def test_two_orders_cannot_both_consume_insufficient_stock():
    context = SchedulingDomainContext(
        released_inventory_kg={"G1": 600.0},
        grade_qualification={"G1": "APPROVED"},
    )
    order_a = _order(
        order_id="A",
        due_date_mins=100,
        total_quantity_kg=500,
        recipe_materials=["G1"],
        recipe_layers=[RecipeLayer(1, "A", "G1", 100.0)],
        recipe_version_id="RV-REL",
        recipe_version_status="RELEASED",
    )
    order_b = _order(
        order_id="B",
        due_date_mins=200,
        total_quantity_kg=500,
        recipe_materials=["G1"],
        recipe_layers=[RecipeLayer(1, "A", "G1", 100.0)],
        recipe_version_id="RV-REL",
        recipe_version_status="RELEASED",
    )
    machine = _machine(recipe_standard_rates_kg_h={"RV-REL": 500.0})
    shortages = apply_material_reservations([order_a, order_b], context, machines=[machine])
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


def test_corona_required_on_non_corona_machine_blocks():
    order = _order(corona_req=True)
    machine = _machine(corona_capable=False)
    fit = evaluate_machine_fit(order, machine)
    assert not fit.eligible
    assert any(issue.code == "eligibility.corona_required" for issue in fit.issues)


def test_recipe_machine_rate_used_for_duration():
    order = _order(
        recipe_version_id="RV-Film-A-01",
        total_quantity_kg=600,
    )
    machine = _machine(
        hourly_output_kg=100,
        recipe_standard_rates_kg_h={"RV-Film-A-01": 300.0},
    )
    context = SchedulingDomainContext(legacy_hourly_rate_allowed=False)
    assert machine.calculate_duration(order, context) == 120


def test_order_snapshot_includes_w3_solver_fields():
    assert "corona_req" in ORDER_SNAPSHOT_FIELDS
    assert "recipe_version_id" in ORDER_SNAPSHOT_FIELDS
    snap = build_order_snapshot(
        {
            "order_id": "O1",
            "product_type": "Film-A",
            "target_width": 500,
            "target_thickness": 40,
            "total_quantity_kg": 1000,
            "cleanroom_req": "Class_10K",
            "order_class": "NORMAL",
            "due_date": "2026-05-20",
            "material_available_time": None,
            "status": "PENDING",
            "priority_override": None,
            "corona_req": True,
            "core_size_inch": 6,
            "customer_class": "VIP",
            "recipe_version_id": "RV-1",
            "hygiene_change_class": "MED_CONTACT",
        }
    )
    assert snap["fields"]["corona_req"] is True
    assert snap["fields"]["recipe_version_id"] == "RV-1"


def test_preplan_screening_helper_passes_domain_and_shortage():
    context = SchedulingDomainContext(
        grade_qualification={"G1": "EXCLUDED_MEDICAL"},
    )
    order = _order()
    machines = [_machine()]
    manager = type(
        "Mgr",
        (),
        {
            "scheduling_domain": context,
            "material_shortage_diagnostics": [],
        },
    )()
    screening = schedule_router._screen_orders_for_preplan(
        manager,
        [order],
        machines,
        [order.order_id],
        {},
    )
    item = screening["items"][0]
    assert item["code"] == "medical_grade_excluded"


def test_hygiene_clearance_ignores_urgent_vs_normal_order_class():
    mgr = SetupMatricesManager.empty_rules()
    mgr.hygiene_clearance_matrix[("NON_CONTACT", "MED_CONTACT")] = 40
    mgr.gmp_clearance_matrix[("URGENT", "NORMAL")] = 99
    mgr.gmp_clearance_matrix[("NORMAL", "URGENT")] = 99
    calc = SetupCalculator(mgr)
    machine = _machine()
    prev = _order(order_id="P", order_class="URGENT", hygiene_change_class="NON_CONTACT")
    nxt_same = _order(order_id="N1", order_class="NORMAL", hygiene_change_class="NON_CONTACT")
    nxt_diff = _order(order_id="N2", order_class="URGENT", hygiene_change_class="MED_CONTACT")
    assert calc.calculate_setup_time(prev, nxt_same, machine) == 0
    assert calc.calculate_setup_time(prev, nxt_diff, machine) == 40


def test_two_machines_pick_shorter_duration_from_recipe_rates():
    order = _order(recipe_version_id="RV-A", total_quantity_kg=600)
    slow = _machine(
        machine_id="SLOW",
        hourly_output_kg=50,
        recipe_standard_rates_kg_h={"RV-A": 100.0},
    )
    fast = _machine(
        machine_id="FAST",
        hourly_output_kg=50,
        recipe_standard_rates_kg_h={"RV-A": 300.0},
    )
    context = SchedulingDomainContext(legacy_hourly_rate_allowed=False)
    assert slow.calculate_duration(order, context) == 360
    assert fast.calculate_duration(order, context) == 120
    assert fast.calculate_duration(order, context) < slow.calculate_duration(order, context)


def test_order_snapshot_stale_when_corona_or_recipe_changes():
    base_fields = {key: None for key in ORDER_SNAPSHOT_FIELDS}
    base_fields.update(
        {
            "product_type": "Film-A",
            "target_width": 500,
            "status": "PENDING",
        }
    )
    saved = {"order_id": "O1", "fields": dict(base_fields, corona_req=False, recipe_version_id="RV-1")}
    saved["hash"] = schedule_router._order_snapshot_hash(saved)
    current = {
        **saved,
        "fields": {**saved["fields"], "corona_req": True, "recipe_version_id": "RV-2"},
    }
    current["hash"] = schedule_router._order_snapshot_hash(current)
    items = schedule_router._stale_order_snapshot_items({"O1": saved}, {"O1": current})
    assert len(items) == 1
    assert items[0]["code"] == "order_snapshot_stale"
    assert "corona_req" in items[0]["changed_fields"]
    assert "recipe_version_id" in items[0]["changed_fields"]


def test_qc_hold_inventory_excluded_from_domain_loader_sql_contract():
    from src.scheduling_domain_loader import load_scheduling_domain_context

    source = inspect.getsource(load_scheduling_domain_context)
    assert "status = 'RELEASED'" in source


def test_maintenance_window_blocks_solver_overlap():
    mgr = SetupMatricesManager.empty_rules()
    aps = AdvancedMedicalAPS(mgr)
    order = _order(
        due_date_mins=10_000,
        total_quantity_kg=60,
        recipe_version_id="RV-A",
    )
    machine = _machine(
        hourly_output_kg=60,
        recipe_standard_rates_kg_h={"RV-A": 60.0},
        forbidden_calendar=[
            ForbiddenWindow(start_mins=0, end_mins=120, reason="maintenance"),
        ],
    )
    result = aps.run([order], [machine])
    assert result.status in {"OPTIMAL", "FEASIBLE"}
    task = result.tasks[0]
    assert task.start_mins >= 120 or task.end_mins <= 0


def test_locked_running_task_blocks_other_orders_on_machine():
    mgr = SetupMatricesManager.empty_rules()
    aps = AdvancedMedicalAPS(mgr)
    machine = _machine(
        hourly_output_kg=60,
        recipe_standard_rates_kg_h={"RV-A": 60.0},
    )
    locked_order = _order(
        order_id="LOCKED",
        due_date_mins=5000,
        total_quantity_kg=60,
        recipe_version_id="RV-A",
    )
    locked_task = ScheduledTask(
        locked_order,
        machine,
        start_mins=100,
        end_mins=200,
        setup_time=0,
        scrap_kg=0,
        sequence_index=0,
    )
    candidate = _order(
        order_id="NEW",
        due_date_mins=8000,
        total_quantity_kg=60,
        recipe_version_id="RV-A",
    )
    result = aps.run([candidate], [machine], locked_tasks=[locked_task])
    assert result.status in {"OPTIMAL", "FEASIBLE"}
    for task in result.tasks:
        overlaps = task.start_mins < locked_task.end_mins and task.end_mins > locked_task.start_mins
        assert not overlaps


def test_material_arrival_during_horizon_delays_earliest_start():
    mgr = SetupMatricesManager.empty_rules()
    aps = AdvancedMedicalAPS(mgr)
    order = _order(
        material_available_mins=480,
        due_date_mins=10_000,
        total_quantity_kg=60,
        recipe_version_id="RV-A",
    )
    machine = _machine(
        hourly_output_kg=60,
        recipe_standard_rates_kg_h={"RV-A": 60.0},
    )
    result = aps.run([order], [machine])
    assert result.status in {"OPTIMAL", "FEASIBLE"}
    assert result.tasks[0].start_mins >= 480


def test_qc_hold_inventory_not_counted_as_released():
    context = SchedulingDomainContext(
        released_inventory_kg={"G1": 0.0},
        grade_qualification={"G1": "APPROVED"},
    )
    order = _order(
        order_id="QC",
        recipe_materials=["G1"],
        total_quantity_kg=500,
        recipe_layers=[RecipeLayer(1, "A", "G1", 100.0)],
    )
    shortages = apply_material_reservations([order], context)
    assert shortages
    screened = screen_orders(
        [order],
        [_machine()],
        domain_context=context,
        material_shortage_order_ids={order.order_id},
    )
    assert screened["items"][0]["code"] == "material_shortage"


def test_p0_09_continuous_run_policy_provenance_defaults_simulated():
    from types import SimpleNamespace

    from src.plant_rule_provenance import (
        ALLOWED_NON_REGULATORY_SOURCE_TYPES,
        enrich_continuous_run_policy,
        plant_policy_language_violations,
        read_repo_text,
    )

    policy = schedule_router._continuous_run_policy(
        {"continuous_run_limit_mins": 4320, "continuous_run_enforcement_mode": "publish_blocker"},
        SimpleNamespace(continuous_run_cleaning_time=90),
        None,
    )
    limit_meta = policy["provenance"]["continuous_run_limit_mins"]
    weekly_meta = policy["provenance"]["weekly_disinfection"]
    assert limit_meta["regulatory_claim"] is False
    assert weekly_meta["regulatory_claim"] is False
    assert limit_meta["source_type"] in ALLOWED_NON_REGULATORY_SOURCE_TYPES
    assert weekly_meta["source_type"] in ALLOWED_NON_REGULATORY_SOURCE_TYPES

    seeded = enrich_continuous_run_policy(
        {},
        {
            "continuous_run_limit_mins": {
                "source_type": "PLANT_SOP",
                "regulatory_claim": False,
                "source_id": "SRC-RULE-CONTINUOUS-RUN",
                "source_revision": "W2-SEED-001",
            }
        },
    )
    assert seeded["provenance"]["continuous_run_limit_mins"]["source_type"] == "PLANT_SOP"
    assert seeded["provenance"]["continuous_run_limit_mins"]["regulatory_claim"] is False

    builder_src = inspect.getsource(schedule_router._continuous_run_policy)
    config_text = read_repo_text("src/config.py")
    violations = plant_policy_language_violations(config_text, builder_src)
    assert "法规合规" not in violations


def test_orders_screening_endpoint_wires_domain_gates():
    import inspect

    from api.routers import orders as orders_router

    source = inspect.getsource(orders_router._run_order_screening)
    assert "load_scheduling_domain_context" in source
    assert "material_shortage_order_ids=material_shortage_order_ids" in source
    assert "domain_context=domain_context" in source


def test_load_screening_solver_policy_recovers_after_missing_columns():
    from api.routers import orders as orders_router

    class FakeCursor:
        def __init__(self):
            self._fetch = {}

        def execute(self, sql, params=None):
            normalized = " ".join(sql.split())
            if normalized.startswith("SAVEPOINT") or normalized.startswith("RELEASE SAVEPOINT"):
                return
            if normalized.startswith("ROLLBACK TO SAVEPOINT"):
                return
            if "legacy_hourly_rate_allowed" in sql:
                raise Exception("UndefinedColumn")
            if "material_constraint_enabled" in sql:
                self._fetch = {"material_constraint_enabled": False}

        def fetchone(self):
            return dict(self._fetch)

    policy = orders_router._load_screening_solver_policy(FakeCursor())
    assert policy["material_constraint_enabled"] is False
    assert policy["legacy_hourly_rate_allowed"] is False
    assert policy["medical_capability_strict"] is True


def test_cleanroom_mismatch_blocks_eligibility():
    order = _order(cleanroom_req="Class_10K")
    machine = _machine(cleanroom_level="Class_100K")
    fit = evaluate_machine_fit(order, machine)
    assert not fit.eligible
    issue = fit.issues[0]
    assert issue.code == "eligibility.cleanroom_mismatch"
    assert issue.rule_provenance["regulatory_claim"] is False
    assert issue.rule_provenance["source_type"] in {"ENGINEERING", "PLANT_MASTER"}


def test_recipe_ratios_drive_gross_material_demand():
    order = _order(
        total_quantity_kg=1000,
        recipe_layers=[
            RecipeLayer(1, "A", "G1", 70.0),
            RecipeLayer(2, "B", "G2", 30.0),
        ],
    )
    demand = gross_material_demand_kg(order)
    assert demand["G1"] == 700.0
    assert demand["G2"] == 300.0


def test_screening_blockers_carry_rule_provenance():
    context = SchedulingDomainContext(
        grade_qualification={"G1": "EXCLUDED_MEDICAL", "G2": "APPROVED", "G3": "APPROVED"},
    )
    item = screen_order(_order(), [_machine()], domain_context=context)
    assert item["code"] == "medical_grade_excluded"
    meta = item["rule_provenance"]
    assert meta["regulatory_claim"] is False
    assert meta["source_id"] == "material_grade_qualification"
    assert provenance_for_screening_code("missing_recipe")["source_id"] == "W3-GATE-RECIPE-MASTER"


def test_publish_validation_blocks_scheduled_material_shortage_screening():
    from api.routers import schedule as schedule_router

    screening_items = [
        {
            "order_id": "ORD-A",
            "screening_status": "blocked",
            "code": "material_shortage",
            "severity": "critical",
            "root_cause": "库存不足",
        }
    ]
    items = screening_blocker_validation_items(
        screening_items,
        {"ORD-A"},
        validation_item_factory=schedule_router._validation_item,
    )
    assert len(items) == 1
    assert items[0]["level"] == "publish_blocker"
    assert items[0]["order_id"] == "ORD-A"


def test_publish_validation_ignores_unscheduled_screening_blockers():
    from api.routers import schedule as schedule_router

    screening_items = [
        {
            "order_id": "ORD-B",
            "screening_status": "blocked",
            "code": "medical_grade_excluded",
            "severity": "critical",
            "root_cause": "资质",
        }
    ]
    items = screening_blocker_validation_items(
        screening_items,
        {"ORD-A"},
        validation_item_factory=schedule_router._validation_item,
    )
    assert items == []


def test_material_shortage_diagnostic_maps_to_publish_blocker_validation():
    from api.routers import schedule as schedule_router
    from src.diagnostics import build_material_shortage_diagnostics
    from src.solver_domain import MaterialShortageDiagnostic

    diag = build_material_shortage_diagnostics([
        MaterialShortageDiagnostic("ORD-X", "G1", 500.0, 100.0),
    ])[0].to_dict()
    items = schedule_router._diagnostic_validation_items(
        [diag],
        scheduled_order_ids={"ORD-X"},
    )
    assert len(items) == 1
    assert items[0]["level"] == "publish_blocker"
    assert diag["rule_provenance"]["regulatory_claim"] is False