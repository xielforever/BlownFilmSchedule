"""Plant-rule metadata (P0-09): continuous run / cleaning / weekly window provenance."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Mapping, Optional

ALLOWED_NON_REGULATORY_SOURCE_TYPES = frozenset({"SIMULATED", "PLANT_SOP"})

CONTINUOUS_RUN_RULE_KEYS = (
    "continuous_run_limit_mins",
    "mandatory_cleaning_duration_mins",
    "weekly_disinfection",
)

_DEFAULT_SIMULATED: Dict[str, Dict[str, Any]] = {
    "continuous_run_limit_mins": {
        "rule_id": "continuous_run_limit_mins",
        "source_type": "SIMULATED",
        "regulatory_claim": False,
        "source_id": None,
        "source_revision": None,
    },
    "mandatory_cleaning_duration_mins": {
        "rule_id": "mandatory_cleaning_duration_mins",
        "source_type": "SIMULATED",
        "regulatory_claim": False,
        "source_id": None,
        "source_revision": None,
    },
    "weekly_disinfection": {
        "rule_id": "weekly_disinfection",
        "source_type": "SIMULATED",
        "regulatory_claim": False,
        "source_id": None,
        "source_revision": None,
    },
}

_BANNED_PLANT_POLICY_PHRASES = (
    "法规合规",
    "GMP 红线",
    "GMP红线",
    "通用法规",
    "universal regulatory",
    "compliance/regulatory",
)


def rule_provenance_metadata(rule_key: str, provenance_map: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    row = (provenance_map or {}).get(rule_key) if provenance_map else None
    if row:
        source_type = str(row.get("source_type") or "SIMULATED").strip().upper()
        if source_type == "OFFICIAL_STANDARD":
            source_type = "SIMULATED"
        return {
            "rule_id": rule_key,
            "source_type": source_type,
            "regulatory_claim": bool(row.get("regulatory_claim")),
            "source_id": row.get("source_id"),
            "source_revision": row.get("source_revision"),
        }
    fallback = dict(_DEFAULT_SIMULATED.get(rule_key) or {})
    fallback.setdefault("rule_id", rule_key)
    fallback.setdefault("source_type", "SIMULATED")
    fallback.setdefault("regulatory_claim", False)
    return fallback


def continuous_run_provenance_bundle(provenance_map: Optional[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return {key: rule_provenance_metadata(key, provenance_map) for key in CONTINUOUS_RUN_RULE_KEYS}


def enrich_continuous_run_policy(
    policy: Dict[str, Any],
    provenance_map: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    enriched = dict(policy)
    enriched["provenance"] = continuous_run_provenance_bundle(provenance_map)
    return enriched


def plant_policy_language_violations(*texts: str) -> list[str]:
    violations: list[str] = []
    for text in texts:
        for phrase in _BANNED_PLANT_POLICY_PHRASES:
            if phrase in text:
                violations.append(phrase)
    return sorted(set(violations))


def read_repo_text(relative_path: str) -> str:
    path = Path(relative_path)
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")