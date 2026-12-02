# Wave 2 R201/R202 — 实施拆解（可执行清单）

**状态**: active  
**父计划**: [2026-12-02-wave2-r201-r202-plan.md](./2026-12-02-wave2-r201-r202-plan.md)

执行顺序：自上而下勾选；每步完成后运行对应该步的验证命令再进入下一步。

## P0 — 分支与文档

- [x] 自 `main` 创建 `wave2/r201-r202-schema-adapters`
- [x] 本文件 + plan 落盘 `docs/plans/`

**验证**: `git branch --show-current` → `wave2/r201-r202-schema-adapters`

## P1 — 数据库迁移

- [x] 新增 `db/migrations/002_wave2_r201_r202.sql`
  - [ ] §2.1：`raw_materials` 资质列、`material_grade_qualification`
  - [ ] §2.1：`v_raw_materials_legacy`
  - [ ] §2.2：`recipe_versions`、`recipe_layers`、`v_recipes_flat`
  - [ ] `production_orders.recipe_version_id` 可空 FK
  - [ ] 自 `recipes` 回填 RELEASED 版本与层
  - [ ] 可选 registry 种子（`EXCLUDED_MEDICAL` 等）

**验证**:

```powershell
# 有 PostgreSQL 时
psql $env:DATABASE_URL -f db/migrations/002_wave2_r201_r202.sql
python -m pytest tests/test_wave2_schema_adapters.py -k migration -q
```

## P2 — 运行时应用迁移

- [ ] `src/database.py`：`WAVE2_MIGRATION_PATH`、`ensure_wave2_schema()`
- [ ] `load_master_data` / `save_master_data` 入口调用 `ensure_wave2_schema`
- [ ] `_wave2_recipes_available(cur)` 探测

**验证**: `python -m pytest tests/test_wave2_schema_adapters.py -k ensure_wave2 -q`

## P3 — R201 原料适配

- [ ] `src/database.py`：`_save_raw_materials` 去除供应商名 category 推断；新行 `plant_qualification_status='UNKNOWN'`
- [ ] 读取路径可用 `v_raw_materials_legacy`（如需要 category 派生）

**验证**: `python -m pytest tests/test_wave2_schema_adapters.py -k raw_material -q`

## P4 — R202 配方加载 / 保存

- [ ] `src/models.py`：`RecipeLayer`、`ProductionOrderModel.recipe_layers` / `recipe_ratios_pct`
- [ ] `_load_recipes_map`：优先 `v_recipes_flat`
- [ ] `_load_recipe_layers_map` + `_load_orders_from_db` 注入 layers
- [ ] `_save_recipes`：legacy INSERT + `recipe_versions`/`recipe_layers` upsert
- [ ] `_fetch_input_snapshot`：与 `_load_recipes_map` 同源 SQL

**验证**:

```powershell
python -m pytest tests/test_wave2_schema_adapters.py -k recipe -q
python -m pytest tests/test_data_ingestion.py tests/test_snapshotting.py -q
```

## P5 — 快照常量

- [ ] `src/snapshotting.py`：`PROCESS_FIELDS` 增加 `recipe_version_id`
- [ ] `build_process_snapshot` sort_keys 对齐

**验证**: `python -m pytest tests/test_snapshotting.py -q`

## P6 — 治理与全量回归

- [ ] `docs/document-status-governance.md` 增加 `docs/plans/...` 条目（active + 证据命令）
- [ ] `python scripts/validate_doc_status.py`

**验证**:

```powershell
python -m pytest tests/test_data_ingestion.py tests/test_snapshotting.py tests/test_database_save_schedule_result.py tests/test_wave2_schema_adapters.py -q
python scripts/validate_doc_status.py
```

## P7 — Git 推送

- [ ] `docs:` plan + implementation commit
- [ ] `feat(db):` migration commit
- [ ] `feat(src):` adapters + tests commit
- [ ] `git push -u origin wave2/r201-r202-schema-adapters`

## 文件触点摘要

| 文件 | 变更类型 |
| --- | --- |
| `db/migrations/002_wave2_r201_r202.sql` | 新增 |
| `src/database.py` | migration + load/save/snapshot |
| `src/models.py` | RecipeLayer 可选字段 |
| `src/snapshotting.py` | PROCESS_FIELDS |
| `tests/test_wave2_schema_adapters.py` | 新增 |
| `docs/document-status-governance.md` | 登记 |