"""Unit tests for planner real-DB regression checks (no database by default)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.models import BlownFilmMachineModel, ProductionOrderModel
from src.planner_db_regression import (
    STANDARD_MED_LDPE,
    build_stability_scenario_from_machines,
    check_commercial_medical_grade_blocked,
    check_missing_recipe_no_fallback,
    check_rolling_stability_reference_machine,
)
from src.rolling_stability import ReferenceAssignment
from src.setup_matrices import SetupMatricesManager
from src.solver_domain import SchedulingDomainContext

ROOT = Path(__file__).resolve().parents[1]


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


def test_unit_missing_recipe_no_standard_med_ldpe_fallback():
    recipes_map = {"Known": ["G1"]}
    machines = [_machine()]
    passed, _detail = check_missing_recipe_no_fallback(
        recipes_map,
        "Unknown-X",
        machines,
    )
    assert passed
    assert STANDARD_MED_LDPE not in recipes_map.get("Unknown-X", [])


@pytest.mark.parametrize("qualification", ["EXCLUDED_MEDICAL", "UNKNOWN"])
def test_unit_commercial_medical_grade_blocked(qualification):
    machines = [_machine()]
    passed, detail = check_commercial_medical_grade_blocked(
        machines,
        "G1",
        qualification,
        extra_grades=["G2", "G3"],
    )
    assert passed, detail


def test_unit_rolling_stability_reference_machine():
    m1 = _machine(machine_id="M1", recipe_standard_rates_kg_h={"RV-A": 120.0})
    m2 = _machine(
        machine_id="M2",
        hourly_output_kg=240,
        recipe_standard_rates_kg_h={"RV-A": 240.0},
    )
    order = ProductionOrderModel(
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
        due_date_mins=8_000,
        recipe_materials=["G1", "G2", "G3"],
        recipe_version_id="RV-A",
    )
    order_b = ProductionOrderModel(
        order_id="ORD-B",
        product_type="Film-A",
        target_width=500,
        target_thickness=40,
        total_quantity_kg=120,
        cleanroom_req="Class_10K",
        customer_class="STANDARD",
        order_class="NORMAL",
        corona_req=False,
        core_size_inch=3,
        due_date_mins=12_000,
        recipe_materials=["G1", "G2", "G3"],
        recipe_version_id="RV-A",
    )
    refs = [
        ReferenceAssignment(
            order_id="ORD-A",
            machine_id="M1",
            start_mins=500,
            sequence_index=1,
        )
    ]
    passed, detail = check_rolling_stability_reference_machine(
        [order, order_b],
        [m1, m2],
        refs,
        setup_mgr=SetupMatricesManager.empty_rules(),
    )
    assert passed, detail


def test_build_stability_scenario_from_machines():
    machines = [
        _machine(machine_id="M1"),
        _machine(machine_id="M2", hourly_output_kg=200),
    ]
    scenario = build_stability_scenario_from_machines(
        machines,
        recipe_version_id="RV-A",
    )
    assert scenario is not None
    orders, stab_machines, refs = scenario
    assert len(orders) == 2
    assert len(stab_machines) == 2
    assert refs[0].machine_id == stab_machines[0].machine_id


def test_build_stability_scenario_truncates_layers_for_realistic_machines():
    machines = [
        _machine(machine_id="M1", cleanroom_level="Class_100K", layer_structure=3),
        _machine(machine_id="M2", cleanroom_level="Class_100K", layer_structure=3, hourly_output_kg=200),
    ]
    scenario = build_stability_scenario_from_machines(
        machines,
        recipe_materials=["G1", "G2", "G3", "G4", "G5", "G6"],
        recipe_version_id="RV-A",
    )
    assert scenario is not None
    orders, _stab_machines, _refs = scenario
    assert len(orders[0].recipe_materials) <= 3
    assert orders[0].cleanroom_req == "Class_100K"


def test_build_stability_scenario_picks_solver_valid_pair():
    m_ref = _machine(
        machine_id="M-REF",
        hourly_output_kg=100,
        recipe_standard_rates_kg_h={"RV-A": 100.0},
    )
    m_fast = _machine(
        machine_id="M-FAST",
        hourly_output_kg=150,
        recipe_standard_rates_kg_h={"RV-A": 150.0},
    )
    m_slow = _machine(
        machine_id="M-SLOW",
        hourly_output_kg=80,
        recipe_standard_rates_kg_h={"RV-A": 80.0},
    )
    scenario = build_stability_scenario_from_machines(
        [m_ref, m_slow, m_fast],
        recipe_version_id="RV-A",
        setup_mgr=SetupMatricesManager.empty_rules(),
        solver_time_limit_seconds=30.0,
    )
    assert scenario is not None
    orders, stab_machines, refs = scenario
    assert refs[0].machine_id == stab_machines[0].machine_id
    passed, detail = check_rolling_stability_reference_machine(
        orders,
        stab_machines,
        refs,
        setup_mgr=SetupMatricesManager.empty_rules(),
    )
    assert passed, detail


def _load_regression_script():
    from importlib.util import module_from_spec, spec_from_file_location

    spec = spec_from_file_location(
        "real_db_planner_regression",
        ROOT / "scripts" / "real_db_planner_regression.py",
    )
    mod = module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


class _FakeDictCursor:
    def __init__(self, rows: list[dict | None]):
        self._rows = list(rows)
        self._calls = 0

    def execute(self, _sql, _params=None):
        pass

    def fetchone(self):
        if self._calls >= len(self._rows):
            return None
        row = self._rows[self._calls]
        self._calls += 1
        return row


def test_regression_sql_helpers_expect_dict_rows():
    mod = _load_regression_script()
    grade_cur = _FakeDictCursor(
        [{"material_grade": "G-EX", "plant_qualification_status": "UNKNOWN"}]
    )
    assert mod._blocking_material_grade(grade_cur) == ("G-EX", "UNKNOWN")

    product_cur = _FakeDictCursor([{"product_type": "Film-NoRecipe"}])
    assert mod._product_without_recipe(product_cur, {}) == "Film-NoRecipe"


def test_regression_script_exits_2_without_db_env():
    env = os.environ.copy()
    for key in (
        "APS_DB_HOST",
        "APS_DB_PORT",
        "APS_DB_NAME",
        "APS_DB_USER",
        "APS_DB_PASSWORD",
    ):
        env.pop(key, None)
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "real_db_planner_regression.py")],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 2
    assert "APS_DB_HOST" in completed.stderr


@pytest.mark.skipif(
    os.environ.get("APS_RUN_REAL_DB_REGRESSION") != "1",
    reason="set APS_RUN_REAL_DB_REGRESSION=1 to hit live PostgreSQL",
)
def test_integration_real_db_planner_regression_script():
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "real_db_planner_regression.py")],
        cwd=str(ROOT),
        env=os.environ.copy(),
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "[PASS]" in completed.stdout