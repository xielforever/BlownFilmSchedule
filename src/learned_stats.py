"""Wave 4 learned rate/setup observations (read-only unless explicitly adopted)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

SOURCE_LEARNED = "LEARNED"
DEFAULT_MIN_CONFIDENCE = 0.7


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