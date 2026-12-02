"""Wave 3 scheduling domain helpers (eligibility, material, duration, layers)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from src.scheduler import SetupCalculator
    from src.models import BlownFilmMachineModel

from src.learned_stats import DEFAULT_MIN_CONFIDENCE, LearnedStatsStore
from src.models import BlownFilmMachineModel, ProductionOrderModel

# Sentinel for inactive extruder positions in 3↔5 layer transitions.
EMPTY_LAYER_SLOT = ""

MEDICAL_BLOCKING_QUALIFICATIONS = frozenset({"EXCLUDED_MEDICAL", "UNKNOWN"})
TRIAL_ONLY_QUALIFICATION = "TECHNICAL_TRIAL_ONLY"
APPROVED_RECIPE_VERSION_STATUSES = frozenset({"RELEASED", "VALIDATED"})


@dataclass
class SchedulingDomainContext:
    """Master data loaded once per solve / screening run."""

    grade_qualification: Dict[str, str] = field(default_factory=dict)
    polymer_family_by_grade: Dict[str, str] = field(default_factory=dict)
    recipe_process_route_by_product: Dict[str, str] = field(default_factory=dict)
    released_inventory_kg: Dict[str, float] = field(default_factory=dict)
    legacy_hourly_rate_allowed: bool = False
    medical_capability_strict: bool = True
    adopt_learned_rates: bool = False
    learned_stats: Optional[LearnedStatsStore] = None
    learned_rate_min_confidence: float = DEFAULT_MIN_CONFIDENCE
    recipe_version_status_by_id: Dict[str, str] = field(default_factory=dict)
    product_quality_capability_req: Dict[str, str] = field(default_factory=dict)

    @classmethod
    def permissive(cls) -> "SchedulingDomainContext":
        return cls(medical_capability_strict=False, legacy_hourly_rate_allowed=True)


def recipe_materials_for_product(recipes_map: Dict[str, List[str]], product_type: str) -> List[str]:
    """No synthetic fallback — missing recipe is an empty sequence."""
    return list(recipes_map.get(product_type) or [])


def align_layer_materials(
    from_layers: Iterable[str],
    to_layers: Iterable[str],
) -> Tuple[List[str], int, List[str]]:
    from_list = list(from_layers)
    to_list = list(to_layers)
    span = max(len(from_list), len(to_list))
    padded_from = from_list + [EMPTY_LAYER_SLOT] * (span - len(from_list))
    padded_to = to_list + [EMPTY_LAYER_SLOT] * (span - len(to_list))
    return padded_from, span, padded_to


def is_commercial_medical_order(order: ProductionOrderModel) -> bool:
    if order.order_class == "SAMPLE":
        return False
    return str(order.cleanroom_req or "").strip() == "Class_10K"


def is_validation_trial_order(order: ProductionOrderModel) -> bool:
    return str(order.order_class or "").strip().upper() == "SAMPLE"


def qualification_violation_code(
    material_grade: str,
    order: ProductionOrderModel,
    grade_qualification: Dict[str, str],
) -> Optional[str]:
    status = str(grade_qualification.get(material_grade) or "UNKNOWN").strip().upper()
    if status in MEDICAL_BLOCKING_QUALIFICATIONS and is_commercial_medical_order(order):
        return "medical_grade_excluded" if status == "EXCLUDED_MEDICAL" else "grade_unknown"
    if status == TRIAL_ONLY_QUALIFICATION and is_commercial_medical_order(order):
        if not is_validation_trial_order(order):
            return "medical_grade_trial_only"
    return None


def order_grade_qualification_issues(
    order: ProductionOrderModel,
    context: Optional[SchedulingDomainContext],
) -> List[str]:
    if not context or not order.recipe_materials:
        return []
    codes = []
    for grade in order.recipe_materials:
        code = qualification_violation_code(grade, order, context.grade_qualification)
        if code and code not in codes:
            codes.append(code)
    return codes


def recipe_version_screening_code(
    order: ProductionOrderModel,
    context: Optional[SchedulingDomainContext],
) -> Optional[str]:
    """P1-01: commercial medical orders must reference an approved recipe version."""
    if not is_commercial_medical_order(order):
        return None
    if not order.recipe_materials:
        return None
    version_id = order.recipe_version_id
    if not version_id:
        if context and context.recipe_version_status_by_id:
            return "missing_recipe_version"
        return None
    status = None
    if order.recipe_version_status:
        status = str(order.recipe_version_status).strip().upper()
    elif context and version_id:
        mapped = context.recipe_version_status_by_id.get(version_id)
        if mapped:
            status = str(mapped).strip().upper()
        elif context.recipe_version_status_by_id:
            return "recipe_version_not_approved"
    if status and status not in APPROVED_RECIPE_VERSION_STATUSES:
        return "recipe_version_not_approved"
    return None


def order_quality_capability_req(
    order: ProductionOrderModel,
    context: Optional[SchedulingDomainContext],
) -> Optional[str]:
    if order.quality_capability_req:
        return str(order.quality_capability_req).strip().upper() or None
    if context:
        return str(context.product_quality_capability_req.get(order.product_type) or "").strip().upper() or None
    return None


def machine_effective_feature_keys(machine: BlownFilmMachineModel) -> set[str]:
    keys = {str(k).strip().upper() for k in (machine.feature_keys_eligible or []) if k}
    if machine.corona_capable:
        keys.add("CORONA")
    return keys


def order_process_route(order: ProductionOrderModel, context: Optional[SchedulingDomainContext]) -> Optional[str]:
    if order.process_route:
        return str(order.process_route).strip() or None
    if context:
        return context.recipe_process_route_by_product.get(order.product_type)
    return None


def machine_supports_process_route(machine: BlownFilmMachineModel, process_route: str) -> bool:
    if not process_route:
        return True
    if machine.process_route and machine.process_route == process_route:
        return True
    routes = machine.process_routes_eligible or []
    if routes:
        return process_route in routes
    return False


def machine_supports_polymer(machine: BlownFilmMachineModel, polymer_family: str) -> bool:
    families = machine.polymer_families_eligible or []
    if not families:
        return not machine.capability_data_loaded
    return polymer_family in families


def gross_material_demand_kg(order: ProductionOrderModel) -> Dict[str, float]:
    """Pre-solve gross demand by grade using recipe ratios when present."""
    demand: Dict[str, float] = {}
    total_kg = float(order.total_quantity_kg or 0)
    if total_kg <= 0:
        return demand
    layers = order.recipe_layers
    if layers:
        ratio_sum = sum(float(layer.ratio_pct or 0) for layer in layers)
        if ratio_sum <= 0:
            equal = total_kg / max(len(layers), 1)
            for layer in layers:
                demand[layer.material_grade] = demand.get(layer.material_grade, 0.0) + equal
            return demand
        for layer in layers:
            share = float(layer.ratio_pct or 0) / ratio_sum
            demand[layer.material_grade] = demand.get(layer.material_grade, 0.0) + total_kg * share
        return demand
    materials = order.recipe_materials or []
    if not materials:
        return demand
    equal = total_kg / len(materials)
    for grade in materials:
        demand[grade] = demand.get(grade, 0.0) + equal
    return demand


def allocate_scrap_across_grades(
    demand_by_grade: Dict[str, float],
    scrap_kg: float,
) -> Dict[str, float]:
    if scrap_kg <= 0:
        return dict(demand_by_grade)
    total = sum(demand_by_grade.values())
    if total <= 0:
        return dict(demand_by_grade)
    ratio = (total + scrap_kg) / total
    return {grade: qty * ratio for grade, qty in demand_by_grade.items()}


def estimate_presolve_scrap_kg(
    order: ProductionOrderModel,
    machines: Iterable[BlownFilmMachineModel],
    setup_calc: Optional["SetupCalculator"],
) -> float:
    if setup_calc is None or not machines:
        return 0.0
    estimates = [
        float(setup_calc.calculate_scrap_weight(None, order, machine))
        for machine in machines
    ]
    return min(estimates) if estimates else 0.0


def gross_material_demand_with_scrap(
    order: ProductionOrderModel,
    scrap_kg: float,
) -> Dict[str, float]:
    return allocate_scrap_across_grades(gross_material_demand_kg(order), scrap_kg)


@dataclass
class MaterialShortageDiagnostic:
    order_id: str
    material_grade: str
    required_kg: float
    available_kg: float


def apply_material_reservations(
    orders: List[ProductionOrderModel],
    context: SchedulingDomainContext,
    machines: Optional[List[BlownFilmMachineModel]] = None,
    setup_calc: Optional["SetupCalculator"] = None,
) -> List[MaterialShortageDiagnostic]:
    """Reserve released stock in due-date order; surface shortage diagnostics."""
    shortages: List[MaterialShortageDiagnostic] = []
    available = dict(context.released_inventory_kg)
    machine_list = list(machines or [])
    ranked = sorted(orders, key=lambda o: (o.due_date_mins, o.order_id))
    for order in ranked:
        if not order.recipe_materials:
            continue
        scrap_kg = estimate_presolve_scrap_kg(order, machine_list, setup_calc)
        demand = gross_material_demand_with_scrap(order, scrap_kg)
        order_shortage = False
        peak_delay = int(order.material_available_mins or 0)
        for grade, required in demand.items():
            stock = float(available.get(grade, 0.0))
            if stock + 1e-6 < required:
                order_shortage = True
                shortages.append(
                    MaterialShortageDiagnostic(
                        order_id=order.order_id,
                        material_grade=grade,
                        required_kg=required,
                        available_kg=stock,
                    )
                )
                peak_delay = max(peak_delay, order.due_date_mins)
                continue
            available[grade] = stock - required
        if order_shortage:
            order.material_available_mins = peak_delay
    return shortages


def resolve_duration_rate_kg_h(
    machine: BlownFilmMachineModel,
    order: ProductionOrderModel,
    context: Optional[SchedulingDomainContext],
) -> Tuple[Optional[float], str]:
    version_id = order.recipe_version_id
    if (
        context
        and context.adopt_learned_rates
        and context.learned_stats
        and version_id
    ):
        learned = context.learned_stats.suggest_rate_kg_h(machine.machine_id, version_id)
        if learned is not None:
            return float(learned.observed_rate_kg_h), "learned_adopted"
    if version_id and version_id in (machine.recipe_standard_rates_kg_h or {}):
        return float(machine.recipe_standard_rates_kg_h[version_id]), "machine_recipe"
    if context and context.legacy_hourly_rate_allowed and machine.hourly_output_kg > 0:
        return float(machine.hourly_output_kg), "legacy_hourly_allowed"
    if machine.hourly_output_kg > 0 and not is_commercial_medical_order(order):
        return float(machine.hourly_output_kg), "legacy_non_medical"
    return None, "missing_machine_recipe_rate"