import assert from 'node:assert/strict';
import test from 'node:test';

import {
  validationDisplayMeta,
  validationDisplayCounts,
  matchesScreeningFilter,
  screeningOverrideAction,
  screeningOverrideBadge,
  screeningOverrideDraftRisk,
  screeningHandlingBadge,
  screeningHandlingAction,
  canCreateScreeningOverride,
  deferredReasonFilterOptions,
  matchesDeferredReasonFilter,
  derivePublishChecklist,
  deriveDraftVersionState,
  derivePrimaryAction,
  deriveReviewTabs,
  adjustmentImpactSummaryCards,
  adjustmentReasonSummaryRows,
  adjustmentReviewReasonRows,
  lockedTaskSummaryCards,
  solverEvidenceCards,
  plannerClosedLoopSummary,
  solverQualitySummary,
  deriveWorkflowStep,
  isDraftStale,
  screeningPoolCounts,
  selectableOrderIds,
  staleOrderIds,
} from './workbenchViewModel.js';

test('validationDisplayMeta maps publishable contract levels for UI display', () => {
  assert.deepEqual(
    validationDisplayMeta({ level: 'publish_blocker', severity: 'error' }),
    { level: 'publish_blocker', label: '阻断', tone: 'danger', severityClass: 'error' },
  );
  assert.deepEqual(
    validationDisplayMeta({ level: 'invalid', severity: 'error' }),
    { level: 'invalid', label: '无效', tone: 'danger', severityClass: 'error' },
  );
  assert.deepEqual(
    validationDisplayMeta({ level: 'warning', severity: 'warning' }),
    { level: 'warning', label: '警告', tone: 'warning', severityClass: 'warning' },
  );
  assert.deepEqual(
    validationDisplayMeta({ level: 'info', severity: 'info' }),
    { level: 'info', label: '提示', tone: 'neutral', severityClass: 'info' },
  );
  assert.equal(validationDisplayMeta({ severity: 'error' }).level, 'publish_blocker');
});

test('validationDisplayCounts separates blockers warnings and info without double counting', () => {
  assert.deepEqual(
    validationDisplayCounts({
      publish_blocker_count: 1,
      warning_count: 2,
      info_count: 3,
      hard_error_count: 9,
    }),
    { blockers: 1, warnings: 2, info: 3 },
  );
  assert.deepEqual(
    validationDisplayCounts({
      hard_error_count: 1,
      warning_count: 2,
    }),
    { blockers: 1, warnings: 2, info: 0 },
  );
});

test('selectableOrderIds excludes blocked screening orders', () => {
  const orders = [
    { order_id: 'ORD-READY' },
    { order_id: 'ORD-RISK' },
    { order_id: 'ORD-BLOCKED' },
    { order_id: 'ORD-STALE' },
  ];
  const screeningByOrderId = new Map([
    ['ORD-READY', { screening_status: 'ready' }],
    ['ORD-RISK', { screening_status: 'risk' }],
    ['ORD-BLOCKED', { screening_status: 'blocked' }],
    ['ORD-STALE', { screening_status: 'ready', is_stale: true }],
  ]);

  assert.deepEqual(
    selectableOrderIds(orders, screeningByOrderId),
    ['ORD-READY', 'ORD-RISK'],
  );
});

test('matchesScreeningFilter treats schedulable as ready or risk only', () => {
  assert.equal(matchesScreeningFilter('ready', 'schedulable'), true);
  assert.equal(matchesScreeningFilter('risk', 'schedulable'), true);
  assert.equal(matchesScreeningFilter('blocked', 'schedulable'), false);
  assert.equal(matchesScreeningFilter('blocked', 'blocked'), true);
  assert.equal(matchesScreeningFilter('ready', ''), true);
});

test('matchesScreeningFilter supports blocked business bucket routing', () => {
  assert.equal(
    matchesScreeningFilter(
      { screening_status: 'blocked', business_bucket: 'blocked_machine_capability', is_stale: false },
      'blocked_machine_capability',
    ),
    true,
  );
  assert.equal(
    matchesScreeningFilter(
      { screening_status: 'blocked', business_bucket: 'blocked_material', is_stale: false },
      'blocked_machine_capability',
    ),
    false,
  );
  assert.equal(
    matchesScreeningFilter(
      { screening_status: 'ready', business_bucket: 'ready', is_stale: false },
      'blocked_machine_capability',
    ),
    false,
  );
});

test('matchesScreeningFilter separates stale screening results from schedulable pool', () => {
  assert.equal(matchesScreeningFilter({ screening_status: 'ready', is_stale: true }, 'schedulable'), false);
  assert.equal(matchesScreeningFilter({ screening_status: 'risk', is_stale: false }, 'schedulable'), true);
  assert.equal(matchesScreeningFilter({ screening_status: 'blocked', is_stale: true }, 'stale'), true);
  assert.equal(matchesScreeningFilter({ screening_status: 'ready', is_stale: false }, 'stale'), false);
});

test('staleOrderIds returns only stale visible orders', () => {
  const orders = [
    { order_id: 'ORD-STALE-A' },
    { order_id: 'ORD-FRESH' },
    { order_id: 'ORD-STALE-B' },
  ];
  const screeningByOrderId = new Map([
    ['ORD-STALE-A', { screening_status: 'ready', is_stale: true }],
    ['ORD-FRESH', { screening_status: 'ready', is_stale: false }],
    ['ORD-STALE-B', { screening_status: 'blocked', is_stale: true }],
  ]);

  assert.deepEqual(staleOrderIds(orders, screeningByOrderId), ['ORD-STALE-A', 'ORD-STALE-B']);
});

test('screeningPoolCounts includes stale count without changing status counts', () => {
  const items = [
    { screening_status: 'ready', is_stale: false },
    { screening_status: 'ready', is_stale: true },
    { screening_status: 'risk', is_stale: false },
    { screening_status: 'blocked', is_stale: true },
  ];

  assert.deepEqual(screeningPoolCounts(items), {
    ready_count: 2,
    risk_count: 1,
    blocked_count: 1,
    stale_count: 2,
  });
});

test('deferredReasonFilterOptions exposes backend reason counts for filtering', () => {
  assert.deepEqual(
    deferredReasonFilterOptions({
      candidate_optional_rejected: 2,
      planning_window_deferred: 3,
      unknown_reason: 1,
    }),
    [
      { key: 'all', label: '全部延后', count: 6 },
      { key: 'planning_window_deferred', label: '计划窗口延后', count: 3 },
      { key: 'candidate_optional_rejected', label: '候选策略延后', count: 2 },
      { key: 'unknown_reason', label: 'unknown_reason', count: 1 },
    ],
  );
  assert.deepEqual(deferredReasonFilterOptions({}), []);
});

test('matchesDeferredReasonFilter uses backend deferred reason codes', () => {
  assert.equal(
    matchesDeferredReasonFilter({ deferred_reason_code: 'candidate_optional_rejected' }, 'candidate_optional_rejected'),
    true,
  );
  assert.equal(
    matchesDeferredReasonFilter({ deferred_reason_code: 'planning_window_deferred' }, 'candidate_optional_rejected'),
    false,
  );
  assert.equal(
    matchesDeferredReasonFilter({ reason: 'candidate_optional_rejected' }, 'candidate_optional_rejected'),
    true,
  );
  assert.equal(matchesDeferredReasonFilter({ deferred_reason_code: 'x' }, 'all'), true);
  assert.equal(matchesDeferredReasonFilter({ deferred_reason_code: 'x' }, ''), true);
});

test('screeningOverrideBadge explains override boundaries and applied overrides', () => {
  assert.deepEqual(
    screeningOverrideBadge({
      override_decision: { allowed: true, policy: 'restricted', requires_reason: true },
    }),
    { label: '可受限豁免', tone: 'warning', detail: '需要权限和原因' },
  );
  assert.deepEqual(
    screeningOverrideBadge({
      override_decision: { allowed: false, policy: 'prohibited' },
    }),
    { label: '禁止豁免', tone: 'danger', detail: '需先修正订单或主数据' },
  );
  assert.deepEqual(
    screeningOverrideBadge({
      applied_override: { audit_id: 7, reason_text: '物料替代方案已确认' },
      override_decision: { allowed: true, policy: 'restricted' },
    }),
    { label: '已豁免', tone: 'warning', detail: '物料替代方案已确认' },
  );
});

test('screeningOverrideAction only enables restricted unapplied overrides with permission', () => {
  assert.deepEqual(
    screeningOverrideAction({
      order_id: 'ORD-RISK',
      override_decision: { allowed: true, policy: 'restricted', requires_reason: true },
    }, { canOverride: true }),
    {
      orderId: 'ORD-RISK',
      label: '申请豁免',
      disabled: false,
      reasonRequired: true,
      reasonCode: 'SCREENING_OVERRIDE',
    },
  );
  assert.equal(
    screeningOverrideAction({
      order_id: 'ORD-WIDE',
      override_decision: { allowed: false, policy: 'prohibited' },
    }, { canOverride: true }),
    null,
  );
  assert.deepEqual(
    screeningOverrideAction({
      order_id: 'ORD-RISK',
      override_decision: { allowed: true, policy: 'restricted', requires_reason: true },
    }, { canOverride: false }),
    {
      orderId: 'ORD-RISK',
      label: '申请豁免',
      disabled: true,
      reasonRequired: true,
      reasonCode: 'SCREENING_OVERRIDE',
      disabledReason: '当前账号无豁免权限',
    },
  );
  assert.equal(
    screeningOverrideAction({
      order_id: 'ORD-DONE',
      applied_override: { audit_id: 9 },
      override_decision: { allowed: true, policy: 'restricted' },
    }, { canOverride: true }),
    null,
  );
});

test('screeningHandlingAction maps screening recommendations to worker handling actions', () => {
  assert.deepEqual(
    screeningHandlingAction({
      order_id: 'ORD-WIDE',
      screening_status: 'blocked',
      business_bucket: 'blocked_machine_capability',
      recommendations: [{ category: 'machine' }],
    }),
    {
      orderId: 'ORD-WIDE',
      actionType: 'update_master_data',
      handlingStatus: 'in_progress',
      label: '记录处理',
    },
  );
  assert.deepEqual(
    screeningHandlingAction({
      order_id: 'ORD-MATERIAL',
      screening_status: 'blocked',
      business_bucket: 'blocked_material',
      recommendations: [{ category: 'material' }],
    }).actionType,
    'confirm_material',
  );
  assert.equal(screeningHandlingAction({ order_id: 'ORD-READY', screening_status: 'ready' }), null);
});

test('screeningHandlingBadge exposes latest exception handling state', () => {
  assert.deepEqual(
    screeningHandlingBadge({
      latest_action: {
        action_type: 'update_master_data',
        handling_status: 'waiting_external',
        assignee: '工艺主管',
      },
    }),
    {
      label: '等待外部确认',
      tone: 'warning',
      detail: '维护机台/工艺主数据 · 工艺主管',
    },
  );
  assert.equal(screeningHandlingBadge({}), null);
});

test('canCreateScreeningOverride follows operator role permissions', () => {
  assert.equal(canCreateScreeningOverride({ role: 'admin' }), true);
  assert.equal(canCreateScreeningOverride({ role: 'planner' }), true);
  assert.equal(canCreateScreeningOverride({ role: 'viewer' }), false);
  assert.equal(canCreateScreeningOverride(null), false);
});

test('deriveWorkflowStep returns cancelled drafts to the order pool', () => {
  assert.equal(
    deriveWorkflowStep({
      activePlan: { run: { lifecycle_status: 'CANCELLED' } },
      queue: [],
    }),
    'order_pool',
  );
});

test('deriveWorkflowStep treats input snapshot stale drafts as needing replan', () => {
  const activePlan = {
    run: { lifecycle_status: 'VALIDATED' },
    validation: {
      items: [{ code: 'input_snapshot_stale', level: 'publish_blocker' }],
    },
  };

  assert.equal(deriveDraftVersionState(activePlan), 'input_stale');
  assert.equal(isDraftStale('input_stale'), true);
  assert.equal(
    deriveWorkflowStep({
      activePlan,
      queue: [],
      draftVersionState: deriveDraftVersionState(activePlan),
      hasHardErrors: false,
    }),
    'draft_review',
  );
});

test('derivePrimaryAction directs stale drafts to discard before replan', () => {
  assert.deepEqual(
    derivePrimaryAction({
      activePlan: { run: { lifecycle_status: 'VALIDATED' } },
      selectedCount: 1,
      canEditDraft: true,
      draftVersionState: 'input_stale',
    }),
    {
      key: 'discard_stale',
      label: '废弃后重排',
      disabled: false,
      target: 'cancel',
    },
  );
});

test('deriveReviewTabs keeps draft review compact for workers', () => {
  assert.deepEqual(
    deriveReviewTabs({
      counts: { scheduled: 4, input: 9, blocked: 2, late: 1, schedulable: 7, deferred: 2 },
      needsActionCount: 3,
    }).map(tab => ({ key: tab.key, label: tab.label, count: tab.count })),
    [
      { key: 'needs_action', label: '需处理', count: 3 },
      { key: 'deferred', label: '延后', count: 2 },
      { key: 'scheduled', label: '已排', count: 4 },
      { key: 'input', label: '全部输入', count: 9 },
    ],
  );
});

test('derivePublishChecklist surfaces deferred orders before release', () => {
  const checklist = derivePublishChecklist({
    activePlan: { run: { lifecycle_status: 'DRAFT' } },
    counts: { scheduled: 4, blocked: 0, deferred: 2 },
    validation: { hard_error_count: 0, warning_count: 0 },
    draftVersionLabel: '当前快照',
    canConfirm: true,
    queueCount: 0,
  });

  assert.deepEqual(
    checklist.find(item => item.key === 'deferred'),
    { key: 'deferred', label: '延后订单', status: 'warning', detail: '2 单' },
  );
});

test('lockedTaskSummaryCards exposes locked machine and time protection', () => {
  assert.deepEqual(
    lockedTaskSummaryCards({
      locked_task_count: 3,
      machine_locked_count: 2,
      time_locked_count: 1,
      protected_machine_ids: ['LINE-02', 'LINE-01'],
    }),
    [
      { key: 'locked', label: '锁定任务', value: 3, tone: 'warning' },
      { key: 'machine', label: '锁定机台', value: 2, tone: 'warning' },
      { key: 'time', label: '锁定时间', value: 1, tone: 'warning' },
      { key: 'machines', label: '受保护机台', value: 'LINE-01, LINE-02', tone: 'neutral' },
    ],
  );
  assert.deepEqual(lockedTaskSummaryCards(null), []);
});

test('adjustmentImpactSummaryCards exposes move cost and review risk', () => {
  assert.deepEqual(
    adjustmentImpactSummaryCards({
      adjustment_count: 2,
      machine_change_count: 1,
      time_changed_count: 2,
      locked_after_adjustment_count: 1,
      total_setup_time_delta_mins: 35,
      total_tardiness_delta_mins: 50,
      max_delay_delta_mins: 120,
      review_required_count: 1,
      has_negative_impact: true,
    }),
    [
      { key: 'adjustments', label: '调整次数', value: 2, tone: 'warning' },
      { key: 'machine_changes', label: '换机', value: 1, tone: 'warning' },
      { key: 'time_changes', label: '时间变化', value: 2, tone: 'warning' },
      { key: 'locked_after', label: '调整后锁定', value: 1, tone: 'warning' },
      { key: 'setup_delta', label: '换产增加', value: '35 分钟', tone: 'warning' },
      { key: 'tardiness_delta', label: '延期增加', value: '50 分钟', tone: 'danger' },
      { key: 'max_delay', label: '最大完工延后', value: '120 分钟', tone: 'danger' },
      { key: 'review_required', label: '需复核', value: 1, tone: 'danger' },
    ],
  );
  assert.deepEqual(adjustmentImpactSummaryCards(null), []);
});

test('adjustmentReviewReasonRows sorts review causes by affected count and excess', () => {
  assert.deepEqual(
    adjustmentReviewReasonRows({
      tardiness_increased: {
        code: 'tardiness_increased',
        label: '逾期增加',
        count: 1,
        affected_order_count: 1,
        max_actual_delta_mins: 45,
        max_excess_mins: 30,
        total_excess_mins: 30,
        threshold_mins: 15,
        order_ids: ['ORD-B'],
      },
      end_delayed: {
        code: 'end_delayed',
        label: '完工延后',
        count: 2,
        affected_order_count: 1,
        max_actual_delta_mins: 120,
        max_excess_mins: 90,
        total_excess_mins: 110,
        threshold_mins: 30,
        order_ids: ['ORD-A'],
      },
    }),
    [
      {
        key: 'end_delayed',
        title: '完工延后 · 2 次',
        detail: '影响 1 单 · 最大 120 分钟 · 超阈值 90 分钟',
        orders: 'ORD-A',
      },
      {
        key: 'tardiness_increased',
        title: '逾期增加 · 1 次',
        detail: '影响 1 单 · 最大 45 分钟 · 超阈值 30 分钟',
        orders: 'ORD-B',
      },
    ],
  );
  assert.deepEqual(adjustmentReviewReasonRows(null), []);
});

test('adjustmentReasonSummaryRows exposes audit causes and actors', () => {
  assert.deepEqual(
    adjustmentReasonSummaryRows({
      failed_adjustment_count: 1,
      reason_items: [
        { reason_code: 'URGENT_INSERT', count: 2, sample_reason_text: '客户急单插入' },
        { reason_code: 'MATERIAL_DELAY', count: 1, sample_reason_text: '原料延期' },
      ],
      actor_counts: { 'planner-a': 2, 'planner-b': 1 },
    }),
    [
      {
        key: 'reason-URGENT_INSERT',
        title: 'URGENT_INSERT · 2 次',
        detail: '客户急单插入',
        tone: 'neutral',
      },
      {
        key: 'reason-MATERIAL_DELAY',
        title: 'MATERIAL_DELAY · 1 次',
        detail: '原料延期',
        tone: 'neutral',
      },
      {
        key: 'failed-adjustments',
        title: '失败调整 · 1 次',
        detail: '需要复核未生效的人工调整记录',
        tone: 'danger',
      },
      {
        key: 'actors',
        title: '执行人',
        detail: 'planner-a 2 次, planner-b 1 次',
        tone: 'neutral',
      },
    ],
  );
  assert.deepEqual(adjustmentReasonSummaryRows(null), []);
});

test('solverQualitySummary explains solver proof and candidate deferrals for workers', () => {
  assert.deepEqual(
    solverQualitySummary({
      run: {
        status: 'FEASIBLE',
        summary: {
          deferred_order_count: 2,
          deferred_reason_counts: { candidate_optional_rejected: 2 },
          planning_bucket_counts: { must_schedule: 6, candidate: 4, deferred: 2 },
        },
        solver_metrics: {
          phase_1: { status: 'FEASIBLE', gap: 0.125, wall_time: 1.4 },
          phase_2: { status: 'UNKNOWN', gap: null, wall_time: 0.8 },
          model_size: { order_count: 12, arc_count: 40, pruned_arc_count: 5 },
        },
      },
    }),
    {
      tone: 'warning',
      label: '可行但未证明最优',
      detail: 'Phase 1 FEASIBLE · gap 12.5% · Phase 2 UNKNOWN · 候选延后 2 单',
      metrics: [
        { key: 'orders', label: '输入', value: 12 },
        { key: 'must_schedule', label: '必排', value: 6 },
        { key: 'candidate', label: '候选', value: 4 },
        { key: 'deferred', label: '延后', value: 2 },
        { key: 'arcs', label: '弧', value: 40 },
        { key: 'pruned_arcs', label: '裁剪', value: 5 },
        { key: 'wall_time', label: '耗时', value: '2.2s' },
      ],
    },
  );
});

test('solverEvidenceCards exposes model size pruning profile and machine bottleneck evidence', () => {
  assert.deepEqual(
    solverEvidenceCards({
      run: {
        policy_snapshot: {
          solver_profile: {
            profile: 'fast',
            time_limit_seconds: 60,
            relative_gap_limit: 0.1,
            num_workers: 8,
            random_seed: 7,
          },
        },
        solver_metrics: {
          model_size: {
            order_count: 120,
            machine_count: 4,
            assignment_count: 360,
            arc_count: 18000,
            pruned_arc_count: 4200,
            setup_cache_size: 14400,
            arc_pruning_policy: {
              enabled: true,
              max_setup_time_mins: 240,
              top_k_per_order: 8,
              same_material_family_top_k: 4,
              same_cleanroom_top_k: 3,
              due_window_mins: 1440,
              due_window_top_k: 5,
            },
            machine_model_sizes: {
              'LINE-A': {
                eligible_order_count: 40,
                arc_count: 4000,
                pruned_arc_count: 800,
                setup_cache_size: 1600,
              },
              'LINE-B': {
                eligible_order_count: 80,
                arc_count: 12000,
                pruned_arc_count: 3000,
                setup_cache_size: 6400,
              },
            },
          },
        },
      },
    }),
    [
      {
        key: 'model-size',
        title: '模型规模',
        value: '120单 / 4台',
        detail: '分派 360 · 弧 18,000 · setup cache 14,400',
        tone: 'warning',
      },
      {
        key: 'arc-pruning',
        title: '弧裁剪策略',
        value: '已开启',
        detail: '裁剪 4,200 · 换产≤240 · top-k 8 · 材料族 4 · 洁净 3 · 交期 1,440/5',
        tone: 'success',
      },
      {
        key: 'solver-profile',
        title: '求解 profile',
        value: 'fast',
        detail: 'time 60s · gap 10.0% · workers 8 · seed 7',
        tone: 'neutral',
      },
      {
        key: 'machine-bottleneck',
        title: '最大机台模型',
        value: 'LINE-B',
        detail: '候选 80 · 弧 12,000 · 裁剪 3,000 · cache 6,400',
        tone: 'warning',
      },
    ],
  );
  assert.deepEqual(solverEvidenceCards(null), []);
});

test('screeningOverrideDraftRisk labels applied overrides for draft review', () => {
  assert.equal(
    screeningOverrideDraftRisk({
      applied_override: {
        override_policy: 'restricted',
        reason_text: '物料替代方案已确认',
      },
    }),
    '筛选豁免排入：物料替代方案已确认',
  );
  assert.equal(screeningOverrideDraftRisk({}), '');
});

test('plannerClosedLoopSummary reads planner_insights on preplan payload', () => {
  const summary = plannerClosedLoopSummary({
    planner_insights: {
      gate_blockers: [{ order_id: 'ORD-1', code: 'missing_recipe' }],
      publish_blockers: [],
      stability_deviations: [{ order_id: 'ORD-2' }],
      stability_metrics: { total: 42 },
      rolling_stability: { enabled: true },
      learned_rates: { adopt_enabled: false },
    },
  });
  assert.equal(summary.gateBlockerCount, 1);
  assert.equal(summary.stabilityDeviationCount, 1);
  assert.equal(summary.stabilityTotal, 42);
  assert.equal(summary.learnedAdoptEnabled, false);
  assert.equal(summary.rollingEnabled, true);
});
