### 背景与审计引用

- 审计文档 `docs/medical-blownfilm-domain-gap-audit.md` §9、§11：Wave 2 完成主数据/Schema，Wave 3 修正求解器语义，使工业医疗吹膜基准可验收。
- §6 Crosswalk：当前主要风险为**领域语义未从主数据贯穿至 CP-SAT**。

### 范围

| 分类 | 内容 |
| --- | --- |
| **Must** | 关闭全部 P0 发现（P0-01～P0-10）；保留 CP-SAT 架构与发布治理 |
| **Should** | P1 配方生命周期、溯源一等公民（与 W2 子 Issue 对齐） |
| **Won't** | 印刷/制袋/物流链扩展（§7 Out of scope）；Wave 4 滚动优化 |

### 技术要点

- Wave 2：`docs/wave2-schema-design.md` _additive migrations + 兼容视图/适配器_
- Wave 3：按 §9.3 固定顺序改 eligibility、duration、setup、material pre-solve、snapshot

### 验收标准

- [ ] §11「Industrial Benchmark v2」清单全部可勾选
- [ ] §10 确定性基准场景包有对应自动化用例（Wave 3.5）
- [ ] 所有 Wave 3 Issue 标明 Wave 2 阻塞项且已解除

### 依赖关系

- 阻塞：Wave 1 审计文档（已完成）
- 子 Issue：W2-R201～W2-R208、W3-S301～W3-S308

### 估计复杂度

**L**（跨多迭代；Epic 本身不编码）

---

### GitHub 子 Issue 索引

- **W2-R201**: #19 — W2-R201 原料牌号资质与溯源字段（替换供应商名推断前置）
- Epic 跟踪: #2

- **W2-R202**: #3 — W2-R202 配方版本与层级比例 DB→模型→快照贯通
- **W2-R203**: #4 — W2-R203 机台×配方标准产能表与加载适配
- **W2-R204**: #5 — W2-R204 机台工艺路线与材料/功能能力 Schema
- **W2-R205**: #6 — W2-R205 清场矩阵改键 hygiene 类（与 URGENT/NORMAL 脱钩）
- **W2-R206**: #7 — W2-R206 库存批次状态扩展与 material_reservations 表
- **W2-R207**: #8 — W2-R207 连续运行与周消毒规则的 plant_rule_provenance
- **W2-R208**: #9 — W2-R208 求解相关字段快照登记与 registry 设计
- **W3-S301**: #10 — W3-S301 移除 Standard_Med_LDPE 回退并硬阻断 missing_recipe
- **W3-S302**: #11 — W3-S302 求解/筛选以 plant_qualification_status 替代文本推断
- **W3-S303**: #12 — W3-S303 工艺路线/电晕/材料族硬门禁接入 evaluate_machine_fit
- **W3-S304**: #13 — W3-S304 duration_cache 使用 machine_recipe standard_rate
- **W3-S305**: #14 — W3-S305 层数过渡 setup 覆盖未匹配挤出层
- **W3-S306**: #15 — W3-S306 比例→毛需求→预留→最早可开工时间
- **W3-S307**: #16 — W3-S307 快照/hash 覆盖全部求解相关字段并 stale 阻断
- **W3-S308**: #17 — W3-S308 新 domain blocker 诊断与 publish 治理对齐
- **W3-S309**: #18 — W3-S309 工业基准确定性场景包与回归套件

