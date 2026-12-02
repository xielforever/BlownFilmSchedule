#!/usr/bin/env python3
"""Planner closed-loop regression against a live PostgreSQL (read-only + rollback writes)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg2.extras

from src.database import DatabaseManager
from src.models import BlownFilmMachineModel
from src.planner_db_regression import (
    build_stability_scenario_from_machines,
    check_commercial_medical_grade_blocked,
    check_missing_recipe_no_fallback,
    check_rolling_stability_reference_machine,
    format_check_line,
)
from src.solver_domain import SchedulingDomainContext, recipe_materials_for_product

REGRESSION_PRODUCT_PREFIX = "REGRESSION-"


def _dict_cursor(conn):
    return conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)


def _required_env() -> dict[str, str | int]:
    if not os.environ.get("APS_DB_PASSWORD"):
        from src.config import DATABASE_CONFIG

        os.environ["APS_DB_PASSWORD"] = DATABASE_CONFIG["password"]
    names = (
        "APS_DB_HOST",
        "APS_DB_PORT",
        "APS_DB_NAME",
        "APS_DB_USER",
        "APS_DB_PASSWORD",
    )
    missing = [key for key in names if not os.environ.get(key)]
    if missing:
        print(
            "Missing APS database environment variables: "
            + ", ".join(missing)
            + ". Set APS_DB_HOST, APS_DB_PORT, APS_DB_NAME, APS_DB_USER, APS_DB_PASSWORD.",
            file=sys.stderr,
        )
        raise SystemExit(2)

    return {
        "host": os.environ["APS_DB_HOST"],
        "port": int(os.environ["APS_DB_PORT"]),
        "database": os.environ["APS_DB_NAME"],
        "username": os.environ["APS_DB_USER"],
        "password": os.environ["APS_DB_PASSWORD"],
    }


def _active_machines(machines: list[BlownFilmMachineModel]) -> list[BlownFilmMachineModel]:
    return [
        m
        for m in machines
        if str(getattr(m, "status", "ACTIVE") or "ACTIVE").upper() == "ACTIVE"
        or not getattr(m, "status", None)
    ]


def _product_without_recipe(cur, recipes_map: dict[str, list[str]]) -> str:
    cur.execute("""
        SELECT product_type
        FROM products
        WHERE NOT EXISTS (
            SELECT 1 FROM recipes r WHERE r.product_type = products.product_type
        )
        ORDER BY product_type
        LIMIT 1
    """)
    row = cur.fetchone()
    if row and row.get("product_type"):
        product_type = str(row["product_type"])
        if not recipe_materials_for_product(recipes_map, product_type):
            return product_type

    cur.execute("""
        SELECT pt AS product_type
        FROM (
            SELECT DISTINCT product_type AS pt FROM products
            UNION
            SELECT DISTINCT product_type AS pt FROM production_orders
        ) AS candidates
        WHERE NOT EXISTS (
            SELECT 1 FROM recipes r WHERE r.product_type = candidates.pt
        )
        LIMIT 1
    """)
    row = cur.fetchone()
    if row and row.get("product_type"):
        return str(row["product_type"])

    return f"{REGRESSION_PRODUCT_PREFIX}NO-RECIPE-PT"


def _ensure_regression_product(cur, product_type: str) -> None:
    if not product_type.startswith(REGRESSION_PRODUCT_PREFIX):
        return
    cur.execute(
        """
        INSERT INTO products (product_type, layer_type, cleanroom_requirement)
        VALUES (%s, %s, %s)
        ON CONFLICT (product_type) DO NOTHING
        """,
        (product_type, "3层共挤", "Class_10K"),
    )


def _blocking_material_grade(cur) -> tuple[str, str] | None:
    cur.execute("""
        SELECT material_grade, plant_qualification_status
        FROM raw_materials
        WHERE UPPER(COALESCE(plant_qualification_status, 'UNKNOWN')) IN (
            'EXCLUDED_MEDICAL', 'UNKNOWN'
        )
        ORDER BY material_grade
        LIMIT 1
    """)
    row = cur.fetchone()
    if not row:
        return None
    return str(row["material_grade"]), str(row["plant_qualification_status"])


def _ensure_regression_raw_material(cur, grade: str, status: str) -> None:
    if not grade.startswith(REGRESSION_PRODUCT_PREFIX):
        return
    cur.execute(
        """
        INSERT INTO raw_materials (material_grade, material_category, plant_qualification_status)
        VALUES (%s, %s, %s)
        ON CONFLICT (material_grade) DO NOTHING
        """,
        (grade, "REGRESSION", status),
    )


def run_checks() -> int:
    config = _required_env()
    db = DatabaseManager(config)
    db.connect()

    results: list[tuple[str, bool, str]] = []

    try:
        machines, _orders, recipes_map, setup_mgr = db.load_master_data(
            order_statuses=("PENDING", "SCHEDULED"),
        )
        domain = db.scheduling_domain or SchedulingDomainContext()
        machine_list = _active_machines(machines) or machines

        with _dict_cursor(db.conn) as cur:
            product_type = _product_without_recipe(cur, recipes_map)
        if product_type.startswith(REGRESSION_PRODUCT_PREFIX):
            with _dict_cursor(db.conn) as cur:
                _ensure_regression_product(cur, product_type)
            db.conn.rollback()

        passed, detail = check_missing_recipe_no_fallback(
            recipes_map,
            product_type,
            machine_list,
            domain_context=domain,
        )
        results.append(("missing_recipe_no_fallback", passed, detail))

        with _dict_cursor(db.conn) as cur:
            grade_info = _blocking_material_grade(cur)
        if not grade_info:
            grade = f"{REGRESSION_PRODUCT_PREFIX}EXCLUDED-GRADE"
            status = "EXCLUDED_MEDICAL"
            with _dict_cursor(db.conn) as cur:
                _ensure_regression_raw_material(cur, grade, status)
            db.conn.rollback()
            grade_ctx = SchedulingDomainContext(grade_qualification={grade: status})
        else:
            grade, status = grade_info
            grade_ctx = domain
        passed, detail = check_commercial_medical_grade_blocked(
            machine_list,
            grade,
            status,
            domain_context=grade_ctx,
        )
        results.append(("commercial_medical_grade_blocked", passed, detail))

        recipe_pt = next((pt for pt, mats in recipes_map.items() if mats), None)
        recipe_mats = list(recipes_map.get(recipe_pt) or []) if recipe_pt else []
        scenario = build_stability_scenario_from_machines(
            machine_list,
            product_type=recipe_pt or "Film-A",
            recipe_materials=recipe_mats or None,
            domain_context=domain,
            setup_mgr=setup_mgr,
        )
        if scenario is None:
            results.append(
                (
                    "rolling_stability_reference_machine",
                    False,
                    "could not build two-machine eligible scenario from DB machines",
                )
            )
        else:
            stab_orders, stab_machines, refs = scenario
            passed, detail = check_rolling_stability_reference_machine(
                stab_orders,
                stab_machines,
                refs,
                setup_mgr=setup_mgr,
            )
            results.append(("rolling_stability_reference_machine", passed, detail))

        for name, passed, detail in results:
            print(format_check_line(name, passed, detail))

        return 0 if all(p for _n, p, _d in results) else 1
    finally:
        db.close()


def main() -> int:
    try:
        return run_checks()
    except SystemExit:
        raise
    except Exception as exc:  # pragma: no cover - surfaced to operator
        print(f"[FAIL] regression runner: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit as exc:
        if exc.code is None:
            raise
        raise SystemExit(exc.code) from None