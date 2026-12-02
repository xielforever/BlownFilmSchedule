"""Provenance metadata for hard medical/domain eligibility gates (Wave 3 §11)."""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

ALLOWED_GATE_SOURCE_TYPES = frozenset(
    {"SIMULATED", "PLANT_SOP", "PLANT_MASTER", "ENGINEERING", "LEARNED"}
)

_DEFAULT_GATE: Dict[str, Any] = {
    "source_type": "PLANT_MASTER",
    "regulatory_claim": False,
    "source_id": "W3-GATE-SCHEDULING-DOMAIN",
    "source_revision": None,
    "rule_id": "W3-GATE-SCHEDULING-DOMAIN",
}

_SCREENING_CODE_PROVENANCE: Dict[str, Dict[str, Any]] = {
    "missing_product": {
        "rule_id": "W3-GATE-PRODUCT-MASTER",
        "source_type": "PLANT_MASTER",
        "source_id": "W3-GATE-PRODUCT-MASTER",
    },
    "missing_recipe": {
        "rule_id": "W3-GATE-RECIPE-MASTER",
        "source_type": "PLANT_MASTER",
        "source_id": "W3-GATE-RECIPE-MASTER",
    },
    "medical_grade_excluded": {
        "rule_id": "W3-GATE-MATERIAL-QUALIFICATION",
        "source_type": "PLANT_MASTER",
        "source_id": "material_grade_qualification",
    },
    "grade_unknown": {
        "rule_id": "W3-GATE-MATERIAL-QUALIFICATION",
        "source_type": "PLANT_MASTER",
        "source_id": "material_grade_qualification",
    },
    "medical_grade_trial_only": {
        "rule_id": "W3-GATE-MATERIAL-QUALIFICATION",
        "source_type": "PLANT_MASTER",
        "source_id": "material_grade_qualification",
    },
    "material_shortage": {
        "rule_id": "W3-GATE-RELEASED-INVENTORY",
        "source_type": "PLANT_MASTER",
        "source_id": "W3-GATE-RELEASED-INVENTORY",
    },
    "material_not_ready": {
        "rule_id": "W3-GATE-MATERIAL-READY-TIME",
        "source_type": "PLANT_MASTER",
        "source_id": "W3-GATE-MATERIAL-READY-TIME",
    },
    "missing_machine_recipe_rate": {
        "rule_id": "W3-GATE-MACHINE-RECIPE-RATE",
        "source_type": "PLANT_MASTER",
        "source_id": "machine_recipe_capabilities",
    },
    "missing_recipe_version": {
        "rule_id": "W3-GATE-RECIPE-VERSION",
        "source_type": "PLANT_MASTER",
        "source_id": "recipe_versions",
    },
    "recipe_version_not_approved": {
        "rule_id": "W3-GATE-RECIPE-VERSION",
        "source_type": "PLANT_MASTER",
        "source_id": "recipe_versions.status",
    },
    "no_eligible_machine": {
        "rule_id": "W3-GATE-MACHINE-ELIGIBILITY",
        "source_type": "PLANT_MASTER",
        "source_id": "W3-GATE-MACHINE-ELIGIBILITY",
    },
}

_ELIGIBILITY_CODE_PROVENANCE: Dict[str, Dict[str, Any]] = {
    "eligibility.medical_grade_excluded": dict(_SCREENING_CODE_PROVENANCE["medical_grade_excluded"]),
    "eligibility.grade_unknown": dict(_SCREENING_CODE_PROVENANCE["grade_unknown"]),
    "eligibility.medical_grade_trial_only": dict(_SCREENING_CODE_PROVENANCE["medical_grade_trial_only"]),
    "eligibility.process_route_mismatch": {
        "rule_id": "W3-GATE-PROCESS-ROUTE",
        "source_type": "ENGINEERING",
        "source_id": "SRC-OEM-WH-VAREX2",
    },
    "eligibility.corona_required": {
        "rule_id": "W3-GATE-CORONA-EQUIPMENT",
        "source_type": "PLANT_MASTER",
        "source_id": "machines.corona_capable",
    },
    "eligibility.machine_feature_missing": {
        "rule_id": "W3-GATE-MACHINE-FEATURE",
        "source_type": "PLANT_MASTER",
        "source_id": "machine_feature_capability",
    },
    "eligibility.quality_capability_missing": {
        "rule_id": "W3-GATE-QUALITY-CAPABILITY",
        "source_type": "PLANT_MASTER",
        "source_id": "machine_recipe_qualification",
    },
    "eligibility.recipe_qualification_missing": {
        "rule_id": "W3-GATE-RECIPE-QUALIFICATION",
        "source_type": "PLANT_MASTER",
        "source_id": "machine_recipe_capability",
    },
    "eligibility.die_width_unreachable": {
        "rule_id": "W3-GATE-DIE-WIDTH",
        "source_type": "ENGINEERING",
        "source_id": "machines.die_supported_max_width",
    },
    "eligibility.cleanroom_mismatch": {
        "rule_id": "W3-GATE-CLEANROOM",
        "source_type": "ENGINEERING",
        "source_id": "SRC-CONV-TEKNIPLEX-5L",
    },
    "eligibility.polymer_family_mismatch": {
        "rule_id": "W3-GATE-POLYMER-FAMILY",
        "source_type": "PLANT_MASTER",
        "source_id": "machine_polymer_capabilities",
    },
    "eligibility.capability_data_missing": {
        "rule_id": "W3-GATE-CAPABILITY-DATA",
        "source_type": "PLANT_MASTER",
        "source_id": "machines.process_capability",
    },
    "eligibility.width_out_of_range": {
        "rule_id": "W3-GATE-MACHINE-WIDTH",
        "source_type": "PLANT_MASTER",
        "source_id": "machines.width_range",
    },
    "eligibility.thickness_out_of_range": {
        "rule_id": "W3-GATE-MACHINE-THICKNESS",
        "source_type": "PLANT_MASTER",
        "source_id": "machines.thickness_range",
    },
    "eligibility.layer_mismatch": {
        "rule_id": "W3-GATE-MACHINE-LAYERS",
        "source_type": "PLANT_MASTER",
        "source_id": "machines.layer_structure",
    },
}

_DIAGNOSTIC_CODE_ALIASES: Dict[str, str] = {
    "material_shortage": "material_shortage",
    "eligibility.cleanroom_mismatch": "eligibility.cleanroom_mismatch",
    "eligibility.corona_required": "eligibility.corona_required",
    "eligibility.process_route_mismatch": "eligibility.process_route_mismatch",
    "eligibility.layer_mismatch": "eligibility.layer_mismatch",
    "eligibility.width_out_of_range": "eligibility.width_out_of_range",
    "eligibility.thickness_out_of_range": "eligibility.thickness_out_of_range",
    "eligibility.combined_constraint_mismatch": "no_eligible_machine",
    "eligibility.capability_data_missing": "eligibility.capability_data_missing",
    "missing_recipe": "missing_recipe",
    "missing_product": "missing_product",
}


def _normalize_provenance(row: Mapping[str, Any]) -> Dict[str, Any]:
    source_type = str(row.get("source_type") or "PLANT_MASTER").strip().upper()
    if source_type not in ALLOWED_GATE_SOURCE_TYPES:
        source_type = "PLANT_MASTER"
    return {
        "rule_id": row.get("rule_id") or row.get("source_id") or _DEFAULT_GATE["rule_id"],
        "source_type": source_type,
        "regulatory_claim": bool(row.get("regulatory_claim", False)),
        "source_id": row.get("source_id"),
        "source_revision": row.get("source_revision"),
    }


def provenance_for_eligibility_code(code: str) -> Dict[str, Any]:
    template = _ELIGIBILITY_CODE_PROVENANCE.get(code)
    if not template:
        template = dict(_DEFAULT_GATE)
        template["rule_id"] = code
    return _normalize_provenance(template)


def provenance_for_screening_code(
    code: str,
    diagnostic_code: Optional[str] = None,
) -> Dict[str, Any]:
    if diagnostic_code and diagnostic_code in _ELIGIBILITY_CODE_PROVENANCE:
        return provenance_for_eligibility_code(diagnostic_code)
    template = _SCREENING_CODE_PROVENANCE.get(code)
    if not template:
        template = dict(_DEFAULT_GATE)
        template["rule_id"] = code
    return _normalize_provenance(template)


def provenance_for_diagnostic_code(code: str) -> Dict[str, Any]:
    alias = _DIAGNOSTIC_CODE_ALIASES.get(code, code)
    if alias in _SCREENING_CODE_PROVENANCE:
        return provenance_for_screening_code(alias)
    if alias in _ELIGIBILITY_CODE_PROVENANCE:
        return provenance_for_eligibility_code(alias)
    template = dict(_DEFAULT_GATE)
    template["rule_id"] = code
    return _normalize_provenance(template)