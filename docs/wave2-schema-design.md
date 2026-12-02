# Wave 2 — 领域 Schema 设计草案（Additive Migrations）

**状态**: draft  
**基准**: `db/init_schema.sql`、`docs/medical-blownfilm-domain-gap-audit.md` §6、§9.2  
**原则**: 仅加表/列/视图；保留现有 API 字段语义；通过 compatibility view + adapter 层过渡。

## 1. 设计总览

```text
raw_materials (+ qualification / provenance)
     │
     ├── material_grade_qualification (plant scope, validity)
     └── material_inventory (+ lot release states)

products
     └── recipe_versions
              └── recipe_layers (ratio_pct, extruder_position)

machines (+ process_route, feature flags)
     ├── machine_process_capability
     ├── machine_material_capability
     ├── machine_feature_capability
     └── machine_recipe_capability (standard_rate_kg_h)

gmp_clearance_matrix → hygiene_change_class 维度（新表或并行表）
plant_rule_provenance (72h / weekly sanitation 等)

order / schedule: recipe_version_id FK（可选列，W2 可 NULL）
material_reservations (pre-solve，W2 仅 schema)
```

## 2. DDL Sketch（PostgreSQL）

> 实施时拆为 `db/migrations/002_wave2_*.sql`；以下为逻辑合一稿，非直接执行脚本。

### 2.1 溯源与主数据资质（P0-01 / P1-09）

```sql
-- raw_materials 扩展（保持 material_grade PK）
ALTER TABLE raw_materials
    ADD COLUMN IF NOT EXISTS polymer_family        VARCHAR(40),
    ADD COLUMN IF NOT EXISTS manufacturer          VARCHAR(100),
    ADD COLUMN IF NOT EXISTS commercial_grade      VARCHAR(80),
    ADD COLUMN IF NOT EXISTS manufacturer_application_status VARCHAR(40),
    ADD COLUMN IF NOT EXISTS plant_qualification_status VARCHAR(30)
        CHECK (plant_qualification_status IN (
            'APPROVED','CONDITIONAL','TECHNICAL_TRIAL_ONLY',
            'EXCLUDED_MEDICAL','UNKNOWN'
        )),
    ADD COLUMN IF NOT EXISTS qualification_scope   TEXT,
    ADD COLUMN IF NOT EXISTS source_type           VARCHAR(30),
    ADD COLUMN IF NOT EXISTS source_id             VARCHAR(100),
    ADD COLUMN IF NOT EXISTS source_revision       VARCHAR(40),
    ADD COLUMN IF NOT EXISTS valid_from            DATE,
    ADD COLUMN IF NOT EXISTS valid_to              DATE;

-- 可选：多工厂/多范围资质行
CREATE TABLE IF NOT EXISTS material_grade_qualification (
    id                          SERIAL PRIMARY KEY,
    material_grade              VARCHAR(50) NOT NULL REFERENCES raw_materials(material_grade),
    qualification_scope         TEXT,
    plant_qualification_status  VARCHAR(30) NOT NULL,
    source_type                 VARCHAR(30),
    source_id                   VARCHAR(100),
    source_revision             VARCHAR(40),
    valid_from                  DATE,
    valid_to                    DATE,
    approved_by                 VARCHAR(50),
    approved_at                 TIMESTAMPTZ,
    UNIQUE (material_grade, qualification_scope, valid_from)
);

-- 兼容视图：继续向旧消费方暴露 material_category（只读派生，逐步废弃）
CREATE OR REPLACE VIEW v_raw_materials_legacy AS
SELECT
    material_grade,
    material_name,
    supplier,
    COALESCE(
        CASE plant_qualification_status
            WHEN 'EXCLUDED_MEDICAL' THEN 'PACKAGING'
            WHEN 'TECHNICAL_TRIAL_ONLY' THEN 'SPECIAL'
            ELSE material_category
        END,
        material_category
    ) AS material_category,
    melt_index,
    density,
    is_special,
    scrap_per_layer_kg
FROM raw_materials;
```

### 2.2 配方版本与层级（P0-03 / P1-01）

```sql
CREATE TABLE IF NOT EXISTS recipe_versions (
    recipe_version_id   VARCHAR(40) PRIMARY KEY,
    product_type        VARCHAR(50) NOT NULL REFERENCES products(product_type),
    revision            VARCHAR(20) NOT NULL,
    process_route       VARCHAR(40),
    layer_count         INTEGER NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
        CHECK (status IN ('DRAFT','VALIDATED','RELEASED','RETIRED')),
    valid_from          TIMESTAMPTZ,
    valid_to            TIMESTAMPTZ,
    approved_by         VARCHAR(50),
    approved_at         TIMESTAMPTZ,
    change_reason       TEXT,
    source_type         VARCHAR(30),
    source_id           VARCHAR(100),
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (product_type, revision)
);

CREATE TABLE IF NOT EXISTS recipe_layers (
    id                  SERIAL PRIMARY KEY,
    recipe_version_id   VARCHAR(40) NOT NULL REFERENCES recipe_versions(recipe_version_id),
    layer_index         INTEGER NOT NULL,
    extruder_position   INTEGER,
    layer_name          VARCHAR(20),
    material_grade      VARCHAR(50) NOT NULL REFERENCES raw_materials(material_grade),
    ratio_pct           NUMERIC(5,2),
    target_layer_thickness_um INTEGER,
    UNIQUE (recipe_version_id, layer_index)
);

-- 迁移：自 recipes 表填充 RELEASED 版本（一次性数据脚本，非 DDL）
-- 保留 recipes 表至 W3 完成后 deprecate

CREATE OR REPLACE VIEW v_recipes_flat AS
SELECT
    rv.product_type,
    rl.layer_index,
    rl.layer_name AS layer,
    rl.material_grade,
    rl.ratio_pct,
    rv.recipe_version_id,
    rv.status AS recipe_version_status
FROM recipe_versions rv
JOIN recipe_layers rl ON rl.recipe_version_id = rv.recipe_version_id
WHERE rv.status = 'RELEASED'
  AND (rv.valid_to IS NULL OR rv.valid_to > NOW());

ALTER TABLE production_orders
    ADD COLUMN IF NOT EXISTS recipe_version_id VARCHAR(40)
        REFERENCES recipe_versions(recipe_version_id);
```

**Adapter 要点**（`src/database.py`）：

- `_load_recipes_map()` → 改读 `v_recipes_flat` 或返回 `List[RecipeLayerDTO]`；
- `_save_recipes()` → 写 `recipe_versions` + `recipe_layers`，含 `ratio_pct`；
- Excel 路径同步扩展列映射。

**Model 要点**（`src/models.py`）：

- `ProductionOrderModel` 增加可选 `recipe_layers: List[RecipeLayerSnapshot]` 或保留 `recipe_materials` + 并行 `recipe_ratios_pct`。

### 2.3 机台×配方产能（P0-04）

```sql
CREATE TABLE IF NOT EXISTS machine_recipe_capability (
    id                  SERIAL PRIMARY KEY,
    machine_id          VARCHAR(20) NOT NULL REFERENCES machines(machine_id),
    recipe_version_id   VARCHAR(40) NOT NULL REFERENCES recipe_versions(recipe_version_id),
    eligible            BOOLEAN NOT NULL DEFAULT TRUE,
    standard_rate_kg_h    NUMERIC(10,2) NOT NULL,
    min_rate_kg_h       NUMERIC(10,2),
    max_rate_kg_h       NUMERIC(10,2),
    startup_rate_factor NUMERIC(4,2) DEFAULT 1.0,
    source_type         VARCHAR(30),
    source_id           VARCHAR(100),
    confidence          VARCHAR(20),
    valid_from          TIMESTAMPTZ,
    valid_to            TIMESTAMPTZ,
    UNIQUE (machine_id, recipe_version_id, valid_from)
);

-- 兼容：无机台×配方行时 fallback 至 machines.hourly_output_kg（W2 文档化，W3 求解器切换）
```

### 2.4 机台多维能力（P0-06）

```sql
ALTER TABLE machines
    ADD COLUMN IF NOT EXISTS process_route VARCHAR(40)
        CHECK (process_route IN (
            'UPWARD_AIR','DOWNWARD_WATER_QUENCH','UNKNOWN'
        )),
    ADD COLUMN IF NOT EXISTS corona_capable BOOLEAN DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS medical_release_status VARCHAR(30);

CREATE TABLE IF NOT EXISTS machine_material_capability (
    id              SERIAL PRIMARY KEY,
    machine_id      VARCHAR(20) NOT NULL REFERENCES machines(machine_id),
    polymer_family  VARCHAR(40) NOT NULL,
    max_layers      INTEGER,
    eligible        BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (machine_id, polymer_family)
);

CREATE TABLE IF NOT EXISTS machine_extruder_lane_capability (
    id                  SERIAL PRIMARY KEY,
    machine_id          VARCHAR(20) NOT NULL REFERENCES machines(machine_id),
    extruder_position   INTEGER NOT NULL,
    allowed_polymer_families TEXT[],
    allowed_material_grades  TEXT[],
    UNIQUE (machine_id, extruder_position)
);
```

### 2.5 清场/卫生类与 order_class 分离（P0-08）

```sql
-- 订单侧属性（W2 加列，W3 才驱动 SetupCalculator）
ALTER TABLE production_orders
    ADD COLUMN IF NOT EXISTS hygiene_change_class VARCHAR(40),
    ADD COLUMN IF NOT EXISTS cleaning_validation_group VARCHAR(40),
    ADD COLUMN IF NOT EXISTS product_contact_risk_group VARCHAR(40);

CREATE TABLE IF NOT EXISTS cleaning_clearance_matrix (
    id                      SERIAL PRIMARY KEY,
    from_hygiene_class      VARCHAR(40) NOT NULL,
    to_hygiene_class        VARCHAR(40) NOT NULL,
    clearance_time_mins     INTEGER NOT NULL,
    description             TEXT,
    is_enabled              BOOLEAN NOT NULL DEFAULT TRUE,
    source_type             VARCHAR(30),
    source_id               VARCHAR(100),
    UNIQUE (from_hygiene_class, to_hygiene_class)
);

-- 保留 gmp_clearance_matrix；W2 标记 deprecated，适配层按 feature flag 读新表
```

### 2.6 批次/预留（P0-05 基础）

```sql
ALTER TABLE material_inventory
    DROP CONSTRAINT IF EXISTS material_inventory_status_check;

ALTER TABLE material_inventory
    ADD CONSTRAINT material_inventory_status_check
    CHECK (status IN (
        'IN_STOCK','IN_TRANSIT','RESERVED','DEPLETED',
        'RELEASED','QC_HOLD','QUARANTINE','REJECTED',
        'TECHNICAL_TRIAL_ONLY','EXPIRED'
    ));

CREATE TABLE IF NOT EXISTS material_reservations (
    id                  SERIAL PRIMARY KEY,
    material_grade      VARCHAR(50) NOT NULL REFERENCES raw_materials(material_grade),
    lot_number          VARCHAR(50),
    order_id            VARCHAR(20) REFERENCES production_orders(order_id),
    schedule_run_id     INTEGER REFERENCES schedule_runs(run_id),
    reserved_kg         NUMERIC(12,2) NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'HOLD'
        CHECK (status IN ('HOLD','COMMITTED','RELEASED','CANCELLED')),
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    expires_at          TIMESTAMPTZ
);
```

### 2.7 工厂规则溯源（P0-09，元数据）

```sql
CREATE TABLE IF NOT EXISTS plant_rule_provenance (
    rule_key            VARCHAR(80) PRIMARY KEY,
    rule_value_json     JSONB NOT NULL,
    source_type         VARCHAR(30) NOT NULL
        CHECK (source_type IN (
            'PLANT_SOP','PLANT_MASTER','ENGINEERING',
            'LEARNED','SIMULATED','OFFICIAL_STANDARD'
        )),
    regulatory_claim    BOOLEAN NOT NULL DEFAULT FALSE,
    source_id           VARCHAR(100),
    source_revision     VARCHAR(40),
    effective_from      TIMESTAMPTZ,
    effective_to        TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

-- 种子行示例：continuous_run_limit_mins, mandatory_cleaning_duration, weekly_disinfection_*
-- W2 不改编译期 config 行为，仅 DB/API 可查询溯源
```

### 2.8 快照登记扩展（P0-10 设计）

W2 交付 **registry 设计 + 常量草案**，实现可部分落在 W3：

```text
ORDER_SNAPSHOT_FIELDS 扩展候选:
  corona_req, core_size_inch, customer_class, recipe_version_id,
  hygiene_change_class

MACHINE_CAPABILITY_FIELDS 扩展候选:
  process_route, corona_capable

PROCESS_FIELDS 扩展候选:
  recipe_version_id, layer_index, extruder_position

RULE_MATRIX_FIELDS:
  cleaning_clearance_matrix 条目
  plant_rule_provenance 版本哈希
```

新增表（可选 W2）：

```sql
CREATE TABLE IF NOT EXISTS snapshot_field_registry (
    registry_version    INTEGER PRIMARY KEY,
    entity_type         VARCHAR(40) NOT NULL,
    field_name          VARCHAR(80) NOT NULL,
    affects_dimensions  TEXT[] NOT NULL,  -- eligibility|duration|setup|material|objective|lock
    introduced_in_wave  VARCHAR(10),
    UNIQUE (registry_version, entity_type, field_name)
);
```

## 3. 迁移与兼容策略

| 消费方 | W2 行为 |
| --- | --- |
| REST/API 序列化 | 保持 `recipeMaterialsSequence: string[]`；可选增加 `recipeLayers` 对象数组 |
| `BlownFilmMachineModel.calculate_duration` | 仍用 `hourly_output_kg`（W3 切换） |
| `evaluate_machine_fit` | 仍用宽度/厚度/层数/cleanroom（W3 加 gate） |
| Excel 导入 | 新列可选；缺省时从 `recipes` 回填 `recipe_versions` |
| 快照哈希 | 扩展字段编入 hash 前需 `registry_version`  bump |

## 4. 建议实施顺序（与 Issue 依赖一致）

1. `plant_rule_provenance` + 溯源列模板（横切）  
2. `material_grade_qualification`  
3. `recipe_versions` / `recipe_layers` + 数据迁移  
4. `machine_*_capability` + `machine_recipe_capability`  
5. `cleaning_clearance_matrix` + 订单 hygiene 列  
6. `material_inventory` 状态扩展 + `material_reservations`  
7. `snapshot_field_registry` 设计与 `snapshotting.py` 常量对齐 PR（可与 W3-07 分拆）

## 5. 验收核对（Schema 层）

- [ ] `init_schema.sql` 或 migration 在空库与现有库均可应用  
- [ ] `v_recipes_flat` / `v_raw_materials_legacy` 对现有集成测试数据集不产生破坏性 SELECT 失败  
- [ ] 每条 `machine_recipe_capability` 可关联有效 `recipe_version_id`  
- [ ] `ratio_pct` 在 `recipe_layers` 中非空约束策略文档化（单层产品允许 NULL 或 100 默认值）  
- [ ] 未引入 Wave 3 求解行为变更（CI 排程结果与 W1 一致，除非显式打开 feature flag）