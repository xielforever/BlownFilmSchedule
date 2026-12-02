# Wave 4 滚动优化 — 执行清单

**状态**: active  
**父计划**: [2026-12-02-wave4-rolling-optimization-plan.md](./2026-12-02-wave4-rolling-optimization-plan.md)  
**分支（建议）**: `wave4/rolling-stability`（自 `wave3/solver-correctness` 或 `main` 切出）

## 任务顺序

### P0 — 文档与设计

- [ ] 评审父计划 MoSCoW 与非目标
- [ ] 确认参考 run 数据源（`active published` vs 显式 `reference_run_id`）
- [ ] 将本文件与父计划在 `document-status-governance.md` 保持 `draft`

### P1 — 策略与快照

- [x] 定义 `ROLLING_STABILITY_DEFAULTS` 常量（权重、enabled=false）
- [x] `database` / settings API：读写 `rolling_stability_*` 键
- [x] `_policy_snapshot()` 增加 `rolling_stability` 块
- [x] `test_policy_settings`：快照含新键；stale 检测覆盖稳定性字段

### P2 — 参考排程适配

- [x] `load_reference_schedule_tasks(db, run_id | None)` → `List[ReferenceTask]`（order_id, machine_id, start_mins, sequence_index）
- [x] 过滤：仅 `published` + `start_mins > planning_anchor` + 非 locked 硬约束冲突
- [x] 排程 job 参数：`reference_run_id` 传入 `AdvancedMedicalAPS`

### P3 — 求解器 Phase 3

- [x] 扩展 `solve()`：Phase 2 成功后 optional Phase 3（`rolling_stability.enabled`）
- [x] 变量：机台分配偏差、开工偏移（分钟整数）、序列逆序数或 arc 差异
- [x] 约束：交期 ≤ Phase2 bound；换产 ≤ Phase2 setup + 容忍（与现 `phase2` 语义一致）
- [x] 目标：`Minimize(stability_cost)`；记录 `phase3_score`
- [x] 默认关闭时 **不** 进入 Phase 3（零行为变化）

### P4 — 结果与诊断

- [x] `ScheduleResult.stability_metrics`：`total`, `machine_change`, `start_shift`, `sequence_change`
- [x] 可选 diagnostic：`stability.reference_deviation`（informational）

### P5 — 学习统计（Should，可次 PR）

- [x] DDL 草案 `004_wave4_learned_stats.sql`（观测表 + 索引）
- [x] 插入 API / 批导入 stub；**无** 自动 UPDATE `machine_recipe_capability`
- [x] 文档：置信度门槛与 `source_type=LEARNED` 写回规则（`src/learned_stats.py` + `adopt_learned_rates`）

### P6 — 测试

- [x] `tests/test_wave4_rolling_stability.py` — §10 场景 13
- [ ] `tests/test_wave4_sensitivity.py` — 计划中的阈值表（§10-13 灵敏度已并入 rolling 测试）
- [x] 回归：`tests/test_wave3_solver_correctness.py`（稳定性关）

### P7 — 收尾

- [x] 更新父计划状态（实现完成后 → `active` / `verified` + 证据）
- [x] `python scripts/validate_doc_status.py`

## 验证（与父计划一致）

```powershell
python -m pytest tests/test_wave4_rolling_stability.py tests/test_wave4_sensitivity.py -q
python -m pytest tests/test_wave3_solver_correctness.py tests/test_policy_settings.py -q
python scripts/validate_doc_status.py
```

## 未完成即禁止宣称

- 「工业基准 v2」全 §10 十八场景 — 仍缺部分场景与 UI
- Wave 4 全 Should（学习统计写回、全灵敏度表）— 可分期 PR