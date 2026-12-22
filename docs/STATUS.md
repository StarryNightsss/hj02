# 当前状态

更新日期：2026-12-22。

## 当前实现

- 统一准备和运行入口；四种方法共用持久化冻结任务，不各自重新解析。
- 约束解析：四路 LLM 提取 + 确定性展开与兜底——
  count 强制展开 exact/exist 并在 objects 漏数词时从 prompt 恢复；
  attribute 校验原文有源与就近，并用闭词表补回 LLM 漏掉的词表属性（`attribute_fallback`）；
  spatial/action 保留原文核对，不支持的 action 介词丢弃而不让任务失败；
  pose 属性被同主语同义动作覆盖时丢弃（`pose_action_dedupe`）。
- 非标准复数 `sheeps` 与 `sheep` 等价匹配（dev 数据集用法），避免空间约束被误丢弃。
- 判官：3 个跨厂商 VLM 并行、逐约束多数投票（`qwen3-vl-plus` / `deepseek-v4-flash-vision-exp` /
  `doubao-seed-2-1-pro-260915`，`max_vote_rounds: 1` 不重投，平票按保守兜底取 violated）；
  豆包附加 `prompt_note` 提醒观察协议（bbox 归一化、decision_mode、shared 用法等）。
- B1 为等预算 best-of-N（图像请求上限 N）：候选完整且全部 satisfied 时提前停止采样，
  否则按已验证 → 满足数 → 最早选择；失败与重试计入图像预算。
- loop / rule：诊断失败项并做定向修复，共享同一图像预算。
- 约束审计 `tools.audit_extraction.py`：对照数据集自带的 `vqa_list` 报告多生成/漏生成、
  数量偏差、属性值缺失和解析失败（`aligned=False` 时退出非 0）。
- 观察记录定位非法框的字段和值，不猜测坐标系；原始响应继续保存。
- 任务集签名校验容忍 CRLF（Git autocrlf 检出也可通过）。
- 实验汇总拒绝把不同约束或缺失协议的运行当作可控比较。
- Skill 目录按需加载，编辑模板参与真实指令构造；退役实现保存在本地 `tmp/retired/`。

上述内容通过离线回归验证。离线通过不能证明模型一定服从或真实图片质量提高。

## 当前实验输入

- 配置：seed 2026，**dev 100 / test 200**；`data/processed/dev.jsonl`、`test.jsonl` 已纳入版本控制。
- 25 条实验任务集（均 `aligned=True`）：
  - dev 1–10：`data/prepared/dev_s2026_10_v1/`
  - dev 6–10 子集：`data/prepared/dev_s2026_5b_v1/`
  - dev 11–15：`data/prepared/dev_s2026_11_15_v1/`
  - H1（高约束、无 action）5 条：`data/prepared/dev_s2026_H1_v1/`
  - H2（action）5 条：`data/prepared/dev_s2026_H2_v1/`
- 每组 5 条、四个方法并行；同一任务集四种方法共用同一份冻结约束。

## 已有实验证据（seed 2026）

详见 `docs/results/seed2026/README.md`（逐任务表、分组汇总、轨迹与图片压缩包
`outputs_s2026_*.zip`）。

| 组 | loop | rule | b1 | b0 |
|---|---|---|---|---|
| dev 1–15 | 15/15 | 15/15 | 14/15 | 9/15 |
| H1 高约束 | 4/5 | 5/5 | 3/5 | 2/5 |
| H2 动作 | 3/5 | 2/5 | 2/5 | 0/5 |
| **合计 25** | **22/25 (88%)** | **22/25 (88%)** | **19/25 (76%)** | **11/25 (44%)** |

总图像请求 / 总耗时：loop 66 / 8096 s，rule 61 / 5897 s，b1 84 / 8921 s，b0 25 / 2122 s。
网络/SSL 失败的重试结果已合并回源目录，不计为方法失败。

## 已知问题与后续验证

- H2 action 约束最难：b0 0/5、b1 2/5、rule 2/5、loop 3/5；失败模式以
  `budget_exhausted`、`repeated_rejection` 为主。
- 样本量仍小（25 条，H1/H2 各 5 条）；暂未做 ablation（判官数量、是否使用诊断/修复等）。
- 主要指标为整条 accepted；约束级 satisfaction（按 count/attribute/spatial/action）可由
  trajectory 计算，尚未加入统计。
- 局部编辑在真实实验中尚未被触发（`local_edit.mode: "off"`），局部编辑效果尚无证据。
- 人工复核自动接受及不确定样本，记录判官误判，避免只报告通过率。

入口见 [README](../README.md)，实施边界见 [架构](ARCHITECTURE.md)，评测口径见 [实验协议](EXPERIMENTS.md)。
