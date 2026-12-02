# GitHub Issues — Wave 2 / Wave 3（Industrial Benchmark v2）

**生成日期**: 2026-12-02  
**状态**: 已在 GitHub 创建 — [Epic #2](https://github.com/xielforever/BlownFilmSchedule/issues/2)（子 Issue [#3](https://github.com/xielforever/BlownFilmSchedule/issues/3)–[#18](https://github.com/xielforever/BlownFilmSchedule/issues/18)、[#19](https://github.com/xielforever/BlownFilmSchedule/issues/19)）。**W2-R201 → #19**（`create_wave_issues.py` 解析 Wave 2 首段 `###` 时漏掉 W2-R201，由 `scripts/create_w2_r201.py` 补建）。  
**建议标签**: `domain-p0`, `wave-2`, `wave-3`, `epic`  
**建议 Milestone**: `Wave 2 — Domain Model / Schema`、`Wave 3 — Solver Correctness`

---

## Epic（可选）

**标题**: `[Epic] Domain Wave 2–3 — Industrial Benchmark v2`

**标签**: `epic`, `domain-p0`

**正文**:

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

## Wave 2 Issues

### W2-R201 — 原料资质与溯源主数据（P0-01 / P1-09）

**标题**: `W2-R201 原料牌号资质与溯源字段（替换供应商名推断前置）`

**标签**: `wave-2`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-01**: `src/database.py::_save_raw_materials()` 用供应商/牌号文本推断 `material_category`（如含 Borealis → MEDICAL_HIGH），与官方牌号医疗适用性不一致。
- **P1-09**: 溯源 `source_type/source_id/revision` 未进入 Schema 一等公民。
- 审计 §9.2 第 1、2 项；§6 Crosswalk「Medical material eligibility / Provenance」。

#### 范围

| 分类 | 内容 |
| --- | --- |
| **Must** | `raw_materials` 扩展资质列 + `material_grade_qualification` 表；迁移脚本；`v_raw_materials_legacy` 兼容视图；停止**新写入**基于供应商名的 category 推断（适配层可读旧列） |
| **Should** | 与 `docs/medical-blownfilm-official-source-registry.md` 的 `source_id` 对齐种子数据 |
| **Won't** | Wave 3 求解器门禁逻辑（属 W3-S302）；Excel 全字段强制校验 |

#### 技术要点

- **表/字段**: 见 `docs/wave2-schema-design.md` §2.1
- **API**: 原料 CRUD 响应增加 `plantQualificationStatus`、`sourceId`（可选，保持旧 `materialCategory` 只读）
- **代码触点**: `database.py::_save_raw_materials`、导入管道；**暂不**改 `scheduler.py`

#### 验收标准

- [ ] Migration 在现有库应用成功，旧 `material_category` 值保留
- [ ] 至少 3 个审计/registry 牌号以显式 `plant_qualification_status` 入库（含 `EXCLUDED_MEDICAL` 样例）
- [ ] 新导入路径不再根据 supplier 字符串改写 category
- [ ] 单元/集成测试：资质行 CRUD + 视图查询

#### 依赖关系

- 无（Wave 2 起点之一）
- **被依赖**: W3-S302（Borealis 推断替换）

#### 估计复杂度

**M**

---

### W2-R202 — 配方版本 RecipeVersion + RecipeLayer + ratio_pct 端到端（P0-03 / P1-01）

**标题**: `W2-R202 配方版本与层级比例 DB→模型→快照贯通`

**标签**: `wave-2`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-03**: `recipes.ratio_pct` 存在但未进入 `_load_recipes_map()`、`ProductionOrderModel` 仅 `List[str]`。
- **P1-01**: 缺 `recipe_version_id`、RELEASED/RETIRED 生命周期。
- 审计 §9.2 第 3 项；§6「Recipe ratio」。

#### 范围

| 分类 | 内容 |
| --- | --- |
| **Must** | `recipe_versions`、`recipe_layers`；从 `recipes` 一次性迁移；`ratio_pct` 写入/读出；`snapshotting.PROCESS_FIELDS` 含 version 键；`production_orders.recipe_version_id` 可空列 |
| **Should** | Excel `_parse_recipes` / `_save_recipes` 支持比例列；API 可选 `recipeLayers[]` |
| **Won't** | 求解器用料量计算（W3）；删除 legacy `recipes` 表 |

#### 技术要点

- **表**: §2.2；**视图**: `v_recipes_flat`
- **模型**: `ProductionOrderModel` 扩展层结构或并行 DTO（保持 `recipe_materials` 向后兼容）
- **快照**: 已含 `ratio_pct`，扩展 `recipe_version_id`

#### 验收标准

- [ ] DB 加载订单时层比例与 `recipe_layers.ratio_pct` 一致（集成测试）
- [ ] 流程快照 JSON 含 `recipe_version_id` + 每层 `ratio_pct`
- [ ] 现有 API 消费者仅读 `recipeMaterialsSequence` 时行为不变
- [ ] RELEASED 版本唯一性策略文档化并测试

#### 依赖关系

- 建议先于 W2-R203（`machine_recipe_capability` FK）
- **被依赖**: W3-S301、W3-S304、W3-S305、W3-S306、W3-S307

#### 估计复杂度

**L**

---

### W2-R203 — machine_recipe_capability / standard_rate（P0-04）

**标题**: `W2-R203 机台×配方标准产能表与加载适配`

**标签**: `wave-2`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-04**: `BlownFilmMachineModel.calculate_duration()` 仅用 `hourly_output_kg` 常数。
- 审计 §9.2 第 5 项；目标 `machine_recipe_capability.standard_rate_kg_h`。

#### 范围

| 分类 | 内容 |
| --- | --- |
| **Must** | `machine_recipe_capability` 表 + 加载到内存结构（新字段或 sidecar map）；无匹配行时文档化 fallback 至 `hourly_output_kg`（W2 不改变 duration 公式） |
| **Should** | 种子数据覆盖至少 2 机台 × 2 配方版本不同 `standard_rate_kg_h` |
| **Won't** | `scheduler.py` 使用新速率（W3-S304） |

#### 技术要点

- **FK**: `machine_id`, `recipe_version_id`
- **API**: 机台详情可选返回 `recipeCapabilities[]`

#### 验收标准

- [ ] CRUD + 唯一约束 `(machine_id, recipe_version_id, valid_from)` 测试
- [ ] `_load_machines` 或等价路径可在内存中解析 capability map
- [ ] 无 capability 行时 fallback 路径有单测

#### 依赖关系

- **阻塞**: W2-R202（`recipe_version_id`）
- **被依赖**: W3-S304

#### 估计复杂度

**M**

---

### W2-R204 — 机台多维能力（工艺路线/电晕/材料族）（P0-06）

**标题**: `W2-R204 机台工艺路线与材料/功能能力 Schema`

**标签**: `wave-2`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-06**: `evaluate_machine_fit()` 仅 cleanroom/width/thickness/层数；无 process route、corona、聚合物族。
- 审计 §6「Process route / Material family capability」。

#### 范围

| 分类 | 内容 |
| --- | --- |
| **Must** | `machines.process_route`, `corona_capable`；`machine_material_capability`；可选 `machine_extruder_lane_capability` |
| **Should** | `medical_release_status` 或等价监管资格列 |
| **Won't** | 硬 eligibility 接入求解器（W3-S303） |

#### 技术要点

- 枚举: `UPWARD_AIR`, `DOWNWARD_WATER_QUENCH`
- 快照: `MACHINE_CAPABILITY_FIELDS` 草案列入本 Issue PR（完整 registry 在 W2-R208）

#### 验收标准

- [ ] Migration + 种子机台区分向上空气冷 vs 水淬（至少 1 对）
- [ ] 数据加载后机台模型可访问新字段（即使 `can_produce` 尚未使用）
- [ ] API/Excel 导入可选手段，缺省 `UNKNOWN` / `false`

#### 依赖关系

- 可与 W2-R201 并行
- **被依赖**: W3-S303

#### 估计复杂度

**M**

---

### W2-R205 — 卫生/清场类与 order_class 分离 + GMP 矩阵重设计（P0-08）

**标题**: `W2-R205 清场矩阵改键 hygiene 类（与 URGENT/NORMAL 脱钩）`

**标签**: `wave-2`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-08**: `gmp_clearance_matrix` 以 `from_order_class/to_order_class` 为键，与 GMP 卫生风险语义不符。
- 审计 §9.2 第 6 项。

#### 范围

| 分类 | 内容 |
| --- | --- |
| **Must** | 订单列 `hygiene_change_class` 等；新表 `cleaning_clearance_matrix`；保留旧表 + feature flag 读表选择（默认仍读旧表至 W3） |
| **Should** | 从现有矩阵推导初始 hygiene 映射的迁移说明 |
| **Won't** | `SetupCalculator` 默认切换新矩阵（避免无数据时行为漂移，可在 W3 专 Issue 子任务开启） |

#### 技术要点

- `order_class` 仍仅表示优先级
- 配置: `schedule_settings` 或 `plant_rule_provenance` 标记矩阵来源

#### 验收标准

- [ ] 新矩阵 CRUD；订单可存 hygiene 类
- [ ] 旧 `gmp_clearance_matrix` 只读兼容
- [ ] 文档说明工厂批准的 taxonomy 示例

#### 依赖关系

- 无硬依赖；与 W2-R207 溯源可协同
- **被依赖**: W3 清场相关场景（§10 case 17 部分）

#### 估计复杂度

**M**

---

### W2-R206 — 原料批次与预留模型基础（P0-05 基础）

**标题**: `W2-R206 库存批次状态扩展与 material_reservations 表`

**标签**: `wave-2`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-05**: 求解器仅 `material_available_mins`；`material_inventory` 未参与数量平衡。
- 审计 §9.2 第 7 项；目标 lot 状态与预留服务。

#### 范围

| 分类 | 内容 |
| --- | --- |
| **Must** | `material_inventory.status` 扩展医疗 lot 状态；`material_reservations` 表；预留 CRUD API（无求解器调用） |
| **Should** | 与 `ratio_pct` 字段联调接口契约（ gross demand 计算输入类型） |
| **Won't** | CP-SAT 内 lot 分配；pre-solve 流水线（W3-S305） |

#### 技术要点

- 状态: `RELEASED`, `QC_HOLD`, `QUARANTINE`, `REJECTED`, `TECHNICAL_TRIAL_ONLY`, `EXPIRED`
- `reservation` 关联 `order_id`, `schedule_run_id` 可选

#### 验收标准

- [ ] 状态 CHECK 约束 migration 不破坏现有 `IN_STOCK` 行
- [ ] 预留创建/释放 API 单测
- [ ] 短缺证据结构（JSON schema）在 Issue/附录中冻结供 W3 使用

#### 依赖关系

- **阻塞**: W2-R202（比例用于需求估算契约）
- **被依赖**: W3-S305

#### 估计复杂度

**M**

---

### W2-R207 — 工厂规则溯源（72h / 周消毒）（P0-09 元数据）

**标题**: `W2-R207 连续运行与周消毒规则的 plant_rule_provenance`

**标签**: `wave-2`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-09**: `config.py` / `schedule_settings` 将 72h、90min 清场、周消毒表述为合规控制，但无工厂 SOP 证据。
- 审计 §12：值应标记为 `SIMULATED` / `PLANT_SOP`，`regulatory_claim=false` 直至有依据。

#### 范围

| 分类 | 内容 |
| --- | --- |
| **Must** | `plant_rule_provenance` 表；为 `continuous_run_limit_mins`、`mandatory_cleaning_duration_minutes`、`weekly_disinfection_*` 写入种子元数据；UI/API 只读展示（可选） |
| **Should** | `schedule_settings` 行与 `rule_key` 双向引用文档 |
| **Won't** | 改变现网 4320 分钟行为或关闭周消毒（避免 W2 行为风险） |

#### 技术要点

- `source_type` 枚举；`regulatory_claim` 布尔
- 不改 `scheduler.py` publish blocker 逻辑

#### 验收标准

- [ ] 三条核心规则均有 `plant_rule_provenance` 行且 `regulatory_claim=false`（当前缺 SOP 时）
- [ ] 管理 API 或 SQL 查询可列出 rule → source
- [ ] 审计 §10 case 17 所需元数据字段齐全

#### 依赖关系

- 可与 W2-R205 并行
- **被依赖**: W3-S308（基准场景 17）

#### 估计复杂度

**S**

---

### W2-R208 — 快照字段登记扩展设计（P0-10）

**标题**: `W2-R208 求解相关字段快照登记与 registry 设计`

**标签**: `wave-2`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-10**: `ORDER_SNAPSHOT_FIELDS` 缺 `corona_req`, `core_size_inch`, `customer_class` 等；草稿可 stale 未检出。
- `snapshotting.py` 当前常量见仓库。

#### 范围

| 分类 | 内容 |
| --- | --- |
| **Must** | `snapshot_field_registry` 表或等效 JSON 制品；扩展 `ORDER_*` / `MACHINE_*` / `PROCESS_*` 清单；`registry_version`  bump 策略 |
| **Should** | 实现 `stable_hash` 纳入新字段（feature flag 关闭时与 W1 hash 一致） |
| **Won't** | 全部 stale 校验逻辑（W3-S307） |

#### 技术要点

- `affects_dimensions`: eligibility | duration | setup | material | objective | lock
- 订单 `recipe_version_id` 纳入 PROCESS/ORDER 维度

#### 验收标准

- [ ] Registry 文档列出每个求解相关字段及维度
- [ ] 单测：flag off 时订单快照 hash 与基线一致；flag on 时 corona 变更改变 hash
- [ ] 与 W2-R202/R204 新增字段无遗漏交叉审查表

#### 依赖关系

- **软依赖**: W2-R202、W2-R204（字段清单完整）
- **被依赖**: W3-S307

#### 估计复杂度

**M**

---

## Wave 3 Issues（顺序同审计 §9.3）

### W3-S301 — 移除 missing recipe 合成回退（P0-02）

**标题**: `W3-S301 移除 Standard_Med_LDPE 回退并硬阻断 missing_recipe`

**标签**: `wave-3`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-02**: `database.py` / `data_ingestion.py` 中 `recipes_map.get(..., ["Standard_Med_LDPE"])`；`order_screening` 可被非空假配方绕过。
- 审计 §9.3 第 1 项；§10 case 1。

#### Wave 2 阻塞项

- **W2-R202**（必须有可判定 MISSING 的配方版本/层数据模型）

#### 范围

| 分类 | 内容 |
| --- | --- |
| **Must** | 删除一切生产路径合成回退；`recipe_status=MISSING` → `blocked` / `missing_recipe` |
| **Should** | 诊断消息含 `product_type`、期望 `recipe_version_id` |
| **Won't** | 自动创建占位配方 |

#### 技术要点

- 触点: `database.py` ~1033, `data_ingestion.py` ~180, `order_screening.py`
- KPI: 无订单在缺配方时被排程

#### 验收标准

- [ ] §10 case 1 自动化通过
- [ ] 回归：有效配方订单仍可 screened eligible
- [ ] Excel/DB 导入缺配方行进入 `rejected` 或 blocked bucket

#### 依赖关系

- **阻塞**: W2-R202

#### 估计复杂度

**S**

---

### W3-S302 — 用资质门禁替换供应商名医疗推断（P0-01）

**标题**: `W3-S302 求解/筛选以 plant_qualification_status 替代文本推断`

**标签**: `wave-3`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-01** 求解规则：商业医疗订单不得使用 `EXCLUDED_MEDICAL` / `UNKNOWN`；`TECHNICAL_TRIAL_ONLY` 仅验证场景。
- 审计 §9.3 第 2 项；§10 cases 2–3。

#### Wave 2 阻塞项

- **W2-R201**

#### 范围

| Must | eligibility / order_screening 读取资质；移除运行时推断 |
| Should | trial 场景 feature flag |
| Won't | QMS 审批工作流 UI |

#### 技术要点

- 与 `raw_materials` / `material_grade_qualification` JOIN
- 诊断码如 `medical_grade_excluded`, `grade_unknown`

#### 验收标准

- [ ] §10 cases 2–3 通过
- [ ] 无代码路径根据 supplier 子串设 category
- [ ] 发布前 hard constraint violations = 0

#### 依赖关系

- **阻塞**: W2-R201

#### 估计复杂度

**M**

---

### W3-S303 — 新 eligibility 门禁（P0-06）

**标题**: `W3-S303 工艺路线/电晕/材料族硬门禁接入 evaluate_machine_fit`

**标签**: `wave-3`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-06**；§9.3 第 3 项；§10 cases 4、14、16。

#### Wave 2 阻塞项

- **W2-R204**

#### 范围

| Must | process_route、corona_capable、polymer_family 交集硬过滤；诊断细化 |
| Should | 挤塑层位材料能力（若 W2-R204 已建 lane 表） |
| Won't | 质量协议 OTR/WVTR 细测（P1-08） |

#### 验收标准

- [ ] 水淬 PP 订单在向上空气线 blocked（case 4）
- [ ] 需电晕产品无上电晕能力机台 blocked（case 16）
- [ ] cleanroom 既有逻辑保留（case 14）

#### 依赖关系

- **阻塞**: W2-R204

#### 估计复杂度

**M**

---

### W3-S304 — 机台×配方 duration（P0-04）

**标题**: `W3-S304 duration_cache 使用 machine_recipe standard_rate`

**标签**: `wave-3`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-04**；§9.3 第 4 项；§10 case 7。

#### Wave 2 阻塞项

- **W2-R203**, **W2-R202**

#### 范围

| Must | `run_minutes = ceil(qty / standard_rate_kg_h * 60)`；无 capability 时显式 warning 或可配置 block |
| Won't | MES 学习率分布（P2） |

#### 验收标准

- [ ] 同量同产品在两机不同速率下 duration 不同且影响机台选择（case 7）
- [ ] `scheduler.py` duration_cache 单测覆盖

#### 依赖关系

- **阻塞**: W2-R203, W2-R202

#### 估计复杂度

**M**

---

### W3-S305 — 3↔5 层换产 setup（P0-07）

**标题**: `W3-S305 层数过渡 setup 覆盖未匹配挤出层`

**标签**: `wave-3`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-07**: `SetupCalculator` 使用 `min(len(m_from), len(m_to))` 截断。
- §9.3 第 5 项；§10 cases 5–6。

#### Wave 2 阻塞项

- **W2-R202**（ extruder_position / 层索引规范化）

#### 范围

| Must | 按最大相关挤出位比较 EMPTY↔MATERIAL；3→5、5→3 回归用例 |
| Should | scrap 加法规则与并行 max 清场时间保留 |
| Won't | 全物理 purge 模型 |

#### 验收标准

- [ ] cases 5–6 自动化通过
- [ ] 不改变同层数仅换料基准 setup 回归集

#### 依赖关系

- **阻塞**: W2-R202

#### 估计复杂度

**M**

---

### W3-S306 — 物料毛需求与 pre-solve 预留（P0-05）

**标题**: `W3-S306 比例→毛需求→预留→最早可开工时间`

**标签**: `wave-3`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-05**；§9.3 第 6 项；§10 cases 8–10；P1-10 闭环前移至 pre-solve。

#### Wave 2 阻塞项

- **W2-R206**, **W2-R202**

#### 范围

| Must | gross demand；released stock；inbound；reservation；`earliest feasible` → solver；短缺证据 |
| Should | QC_HOLD lot 不可用（case 9） |
| Won't | CP-SAT 内 lot 变量 |

#### 验收标准

- [ ] 两订单竞争不足库存不能同时 feasible（case 8）
- [ ] 到货时间传播（case 10）
- [ ] 仅 `material_available_mins` 不透明阻断 → 有 grade 级 shortage 明细

#### 依赖关系

- **阻塞**: W2-R206, W2-R202

#### 估计复杂度

**L**

---

### W3-S307 — 快照覆盖与 stale 校验（P0-10）

**标题**: `W3-S307 快照/hash 覆盖全部求解相关字段并 stale 阻断`

**标签**: `wave-3`, `domain-p0`

**正文**:

#### 背景与审计引用

- **P0-10**；§9.3 第 7 项；§10 case 15。

#### Wave 2 阻塞项

- **W2-R208**（及 W2-R202/R204 字段落地）

#### 范围

| Must | 启用 registry 全量字段；草稿 rerun stale 检测；配方修订变更触发 stale（case 15） |
| Should | publish blocker 与 diagnostic 联动 |
| Won't | 非求解字段全部入 hash |

#### 验收标准

- [ ] 修改 `corona_req` / `customer_class` / `recipe_version` 后 stale
- [ ] §11 快照条款可满足

#### 依赖关系

- **阻塞**: W2-R208

#### 估计复杂度

**M**

---

### W3-S308 — 诊断与发布阻断扩展（审计 §9.3 #8）

**标题**: `W3-S308 新 domain blocker 诊断与 publish 治理对齐`

**标签**: `wave-3`, `domain-p0`

**正文**:

#### 背景与审计引用

- 审计 §9.3 第 8 项「new diagnostics and publish blockers」；§10 case 18。

#### Wave 2 阻塞项

- 依赖 W3-S301～S307 产生的 blocker 码表（**软阻塞**: 可与 S301–S307 同里程碑并行收尾）

#### 范围

| Must | 统一 diagnostic 枚举；不可发布场景含精确 blocker；case 18 |
| Should | screening_prohibited 列表更新 |
| Won't | 新 UI 大屏 |

#### 验收标准

- [ ] 每种 P0 失败模式有稳定 diagnostic code
- [ ] publish 路径对 prohibited override 一致

#### 依赖关系

- **阻塞**: W3-S301, W3-S302, W3-S303, W3-S304, W3-S305, W3-S306, W3-S307（逻辑全集）

#### 估计复杂度

**M**

---

### W3-S309 — 确定性基准场景包（§10，Wave 3.5）

**标题**: `W3-S309 工业基准确定性场景包与回归套件`

**标签**: `wave-3`, `domain-p0`

**正文**:

#### 背景与审计引用

- 审计 §10 共 18 类确定性用例；§11 要求除负载测试外含 domain cases。

#### Wave 2 阻塞项

- 无单独 Schema 阻塞；**功能阻塞**: 对应 P0 的 W3-S301～S308 中各 case 的实现 Issue

#### 范围

| Must | 数据集/fixture + 自动化测试映射 cases 1–18（可分阶段标记 xfail 直至前置 W3 完成） |
| Should | CI job `benchmark-domain-v2` |
| Won't | 随机大规模负载生成（Wave 4） |

#### 验收标准

- [ ] 清单表：case → 测试文件 → 状态
- [ ] P0 关闭时 cases 1–17 全绿（case 13 稳定性可 Wave 4 xfail 并文档化）

#### 依赖关系

- **阻塞**: W3-S301～S308（逐项解除 xfail）

#### 估计复杂度

**L**

---

## 依赖 DAG（Mermaid）

```mermaid
flowchart TD
    EPIC[Epic Wave 2-3]

    W2R201[W2-R201 资质溯源]
    W2R202[W2-R202 配方版本]
    W2R203[W2-R203 机台×配方产能]
    W2R204[W2-R204 机台能力]
    W2R205[W2-R205 清场矩阵]
    W2R206[W2-R206 批次预留]
    W2R207[W2-R207 规则溯源]
    W2R208[W2-R208 快照登记]

    W3S301[W3-S301 无配方回退]
    W3S302[W3-S302 资质门禁]
    W3S303[W3-S303 eligibility]
    W3S304[W3-S304 duration]
    W3S305[W3-S305 层换产]
    W3S306[W3-S306 物料预留]
    W3S307[W3-S307 快照 stale]
    W3S308[W3-S308 诊断]
    W3S309[W3-S309 基准包]

    EPIC --> W2R201 & W2R202 & W2R204 & W2R205 & W2R207

    W2R202 --> W2R203
    W2R202 --> W2R206
    W2R202 --> W2R208
    W2R204 --> W2R208

    W2R202 --> W3S301
    W2R201 --> W3S302
    W2R204 --> W3S303
    W2R202 & W2R203 --> W3S304
    W2R202 --> W3S305
    W2R202 & W2R206 --> W3S306
    W2R208 --> W3S307

    W3S301 & W3S302 & W3S303 & W3S304 & W3S305 & W3S306 & W3S307 --> W3S308
    W3S301 & W3S302 & W3S303 & W3S304 & W3S305 & W3S306 & W3S307 & W3S308 --> W3S309
```

---

## Issue 索引

| ID | 标题 | 波次 | 复杂度 |
| --- | --- | --- | --- |
| Epic | Domain Wave 2–3 — Industrial Benchmark v2 | — | L |
| W2-R201 | 原料牌号资质与溯源 | W2 | M |
| W2-R202 | 配方版本与 ratio 贯通 | W2 | L |
| W2-R203 | machine_recipe_capability | W2 | M |
| W2-R204 | 机台多维能力 Schema | W2 | M |
| W2-R205 | hygiene 清场矩阵 | W2 | M |
| W2-R206 | 批次与预留基础 | W2 | M |
| W2-R207 | plant_rule_provenance | W2 | S |
| W2-R208 | 快照 registry 设计 | W2 | M |
| W3-S301 | 移除 LDPE 回退 | W3 | S |
| W3-S302 | 资质门禁 | W3 | M |
| W3-S303 | eligibility | W3 | M |
| W3-S304 | duration | W3 | M |
| W3-S305 | 3↔5 setup | W3 | M |
| W3-S306 | 物料 pre-solve | W3 | L |
| W3-S307 | snapshot stale | W3 | M |
| W3-S308 | 诊断扩展 | W3 | M |
| W3-S309 | 基准场景包 | W3.5 | L |

**文件路径（本地交付）**:

- `docs/github-issues-wave2-wave3.md`（本文件）
- `docs/wave2-schema-design.md`（DDL 草案）