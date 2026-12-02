from src.planner_read_model import (
    build_planner_insights,
    gate_blockers_from_screening,
    stability_deviation_rows,
)


def test_gate_blockers_from_screening_missing_recipe():
    screening = {
        "items": [
            {
                "order_id": "ORD-A",
                "screening_status": "blocked",
                "code": "missing_recipe",
                "root_cause": "缺配方",
            },
            {
                "order_id": "ORD-B",
                "screening_status": "ready",
                "code": "ready",
            },
        ]
    }
    rows = gate_blockers_from_screening(screening)
    assert len(rows) == 1
    assert rows[0]["order_id"] == "ORD-A"
    assert rows[0]["code"] == "missing_recipe"


def test_stability_deviation_row_maps_evidence():
    diagnostics = [
        {
            "entity_type": "order",
            "entity_id": "ORD-1",
            "code": "stability.reference_deviation",
            "root_cause": "偏移",
            "evidence": [
                {"metric": "reference_machine_id", "actual": "M1"},
                {"metric": "scheduled_machine_id", "actual": "M2"},
                {"metric": "start_shift_mins", "actual": 30},
                {"metric": "stability_cost_contribution", "actual": 1030},
            ],
        }
    ]
    rows = stability_deviation_rows(diagnostics)
    assert len(rows) == 1
    assert rows[0]["from_machine_id"] == "M1"
    assert rows[0]["to_machine_id"] == "M2"
    assert rows[0]["start_shift_mins"] == 30
    assert rows[0]["stability_cost_contribution"] == 1030


def test_build_planner_insights_learned_rates_off_by_default():
    insights = build_planner_insights(diagnostics=[], solver_metrics={"stability": {"total": 0}})
    assert insights["learned_rates"]["adopt_enabled"] is False
    assert insights["stability_metrics"]["total"] == 0