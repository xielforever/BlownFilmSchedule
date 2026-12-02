"""Wave 2 R203–R208 migration contract and adapter tests (no live DB)."""

from __future__ import annotations

from pathlib import Path

from src.database import DatabaseManager, WAVE2_MIGRATION_PATHS, _table_exists
from src.snapshotting import (
    REGISTERED_MACHINE_CAPABILITY_FIELDS,
    REGISTERED_ORDER_SNAPSHOT_FIELDS,
    SNAPSHOT_REGISTRY_VERSION,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATION_003 = REPO_ROOT / "db" / "migrations" / "003_wave2_r203_r208.sql"


class _DictCursor:
    def __init__(self, responses: dict):
        self._responses = responses
        self._last_sql = ""
        self._last_params = ()

    def execute(self, sql, params=None, **_kwargs):
        self._last_sql = " ".join(sql.split())
        self._last_params = params or ()

    def fetchone(self):
        sql = self._last_sql
        if "information_schema.tables" in sql:
            table = (self._last_params[0] if self._last_params else "").replace("_", "")
            key = f"table_{self._last_params[0]}" if self._last_params else ""
            exists = self._responses.get(key, False)
            return {"exists": exists}
        if "information_schema.views" in sql and "v_recipes_flat" in sql:
            return {"exists": self._responses.get("wave2_view", False)}
        return {"exists": False}

    def fetchall(self):
        sql = self._last_sql
        if "machine_recipe_capability" in sql:
            return list(self._responses.get("machine_recipe_rows", []))
        if "cleaning_clearance_matrix" in sql:
            return list(self._responses.get("cleaning_rows", []))
        if "plant_rule_provenance" in sql:
            return list(self._responses.get("provenance_rows", []))
        if "snapshot_field_registry" in sql:
            return list(self._responses.get("registry_rows", []))
        if "material_reservations" in sql:
            return list(self._responses.get("reservation_rows", []))
        if "FROM machines" in sql:
            return list(self._responses.get("machine_rows", []))
        return []


def test_migration_paths_include_r203_r208():
    names = [Path(p).name for p in WAVE2_MIGRATION_PATHS]
    assert "002_wave2_r201_r202.sql" in names
    assert "003_wave2_r203_r208.sql" in names


def test_migration_003_contains_wave2_tranche_artifacts():
    assert MIGRATION_003.is_file()
    text = MIGRATION_003.read_text(encoding="utf-8")
    for fragment in (
        "machine_recipe_capability",
        "machine_material_capability",
        "machine_feature_capability",
        "cleaning_clearance_matrix",
        "hygiene_change_class",
        "material_reservations",
        "plant_rule_provenance",
        "snapshot_field_registry",
        "continuous_run_limit_mins",
    ):
        assert fragment in text


def test_load_machine_recipe_capabilities_groups_by_machine():
    cur = _DictCursor({
        "table_machine_recipe_capability": True,
        "machine_recipe_rows": [
            {
                "machine_id": "M1",
                "recipe_version_id": "RV-A",
                "standard_rate_kg_h": 120.5,
                "eligible": True,
            },
            {
                "machine_id": "M1",
                "recipe_version_id": "RV-B",
                "standard_rate_kg_h": 95.0,
                "eligible": True,
            },
        ],
    })
    caps = DatabaseManager()._load_machine_recipe_capabilities(cur)
    assert caps["M1"]["RV-A"] == 120.5
    assert caps["M1"]["RV-B"] == 95.0


def test_load_machine_recipe_capabilities_empty_when_table_missing():
    cur = _DictCursor({})
    assert DatabaseManager()._load_machine_recipe_capabilities(cur) == {}


def test_wave2_extras_load_without_touching_setup_mgr():
    cur = _DictCursor({
        "table_cleaning_clearance_matrix": True,
        "table_plant_rule_provenance": True,
        "table_snapshot_field_registry": True,
        "table_material_reservations": True,
        "cleaning_rows": [
            {
                "from_hygiene_class": "MED_CONTACT",
                "to_hygiene_class": "NON_CONTACT",
                "clearance_time_mins": 45,
            },
        ],
        "provenance_rows": [
            {
                "rule_key": "continuous_run_limit_mins",
                "rule_value_json": {"value": 4320},
                "source_type": "PLANT_SOP",
                "regulatory_claim": False,
                "source_id": "SRC-RULE-CONTINUOUS-RUN",
                "source_revision": "W2-SEED-001",
            },
        ],
        "registry_rows": [
            {
                "registry_version": 2,
                "entity_type": "order",
                "field_name": "corona_req",
                "affects_dimensions": ["eligibility", "setup"],
                "introduced_in_wave": "W2-R208",
            },
        ],
        "reservation_rows": [],
    })
    mgr = DatabaseManager()
    mgr._load_wave2_master_data_extras(cur)
    assert mgr.wave2_cleaning_clearance_matrix[("MED_CONTACT", "NON_CONTACT")] == 45
    assert "continuous_run_limit_mins" in mgr.wave2_plant_rule_provenance
    assert mgr.wave2_snapshot_field_registry[0]["field_name"] == "corona_req"


def test_snapshot_registry_constants_cover_r208_order_fields():
    assert SNAPSHOT_REGISTRY_VERSION == 2
    for field in (
        "corona_req",
        "core_size_inch",
        "customer_class",
        "recipe_version_id",
    ):
        assert field in REGISTERED_ORDER_SNAPSHOT_FIELDS
    assert "process_route" in REGISTERED_MACHINE_CAPABILITY_FIELDS


def test_table_exists_helper():
    cur = _DictCursor({"table_machine_recipe_capability": True})
    assert _table_exists(cur, "machine_recipe_capability") is True
    cur2 = _DictCursor({})
    assert _table_exists(cur2, "machine_recipe_capability") is False