# Wave 3 求解正确性 — 执行清单

**分支**: `wave3/solver-correctness`  
**Issue**: GitHub #10–#18  
**审计**: `docs/medical-blownfilm-domain-gap-audit.md` §9.3、§10

## 已完成（本 PR）

- [x] #10 移除 `Standard_Med_LDPE` 合成回退（`database.py` / `data_ingestion.py`）
- [x] #11 商业医疗订单资质门禁（`order_screening` + `solver_domain`）
- [x] #12 工艺路线 / 电晕 / 材料族 eligibility（`diagnostics.evaluate_machine_fit`）
- [x] #13 机台×配方标准产能 duration（`models.calculate_duration`）
- [x] #14 3↔5 层 setup/scrap 对齐空层位（`SetupCalculator` + `EMPTY_LAYER_SLOT`）
- [x] #15 配方比例粗需求 + 已放行库存预留（`apply_material_reservations`）
- [x] #16 `ORDER_SNAPSHOT_FIELDS` 扩展 + API 与 `snapshotting` 对齐
- [x] #17 材料短缺等 `publish_blocker` 诊断（`build_material_shortage_diagnostics`）
- [x] #18 `tests/test_wave3_solver_correctness.py`（§10 子集 1–3、4、5–6、8、16、case corona）

## 验证

```bash
python -m pytest tests/test_wave3_solver_correctness.py \
  tests/test_wave2_schema_adapters.py tests/test_wave2_r203_r208_adapters.py \
  tests/test_data_ingestion.py tests/test_snapshotting.py tests/test_setup_time.py -q
python scripts/validate_doc_status.py
```

**未纳入 §11「工业基准 v2」完成声明**：benchmark 全 18 场景、GMP/hygiene 矩阵切换求解器输入、rolling stability 等仍待后续 Wave。