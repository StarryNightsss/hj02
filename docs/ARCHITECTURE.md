# 架构与数据流

项目参考 EPIC，以单张场景图的数量、属性、空间和动作约束为目标。
保留“解析并冻结 → 逐条校验与诊断 → 编辑或重采样”的设计。

```mermaid
flowchart LR
    A[场景数据] --> B[prepare：解析一次]
    B --> C[冻结任务集与解析记录]
    C --> D[run：B0 / B1 / rule / loop]
    D --> E[共享图像预算与请求账本]
    E --> F[完整上下文验证]
    F --> G[诊断与修复决策]
    G --> E
    F --> H[严格验收与可靠候选选择]
    H --> I[轨迹与图片保存]
    I --> J[条件核对与实验汇总]
```

## 约束解析与审计

`prepare` 对每个 prompt 调用四路 LLM 提取（objects / attributes / relations / actions），
再由代码做确定性展开与兜底：count 一定产出 exact+exist；attributes 校验原文有源与就近，
并按闭词表补回 LLM 漏掉的属性；spatial/action 按原文短语核对；pose 被同主语动作覆盖时去重。
解析结果连同 `parse_traces.jsonl` 一起冻结进任务集。

`tools/audit_extraction.py` 对照数据集自带的 `vqa_list` 审计任务集，按类型报告多生成/漏生成、
数量偏差、属性值缺失和解析失败；只有 `aligned=True` 的任务集才作为比较基准。

当前实验输入（seed 2026 的 dev 100 / test 200 切分，以及 25 条实验任务集
`dev_s2026_10_v1`、`dev_s2026_5b_v1`、`dev_s2026_11_15_v1`、`dev_s2026_H1_v1`、`dev_s2026_H2_v1`）
已纳入版本控制；旧 seed 的 `dev_s132_v1`、`dev_s7_100_v4` 也保留在仓库。其余历史/中间任务集只保留在本地。

## 文件职责

| 位置 | 职责 |
|---|---|
| `scripts/dataset.py` | 数据转换与固定划分 |
| `scripts/prepare.py`、`src/data/taskset.py` | 保存原文、实体、冻结约束、解析失败及版本签名 |
| `src/data/parser.py`、`spatial.py`、`actions.py` | 约束解析：四路 LLM + 确定性展开/有源核对/词表兜底/pose 去重 |
| `tools/audit_extraction.py` | 约束审计：对照 `vqa_list` 的多生成、漏生成、数量偏差、属性值缺失与解析失败 |
| `scripts/run.py`、`src/experiment.py` | 四方法共用的组装、任务选择和结果保存 |
| `src/runstate.py` | 候选、当前反馈、动作轨迹和最终引用 |
| `src/core/execution.py` | 每次图像请求前预占额度，失败和重试也记账 |
| `src/core/retry.py` | 请求级重试；嵌套调用不放大尝试次数 |
| `src/verifier/service.py` | 保持完整任务上下文，局部请求只筛选返回结果；统一处理验证调用记账 |
| `src/verifier/judge.py` | 请求、原始响应、解析和观察诊断记录 |
| `src/verifier/ensemble.py` | 多判官并行、逐约束多数投票（不重投，平票保守兜底） |
| `src/verifier/acceptance.py`、`ranking.py` | 共同验收和候选选择，不增加模型调用 |
| `src/agent/diagnosis.py` | 对有修复依据的失败项做诊断，并应用历史反馈 |
| `src/agent/strategy/rule.py` | 规则策略；实际执行由 Harness 和共享执行器负责 |
| `src/agent/loop.py`、`loop_policy.py` | 模型工具循环、路线限额、拒绝与恢复 |
| `src/agent/plans.py` | 合法操作、策略和角色组合的唯一来源 |
| `src/agent/instructions.py` | 从冻结目标、模板及可靠观察构建实际编辑指令 |
| `src/editing/service.py` | 共享编辑入口；完成检查后选择局部裁剪合成或整图编辑 |
| `src/baselines/baselines.py` | 直接生成和等预算独立采样；首个完整且全部满足的候选提前停止；后续失败保留已有可靠候选 |
| `src/eval/loader.py`、`comparison.py`、`report.py` | 历史结果读取、可比性核对和统计 |

原三模块的职责仍然存在：冻结位于 `data/constraints.py`，校验与诊断分别由
`verifier/service.py` 和 `agent/diagnosis.py` 实现，修复目标保护位于
`agent/strategy/base.py`。移除了重复的包装层。

Rule 策略只选择动作和冻结目标，实际发送给图像后端的指令由共享编辑入口构造。
局部路径先校验实体绑定、策略和结构化参数，不再生成一份不会使用的整图指令。
计划校验和区域定位共用 `verifier/grounding.py` 的完整实例清单查询；
反馈和轨迹共用 `verifier/observation.py` 的满足项变化比较。

验证服务为不自行记账的模型适配器统计实际尝试次数，包括传输重试、报告修复和最终失败。
使用 `Chat` 自动记账时，服务不重复增加调用次数。图像请求额度仍由共享图像执行器单独统计。

## Skill 与模板

`src/skills/` 是应用运行时提示资产，由 Python 按职责加载。
目录浏览只读取名称和描述；具体调用才读取正文及所需参考文件。
动作映射放在 `repair/action-hints/references/action-map.md`；五类编辑模板实际参与指令渲染。
工具 schema、预算和 `allowed_plan` 由代码产生，Skill 解释使用原则，不维护另一份合法组合表。

写作参考：[OpenAI skill-creator](https://github.com/openai/codex/blob/main/codex-rs/skills/src/assets/samples/skill-creator/SKILL.md)
和 [Anthropic skill-creator](https://github.com/anthropics/skills/blob/main/skills/skill-creator/SKILL.md)。
采用简短入口、按需参考与行为验证；没有把外部仓库的整套模板复制到项目中。

## 归档边界

旧 Planner、随机策略、提示改写、Auditor、旧运行脚本、包装模块及离线语义比较工具保留在本地
`tmp/retired/`，保留原相对路径；归档清单为 `tmp/retired/index.json`。
运行代码不导入该目录，测试不收集它，Git 忽略它。需要恢复消融时，先恢复完整依赖与测试。

旧实验摘要、样本、响应回放和过时说明一并归档；历史证据索引位于本地
`tmp/retired/experiments/index.json`。正式仓库不保留 `experiments/` 或 `improve/`，
运行与测试不依赖这些备份。生成数据、运行图片及临时记录不进入源代码目录。

运行方式和比较规则见 [实验协议](EXPERIMENTS.md)，当前结论见 [状态](STATUS.md)。
