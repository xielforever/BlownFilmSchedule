"""Load scheduling domain context for screening and solve paths."""

from __future__ import annotations

from typing import Any, Dict

from src.solver_domain import SchedulingDomainContext


def _table_exists(cur, table_name: str) -> bool:
    cur.execute("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = %s
        )
    """, (table_name,))
    row = cur.fetchone()
    if isinstance(row, dict):
        return bool(row.get("exists"))
    return bool(row[0] if row else False)


def _wave2_recipes_available(cur) -> bool:
    cur.execute("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.views
            WHERE table_schema = 'public' AND table_name = 'v_recipes_flat'
        )
    """)
    row = cur.fetchone()
    if isinstance(row, dict):
        return bool(row.get("exists"))
    return bool(row[0] if row else False)


def load_scheduling_domain_context(cur, policy: Dict[str, Any]) -> SchedulingDomainContext:
    grade_qualification: Dict[str, str] = {}
    polymer_family_by_grade: Dict[str, str] = {}
    cur.execute("""
        SELECT material_grade,
            COALESCE(plant_qualification_status, 'UNKNOWN') AS plant_qualification_status,
            COALESCE(polymer_family, material_category, 'UNKNOWN') AS polymer_family
        FROM raw_materials
    """)
    for row in cur.fetchall():
        grade_qualification[str(row["material_grade"])] = str(row["plant_qualification_status"])
        polymer_family_by_grade[str(row["material_grade"])] = str(row["polymer_family"])

    recipe_routes: Dict[str, str] = {}
    recipe_version_status_by_id: Dict[str, str] = {}
    if _table_exists(cur, "recipe_versions"):
        cur.execute("""
            SELECT recipe_version_id, status
            FROM recipe_versions
        """)
        for row in cur.fetchall():
            recipe_version_status_by_id[str(row["recipe_version_id"])] = str(row["status"])
    if _wave2_recipes_available(cur):
        cur.execute("""
            SELECT DISTINCT ON (product_type)
                product_type, process_route
            FROM recipe_versions
            WHERE status IN ('RELEASED', 'VALIDATED')
            ORDER BY product_type, approved_at DESC NULLS LAST
        """)
        for row in cur.fetchall():
            if row.get("process_route"):
                recipe_routes[str(row["product_type"])] = str(row["process_route"])

    released_inventory: Dict[str, float] = {}
    if _table_exists(cur, "material_inventory"):
        cur.execute("""
            SELECT material_grade, COALESCE(SUM(quantity_kg), 0) AS total_kg
            FROM material_inventory
            WHERE status = 'RELEASED'
            GROUP BY material_grade
        """)
        for row in cur.fetchall():
            released_inventory[str(row["material_grade"])] = float(row["total_kg"] or 0)

    product_quality_capability_req: Dict[str, str] = {}
    if _table_exists(cur, "products"):
        cur.execute("""
            SELECT column_name FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'products'
              AND column_name = 'quality_capability_req'
        """)
        if cur.fetchone():
            cur.execute("""
                SELECT product_type, quality_capability_req
                FROM products
                WHERE quality_capability_req IS NOT NULL
            """)
            for row in cur.fetchall():
                product_quality_capability_req[str(row["product_type"])] = str(
                    row["quality_capability_req"]
                )

    return SchedulingDomainContext(
        grade_qualification=grade_qualification,
        polymer_family_by_grade=polymer_family_by_grade,
        recipe_process_route_by_product=recipe_routes,
        recipe_version_status_by_id=recipe_version_status_by_id,
        product_quality_capability_req=product_quality_capability_req,
        released_inventory_kg=released_inventory,
        legacy_hourly_rate_allowed=bool(policy.get("legacy_hourly_rate_allowed", False)),
        medical_capability_strict=bool(policy.get("medical_capability_strict", True)),
    )