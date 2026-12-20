# 约束审计记录：dev 100（seed 7）

日期：2026-12-12。切分：`dev_size: 100`、`test_size: 200`、`seed: 7`。
当前任务集：`data/prepared/dev_s7_100_v4/`（100 条，100/100 解析成功）。

## 审计命令

```powershell
python -m tools.audit_extraction --taskset data/prepared/dev_s7_100_v4 --processed data/processed/dev.jsonl
```

## 最终结果

| 类型 | ground truth | 解析出 | 多生成 | 漏生成 |
|---|---|---|---|---|
| 数量 | 532 | 532 | 0 | 0 |
| 属性 | 161 | 161 | 0 | 0 |
| 空间 | 87 | 87 | 0 | 0 |
| 动作 | 11 | 11 | 0 | 0 |

`aligned=True`，0 解析失败，0 数量偏差，0 属性值缺失。

## 迭代过程（LLM 提取会漂移）

同一批 100 条 prompt 多次重新解析，每次出现的问题都不同：

| 版本 | 解析 | 问题 | 处理 |
|---|---|---|---|
| `dev_s7_100` | 100/100 | 2 条 attribute 漏（`ge2_0255` plastic chair、`ge2_0299` purple mushroom，LLM attributes 返回空） | 加闭词表属性兜底 `attribute_fallback`（属性词紧邻实体时补上） |
| `dev_s7_100_v2` | 100/100 | 3 条 attribute 漏（`ge2_0713`/`ge2_0735`/`ge2_0275`，都是 `sparkling`） | 词表差集检查发现 `sparkling` 全局缺失（22 次），加进 `state` 类 |
| `dev_s7_100_v3` | 100/100 | 1 条 attribute 多生成（`ge2_0781`：`cows jumping over a red bird` 同时产出 `pose=jumping` 和 `jump over` 动作） | 加 pose/action 去重 `pose_action_dedupe` |
| `dev_s7_100_v4` | 100/100 | 无 | 审计 `aligned=True` |

结论：约束提取不能依赖 LLM 一次就对；每次换 seed、换切分、换解析器后都要重新解析并审计。
