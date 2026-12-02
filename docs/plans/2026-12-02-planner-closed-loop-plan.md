# 计划员真实库闭环 — 三阶段目标计划

**生成日期**: 2026-12-02  
**状态**: active（Phase 1 已合并；Phase 2 实施中；Phase 3 为草案）  
**基准分支**: `main`（Wave 4 滚动稳定性已合入）  
**域审计**: [medical-blownfilm-domain-gap-audit.md](../medical-blownfilm-domain-gap-audit.md) §4 P1

## 总目标

把已合入的领域门禁与 Wave 4 滚动稳定性，变成计划员在真实 PostgreSQL 库上可日常查看、录入与验证的闭环；并分阶段补齐仍会误排的 P1（跳过已完成的 P1-02 计划稳定性）。

## 非目标（全阶段）

| 类别 | 说明 |
| --- | --- |
| P0 重开 | 不重开已关闭 P0 |
| 求解器替换 | 不替换 CP-SAT |
| 批号级 CP-SAT | 不在核内做 lot 级库存变量 |
| 监管误标 | 不把 72h 等工厂规则标成法规 |
| MES / 大改版 | 不做全量 MES；不做工作台全量重设计 |

## MoSCoW（跨阶段）

### Must

- 计划员在仪表盘 / 工作台看见 **缺配方、医疗牌号资质、发布阻断、稳定性偏移** 的结构化读模型。
- API 在现有 `/api/dashboard/summary`、`/api/schedule/diagnostics`、`/api/schedule/preplans/{id}` 上 **additive** 扩展，不破坏旧客户端。
- 学习速率观测 API 已存在；UI 明确 **采纳默认关闭**。
- Phase 3 真实库回归脚本读 `APS_DB_*` 环境变量，**不提交主机密码**。

### Should

- Phase 2 针对 audit §4 仍误排 P1 逐项设计与验收（recipe 生命周期、质量能力、同材 lot、模头可达、废料闭环）。
- Playwright 仅在可无远程库时追加断言；否则 pytest + `node --test` 足够。

### Could

- 工作台筛选「仅门禁阻断订单」快捷入口。

### Won't（本目标）

- 全量 UI 设计系统、CP-SAT 批号、MES 回写。

---

## Phase 1 — 读模型与工作台展示（本会话）

**状态**: merged（PR #28）

### 交付

- [x] `src/planner_read_model.py`：gate_blockers、publish_blockers、stability_deviations、stability_metrics、learned_rates 说明
- [x] Dashboard / Diagnostics / Preplan API 附加 `planner_insights`、`stability_metrics`
- [x] `Dashboard.jsx`、`ScheduleWorkbench.jsx` 表格展示阻断与 `stability.reference_deviation`
- [x] `tests/test_planner_read_model.py`、`dashboardViewModel.test.js`、`workbenchViewModel.test.js`
- [x] PR 合并 + CI 绿（PR #28）

### 验收

- `pytest tests/test_planner_read_model.py`
- `node --test web/src/pages/dashboardViewModel.test.js web/src/pages/workbenchViewModel.test.js`
- 真实库：有效 run 上 dashboard 出现门禁/稳定性区块（人工 smoke）

---

## Phase 2 — P1 误排审计与修复（下一会话）

**状态**: active

阅读 [medical-blownfilm-domain-gap-audit.md](../medical-blownfilm-domain-gap-audit.md) **§4** 后实施；**跳过 P1-02**（Wave 4 已完成）。

- [x] **P1-01** 配方 revision / 审批生命周期 — 商业医疗初筛与 `recipe_version_status` 快照
- [x] **P1-05** 模头更换可达性 — `die_supported_max_width` 硬门禁；不可达时不计 die_change setup
- [x] **P1-06** 机台 feature 字段强制执行（`machine_feature_capability` + corona）
- [x] **P1-07** 同牌号换产区分 lot change vs 同 running lot（`lot_change_time` 默认 45min）
- [x] **P1-08** 质量能力门禁（`quality_capability_req` / 机台 feature + `machine_recipe_eligible`）
- [x] **P1-10** 废料 / 毛需求与 screening 闭环（`apply_material_reservations` + 首单 scrap 估算）

每项：设计笔记 → 单测场景（对齐 audit §10 若有）→ API/诊断码 → 工作台可见。

### 验收（Phase 2 完成时）

- 上述 P1 子项有 pytest 覆盖且诊断码可在工作台看到
- 不回归 Wave 3/4 门禁基线

---

## Phase 3 — 可重复真实库回归（下一会话）

**状态**: draft

- [ ] `scripts/real_db_planner_regression.py`（或等价）：读 `APS_DB_HOST` / `APS_DB_NAME` / `APS_DB_USER` / `APS_DB_PASSWORD`，**禁止**硬编码生产主机
- [ ] 三类检查：缺配方阻断、排除牌号阻断、滚动稳定性偏移指标非静默丢失
- [ ] 文档写入 `docs/real_data_scheduling.md` 一节「计划员闭环回归」
- [ ] CI：默认 skip；`APS_RUN_REAL_DB_REGRESSION=1` 时可选 job

### 验收

- 本地 export env 后脚本 exit 0；仓库内无密码

---

## 验证命令（Phase 1）

```bash
pytest tests/test_planner_read_model.py
node --test web/src/pages/dashboardViewModel.test.js web/src/pages/workbenchViewModel.test.js
python scripts/validate_doc_status.py
```

## Playwright

本仓库 e2e 依赖已启动的 API 与 DB；**本次不新增 Playwright**（无默认无远程库 harness）。后续 Phase 3 可在 mock/fixture 下补断言。