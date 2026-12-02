# 真实订单数据排程

当前 HTTP 产品闭环以数据库作为排程数据源，直接使用 UI 配置或源工作簿导入后的订单、机台、配方和约束。

## 从当前数据库状态运行

```bash
python main.py --source db --save-db --triggered-by local
```

Dashboard 的“运行排程”按钮使用同一条数据库排程路径：

```bash
python main.py --save-db --source db --triggered-by <user>
```

## 数据前置条件

- 待排订单状态必须是 `PENDING` 或 `SCHEDULED`。
- 可参与求解的机台状态必须是 `ACTIVE`。
- 每个产品类型应在 `recipes` 中有配方记录；缺失时后端会回退到默认材料序列。
- 运行前应确认机台能力、维护窗口、当前机台状态、换产矩阵和规则表符合当前生产假设。

## 验证查询

从样例、导入数据或人工配置切回正常运行前，可用以下查询检查当前状态：

```sql
SELECT order_id, status
FROM production_orders
WHERE status IN ('PENDING', 'SCHEDULED')
ORDER BY due_date, order_id;

SELECT machine_id, status
FROM machines
ORDER BY machine_id;

SELECT run_id, triggered_by, status, is_active
FROM schedule_runs
ORDER BY run_id DESC
LIMIT 10;
```

active run 应反映最新真实订单排程，不应依赖任何合成演示场景行。

## 计划员闭环回归

针对计划员闭环（缺配方阻断、医疗牌号资质、滚动稳定性）在**真实 PostgreSQL**上的可重复烟测，使用：

```bash
export APS_DB_HOST=<主机>
export APS_DB_PORT=5432
export APS_DB_NAME=<库名>
export APS_DB_USER=<用户>
export APS_DB_PASSWORD=<密码>   # 勿写入仓库或提交到 git

python scripts/real_db_planner_regression.py
```

脚本仅从环境变量读取连接信息；任一变量缺失时以退出码 **2** 结束。运行三类检查并打印 `PASS`/`FAIL`，全部通过时退出码 **0**。

| 检查项 | 预期 |
| --- | --- |
| 无配方产品 | `missing_recipe` 阻断，`recipe_materials` 保持空（无 `Standard_Med_LDPE` 回退） |
| 商业医疗 + `EXCLUDED_MEDICAL` / `UNKNOWN` 牌号 | 初筛阻断 |
| 滚动稳定性 | 低机台变更惩罚下参考订单换机并产生稳定性成本；高惩罚下保留参考机台（场景可行时） |

临时探针数据若需写入库表，仅使用 `REGRESSION-` 前缀并在事务中 **rollback**，不改动工厂主数据。

CI 默认不连库：`pytest tests/test_real_db_planner_regression.py` 用假订单覆盖纯函数。要对开发库做集成跑时设置：

```bash
export APS_RUN_REAL_DB_REGRESSION=1
# 同时设置 APS_DB_* 
pytest tests/test_real_db_planner_regression.py -k integration
```
