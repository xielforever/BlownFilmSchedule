# Wave 4 实施计划 — 滚动优化（稳定性 / 学习统计 / 灵敏度）

**状态**: active  
**基准分支**: `wave3/solver-correctness`（Wave 2 #20、Wave 2 二期 #21、Wave 3 正确性 #22 已合并或同线；P0 项在本线关闭）  
**设计参考**: [medical-blownfilm-domain-gap-audit.md](../medical-blownfilm-domain-gap-audit.md) §6（Level 3）、§9.4、§10 场景 13、P1-02  
**执行拆解**: [2026-12-02-wave4-rolling-optimization-implementation.md](./2026-12-02-wave4-rolling-optimization-implementation.md)

## 目标

在 **保留 CP-SAT 两阶段词典序主骨架** 的前提下，补齐审计 Wave 4 范围：

1. **参考 / 已发布排程稳定性**：相对「已发布未来任务」的机台变更、开工偏移、序列变更产生 **可配置、可度量** 的稳定性成本（P1-02；§10 场景 13）。
2. **目标层级合规**：交期（现 Phase 1）→ 换产（现 Phase 2）**不得被稳定性目标反超**；稳定性仅作为更后词典阶段或显式次级加权，且不能压过硬约束与交期阶段最优界。
3. **学习统计设计（Should）**：记录机台×配方速率 / 换产观测，**禁止**在无置信度、`source_type=LEARNED` 未声明时自动覆盖 `standard_rate_kg_h`。
4. **灵敏度基准（Should）**：在既有 `tests/test_wave3_solver_correctness.py` 场景上叠加稳定性权重、速率噪声扰动，阈值在本计划中写明。

## 非目标（本 Wave 明确不做）

| 类别 | 说明 |
| --- | --- |
| P0 重开 | 不重开或回滚 P0-01…P0-10 已关闭项（缺配方回退、资质推断、快照 stale 等仍以 Wave 3 为准）。 |
| 求解器替换 | **不** 用启发式 / MIP 外求解器替换 CP-SAT；不改为单阶段巨型加权和取代现有多阶段结构。 |
| 批号级 CP-SAT | **不** 在 CP-SAT 核内做批号 / 罐级库存变量（仍走粗需求 + 预留 + ready time，与 Wave 3 一致）。 |
| 监管误标 | **不** 将 72h 连续运行等工厂规则升格为「法规事实」；`source_type` 治理保持 Wave 3 / `plant_rule_provenance` 语义。 |
| Schema 大改 | **不** 重做 Wave 2/3 配方版本、资质、门禁 DDL；Wave 4 以 additive 配置列 / 观测表为主。 |
| 集成与 UI | 全量 MES 回写、72h SOP 自动晋升、工作台 UI 重设计 — **Won't**。 |

## 为何现在做（Why now）

- Wave 2 首期 / 二期与 Wave 3 求解正确性已通过 PR [#20](https://github.com/xielforever/BlownFilmSchedule/pull/20)、[#21](https://github.com/xielforever/BlownFilmSchedule/pull/21)、[#22](https://github.com/xielforever/BlownFilmSchedule/pull/22) 落地；域模型与门禁为滚动优化提供了可信输入。
- 审计 §8 明确：**Level 3 滚动稳定性仅在 P0 完成后引入**；Wave 3 实施清单已将 rolling stability 标为后续 Wave。
- 当前 `AdvancedMedicalAPS.solve()` 仅为 **两阶段词典序**：Phase 1 最小化加权延期；Phase 2 在交期上界内最小化换产时间。**无** 对已发布未来计划的软惩罚。锁定任务有硬保护，但非锁定未来单可自由改机 / 改序 — 与 §10 场景 13 差距直接相关。

## 当前求解目标（Wave 4 不得替换）

```text
Phase 1: Minimize( weighted_tardiness + late_order_penalty + … )
Phase 2: subject to tardiness ≤ bound(phase1); Minimize( total_setup + tiny_tardiness + … )
```

实现位置：`src/scheduler.py`（`solve` → `_solve_phase`，`phase` 1/2）。  
Wave 4 **扩展** 为可选 Phase 3（或 Phase 2 内显式分隔的次级项），**不得**删除两阶段交期优先语义。

## Issue 链接（建议 Epic，本 PR 不创建）

见文末 **建议 GitHub Issue 标题**；实施时挂 Epic `W4-Rolling-Optimization`。

## MoSCoW

### Must

- **可配置稳定性策略**：在 `schedule_settings` / `policy_snapshot` 中增加 `rolling_stability`（或等价）块，至少包含：
  - `enabled`（默认 `false`，避免未配置时改变生产行为）；
  - `reference_run_id` 或「自动取当前 active published run」模式；
  - `machine_change_penalty`、`start_shift_penalty_per_min`、`sequence_change_penalty`（与审计 P1-02 对齐）；
  - 冻结窗口：仅对 **已发布且 start > now** 的任务计入稳定性成本（与场景 13「previous published future task」一致）。
- **度量而非魔术数**：求解结果与 diagnostics 输出 `stability_cost` 分量（分项与合计）；权重来自策略快照，单测可断言数值。
- **词典序 / 界限**：Phase 3（或等价）在 Phase 2 最优换产界（含 `phase2_feasible_tardiness_tolerance_mins` 容忍）之上最小化 `stability_cost`；禁止稳定性项在 Phase 1/2 中权重大到改变交期或换产主目标。
- **确定性测试 §10-13**：`tests/test_wave4_rolling_stability.py`（或扩展 `test_wave3_solver_correctness.py` 中独立用例）：
  - 构造：两台机、两笔未来订单，参考排程中订单 A 在机 M1、序 1；
  - 重排时若将 A 挪至 M2 且无交期收益，**高稳定性权重** → 解保持与参考一致（或 `stability_cost=0`）；
  - **低权重 / disabled** → 允许改机且 `stability_cost` 可度量 > 0。
- **policy_snapshot 登记**：`_policy_snapshot()` 含稳定性块；运行参数持久化，`policy_snapshot_stale` 对稳定性键敏感（与现 `solver_quality` 模式一致）。
- **稳定性成本模型（本 PR）**：分项累加 `machine_change_penalty`（每次机台偏离）+ `start_shift_penalty_per_min × |开工偏移分钟|`；`machine_change_penalty=0` 且 `start_shift_penalty_per_min=0` 时跳过 Phase 3，仅度量偏差。
- **文档治理**：本计划与 implementation 在 `document-status-governance.md` 登记为 `active`。

### Should

- **学习统计 schema 设计**（可实现于 `004_wave4_learned_stats.sql` 或文档化 DDL 草案）：
  - `rate_observations` / `setup_duration_observations`：`machine_id`, `recipe_version_id`, `observed_value`, `sample_count`, `confidence`, `source_type`, `recorded_at`；
  - 读取路径：仅当 `confidence ≥ 阈值` 且 `source_type=LEARNED` 时，API/导入可提供「建议速率」，**写回** `machine_recipe_capability.standard_rate_kg_h` 需显式人工或批作业，默认只读建议。
- **灵敏度基准**（`tests/test_wave4_sensitivity.py` 或 parametrize 挂接 Wave 3 场景）：

| 场景基线 | 扰动 | 通过阈值 |
| --- | --- | --- |
| §10-7 双机不同 recipe rate | `standard_rate_kg_h` ±10% 噪声（固定种子） | 仍选择高产能机台分配（机台 ID 不变） |
| §10-13 稳定性 | `machine_change_penalty` ∈ {0, 10⁴, 10⁶} | penalty=0 → `machine_change_count=1`；penalty=10⁶ → 保持参考机台（`tests/test_wave4_rolling_stability.py::test_sensitivity_machine_penalty_monotonic`） |
| §10-1 缺配方 | 稳定性 enabled | 仍 blocked，不因稳定性开而可行 |
| 全 Wave 3 回归子集 | 稳定性 disabled（默认） | 与 Wave 3 基线断言一致（零稳定性项） |

### Won't（本 Wave）

- MES 实绩自动灌入、OEE 闭环 UI。
- 72h 连续运行从 `publish_blocker` 自动升为硬 CP-SAT 约束。
- 工作台甘特图「抖动」可视化（可留 P2 产品项）。

## 阶段与文件触达

| 阶段 | 内容 | 主要文件 |
| --- | --- | --- |
| P0 | 计划评审 + implementation 清单 | `docs/plans/2026-12-02-wave4-*.md` |
| P1 | 策略模型 + DB 设置键（additive） | `src/database.py`（settings 读写）、`api/routers/schedule.py`（`_policy_snapshot`）、可选 `db/migrations/004_wave4_rolling_stability.sql` |
| P2 | 参考排程加载 | `src/database.py` 或 `src/solver_domain.py`（`load_reference_tasks(run_id)`）、`api/routers/schedule.py`（run 参数传入 APS） |
| P3 | CP-SAT Phase 3 / 稳定性变量 | `src/scheduler.py`（`_solve_phase` 扩展或 `_solve_phase_stability`）、`SchedulingResult` 稳定性字段 |
| P4 | 诊断与指标 | `src/diagnostics.py`（可选 `stability.reference_deviation`）、`solver_metrics` |
| P5 | 学习统计（Should） | `db/migrations/004_*`、adapter 只读、`docs/wave2-schema-design.md` 交叉引用（不改正文契约） |
| P6 | 测试 + 灵敏度 | `tests/test_wave4_rolling_stability.py`、`tests/test_wave4_sensitivity.py`、`tests/test_policy_settings.py` |
| P7 | 治理 | `docs/document-status-governance.md`、`scripts/validate_doc_status.py` |

## 验收标准

- [x] 默认配置（`rolling_stability.enabled=false`）下，Wave 3 求解回归子集行为与数值指标与当前主干一致（稳定性 cost 为 0 / 未计算）。
- [x] 启用稳定性且提供参考 run 时，`ScheduleResult` 含可复现的 `stability_metrics` 及分项。
- [x] §10 场景 13 单测绿色；高惩罚下不改已发布未来任务的机台分配（确定性种子）。
- [x] Phase 1/2 现有 pytest（`test_wave3_solver_correctness`、`test_policy_settings`）无意外回归。
- [x] Should：全灵敏度表（§10-7 速率噪声、§10-1 缺配方 × 稳定性）— `tests/test_wave4_sensitivity.py` + `test_wave4_rolling_stability.py::test_sensitivity_machine_penalty_monotonic`。
- [x] `python scripts/validate_doc_status.py` 无 ERROR。

## 测试命令

```powershell
# Wave 4 核心
python -m pytest tests/test_wave4_rolling_stability.py -q

# 灵敏度（Should）
python -m pytest tests/test_wave4_sensitivity.py -q

# Wave 3 回归（稳定性默认关闭）
python -m pytest tests/test_wave3_solver_correctness.py `
  tests/test_wave2_schema_adapters.py tests/test_wave2_r203_r208_adapters.py `
  tests/test_data_ingestion.py tests/test_snapshotting.py tests/test_setup_time.py `
  tests/test_policy_settings.py -q

python scripts/validate_doc_status.py
```

## 回滚

1. **配置回滚**：将 `rolling_stability.enabled=false`（或 revert 设置键迁移）；无需重跑历史 run。
2. **代码回滚**：revert Wave 4 PR；`scheduler.py` 恢复两阶段求解；API 忽略未知 `policy_snapshot` 键（向前兼容）。
3. **Schema**：`004_*` 为 additive；回滚代码后可保留空表。运维清理：`DROP TABLE` 观测表 + `DELETE FROM schedule_settings WHERE key LIKE 'rolling_%'`（仅维护窗口）。
4. **行为预期**：回滚后 §10-13 测试随 revert 移除或 skip；生产行为与 Wave 3 一致。

## 依赖与后续

- **依赖**：Wave 3 已发布 run 存储格式稳定（`schedule_results` / tasks JSON）；`locked_task` 语义不变。
- **后续 P2**：earliness / 机台均衡（审计 Level 6）、全 §10 十八场景覆盖率仪表盘。

## 建议 GitHub Issue 标题（稍后 Epic，勿在本任务创建）

```text
Epic: W4 Rolling optimization — stability, learned stats, sensitivity
W4-01: rolling_stability policy keys + policy_snapshot
W4-02: Load published reference schedule for stability baseline
W4-03: CP-SAT phase-3 lexicographic stability objective
W4-04: Diagnostics and solver_metrics for stability_cost breakdown
W4-05: Deterministic test audit §10 scenario 13 (published future task)
W4-06: Learned rate/setup observation tables (design + read path)
W4-07: Sensitivity benchmarks (stability weight, rate noise) on Wave 3 scenarios
W4-08: Document governance + validate_doc_status for Wave 4 plans
```