"""Wave 2 R201/R202 adapter and migration contract tests (no live DB required)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from src.database import (
    DatabaseManager,
    default_material_category_for_grade,
    _wave2_recipes_available,
)
from src.snapshotting import PROCESS_FIELDS, build_process_snapshot


REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATION_PATH = REPO_ROOT / "db" / "migrations" / "002_wave2_r201_r202.sql"


class _DictCursor:
    def __init__(self, responses: dict[str, list]):
        self._responses = responses
        self._last_sql = ""

    def execute(self, sql, *_args, **_kwargs):
        self._last_sql = " ".join(sql.split())

    def fetchone(self):
        sql = self._last_sql
        if "information_schema.views" in sql and "v_recipes_flat" in sql:
            return {"exists": self._responses.get("wave2_view", False)}
        return {"exists": False}

    def fetchall(self):
        sql = self._last_sql
        if "v_recipes_flat" in sql:
            return list(self._responses.get("flat_rows", []))
        if "FROM recipes" in sql:
            return list(self._responses.get("legacy_rows", []))
        return []


def test_migration_file_contains_r201_r202_artifacts():
    assert MIGRATION_PATH.is_file()
    text = MIGRATION_PATH.read_text(encoding="utf-8")
    for fragment in (
        "material_grade_qualification",
        "v_raw_materials_legacy",
        "recipe_versions",
        "recipe_layers",
        "v_recipes_flat",
        "plant_qualification_status",
        "recipe_version_id",
    ):
        assert fragment in text


def test_default_material_category_avoids_supplier_inference():
    assert default_material_category_for_grade("Borealis Med XY", is_special=False) == "MEDICAL_STD"
    assert default_material_category_for_grade("Dow LDPE", is_special=False) == "MEDICAL_STD"
    assert default_material_category_for_grade("Bird Special", is_special=True) == "SPECIAL"


def test_load_recipes_map_prefers_v_recipes_flat_with_ratio_order():
    cur = _DictCursor({
        "wave2_view": True,
        "flat_rows": [
            {"product_type": "Film-A", "material_grade": "M1"},
            {"product_type": "Film-A", "material_grade": "M2"},
        ],
    })
    recipes = DatabaseManager()._load_recipes_map(cur)
    assert recipes["Film-A"] == ["M1", "M2"]


def test_load_recipes_map_falls_back_to_legacy_recipes():
    cur = _DictCursor({
        "wave2_view": False,
        "legacy_rows": [
            {"product_type": "Film-B", "material_grade": "Legacy-Mat"},
        ],
    })
    recipes = DatabaseManager()._load_recipes_map(cur)
    assert recipes["Film-B"] == ["Legacy-Mat"]


def test_process_snapshot_includes_recipe_version_id_in_hash():
    base = build_process_snapshot([
        {
            "product_type": "Film-A",
            "layer": "A",
            "material_grade": "M1",
            "ratio_pct": Decimal("20.00"),
            "recipe_version_id": "RV-Film-A-MIGRATED",
        }
    ])
    changed = build_process_snapshot([
        {
            "product_type": "Film-A",
            "layer": "A",
            "material_grade": "M1",
            "ratio_pct": Decimal("20.00"),
            "recipe_version_id": "RV-Film-A-OTHER",
        }
    ])
    assert "recipe_version_id" in PROCESS_FIELDS
    assert base["hash"] != changed["hash"]


def test_wave2_recipes_available_reads_information_schema():
    cur = _DictCursor({"wave2_view": True})
    assert _wave2_recipes_available(cur) is True
    cur2 = _DictCursor({"wave2_view": False})
    assert _wave2_recipes_available(cur2) is False


def test_database_manager_has_wave2_migration_path():
    manager = DatabaseManager()
    assert hasattr(manager, "ensure_wave2_schema")


def test_wave2_migration_paths_include_second_tranche():
    from src.database import WAVE2_MIGRATION_PATHS

    assert len(WAVE2_MIGRATION_PATHS) >= 2
    assert any("003_wave2_r203_r208" in p for p in WAVE2_MIGRATION_PATHS)