# 冒烟测试记录：seed 7，5 样本，四条路径

日期：2026-12-12。同一冻结任务集上跑 loop / rule / b1 / b0。**n=5 且生成随机，只作冒烟与趋势参考，不是显著结论。**

> 注：本记录使用旧的 dev 20 切分（`data/prepared/dev_s7_v2`）。当前实验输入已改为
> dev 100 / test 200（seed 7），见 [当前状态](../STATUS.md) 与
> [dev 100 约束审计](../constraint_audit_dev100.md)。

## 设置

- seed 7，`dev` 切分前 5 个样本（`data/prepared/dev_s7_v2`）
- 生图：`doubao-seedream-5-0-flash-260915`（火山方舟）
- 判官：`qwen3-vl-plus`（DashScope），`judge.format_repair_retries: 1`
- 预算：b0 = 1；b1 / rule / loop = 8（`baseline.n == agent.budget == 8`）
- 代码版本：`59962f4`（含策略映射修复 `913a3ed`、退出前恢复 `d624e00`、空间约束解析修复 `59962f4`）

## 结果

| 方法 | 全任务通过 | 图像请求 | 模型调用 |
|---|---|---|---|
| **loop** | **5/5 (100%)** | 10 | 18 |
| rule | 4/5 (80%) | 12 | 19 |
| b1 | 4/5 (80%) | 40 | 52 |
| b0 | 4/5 (80%) | 5 | 6 |

逐样本（✓ = 最终被接受）：

| 样本 | loop | rule | b1 | b0 |
|---|---|---|---|---|
| ge2_0044 | ✓（3 轮） | ✓（1 轮） | ✓（8 轮） | ✓（1 轮） |
| ge2_0069 | ✓（1 轮） | ✓（1 轮） | ✓（8 轮） | ✓（1 轮） |
| ge2_0224 | ✓（2 轮） | ✓（1 轮） | ✓（8 轮） | ✓（1 轮） |
| ge2_0322 | ✓（1 轮） | ✓（1 轮） | ✓（8 轮） | ✓（1 轮） |
| ge2_0533 | ✓（3 轮） | ✗（8 轮预算耗尽） | ✗（8 轮未找到） | ✗（1 轮未满足） |

## 观察

- **loop 5/5，且是唯一通过 `ge2_0533` 的方法。** `ge2_0533` 有 9 条约束（3 组数量 + 材质 + 空间 + 动作），rule/b1/b0 都没修出来；loop 3 轮内通过。这与 seed 42 旧结果（loop 3/5）对比，支持此前「策略映射 + 退出前恢复」修复的有效性。
- b1 每条用满 8 次（best-of-8 机制），是四条路径中图像请求最多的。
- b0 的 `ge2_0533` 是一次生成未满足全部约束，属方法上限，不是约束错误。

## 约束解析审计（同批 dev 20 条）

对 seed 7 的整个 dev 集（20 条）离线解析并与数据集自带 `vqa_list` 对照：

| 类型 | ground truth | 解析出 | 多生成 | 漏生成 |
|---|---|---|---|---|
| 数量 | 98 | 98 | 0 | 0 |
| 属性 | 27 | 27 | 0 | 0 |
| 空间 | 16 | 16 | 0 | 0 |
| 动作 | 3 | 3 | 0 | 0 |

- 解析失败：**0 / 20**
- 数量偏差：**0**
- 结论：在 dev 20 上，约束提取与 ground truth 在类型计数与数量数值上完全一致；没有证据表明存在系统性多生成/漏生成。

## 已知问题

- `run_direct`（b0）的预算只有 1，一次网络失败（已计入预算）后重试会撞 `exec_budget`，因此对瞬时断网很敏感。本次有一次 b0 运行因熄屏断网出现 4 个 `SSL: UNEXPECTED_EOF` 失败，已删除该运行并重跑。
- 约束实现中 `attribute` 仍无程序级原文溯源（只有 `_PLACEHOLDER` 过滤）；`count` 在 objects 阶段漏 count 时会静默按 1 处理。这两点在 dev 20 上未触发，但属于潜在隐患，见后续加固计划。

## 复现

```powershell
python -m scripts.dataset
python -m scripts.prepare --taskset dev_s7_v2 --split dev --limit 5
python -m scripts.run --taskset data/prepared/dev_s7_v2 --method loop --exp loop_s7
python -m scripts.run --taskset data/prepared/dev_s7_v2 --method rule --exp rule_s7
python -m scripts.run --taskset data/prepared/dev_s7_v2 --method b1  --exp b1_s7
python -m scripts.run --taskset data/prepared/dev_s7_v2 --method b0  --exp b0_s7
python -m scripts.summary --runs loop_s7 rule_s7 b1_s7 b0_s7_v2 --baseline b1_s7
```

原始运行（图片与含签名 URL 的轨迹）保留在本地 `outputs/runs/`，不提交。
