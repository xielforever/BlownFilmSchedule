"""Publish validation for domain/screening hard gates on scheduled orders."""

from __future__ import annotations

from typing import Any, Iterable, Optional, Set

from src.order_screening import DEFAULT_SCREENING_POLICY


def _normalize_codes(codes: Optional[Iterable[str]]) -> Set[str]:
    if codes is None:
        return set(DEFAULT_SCREENING_POLICY["prohibited_override_codes"])
    return {str(code).strip().lower() for code in codes if str(code).strip()}


def screening_blocker_validation_items(
    screening_items: Iterable[dict[str, Any]],
    scheduled_order_ids: Set[str],
    *,
    prohibited_codes: Optional[Iterable[str]] = None,
    validation_item_factory,
) -> list[dict[str, Any]]:
    """Emit publish_blocker validation rows when a scheduled order fails domain screening."""
    prohibited = _normalize_codes(prohibited_codes)
    items: list[dict[str, Any]] = []
    for item in screening_items or []:
        order_id = item.get("order_id")
        if not order_id or order_id not in scheduled_order_ids:
            continue
        if item.get("screening_status") != "blocked":
            continue
        code = str(item.get("code") or "").strip().lower()
        if code not in prohibited:
            continue
        if item.get("severity") != "critical":
            continue
        message = item.get("root_cause") or f"订单 {order_id} 初筛阻断 ({code})，不能发布含该订单的草案。"
        items.append(
            validation_item_factory(
                "error",
                f"screening.{code}",
                message,
                order_id=order_id,
                level="publish_blocker",
            )
        )
    return items


def order_publish_blocker_diagnostics(
    diagnostics: Iterable[dict[str, Any]],
    scheduled_order_ids: Optional[Set[str]] = None,
    *,
    blocking_levels: Optional[Set[str]] = None,
) -> list[dict[str, Any]]:
    """Filter persisted diagnostics that should block publish for scheduled orders."""
    levels = blocking_levels or {"publish_blocker", "invalid"}
    filtered: list[dict[str, Any]] = []
    for diagnostic in diagnostics or []:
        level = diagnostic.get("level")
        if level not in levels and diagnostic.get("severity") != "critical":
            continue
        if level not in levels:
            continue
        entity_type = diagnostic.get("entity_type")
        entity_id = diagnostic.get("entity_id")
        if entity_type == "order" and scheduled_order_ids is not None:
            if entity_id not in scheduled_order_ids:
                continue
        category = diagnostic.get("category")
        code = diagnostic.get("code") or ""
        if entity_type == "order" and category in {"material", "eligibility"}:
            filtered.append(diagnostic)
            continue
        if code == "material_shortage":
            filtered.append(diagnostic)
    return filtered