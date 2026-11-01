# HJ02 开发文档

项目架构、实验协议、运行与排错都在这一份里。

- [一、架构](#一架构)
- [二、两种修复模式](#二两种修复模式)
- [三、六个工具](#三六个工具)
- [四、四条兜底](#四四条兜底)
- [五、Skill 系统](#五skill-系统)
- [六、实验协议](#六实验协议)
- [七、运行手册](#七运行手册)
- [八、排错](#八排错)
- [九、未实现](#九未实现)

---

# 一、架构

> 文件级完整树图 + 四种方法（B0 / B1 / loop / rule）的实现逻辑树与对应代码，
> 见 [ARCHITECTURE_TREE.md](ARCHITECTURE_TREE.md)。

## 与提案的对应

提案定义的三个核心模块，在代码里一一对应：

| 提案原文 | 代码位置 | 职责 |
|---|---|---|
| The constraint parsing module | `src/agent/modules/parse.py` | 场景描述 → 结构化约束，**解析后冻结** |
| The verification and diagnosis module | `src/agent/modules/verify_diagnose.py` | 逐条校验 → 满足度向量 → 根因诊断 |
| The repair decision module | `src/agent/modules/repair.py` | 依据诊断路由修复 |

三个模块由 `src/agent/harness.py` 编排成闭环，修复阶段有两种实现（见第二节）。

## 分层

```
scripts/  tools/                     实验入口与辅助工具
        │
src/agent/                           执行层
  ├── harness.py      闭环编排 + 记账 + 轨迹（双模式）
  ├── modules/        三个核心模块（对应提案）
  │   ├── parse.py              ① 解析并冻结
  │   ├── verify_diagnose.py    ② 校验→向量→诊断
  │   └── repair.py             ③ 修复（委托给 loop 或 strategy）
  ├── loop.py         模型驱动主循环
  ├── loop_policy.py  循环策略：图像预算 / LLM 预算 / 白名单 / 去重 / 轮次
  ├── tools/          模型可调用的六个工具
  ├── strategy/       规则策略族（rule 模式或消融）
  ├── diagnosis.py    根因诊断器（规则 / LLM）
  ├── instructions.py 编辑指令模板渲染
  ├── runstate.py     状态（Workspace / Round）
  └── rewrite.py      改写池
        │
src/skills/                          ★ 资产层：所有 prompt 外置
  ├── extract/      6 个约束提取器
  ├── verify/       judge（+ 四类判定细则）
  ├── diagnose/     rootcause（+ 分类表 + 可修性判据）
  ├── repair/       policy · rewriter · templates/（5 个编辑模板）
  └── agent/        director（导演身份与输出格式）· tool-guide（工具说明书）
        │
src/data/  src/gen/  src/verifier/   约束定义 · 生成器 · 校验
        │
src/core/                            协议 · 错误 · 预算 · LLM · 记账 · 配置

src/baselines/   B0 / B1       src/eval/   指标 · 成本 · 报告
```

依赖方向单向：`agent → skills/data/gen/verifier → core`，`src` 不依赖 `scripts`。

## 约束冻结怎么保证

1. `ParseModule.run()` 只被 `harness._loop()` 调用一次
2. 返回 `FrozenConstraints`（tuple 子类，无 append/remove）
3. 之后所有模块只读 `ws.constraints`
4. loop 模式的 system prompt 明确写「约束已冻结，不可新增/删除/修改」

## 满足度向量

`src/verifier/vector.py` 的 `SatisfactionVector`：

```python
full()            # 接受门：全部 satisfied（空向量不算通过）
blocking()        # 阻塞集 F_t
coverage()        # 已满足条数
geomean_score()   # prompt 级评分（任一为 0 则整体趋 0）
```

每位分量是 `Verdict(state, score, region, evidence)`，`score ∈ [0,1]` 是连续分量。

## 约束类型

四类，与提案一致：

| 类型 | 参数结构 | 说明 |
|---|---|---|
| `count` | `{mode: exact\|exist, n: 5}` | 每个物体固定产出两条 |
| `attribute` | `{attr, value}` | color / material / pattern / shape / pose / state |
| `spatial` | `{relation, reference}` | 8 种规范方位 |
| `action` | `{action, object}` | 可见动作与施受关系 |

依赖顺序 `count > spatial > attribute > action`：物体不存在时改属性没意义；重排布局会移动实例，可能作废属性编辑。

---

# 二、两种修复模式

`config.yaml` 的 `agent.mode` 控制修复阶段由谁决策。

## loop（模型自主）

```
初始图 → 校验 → 诊断
      ↓
   ┌──────────────────────────────┐
   │ 模型读状态 + 工具菜单          │
   │   ↓ 输出 JSON tool_calls      │
   │ LoopPolicy：白名单/预算/去重   │
   │   ↓                           │
   │ Harness 执行工具               │
   │   ↓ 结果回传                   │
   │ 模型读结果 → 继续/停止          │
   └──────────────────────────────┘
      ↓
   终止：模型不再调用工具 / 预算耗尽 / give_up / 轮次超限
```

终止原因：`model_finished` / `accepted` / `budget_exhausted` / `model_gave_up` / `no_progress` / `too_many_rejects` / `model_error`

## rule（规则策略）

```
每轮：校验 → 诊断 → RulePolicy.choose() → edit/resample
七步决策：
  ① 历史升级   edit 过 max_repair 次且分数未提升 → resample
  ② 重复保护   上一轮刚 resample 且无改善 → 跳过该目标
  ③ 可修性     diagnosis.localizable=False → resample
  ④ 依赖检查   主体未确认存在 → 不改它的属性/关系/动作
  ⑤ 空间关系   默认 resample（布局级问题）
  ⑥ 数量       过多 → resample；完全不可见 → resample
  ⑦ 其余       edit + 类型化指令模板
```

排序键：`(严重度, 家族依赖序, 存在性优先, 分数, id)`

终止原因：`accepted` / `budget_exhausted` / `max_rounds` / `verify_failed` / `generate_failed` / `error`

## 怎么选

| 模式 | 特点 | 成本 |
|---|---|---|
| `rule` | 可复现、可归因、便宜 | 每轮 1 次 verify |
| `loop` | 模型自主、能 inspect/rollback | 每轮 1 次模型决策 + verify |

**`loop` 的 LLM 成本是 `rule` 的 2~3 倍**（实测一条 prompt 约 12~36 次调用）。

---

# 三、六个工具

| 工具 | 图像执行 | LLM 调用 | 作用 |
|---|---|---|---|
| `generate` | 1 次 | 0 | 用提示重新生成整张图 |
| `edit` | 1 次 | 0 | 局部修改 |
| `inspect` | 0 | 1 次 | 只判指定约束 |
| `compare` | 0 | 2 次 | 对比两张图哪张更好 |
| `rollback` | 0 | 0 | 回到历史某轮（纯查表） |
| `give_up` | 0 | 0 | 主动放弃，返回 best-partial |

**唯一的硬预算**（`loop_policy.py`）：

| 预算 | 上限 | 说明 |
|---|---|---|
| 图像执行 | `agent.budget` | 与 B1 的 N 严格对齐；`inspect`/`compare`/`rollback` 不占这一项 |

**只读查询不设上限，只记账。** 查几次、改几次由模型自己权衡——
给它资源，而不是替它规划。同一查询重复调用仍会被拒（没有信息增益）。

`inspect` 和 `rollback` 是 agent 化的关键：模型可以**主动收集信息**和**回退重来**，而不是机械地「改或重来」。

---

# 四、loop 模式的保护

loop 模式把决策权交给模型。保留下来的规则只防失控，不替它做规划。

| # | 保护 | 机制 | 拒绝码 |
|---|---|---|---|
| ① | **图像预算** | `action_budget` 上限 | `exec_budget` |
| ② | 重复查询 | 同参数只读工具只准一次 | `duplicate_call` |
| ③ | **编辑语义去重** | 指令词干化后取前 4 个实词做指纹 | `edit_repeat` |
| ④ | **generate 配额** | 初始 1 次 + 逃生舱 1 次，其余必须 edit | `generate_too_early` / `generate_budget` |
| ⑤ | **退化自动回滚** | 覆盖率低于历史最好 20% 时自动回滚到 best | `auto_rollback` |
| ⑥ | 无进展终止 | 连续 6 轮没产生新图 | `no_progress` |

**轮次和只读调用次数都不设硬上限**——设了会抢先掐断图像预算，
让 agent 只花 1/8 的钱就退出，等预算对比就不成立了。

## 为什么限制 generate

如果 agent 靠反复 `generate`，它和 B1 best-of-N 就没有本质区别——
两者都在独立采样里挑最好的。

| 方法 | 图像调用构成 | 本质 |
|---|---|---|
| B1 best-of-N | 8 次 generate | 8 个独立样本里挑最好的 |
| Agent（正确版） | 1 次 generate + 7 次 edit | 在 1 个样本上做 7 次定向改进 |

**这才是「等预算对比」真正要证明的东西。** 所以 `generate` 被压成逃生舱：
只有连续多轮 edit 无进展（停滞）时才允许用 1 次。

## 四类终止兜底

| 兜底 | 机制 |
|---|---|
| 可重试错误重试 | `retryable` 类错误自动重试 1 次（间隔 1.5s） |
| 图片 URL 白名单 | 只接受状态里给过的图片 URL |
| 禁止零尝试放弃 | `give_up` 前必须至少执行过一次图像动作 |
| **交付回滚** | 任何非接受终止都交付历史最好的图，绝不交最差的 |

## 拒绝时给具体指引

模型被拒后不知道怎么办会空转。`skills/agent/reject-guide/SKILL.md` +
`loop.REJECT_HINT` 把每个拒绝码映射成具体做法，随拒绝信息一起回传模型。

连续被拒 4 次则终止（`too_many_rejects`），避免烧轮次。

---

# 五、Skill 系统

每个 skill 是 `group/name/SKILL.md` + 可选 `references/`，遵循 agent-skills 开放格式：

```markdown
---
name: judge
description: 对一张图逐条判定约束是否满足...
---
# 正文（规则、示例、输出格式）
```

**渐进披露三层**：

| 层 | 加载什么 | 何时 |
|---|---|---|
| 1 | `name` + `description` | `registry.catalog()` |
| 2 | `SKILL.md` 正文 | 需要时 `load_skill()` |
| 3 | `references/*.md` | 正文引用时 `skill.ref()` |

五组共 12 个技能：`extract`（6）、`verify`（1）、`diagnose`（1）、`repair`（2）、`agent`（2）。

`tests/test_skills.py::test_no_hardcoded_prompts_in_src` 会扫描源码，
防止有人把 prompt 写回 Python 文件。

---

# 六、实验协议

## 预算与可复现

- 一次 `generate` / `edit` 计 **1 Exec**；一次 LLM/VLM 调用计 **1 Call**（附 token）
- `max_rounds` 不得小于 `budget`，否则 agent 用不满预算，等预算对比不成立
- seed=42；判官 T=0。生成侧受 API 随机性影响，轨迹记录完整提示与输出 URL

当前默认：`budget = n = 8`，`max_rounds = 8`，`rewrites = 4`，`max_repair = 2`。

## 等预算口径

**对齐的是图像模型调用次数，不是 LLM 调用次数。**

| 方法 | 图像调用（Exec） | LLM 调用（Call） |
|---|---|---|
| B0 | 1 | 3 次解析 + 1 次最终判定 = 4 |
| B1 (N=8) | 8 | 3 次解析 + 8 次 rerank + 1 次最终判定 = 12 |
| Agent-rule | ≤8 | 3 次解析 + 1 次改写 + 每轮判定 |
| Agent-loop | ≤8 | 3 次解析 + 1 次改写 + 每轮模型决策与判定 |

理由：图像调用是成本主体（1 张图 ≈ 数百次文本调用），提案原文的
"strictly aligned **total image model calls**" 指的也是这一项。
LLM 调用不做人为限制，但完整记账并报告。

## 实验矩阵

| 编号 | 生成器 | 判官 | 数据 | 目的 |
|---|---|---|---|---|
| B0 | Seedream 5.0 | Qwen3-VL | dev 20 / test 80 | 直接提示下界 |
| B1 | Seedream 5.0 | Qwen3-VL | dev 20 / test 80 | 等预算 best-of-N（N=8） |
| Agent-loop | Seedream 5.0 | Qwen3-VL | dev 20 / test 80 | 模型自主决策（主路径） |
| Agent-rule | Seedream 5.0 | Qwen3-VL | dev 20 / test 80 | 规则策略（对照） |
| 跨生成器 | Qwen-Image | Qwen3-VL | dev 20 | 增益方向是否跨模型成立 |
| 判官交叉 | Seedream 5.0 | 第二个 VLM + 人工 | 抽样 40 | judge-human 一致率 |

## 消融（`config.agent.ablation`）

| 开关 | 去掉什么 | 适用模式 |
|---|---|---|
| `no_rewrites` | 改写池 | 两者 |
| `no_diagnose` | 根因诊断 | 两者 |
| `llm_diagnose` | 规则诊断 → LLM 诊断 | 两者 |
| `random_policy` | 规则 → 随机 | 仅 rule |
| `planner` | 规则 → LLM 决策 | 仅 rule |

## 判定与接受

| 概念 | 定义 |
|---|---|
| 三态 | `satisfied` / `uncertain` / `violated` |
| 保守策略 | `uncertain` 按未满足处理 |
| 接受门 | 全部 `satisfied` |
| final 校验 | 约束非空、判定条数一致、无 `uncertain` |
| 回退 | 预算耗尽 → best-partial（覆盖率 → 几何平均分 → 更早候选） |

## 指标

| 指标 | 计算 | 代码 |
|---|---|---|
| `prompt_rate` | 全部约束满足的 prompt 占比 | `eval/metrics.py` |
| `type_<family>` | 按 count/attribute/spatial/action 拆分 | 同上 |
| `atom<K>` | **按原子性 K 分桶的通过率** | `atomicity_buckets()` |
| `exec` / `calls` / `tokens` / `secs` | 成本 | `eval/cost.py` |
| `dP` | 相对基线的增益 | `eval/report.py::efficiency` |
| `dP_per_exec` / `dP_per_call` / `dP_per_kTok` | **归一化效率** | 同上 |

**评测口径**：取 `final_image` 对应那一轮的判定，而不是 `rounds[-1]`
（预算耗尽时会回退 best-partial，那张图可能不是最后一轮）。

`scripts.summary --runs A B C` 默认用第一个 run 作增量基线，也可传 `--baseline`。

## 数据

- 官方 GenEval2（800 条）：`data/raw/geneval2_data.jsonl`
- `python -m scripts.dataset` 转成项目格式并切分
- `atoms` 来自 benchmark 标注，用于分类型统计参考
- agent 的约束由 Parser 从 prompt 解析得到（四路提取 + 确定性展开）

## 运行产物

**每次实验产生一个带时间戳的独立目录，永不覆盖。**

```
outputs/runs/20260115-164512_main_loop/
├── meta.json          这次跑的完整配置 + git commit
├── trajectories/      每条 prompt 一个轨迹
└── images/            全部轮次与全部候选的图
```

命名规则：`{prompt_id}_r{轮次}_c{候选号}.{ext}`，无候选号即该轮唯一图。

| 方法 | 图片命名 |
|---|---|
| B0 | `ge2_0000_r1_c1.png` |
| B1 | `ge2_0000_r1_c1..c8.png`（8 张候选全存） |
| Agent | `ge2_0000_r0.png` 初始，`_r1.png` 起为每轮修复 |

`meta.json` 记录 `generator` / `mode` / `budget` / `ablation` / `git_commit`，
任何时候都能回答「这个结果是用什么配置跑出来的」。

`summary.py --runs main_loop` 传实验名会**自动取最新一次**运行。

## 轨迹格式

```
{
  prompt_id, method, mode{loop|rule}, strategy, atom_count,
  config{budget,max_rounds,rewrites,max_repair,llm_diagnose,validate_final,ablation},
  prompt, constraints[], rounds[], accepted, final_image, final_local,
  selected_index, stop_reason, errors[], rewrite_stats, audits[], ledger{...}
}
```

`rounds[]` 每项：

```
round_no, image, local, verdicts[{constraint_id,state,score,region,evidence}],
blocking[], diagnosis[{constraint_id,failure_type,localizable,reason,source}],
action{kind,arguments,constraint_id,reason}, reason
```

B1 的 `rounds[]` 还带 `candidate`（候选号）、`satisfied`（满足条数）、`selected`（是否被选中）。

---

# 七、运行手册

## 环境

```powershell
cd C:\cuhk\aims5701\project\hj02
uv venv --python 3.12
.\.venv\Scripts\Activate.ps1      # cmd 用 .venv\Scripts\activate.bat
uv pip install -r requirements.txt
python -c "import sys; print(sys.prefix)"   # 应指向 ...\hj02\.venv
python -m pytest -q
```

`Activate.ps1` 报「禁止运行脚本」时先执行 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`。

## 开跑前自检

```powershell
python -m tools.doctor
```

| 输出 | 含义 |
|---|---|
| `5 passed, 0 failed` | 全通，可开跑 |
| `403 access_denied` | key 有效但该模型未授权 → 控制台开通模型 |
| `401 invalid_api_key` | key 无效或没读到 |
| `404 model not exist` | 模型 id 写错或未开通 |
| `timeout / connection` | 网络问题 |

单项检查：`python -m tools.doctor --only judge`

## 常用命令

```powershell
# 数据准备
python -m scripts.dataset

# 三条真机实验
python -m scripts.runbaseline --exp b0_dev    --split dev --method b0 --limit 10
python -m scripts.runbaseline --exp b1_dev    --split dev --method b1 --limit 10
python -m scripts.runagent    --exp main_loop --split dev --limit 10

# 规则策略对照（用独立配置，不动主配置）
python -m scripts.runagent --exp main_rule --split dev --limit 10 ^
    --config config/config.rule.yaml

# 跨生成器
python -m scripts.runagent --exp main_qwen --split dev --limit 10 --generator qwenimage

# 出表（传实验名自动取最新一次运行）
python -m scripts.summary --runs b0_dev main_loop b1_dev main_rule --baseline b0_dev

# 人工抽检
python -m scripts.annotate --exp main_loop --limit 40
```

`--limit N` 只跑前 N 条。`--generator` 不传时用 `config.yaml` 里的默认值。

**注意**：本项目只跑真实 API，没有 mock 生成器。测试用 `tests/fakes.py` 的替身，
不进生产路径。

## 成本估算

| 实验 | prompt 数 | 图像调用 | LLM 调用 | 耗时 |
|---|---|---|---|---|
| B0 dev | 20 | 20 | ~80 | 5 分钟 |
| B1 dev (N=8) | 20 | 160 | ~240 | 20 分钟 |
| Agent-rule dev | 20 | 20~160 | ~200 | 15~40 分钟 |
| Agent-loop dev | 20 | 20~160 | ~500 | 40~90 分钟 |

test 80 条按比例放大 4 倍。

---

# 八、排错

| 现象 | 原因 | 处理 |
|---|---|---|
| `ModuleNotFoundError: yaml` | 没激活 venv | 激活或直接用 `.venv\Scripts\python.exe` |
| `KeyError: DASHSCOPE_API_KEY` | 没读到 `.env` | 确认在项目根目录运行 |
| `stop_reason: generate_failed` | 生成器连续两次失败 | 看轨迹 `errors[]` |
| `stop_reason: verify_failed` | 判官返回空 | 看判官原始输出 |
| `stop_reason: model_gave_up` | 模型主动放弃 | 看 `errors[]` 是否全是网络故障 |
| `stop_reason: no_progress` | 连续 6 轮没产生新图 | 调 `loop_policy.MAX_IDLE_TURNS` |
| `stop_reason: too_many_rejects` | 连续被拒 8 次 | 看 `history` 里模型的重复调用 |
| `stop_reason: budget_exhausted` | 图像预算用完 | 正常结束，交付历史最好的图 |
| `code: invalid_image` | 模型传了不存在的图片 URL | 已被白名单拦下，正常现象 |
| `code: edit_repeat` | 换汤不换药的重复编辑 | 已被语义去重拦下，正常现象 |
| `code: give_up_too_early` | 模型想零尝试放弃 | 已被拦下，正常现象 |
| `error: auth_denied / AccountOverdue` | 账号欠费或未授权 | 去对应厂商控制台处理 |
| `ProxyError` | 网络抖动 | 已自动重试；仍失败则重跑 |
| `prompt_rate` 全是 0 | 判官判定过严 | 检查 `skills/verify/judge/` |

## 调试轨迹

```powershell
# 列出最近几次运行
dir outputs\runs

# 看某次运行每条 prompt 的决策过程
python -c "import json,glob;d=sorted(glob.glob('outputs/runs/*main_loop'))[-1];[print(t['prompt_id'],r['round_no'],r['action'].get('kind'),r['blocking']) for f in glob.glob(d+'/trajectories/*.json') for t in [json.load(open(f,encoding='utf-8'))] for r in t['rounds']]"
```

关键字段：
- `mode` — 这次跑的哪种模式
- `rounds[].blocking` — 这一轮卡在哪些约束
- `rounds[].diagnosis` — 根因诊断
- `rounds[].action.arguments` — 模型调了什么工具、传了什么参数
- `rounds[].local` — 这一轮图片的本地路径
- `selected_index` — B1 选中了第几个候选
- `stop_reason` — 为什么结束
- `errors[]` — 每一步的失败原因（含错误码）

---

# 九、未实现

| 项 | 说明 |
|---|---|
| 判官交叉验证 | 第二个 VLM 交叉判定 + 人工抽检，尚未跑 |
| 跨生成器实验 | Qwen-Image 那组尚未跑 |
| 消融实验 | 5 个开关已实现，尚未跑 |
| Gradio 演示 | 未做 |
