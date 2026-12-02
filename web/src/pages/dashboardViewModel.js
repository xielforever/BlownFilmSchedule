function numberOrFallback(value, fallback = 0) {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

const deferredReasonLabels = {
  planning_window_deferred: '计划窗口延后',
  candidate_optional_rejected: '候选策略延后',
};

export function dashboardOrderBucketCards(summary = {}) {
  const scheduled = numberOrFallback(summary.scheduled_order_count, numberOrFallback(summary.total_orders, 0));
  const input = numberOrFallback(summary.input_order_count, scheduled);
  const blocked = numberOrFallback(summary.blocked_order_count, Math.max(0, input - scheduled));
  const deferred = numberOrFallback(summary.deferred_order_count, 0);
  const unplaced = numberOrFallback(summary.unplaced_solver_failed_order_count, 0);

  return [
    { key: 'input', label: '输入订单', value: input, tone: 'neutral' },
    { key: 'scheduled', label: '已排订单', value: scheduled, tone: 'success' },
    { key: 'blocked', label: '无法排程', value: blocked, tone: blocked ? 'warning' : 'success' },
    { key: 'deferred', label: '策略延后', value: deferred, tone: deferred ? 'warning' : 'success' },
    { key: 'unplaced', label: '求解未落位', value: unplaced, tone: unplaced ? 'danger' : 'success' },
  ];
}

const gateBlockerCodeLabels = {
  missing_recipe: '配方未配置',
  missing_product: '产品不存在',
  medical_grade_excluded: '医疗牌号排除',
  grade_unknown: '牌号资质未知',
  material_shortage: '原料不足',
  no_eligible_machine: '无可用机台',
};

export function plannerGateBlockerRows(insights = {}) {
  return (insights.gate_blockers || []).map(row => ({
    key: `${row.order_id}-${row.code}`,
    orderId: row.order_id,
    code: row.code,
    codeLabel: gateBlockerCodeLabels[row.code] || row.code,
    rootCause: row.root_cause || '',
    source: row.source,
  }));
}

export function plannerPublishBlockerRows(insights = {}) {
  return (insights.publish_blockers || []).slice(0, 12).map(row => ({
    key: `${row.entity_type || 'x'}-${row.entity_id}-${row.code}`,
    orderId: row.order_id || row.entity_id,
    code: row.code,
    level: row.level,
    rootCause: row.root_cause || '',
  }));
}

export function plannerStabilityDeviationRows(insights = {}) {
  return (insights.stability_deviations || []).map(row => ({
    key: row.order_id,
    orderId: row.order_id,
    fromMachineId: row.from_machine_id,
    toMachineId: row.to_machine_id,
    startShiftMins: numberOrFallback(row.start_shift_mins, 0),
    cost: numberOrFallback(row.stability_cost_contribution, 0),
  }));
}

export function plannerLearnedRatesNote(insights = {}) {
  const learned = insights.learned_rates || {};
  return {
    adoptEnabled: Boolean(learned.adopt_enabled),
    apiPath: learned.observation_api_path || '/api/learned-stats/rate-observations',
    note: learned.note || '学习速率默认不参与排程。',
  };
}

export function plannerStabilityMetricsSummary(insights = {}) {
  const metrics = insights.stability_metrics || {};
  return {
    total: numberOrFallback(metrics.total, 0),
    machineChange: numberOrFallback(metrics.machine_change, metrics.machine_change_count, 0),
    startShift: numberOrFallback(metrics.start_shift, metrics.start_shift_count, 0),
    enabled: Boolean((insights.rolling_stability || {}).enabled),
  };
}

export function dashboardDeferredReasonCards(reasonCounts = {}) {
  return Object.entries(reasonCounts || {})
    .map(([key, value]) => ({ key, value: numberOrFallback(value, 0) }))
    .filter(item => item.key && item.value > 0)
    .sort((a, b) => b.value - a.value || a.key.localeCompare(b.key))
    .map(item => ({
      key: item.key,
      label: deferredReasonLabels[item.key] || item.key,
      value: item.value,
      tone: 'warning',
    }));
}
