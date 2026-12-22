# 实验协议与复现

问题是：定向修复是否比直接生成和等预算独立采样更能满足完整场景要求，代价是多少。
参考 EPIC 是本项目的既定方法依据。

## 准备一次，运行四组

```powershell
python -m scripts.dataset
python -m scripts.prepare --taskset dev_v1 --split dev --limit 10
python -m scripts.run --taskset data/prepared/dev_v1 --method b0 --exp b0_dev
python -m scripts.run --taskset data/prepared/dev_v1 --method b1 --exp b1_dev
python -m scripts.run --taskset data/prepared/dev_v1 --method rule --exp rule_dev
python -m scripts.run --taskset data/prepared/dev_v1 --method loop --exp loop_dev
python -m scripts.summary --runs b0_dev b1_dev rule_dev loop_dev --baseline b1_dev
```

`prepare` 调用解析模型；`run` 调用图像及判定模型。配置模型与凭据后再执行这些实验命令。
离线检查只运行测试和命令的 `--help`。

原始数据只保留 `data/raw/geneval2_data.jsonl` 一份（800 条）。`dataset` 按配置中的数量和随机种子
（当前 dev 100 / test 200，seed 2026）生成 `data/processed/dev.jsonl`、`test.jsonl`，不另存完整转换副本。
当前实验输入纳入版本控制：`data/processed/dev.jsonl`、`test.jsonl`，以及 25 条实验任务集
`data/prepared/dev_s2026_10_v1/`、`dev_s2026_5b_v1/`、`dev_s2026_11_15_v1/`、
`dev_s2026_H1_v1/`、`dev_s2026_H2_v1/`（均审计 `aligned=True`）；其余历史/中间任务集仍只保留在本地。
冻结任务集增加了解析约束及记录，用于四组共用，不能用原始数据直接替代。

准备后先跑约束审计，再进入图像实验：

```powershell
python -m tools.audit_extraction --taskset data/prepared/dev_s2026_H2_v1 --processed data/processed/dev.jsonl
```

审计对照数据集自带的 `vqa_list`，按类型报告多生成/漏生成、数量偏差、属性值缺失和解析失败；
只有 `aligned=True` 的任务集才作为当前比较基准。解析器变化或换 seed 后需重新解析并重新审计。

seed 2026 的 25 条结果（dev 1–15 + H1 + H2；逐任务表、汇总和轨迹压缩包）见
`docs/results/seed2026/README.md`。

冻结任务目录包含 `tasks.jsonl`、`manifest.json`、`parse_traces.jsonl`。
原文、约束、实体、解析状态及原始解析记录共同保留；加载时检查文件和约束签名。
解析失败也保留一条任务，四组都记录失败，不从成功率分母中删除。
任务集不能覆盖；改变数据、解析器或提示后创建新名称。

| 方法 | 行为 | 图像请求上限 |
|---|---|---|
| B0 | 原始提示直接生成并校验 | 1 |
| B1 | 原始提示独立采样，选择可靠候选；完整判定且全部满足时提前停止 | N |
| rule | 规则根据反馈选择编辑或重采样 | N |
| loop | 模型通过六个工具决定下一步 | N |

`config/config.yaml` 是唯一公共配置，`baseline.n` 必须等于 `agent.budget`。
“等预算”指相同请求尝试上限，包含失败和重试；满足后可以提前停止（B1/rule/loop 均适用）。
当前判官由 3 个跨厂商 VLM 并行组成、逐约束多数投票（`judge.extra_judges`），
`max_vote_rounds: 1` 表示平票不重投而走保守兜底。
判定、决策和可选画质评审另计模型调用、token 和耗时。解析成本保存在任务集里，
不在每个方法中重复支付；比较运行成本时单列这笔共同准备成本。

## 单样本和初图复用

```powershell
python -m scripts.prepare --taskset single_v1 --prompt "two red cats" --id sample
python -m scripts.run --taskset data/prepared/single_v1 --method loop --exp single_loop --id sample
```

`prepare --prompt` 就是只解析模式。`run --id` 选择已有任务，`--limit` 限制选择数量。
`--generator` 可以切换生成器，并记录实际生效配置。

rule/loop 的单任务运行支持 `--initial-image` 或 `--initial-trajectory`。
复用轨迹必须与任务集的原文和冻结约束一致，初图占一个比较预算位置但不虚报为新请求。
复用实验和全新生成实验不直接计算增益。

## 验收、异常和比较

每条约束为 satisfied、violated 或 uncertain。只有完整、无重复 ID、全部满足的可靠候选通过。
局部 inspect/compare 保留完整任务的数量和实体依赖，但不替代完整验收。
报告格式无效不能视为视觉改善；坐标超出 0～1 时拒绝，不能猜测归一化分母。

B1 后续判定失败保留历史可靠候选。loop 的新候选报告无效时可以恢复父图，
在剩余额度内有限继续；连续无效、无可靠父图或没有可执行目标时停止。
rule 遇到无效观察仍采取保守停止并交付可靠历史候选。

汇总先核对任务成员、原文、实际约束、任务集、模型配置、代码与 Skill 版本、初图协议和预算。
条件不匹配时保留各组原始指标，输出原因，不计算 `dP` 和成本归一化增益。
旧格式可以读取；缺少公共协议的历史记录标为 `legacy_unverified_protocol`，不能自动证明实验条件相同。

`summary.csv` 包含完整任务成功率、分类型表现、失败统计和平均成本；
`comparison.json` 保存比较资格与依据。每次命令默认创建独立的比较目录。

```powershell
python -m tools.checkrun loop_dev
python -m scripts.annotate --exp loop_dev
```

`checkrun` 检查所有任务的最终引用、约束签名和预算账本。
`annotate` 导出 `humancheck.csv`；自动判定仍需人工结合原图复核。
