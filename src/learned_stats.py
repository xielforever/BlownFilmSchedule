"""Wave 4 learned rate/setup observations (read-only unless explicitly adopted)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

SOURCE_LEARNED = "LEARNED"
DEFAULT_MIN_CONFIDENCE = 0.7
UPSERT_RATE_OBSERVATION_SQL = """
    INSERT INTO rate_observations (
        machine_id,
        recipe_version_id,
        observed_rate_kg_h,
        sample_count,
        confidence,
        source_type
    ) VALUES (%s, %s, %s, %s, %s, %s)
    ON CONFLICT (machine_id, recipe_version_id) DO UPDATE SET
        observed_rate_kg_h = EXCLUDED.observed_rate_kg_h,
        sample_count = EXCLUDED.sample_count,
        confidence = EXCLUDED.confidence,
        source_type = EXCLUDED.source_type,
        recorded_at = NOW()
    RETURNING machine_id, recipe_version_id, observed_rate_kg_h,
        sample_count, confidence, source_type, recorded_at
"""


@dataclass(frozen=True)
class RateObservation:
    machine_id: str
    recipe_version_id: str
    observed_rate_kg_h: float
    sample_count: int = 1
    confidence: float = 0.0
    source_type: str = SOURCE_LEARNED


@dataclass
class LearnedStatsStore:
    """In-memory observation table keyed by (machine_id, recipe_version_id)."""

    rate_observations: Dict[Tuple[str, str], RateObservation] = field(default_factory=dict)
    min_confidence: float = DEFAULT_MIN_CONFIDENCE

    def put_rate(self, observation: RateObservation) -> None:
        if str(observation.source_type).upper() != SOURCE_LEARNED:
            return
        key = (observation.machine_id, observation.recipe_version_id)
        self.rate_observations[key] = observation

    def suggest_rate_kg_h(
        self,
        machine_id: str,
        recipe_version_id: str,
    ) -> Optional[RateObservation]:
        obs = self.rate_observations.get((machine_id, recipe_version_id))
        if not obs:
            return None
        if obs.confidence < self.min_confidence:
            return None
        if str(obs.source_type).upper() != SOURCE_LEARNED:
            return None
        return obs


def rate_observation_row_to_dict(row) -> dict:
    if row is None:
        return {}
    if isinstance(row, dict):
        data = dict(row)
    else:
        data = {
            "machine_id": row[0],
            "recipe_version_id": row[1],
            "observed_rate_kg_h": float(row[2]),
            "sample_count": int(row[3]),
            "confidence": float(row[4]),
            "source_type": row[5],
            "recorded_at": row[6] if len(row) > 6 else None,
        }
    recorded = data.get("recorded_at")
    if hasattr(recorded, "isoformat"):
        data["recorded_at"] = recorded.isoformat()
    data["observed_rate_kg_h"] = float(data.get("observed_rate_kg_h") or 0)
    data["sample_count"] = int(data.get("sample_count") or 0)
    data["confidence"] = float(data.get("confidence") or 0)
    data["source_type"] = str(data.get("source_type") or SOURCE_LEARNED).upper()
    return data


def persist_rate_observation(cur, observation: RateObservation) -> dict:
    """Write LEARNED rate observation (does not adopt into machine capability)."""
    if str(observation.source_type).upper() != SOURCE_LEARNED:
        raise ValueError("rate observations must use source_type=LEARNED")
    if observation.sample_count < 1:
        raise ValueError("sample_count must be >= 1")
    if not (0.0 <= float(observation.confidence) <= 1.0):
        raise ValueError("confidence must be between 0 and 1")
    if float(observation.observed_rate_kg_h) <= 0:
        raise ValueError("observed_rate_kg_h must be positive")
    cur.execute(
        UPSERT_RATE_OBSERVATION_SQL,
        (
            observation.machine_id,
            observation.recipe_version_id,
            float(observation.observed_rate_kg_h),
            int(observation.sample_count),
            float(observation.confidence),
            SOURCE_LEARNED,
        ),
    )
    row = cur.fetchone()
    return rate_observation_row_to_dict(row)