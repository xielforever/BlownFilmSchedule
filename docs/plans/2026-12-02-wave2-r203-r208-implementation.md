# Wave 2 R203–R208 执行清单

**状态**: active  
**分支**: `wave2/r203-r208-schema`

## DDL

- [x] `003_wave2_r203_r208.sql` — R203–R208 additive DDL + 种子行

## 适配层

- [x] `WAVE2_MIGRATION_PATHS` / 双迁移 `ensure_wave2_schema`
- [x] `_load_machine_recipe_capabilities` → `BlownFilmMachineModel.recipe_standard_rates_kg_h`
- [x] `_load_wave2_master_data_extras`（清场矩阵 / 溯源 / registry / 预留）
- [x] `snapshotting.SNAPSHOT_REGISTRY_VERSION` + `REGISTERED_*_FIELDS`

## 测试

- [x] `tests/test_wave2_r203_r208_adapters.py`

## 验证命令

```powershell
python -m pytest tests/test_wave2_schema_adapters.py tests/test_wave2_r203_r208_adapters.py tests/test_data_ingestion.py tests/test_snapshotting.py -q
python scripts/validate_doc_status.py
```