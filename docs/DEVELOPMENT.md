# HJ02 开发文档

项目架构、实验协议、运行与排错都在这一份里。

- [一、架构](#一架构)
- [二、仓库文件树](#二仓库文件树)
- [三、四种方法](#三四种方法)
- [四、六个工具](#四六个工具)
- [五、loop 模式的保护](#五loop-模式的保护)
- [六、Skill 系统](#六skill-系统)
- [七、实验协议](#七实验协议)
- [八、运行手册](#八运行手册)
- [九、排错](#九排错)
- [十、未实现](#十未实现)

---

# 一、架构

## 与提案的对应

提案定义的三个核心模块，在代码里一一对应：

| 提案原文 | 代码位置 | 职责 |
|---|---|---|
| The constraint parsing module | `src/agent/modules/parse.py` | 场景描述 → 结构化约束，**解析后冻结** |
| The verification and diagnosis module | `src/agent/modules/verify_diagnose.py` | 逐条校验 → 满足度向量 → 根因诊断 |
| The repair decision module | `src/agent/modules/repair.py` | 依据诊断路由修复 |

三个模块由 `src/agent/harness.py` 编排成闭环，修复阶段有两种实现（见第三节）。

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

# 二、仓库文件树

只列受版本控制的文件；`outputs/` 与 `data/processed/` 是运行产物，见第七节。

```
hj02/
├── README.md                                        46
├── conftest.py                                       3
├── requirements.txt
├── .gitignore
│
├── .github/workflows/
│   ├── ci.yml                                      126   lint + pytest + skills + 无硬编码 prompt + 数据格式
│   └── docs.yml                                     54   文档命令存在性 + 无过期说明
│
├── config/
│   ├── config.yaml                                  30   主配置（mode: loop，budget: 8）
│   ├── config.rule.yaml                             34   mode: rule 的副本，跑规则对照组
│   └── .env.example                                      密钥模板（真实 .env 不入库）
│
├── data/raw/
│   └── geneval2_data.jsonl                              官方 GenEval2 800 条（原始，不可再生）
│
├── docs/DEVELOPMENT.md                             322   本文件
│
├── scripts/                                              实验入口
│   ├── dataset.py                                   58   官方数据 → dev 20 / test 80
│   ├── runagent.py                                  31   跑 agent（loop 或 rule）
│   ├── runbaseline.py                              140   跑 B0 / B1
│   ├── summary.py                                   31   出汇总表
│   └── annotate.py                                  39   导出人工抽检 CSV
│
├── src/
│   │
│   ├── core/                                             基础设施
│   │   ├── config.py                                27   配置加载 + ROOT
│   │   ├── errors.py                                41   AgentError + classify（错误码/可重试/终态）
│   │   ├── llm.py                                  105   Chat（唯一 HTTP 出口，含重试）
│   │   ├── ledger.py                                18   记账：exec / calls / tokens / 耗时
│   │   ├── images.py                                40   图片下载落盘
│   │   └── rundir.py                                73   时间戳运行目录 + meta.json
│   │
│   ├── skills/                                           ★ 资产层：所有 prompt 外置
│   │   ├── loader.py                                65   渐进披露加载（frontmatter + 正文 + references）
│   │   ├── registry.py                              26   技能目录（name + description）
│   │   │
│   │   ├── extract/                                      ① 约束解析
│   │   │   ├── objects/      SKILL.md 28  + references/numeral-table.md 26
│   │   │   ├── structure/    SKILL.md 35  + references/{relation-table 33, attribute-lexicon 33}.md
│   │   │   ├── count/        SKILL.md 28  + references/expansion-rules.md 24
│   │   │   ├── attribute/    SKILL.md 30  + references/extraction-rules.md 33
│   │   │   ├── spatial/      SKILL.md 35  + references/extraction-rules.md 46
│   │   │   └── action/       SKILL.md 24  + references/extraction-rules.md 43
│   │   │
│   │   ├── verify/                                       ② 校验
│   │   │   ├── judge/        SKILL.md 37  + references/{count 29, attribute 35, spatial 28, action 167}.md
│   │   │   └── auditor/      SKILL.md 26                  受限存疑复核
│   │   │
│   │   ├── diagnose/                                     ② 诊断
│   │   │   └── rootcause/    SKILL.md 35  + references/{taxonomy 56, localizability 37}.md
│   │   │
│   │   ├── repair/                                       ③ 修复（rule 模式）
│   │   │   ├── policy/       SKILL.md 43  + references/routing-examples.md 54
│   │   │   ├── action-hints/ SKILL.md                          97 个动词的编辑片段
│   │   │   ├── rewriter/     SKILL.md 24
│   │   │   └── templates/    add-object 34 · remove-object 30 · change-attribute 42
│   │   │                     · change-relation 34 · change-action 36
│   │   │
│   │   └── agent/                                        ③ 修复（loop 模式）
│   │       ├── director/     SKILL.md 70                  身份 + 默认 edit + 输出格式
│   │       ├── tool-guide/   SKILL.md 66                  六工具说明 + 速查表
│   │       └── reject-guide/ SKILL.md 39                  被拒后怎么改
│   │
│   ├── data/                                             约束
│   │   ├── constraints.py                           64   Type 四类 + Constraint + 语义访问器
│   │   ├── expand.py                               102   确定性展开（数量/方位/去重/编号）
│   │   ├── parser.py                                61   四路提取编排
│   │   └── loader.py                                 9   jsonl 读取
│   │
│   ├── gen/
│   │   ├── factory.py                               12   provider → adapter
│   │   └── adapters/
│   │       ├── seedream.py                          28   火山方舟
│   │       └── qwenimage.py                         51   阿里云百炼
│   │
│   ├── verifier/
│   │   ├── state.py                                 28   State 三态 + Verdict
│   │   ├── vector.py                                58   SatisfactionVector
│   │   └── judge.py                                 70   VLMJudge（解析防御 + 重试）
│   │
│   ├── agent/                                            ★ 执行层
│   │   ├── harness.py                              316   双模式编排 + 在线判定 + 存图 + 轨迹
│   │   ├── loop.py                                 232   模型驱动主循环（LoopState）
│   │   ├── loop_policy.py                          156   预算与防呆（唯一硬预算=图像次数）
│   │   ├── auditor.py                               92   受限存疑复核
│   │   ├── runstate.py                              75   Workspace / Round
│   │   ├── diagnosis.py                             87   诊断器（规则 / LLM）
│   │   ├── instructions.py                          76   编辑指令模板渲染
│   │   ├── rewrite.py                               19   保义改写池
│   │   │
│   │   ├── modules/                                     对应提案三模块
│   │   │   ├── parse.py                             26   ① 解析并冻结（FrozenConstraints）
│   │   │   ├── verify_diagnose.py                   31   ② 向量 + 诊断
│   │   │   └── repair.py                            17   ③ 委托给 loop 或 strategy
│   │   │
│   │   ├── tools/
│   │   │   ├── base.py                              24   Tool 声明
│   │   │   └── builtin.py                           86   六工具执行体
│   │   │
│   │   └── strategy/
│   │       ├── base.py                              27   Action + rank_blocking
│   │       ├── rule.py                             134   ★ edit 优先 + 四种 resample 例外
│   │       ├── random.py                            14   消融
│   │       └── planner.py                           44   消融（LLM 决策）
│   │
│   ├── baselines/
│   │   └── baselines.py                             42   B0 / B1（严格 n 次调用，返回全部候选）
│   │
│   └── eval/
│       ├── metrics.py                               59   prompt_rate + 分类型 + 原子性分桶
│       ├── cost.py                                   6   成本汇总
│       └── report.py                                63   汇总表 + 归一化效率
│
├── tests/                                                172 个用例，不联网
│   ├── fakes.py                                     33   Fake{Generator,Judge,Parser}
│   ├── conftest.py                                  21
│   ├── smoke.py                                     88   端到端冒烟（两种模式跑满预算）
│   ├── test_loop.py                                292
│   ├── test_policy.py                              161
│   ├── test_eval.py                                 98
│   ├── test_harness.py                              83
│   ├── test_auditor.py                              80
│   ├── test_skills.py                               76
│   ├── test_modules.py                              72
│   ├── test_baselines.py                            67
│   ├── test_parser.py                               54
│   ├── test_expand.py                               52
│   ├── test_rundir.py                               46
│   ├── test_instructions.py                         42
│   ├── test_llm.py                                  39
│   ├── test_core.py                                 38
│   ├── test_diagnosis.py                            36
│   ├── test_vector.py                               36
│   ├── test_ledger.py                               18
│   ├── test_workspace.py                            13
│   └── test_loader.py                               12
│
└── tools/
    └── doctor.py                                   283   API 自检（模型可见性 / 判官 / 出图 / 密钥）
```

依赖方向单向：`scripts → agent → skills/data/gen/verifier → core`。

---

# 三、四种方法

四条管线共享同一套骨架，只在「怎么产生图像」上分叉。

```
prompt
  │
  ├─ scripts/dataset.py 准备好的 dev / test 数据
  │
  ▼
【解析】src/data/parser.py → ParseModule
  四路提取（objects / structure / count / attribute / spatial / action）
  → 确定性展开（expand.py）
  → 冻结为 FrozenConstraints（之后任何模块只读，不可增删改）
  │
  ▼
【分叉】—— 四种方法从这里开始不同
  │
  ▼
【判定】src/verifier/judge.py → SatisfactionVector
  每条约束一个 Verdict(state ∈ {satisfied, uncertain, violated}, score ∈ [0,1])
  │
  ▼
【记账】src/core/ledger.py
  图像调用 = exec，LLM 调用 = calls，另记 tokens 与耗时
```

## B0 · 直接提示

```
prompt ──► generate × 1 ──► judge × 1 ──► 结束
```

| 项 | 值 |
|---|---|
| 图像调用 | **1** |
| LLM 调用 | 解析 3 + 判定 1 |
| 代码 | `src/baselines/baselines.py::run_direct` |
| 入口 | `scripts/runbaseline.py --method b0` |

下界。回答「单次生成能到什么水平」。

## B1 · 等预算 best-of-N

```
prompt ──► ┌ generate #1 ──► judge ─┐
           ├ generate #2 ──► judge ─┤
           ├ ...                    ├──► 按满足条数取最高 ──► 用它已有的判定 ──► 结束
           └ generate #8 ──► judge ─┘
             （8 张候选全部落盘，selected_index 记进轨迹）
```

| 项 | 值 |
|---|---|
| 图像调用 | **8**（与 agent 的 budget 严格对齐） |
| LLM 调用 | 解析 3 + rerank 8 |
| 代码 | `src/baselines/baselines.py::run_bestofn` |
| 入口 | `scripts/runbaseline.py --method b1` |

纯采样，没有任何修复。回答「同样的钱只靠多抽几次能到什么水平」——
这是本方案最核心的对照。

**选中的那张不再二次判定**：候选阶段已经判过，
对同一张图再判一次会因 VLM 抖动给出矛盾结论。

## Agent-rule · 人定规则

```
generate × 1 ──► judge
                  │
                  ▼
        ┌──────────────────────────┐
        │ src/agent/strategy/rule.py│
        │  _resample_reason()       │
        └──────────────────────────┘
                  │
        ┌─────────┴──────────┐
        ▼                    ▼
   【resample】          【edit】← 默认
   四种例外              其余全部
        │                    │
        └─────────┬──────────┘
                  ▼
          judge ──► 循环（≤ budget 次）
```

四种 resample 例外（`rule.py::_resample_reason`）：

| # | 条件 | 判据 |
|---|---|---|
| ① | 修不完 | 阻塞条数 > 剩余图像执行次数 |
| ② | 底图太差 | 覆盖率 < 30% 且不止一条待修 |
| ③ | 改不动 | 同一张图上编辑达 `max_repair` 次且分数无提升 |
| ④ | 删实例 | 数量偏多，删除会破坏其它已满足约束 |

**关键细节**：edit 计数只在同一张图上累计。一旦 resample 换了底图，
旧图的失败经验作废——否则新图会立刻被判「改不动」，陷入 resample 死循环。
连续 resample 上限 2 次，且若前几次 resample 没能减少阻塞集，就不再重采样。

| 项 | 值 |
|---|---|
| 图像调用 | **≤8**（初始 1 + 修复 ≤7） |
| 决策者 | 人写死的 if/else |
| 代码 | `src/agent/strategy/rule.py` + `src/agent/harness.py::_run_rule_loop` |
| 入口 | `scripts/runagent.py --config config/config.rule.yaml` |

回答「人预先规定的编辑/重来边界有没有用」。

## Agent-loop · 模型自主

```
generate × 1 ──► judge
                  │
                  ▼
        ┌───────────────────────────┐
        │ 状态摘要（每轮回传模型）      │
        │  当前覆盖率 / 历史最好       │
        │  图像预算 已用/上限          │
        │  阻塞 N 条 vs 剩 M 次        │
        │  可回滚的轮次                │
        │  已用过的编辑思路            │
        └───────────────────────────┘
                  │
                  ▼
        模型输出 JSON：{thinking, tool_calls}
                  │
                  ▼
        ┌───────────────────────────┐
        │ src/agent/loop_policy.py   │
        │  唯一的硬预算：图像执行次数  │
        │  + 六条防呆（见第五节）      │
        └───────────────────────────┘
                  │
                  ▼
        自己选六个工具之一：
        edit（主力）· generate（配额 1）· inspect · compare · rollback · give_up
                  │
                  ▼
        judge ──► 循环（≤ budget 次）
```

| 项 | 值 |
|---|---|
| 图像调用 | **≤8**（1 初始 + ≤7 修复） |
| 决策者 | 模型 |
| 代码 | `src/agent/loop.py` + `src/agent/loop_policy.py` |
| 入口 | `scripts/runagent.py` |

回答「把同样的资源交给模型自己支配，比人工规则好还是差」。

## 四者对照

| | 图像调用 | 修复方式 | 决策者 | 回答的问题 |
|---|---|---|---|---|
| **B0** | 1 | 无 | — | 单次生成的水平 |
| **B1** | 8 | 8 张独立采样 | — | 纯采样的上限 |
| **Agent-rule** | ≤8 | 1 张 + 定向编辑 | 人工规则 | 人工边界是否有效 |
| **Agent-loop** | ≤8 | 1 张 + 定向编辑 | 模型 | 模型自主的增益与代价 |

**两组核心对照：**

```
Agent vs B1        增益来自「定向修复」还是「多生成几张」？
Agent-loop vs rule 模型决策比人工规则好多少，贵多少？
```

**对齐的是图像模型调用次数。** 两者都是付费调用，同样 8 次就是同样成本；
B1 有 8 个独立起点，agent 有 1 个起点改 7 次——这个差异正是实验要回答的问题。

---

# 四、六个工具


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

# 五、loop 模式的保护

loop 模式把决策权交给模型。保留下来的规则只防失控，不替它做规划。

| # | 保护 | 机制 | 拒绝码 |
|---|---|---|---|
| ① | **图像预算** | `action_budget` 上限 | `exec_budget` |
| ② | 重复查询 | 同参数只读工具只准一次 | `duplicate_call` |
| ③ | **编辑语义去重** | 指令词干化后取前 4 个实词做指纹 | `edit_repeat` |
| ④ | **generate 配额** | 初始 1 次 + 逃生舱 1 次，其余必须 edit | `generate_too_early` / `generate_budget` |
| ⑤ | **退化自动回滚** | 覆盖率低于历史最好 20% 时自动回滚到 best | `auto_rollback` |
| ⑥ | 无进展终止 | 连续 6 轮没产生新图 | `no_progress` |

其中 ②③④⑤⑥ 是纯粹的防呆，① 才是实验契约要求的硬预算。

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

# 六、Skill 系统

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

五组共 15 个技能：

| 组 | 数量 | 技能 |
|---|---|---|
| `extract` | 6 | objects · structure · count · attribute · spatial · action |
| `verify` | 2 | judge · auditor |
| `diagnose` | 1 | rootcause |
| `repair` | 3 | policy · rewriter · **action-hints** |
| `agent` | 3 | director · tool-guide · reject-guide |

## 动作动词库

动作类约束最难判定也最难修，单独放在两处 skill 里：

| 位置 | 内容 | 谁用 |
|---|---|---|
| `verify/judge/references/action.md` | **约 150 个动词**的判定标准，按 10 类组织（互动 / 追逐 / 位移 / 持握 / 穿戴 / 饮食 / 骑乘 / 投掷 / 制造 / 感知） | 判官 |
| `repair/action-hints/SKILL.md` | **97 个动词**的英文编辑片段，写明「画面要变成什么样」 | `instructions.py` |

**GenEval2 实测只用到 3 个动词**（playing 30、chasing 28、jumping 28，
占全部 86 个 verb 问句），但动词库按泛化设计——换数据集时只需改这两个 markdown，
不用动代码。

`instructions.py::action_hints()` 在首次调用时解析 `action-hints/SKILL.md`
的 `## <动词>` 段落并缓存；未收录的动词回退到通用模板。

`tests/test_skills.py::test_no_hardcoded_prompts_in_src` 会扫描源码，
防止有人把 prompt 写回 Python 文件。

---

# 七、实验协议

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

# 八、运行手册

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

# 九、排错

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

# 十、未实现

| 项 | 说明 |
|---|---|
| 判官交叉验证 | 第二个 VLM 交叉判定 + 人工抽检，尚未跑 |
| 跨生成器实验 | Qwen-Image 那组尚未跑 |
| 消融实验 | 5 个开关已实现，尚未跑 |
| Gradio 演示 | 未做 |
