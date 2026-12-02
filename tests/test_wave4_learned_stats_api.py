"""Unit tests for learned rate observation persistence (no remote DB)."""

from src.learned_stats import (
    SOURCE_LEARNED,
    LearnedStatsStore,
    RateObservation,
    persist_rate_observation,
)


class _FakeCursor:
    def __init__(self):
        self.executed = None
        self.row = {
            "machine_id": "M1",
            "recipe_version_id": "RV-A",
            "observed_rate_kg_h": 150.0,
            "sample_count": 3,
            "confidence": 0.92,
            "source_type": SOURCE_LEARNED,
            "recorded_at": None,
        }

    def execute(self, sql, params):
        self.executed = (sql.strip(), params)

    def fetchone(self):
        return dict(self.row)


def test_persist_rate_observation_upserts_learned_row():
    cur = _FakeCursor()
    obs = RateObservation(
        machine_id="M1",
        recipe_version_id="RV-A",
        observed_rate_kg_h=150.0,
        sample_count=3,
        confidence=0.92,
        source_type=SOURCE_LEARNED,
    )
    payload = persist_rate_observation(cur, obs)
    assert payload["machine_id"] == "M1"
    assert payload["source_type"] == SOURCE_LEARNED
    assert cur.executed is not None
    assert cur.executed[1][0] == "M1"


def test_persist_rate_observation_rejects_non_learned_source():
    cur = _FakeCursor()
    obs = RateObservation(
        machine_id="M1",
        recipe_version_id="RV-A",
        observed_rate_kg_h=150.0,
        source_type="MANUAL",
    )
    try:
        persist_rate_observation(cur, obs)
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "LEARNED" in str(exc)


def test_learned_store_does_not_adopt_without_flag():
    from src.solver_domain import SchedulingDomainContext
    from tests.test_wave4_rolling_stability import _machine, _order

    store = LearnedStatsStore()
    store.put_rate(
        RateObservation(
            machine_id="M1",
            recipe_version_id="RV-A",
            observed_rate_kg_h=300.0,
            confidence=0.99,
            source_type=SOURCE_LEARNED,
        )
    )
    machine = _machine(recipe_standard_rates_kg_h={"RV-A": 120.0})
    order = _order(total_quantity_kg=600)
    baseline = machine.calculate_duration(order, SchedulingDomainContext(adopt_learned_rates=False))
    with_store = SchedulingDomainContext(learned_stats=store, adopt_learned_rates=False)
    assert machine.calculate_duration(order, with_store) == baseline