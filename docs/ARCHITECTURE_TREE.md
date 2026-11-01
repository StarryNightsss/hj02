# HJ02 项目树图与四种方法实现逻辑

> 本文档全部以树形架构图展开：① 文件级完整树；② 四种方法的实现逻辑树；
> ③ 对应的关键代码（带文件:行号）；④ 实测轨迹佐证。
>
> 所有 `文件:行号` 均对应当前工作区代码。方法编号沿用
> [`README.md#L21-L25`](../README.md)：**B0 / B1 / Agent-loop / Agent-rule**。

---

## 目录

- [Part 0 · 总览：一次实验的四种走法](#part-0--总览一次实验的四种走法)
- [Part 1 · 文件级完整树图](#part-1--文件级完整树图)
- [Part 2 · 四种方法实现逻辑树](#part-2--四种方法实现逻辑树)
  - [2.1 B0 直接提示](#21-b0--直接提示direct-prompt)
  - [2.2 B1 等预算 best-of-N](#22-b1--等预算-best-of-n)
  - [2.3 Agent-loop 模型自主](#23-agent-loop--模型自主调用工具)
  - [2.4 Agent-rule 规则策略](#24-agent-rule--依赖感知规则策略)
- [Part 3 · 关键代码](#part-3--关键代码按方法归位)
- [Part 4 · 横向对比树](#part-4--横向对比树)
- [Part 5 · 实测轨迹佐证](#part-5--实测轨迹佐证)

---

# Part 0 · 总览：一次实验的四种走法

```
一条 GenEval2 prompt（dev/test 切分）
│
├─ 共用前置（四种方法都做，但记账口径不同）
│   ├─ Parser.parse(prompt)            → 结构化约束 + 冻结
│   └─ VLMJudge.verify(image, cons)    → 逐条三态判定（satisfied/uncertain/violated）
│
├─【B0】  直接提示 ────────────── 生成 1 张 → 判 1 次 → 结束
├─【B1】  等预算 best-of-N ────── 生成 8 张 → 每张判 1 次 → 挑最高 → 结束
├─【loop】Agent-循环 ──────────── 生成 1 张 → 校验/诊断 → 模型选工具 ×N → 接受或交付历史最好
└─【rule】Agent-规则 ──────────── 生成 1 张 → 校验/诊断 → 七步规则选动作 ×N → 接受或交付历史最好
```

两条入口脚本的分工：

```
scripts/runbaseline.py ──┬── method=b0 → src/baselines/baselines.py::run_direct
（无 Harness，无闭环）   └── method=b1 → src/baselines/baselines.py::run_bestofn

scripts/runagent.py ───── src/agent/harness.py::Harness.run
                            ├── config.yaml（mode: loop）      → _run_agent_loop
                            └── config.rule.yaml（mode: rule） → _run_rule_loop
```

**等预算口径**等于「图像模型调用次数 Exec」，上限都是 `budget = n = 8`（[`config/config.yaml:26,41`](../config/config.yaml)）。

---

# Part 1 · 文件级完整树图

## 1.1 全量项目树（含 4 次真实运行产物）

```
hj02/
│
├── README.md                              项目简介 · 快速开始 · 5 条核心设计
├── requirements.txt                       pyyaml 6.0.3 / requests 2.34.2 / pytest 9.2.0
├── conftest.py                            把项目根插进 sys.path
├── .gitignore                             .env / data/processed / outputs/runs/*/images/
├── _bug.py                                临时调试脚本：查 B1 选中候选的判定
├── _prog.py                               临时调试脚本：按 run 打印 best/exec/动作分布
│
├── .github/workflows/
│   ├── ci.yml                             pytest + ruff
│   └── docs.yml                           文档构建
│
├── config/
│   ├── config.yaml                        ★ 主配置：mode=loop, budget=8, n=8, ablation 4 开关
│   ├── config.rule.yaml                   ★ 同内容的 mode=rule 副本（规则策略对照组）
│   ├── .env.example                       需要的两个 key 名
│   └── .env                               实际 key（已 gitignore）
│
├── data/
│   ├── raw/
│   │   ├── geneval2_data.jsonl            官方 GenEval2 800 条
│   │   └── gen_eval2.jsonl                转换后备份
│   └── processed/
│       ├── dev.jsonl                      20 条（prompt / id / atom_count / atoms）
│       └── test.jsonl                     80 条
│
├── src/
│   ├── __init__.py
│   │
│   ├── core/                              ░ 地基层：协议 · 错误 · 预算 · LLM · 记账 · 目录
│   │   ├── config.py                      ROOT / load_env / Cfg（dict 点访问）/ load
│   │   ├── errors.py                      AgentError · HarnessError · BudgetExceeded · classify()
│   │   ├── budget.py                      RunBudget：先预占后执行（reserve_exec/reserve_call）
│   │   ├── ledger.py                      Ledger：exec / calls / tokens / secs 累计
│   │   ├── llm.py                         Chat（complete / complete_json / vision_json）
│   │   │                                  · ApiError · load_json 容错解析 · build_chat
│   │   ├── images.py                      save() 下载到本地 · mirror() 存进 run 目录
│   │   └── rundir.py                      make_run_dir（带时间戳、永不覆盖）· write_meta
│   │                                      · find_runs（实验名 → 最新目录）
│   │
│   ├── skills/                            ░ 资产层：所有 prompt 外置，源码里不许出现 prompt
│   │   ├── loader.py                      Skill 数据类 + frontmatter 解析 + ref() 懒加载
│   │   ├── registry.py                    分组缓存 · catalog()（渐进披露第 1 层）
│   │   │
│   │   ├── extract/                       ── ① 约束解析用 ──
│   │   │   ├── objects/     SKILL.md + references/numeral-table.md
│   │   │   ├── structure/   SKILL.md + references/relation-table.md
│   │   │   │                          + references/attribute-lexicon.md
│   │   │   ├── action/      SKILL.md + references/extraction-rules.md
│   │   │   ├── count/       SKILL.md + references/expansion-rules.md
│   │   │   ├── attribute/   SKILL.md + references/extraction-rules.md
│   │   │   └── spatial/     SKILL.md + references/extraction-rules.md
│   │   │
│   │   ├── verify/                        ── ② 校验用 ──
│   │   │   ├── judge/       SKILL.md + references/{count,attribute,spatial,action}.md
│   │   │   └── auditor/     SKILL.md          （存疑复核者）
│   │   │
│   │   ├── diagnose/                      ── ② 诊断用 ──
│   │   │   └── rootcause/   SKILL.md + references/taxonomy.md
│   │   │                              + references/localizability.md
│   │   ├── repair/                        ── ③ 修复用 ──
│   │   │   ├── policy/      SKILL.md + references/routing-examples.md  （Planner 消融）
│   │   │   ├── rewriter/    SKILL.md                                   （改写池）
│   │   │   └── templates/   add-object.md · remove-object.md · change-attribute.md
│   │   │                    · change-action.md · change-relation.md
│   │   └── agent/                         ── loop 模式专用 ──
│   │       ├── director/    SKILL.md   导演身份与输出格式
│   │       ├── tool-guide/  SKILL.md   六工具说明书
│   │       └── reject-guide/SKILL.md   每个拒绝码 → 具体做法
│   │
│   ├── data/                              ░ 约束定义与解析
│   │   ├── constraints.py                 Type 枚举 · FAMILY_ORDER/RANK · Constraint + 语义访问器
│   │   ├── expand.py                      to_number · normalize_relation · expand_count
│   │   │                                  · expand_spatial · render_text · dedupe · index
│   │   ├── parser.py                      Parser.parse = 四路提取（物体/结构/动作 + 确定性展开）
│   │   └── loader.py                      load_jsonl(path, limit)
│   │
│   ├── gen/                               ░ 图像生成
│   │   ├── factory.py                     build_generator(cfg, provider)
│   │   └── adapters/
│   │       ├── seedream.py                SeedreamGenerator.generate / .edit
│   │       └── qwenimage.py               QwenImageGenerator.generate / .edit
│   │
│   ├── verifier/                          ░ 判定与满足度向量
│   │   ├── state.py                       State(SAT/UNC/VIO) · Verdict + from_dict 防御
│   │   ├── judge.py                       build_prompt（按类型挂细则）· parse_output 防御
│   │   │                                  · VLMJudge.verify
│   │   └── vector.py                      SatisfactionVector：full/blocking/coverage/geomean
│   │
│   ├── agent/                             ░ 执行层：闭环
│   │   ├── harness.py                     ★ 编排器（双模式）· 记账 · 轨迹落盘 · 最终回滚
│   │   ├── loop.py                        ★ 模型驱动主循环 · 6 工具分发 · 4 条兜底 · REJECT_HINT
│   │   ├── loop_policy.py                 ★ 7 层保护 · 编辑指纹 · 上下文裁剪
│   │   ├── runstate.py                    Workspace（best_round/best_rewrite）· Round
│   │   ├── diagnosis.py                   RuleDiagnoser（类型+关键词）· LLMDiagnoser（回退）
│   │   ├── instructions.py                5 个类型化编辑模板 + PRESERVE 尾缀
│   │   ├── auditor.py                     受限存疑覆盖：三条件 + 可复核类别白名单
│   │   ├── rewrite.py                     Rewriter（LLM 改写池）· IdentityRewriter
│   │   ├── modules/                       ── 提案三模块 ──
│   │   │   ├── parse.py                   ParseModule.run → FrozenConstraints
│   │   │   ├── verify_diagnose.py         check() → vector · diagnose() → Diagnosis[]
│   │   │   └── repair.py                  RepairModule.run → Action（策略可替换）
│   │   ├── tools/
│   │   │   ├── base.py                    Tool 声明（name/description/params/read_only/costly）
│   │   │   └── builtin.py                 build_tools：generate/edit/inspect/compare/rollback/give_up
│   │   └── strategy/
│   │       ├── base.py                    Action · Decider · rank_blocking（排序键）
│   │       ├── rule.py                    ★ RulePolicy：①→⑦ 七步决策
│   │       ├── random.py                  RandomPolicy（消融）
│   │       └── planner.py                 Planner（LLM 决策器，消融）
│   │
│   ├── baselines/
│   │   └── baselines.py                   ★ run_direct（B0）· run_bestofn（B1）
│   │
│   └── eval/                              ░ 评测
│       ├── metrics.py                     prompt_ok · type_stats · final_verdicts（按图反查）
│       │                                  · atomicity_buckets · aggregate
│       ├── cost.py                        aggregate_cost：exec/calls/tokens/secs + 均值
│       └── report.py                      build_report → summary.csv · efficiency（dP 族）
│
├── scripts/                               ░ 实验入口
│   ├── dataset.py                         GenEval2 → dev 20 / test 80
│   ├── runbaseline.py                     ★ B0/B1 入口（with_retry + 失败轨迹）
│   ├── runagent.py                        ★ Agent 入口（loop/rule 由 config 决定）
│   ├── summary.py                         出表 → outputs/tables/summary.csv
│   └── annotate.py                        人工抽检 CSV
│
├── tools/
│   └── doctor.py                          API 自检 5 项（judge/generator/key/...）
│
├── docs/
│   ├── DEVELOPMENT.md                     开发文档：架构 · 实验协议 · 运行手册 · 排错
│   └── ARCHITECTURE_TREE.md               ★ 本文档
│
├── tests/                                 19 个测试文件，不联网（tests/fakes.py 替身）
│   ├── conftest.py                        make_cfg / make_backends / make_verdict
│   ├── fakes.py                           FakeGenerator · FakeJudge(ok_every) · FakeParser
│   ├── test_core.py          test_llm.py        test_rundir.py   test_ledger.py
│   ├── test_loader.py        test_parser.py     test_expand.py   test_vector.py
│   ├── test_skills.py        test_modules.py    test_instructions.py
│   ├── test_policy.py        test_diagnosis.py  test_auditor.py  test_workspace.py
│   ├── test_loop.py          test_harness.py    test_baselines.py
│   └── test_eval.py
│   （注：README 写「160 个用例」，`pytest -q` 以实际收集数为准）
│
└── outputs/
    ├── runs/                              ★ 4 次真实运行（见下）
    │   ├── 20261101-133226_b0_dev/         method=b0   · 10 条 · 5 accepted · 10 exec
    │   │   ├── meta.json
    │   │   ├── trajectories/  ge2_0358.json … ge2_0773.json   （10 个）
    │   │   └── images/        {pid}_r1_c1.jpeg                  （1 张/prompt）
    │   ├── 20261101-134047_b1_dev/         method=b1   · 10 条 · 4 accepted · 80 exec
    │   │   ├── meta.json
    │   │   ├── trajectories/  （10 个，每个 round 带 candidate/satisfied/selected）
    │   │   └── images/        {pid}_r1_c1..c8.jpeg             （8 张/prompt）
    │   ├── 20261101-134050_main_loop/      mode=loop   · 10 条 · 4 accepted · 10 exec
    │   │   ├── meta.json
    │   │   ├── trajectories/  （10 个，action.kind ∈ initial/edit/generate/auto_rollback）
    │   │   └── images/        {pid}_r0.jpeg 起                 （按轮次）
    │   └── 20261101-143009_main_rule/      mode=rule   · 6 条  · 3 accepted · 29 exec
    │       ├── meta.json
    │       ├── trajectories/  （6 个，action.kind ∈ accept/edit/resample）
    │       └── images/        {pid}_r1.jpeg 起
    └── tables/                             summary.csv（summary.py 产出）
```

## 1.2 文件职责速查（按层）

```
┌─ 入口层 ─────────────────────────────────────────────────────────┐
│ scripts/runbaseline.py   两方法共用骨架：parse → 生成 → 判定 → 存轨迹 │
│ scripts/runagent.py      两模式共用骨架：parse → rewrites → 生成 → 闭环│
│ scripts/summary.py       聚合 → dP / dP_per_exec / dP_per_call       │
└──────────────────────────────────────────────────────────────────┘
┌─ 编排层 ─────────────────────────────────────────────────────────┐
│ src/baselines/baselines.py  run_direct(1 图)  run_bestofn(N 图)     │
│ src/agent/harness.py        _loop → _run_agent_loop | _run_rule_loop│
│ src/agent/loop.py           AgentLoop.run（模型 ↔ 工具 交替）        │
│ src/agent/loop_policy.py    LoopPolicy（预算/去重/配额/退化）        │
│ src/agent/strategy/rule.py  RulePolicy.choose（①→⑦）                │
└──────────────────────────────────────────────────────────────────┘
┌─ 模块层（提案三模块，两模式相同）───────────────────────────────────┐
│ modules/parse.py            ① 解析并冻结                             │
│ modules/verify_diagnose.py  ② 校验 → 满足度向量 → 根因诊断           │
│ modules/repair.py           ③ 诊断 → 动作（委托 strategy/）           │
└──────────────────────────────────────────────────────────────────┘
┌─ 能力层 ─────────────────────────────────────────────────────────┐
│ data/parser.py + expand     约束产生（LLM 语义标注 + 确定性展开）      │
│ verifier/judge.py + vector  三态判定 + 满足度向量                     │
│ gen/adapters/*              generate / edit 两个原语                 │
│ skills/*                    所有 prompt 的唯一住所                   │
│ agent/tools/builtin.py      六工具（loop 才有）                      │
└──────────────────────────────────────────────────────────────────┘
```

---

# Part 2 · 四种方法实现逻辑树

四种方法共享同一个「解析 → 判定」前置，差别在于**生成与修复之间谁做决策、决策几次**。

## 2.0 共用前置（四种方法都走）

```
prompt: "a photo of two red apples next to a blue mug"
│
└─ Parser.parse()                                  src/data/parser.py:38
   ├─ ① _objects   ← skills/extract/objects (+numeral-table)        1 Call
   ├─ ② expand.expand_count  ── 每个物体强制产出 exact + exist 两条
   ├─ ③ _structure ← skills/extract/structure
   │                 (+relation-table +attribute-lexicon)            1 Call
   │    ├─ attributes[] → attribute 约束
   │    └─ relations[]  → expand.expand_spatial（8 种规范方位）
   ├─ ④ _actions   ← skills/extract/action (+extraction-rules)       1 Call
   ├─ ⑤ render_text  → 补可读问句
   ├─ ⑥ dedupe       → (type, subject, text) 去重
   └─ ⑦ index        → 统一编号 c1..cn  →  Constraint[]
         │
         └─ ParseModule.run → freeze() → FrozenConstraints（tuple 子类，无 append）
                                                          src/agent/modules/parse.py:19
         │
VLMJudge.verify(image, constraints)                   src/verifier/judge.py:84
   ├─ build_prompt: judge 正文 + 只挂「出现过的类型」的细则（渐进披露）
   ├─ chat.vision_json → parse_output 防御
   │    ├─ 漏条 → 补 uncertain
   │    ├─ 非法 state → 降级 uncertain
   │    ├─ 多余/重复 id → 丢弃
   │    └─ 按输入顺序重排
   └─ SatisfactionVector(Verdict[state, score, region, evidence])   src/verifier/vector.py
        ├─ full()          接受门：全部 satisfied（空向量不算过）
        ├─ blocking()      阻塞集 F_t
        ├─ coverage()      已满足条数
        └─ geomean_score() 任一为 0 则整体趋 0
```

**注意**：B0/B1 的 `parse` 只是一次性前置（B0 甚至不真正使用约束，见 2.1 的说明）；
Agent 的 `parse` 是闭环的**第 0 步**，且结果被冻结后不再重解析。

---

## 2.1 B0 · 直接提示（Direct Prompt）

### 逻辑树

```
run_direct(gen, prompt, ledger)                        src/baselines/baselines.py:4
│
├─ 调用脚本内骨架                                       scripts/runbaseline.py:68
│   ① Parser.parse(prompt)                    → constraints     1 Call
│   ② run_direct → gen.generate(prompt)       → img             1 Exec
│   ③ VLMJudge.verify(img, constraints)       → verdicts        1 Call
│   ④ mirror(img, outdir, f"{pid}_r1_c1")     → 本地存档
│   ⑤ accepted = all(state == satisfied)
│               stop_reason = "accepted" | "b0_done"
│
└─ 终止
   ├─ accepted        全部 satisfied
   ├─ b0_done         判定完成但未全满足（不再尝试）
   └─ error           parse / 生成 / 判定 失败（写 _failed 轨迹）
```

### 结构特点

```
无循环        1 Exec
无工具        1 Call（parse 2~3 次不计入 Exec）
无回退        final_image 恒等于唯一那张图
```

### 关于 B0 的实际语义（读码结论）

`runbaseline.py` 在 `method == b0` 时**确实先调用了 `parser.parse`**（[`scripts/runbaseline.py:90`](../scripts/runbaseline.py)），
但 `run_direct` 只把**原始 `it["prompt"]`** 传给生成器：

```python
img, err = with_retry(run_direct, gen, it["prompt"], ledger)   # scripts/runbaseline.py:98
```

解析出的 `constraints` 只用于最后一步判定的**评测标尺**，不进入生成提示。
因此 B0 是严格的「一次原始提示 → 一张图」，代价是白白多花了 2~3 次 parse 调用。
实测账本印证：`n=10, exec=10, calls=20`（10 次 verify + 10 次 parse，而 parse 内部
3 路提取只合并记 1 次 `add_call`）。

### 输出

```
rounds[] 恰好 1 条：
  { round_no:1, candidate:1, image, local, selected:true,
    satisfied:N, verdicts[], action:{kind:"b0"}, blocking:[], diagnosis:[], reason:"" }
```

---

## 2.2 B1 · 等预算 best-of-N

### 逻辑树

```
run_bestofn(gen, judge, prompt, constraints, n=8, ledger)   src/baselines/baselines.py:13
│
├─ for i in 1..n:                                   ← 8 次独立采样
│   ├─ img = gen.generate(prompt)                   1 Exec
│   ├─ verdicts = judge.verify(img, constraints)    1 Call
│   ├─ sat = count(state is SAT)
│   ├─ cands.append({index:i, image, verdicts, satisfied:sat})
│   └─ on_candidate(i, img, verdicts)               ← 脚本层回调（当前未接线）
│
├─ 选择规则（关键）
│   best = max(cands, key=lambda c: (c["satisfied"], -c["index"]))
│          └─ 先比满足条数；平手取「更早」的候选
│          └─ 注意：这里只比「条数」，不比比例、不比分数
│
└─ 终止
   ├─ accepted      被选中那张的 verdicts 全 satisfied
   └─ b1_done       判定完成但未全满足
```

### 脚本层如何落盘（与 B0 的差别）

```
scripts/runbaseline.py:126  candidate_rows(cands, outdir, pid)      scripts/runbaseline.py:43
│
├─ 把 8 个候选各自写成一条 round（round_no 恒为 1）
│    { round_no:1, candidate:i, image, local:{pid}_r1_c{i}.jpeg,
│      selected:(i == best.index), satisfied, verdicts[], action:{kind:"candidate"},
│      blocking:[非 satisfied 的 constraint_id], diagnosis:[], reason:"候选 i，满足 s/t" }
│
└─ 复用了候选阶段已算好的判定，不重判
   final_verdicts = chosen["verdicts"]     scripts/runbaseline.py:128-130
   （注释说明：对同一张图重判会因 VLM 抖动产生矛盾结论）
```

### 结构特点

```
8 Exec × 1 Call = 8 Exec + 8 次 verify（+ parse）
选择 = 一次 argmax，无信息反馈、无跨候选推理
图像之间互相独立，任何一个约束失败只能靠「碰运气抽到好的那张」
```

### 一个必须知道的实现细节

选择键用的是**满足条数**而不是**比例**，而 GenEval2 不同 prompt 的约束条数是变动的
（实测 8 ~ 12 条）。同一 prompt 内各候选共享同一份约束，所以条数比较仍然自洽；
但**跨 prompt 聚合时**，约束条数越多的 prompt 自然越难全通过——这正是 `eval/metrics.py`
额外提供 `atomicity_buckets()` 按原子性分桶的原因。
另外一个可见后果是平手取**最早**（`-c["index"]`），于是实测里 `c1` 被选中的比例很高（6/10）。

---

## 2.3 Agent-loop · 模型自主调用工具

### 逻辑树（总）

```
scripts/runagent.py:14                                          scripts/runagent.py
└─ Harness(...).run(prompt, pid)                                src/agent/harness.py:66
   │
   ├─ Workspace(prompt)  budget = cfg.agent.budget (=8)
   │
   └─ _loop(ws)                                                 src/agent/harness.py:79
      │
      ├─ ① 约束解析（一次 → 冻结）
      │    ws.constraints = ParseModule.run(prompt)             add_call
      │
      ├─ ② 改写池（no_rewrites=False 时）
      │    ws.rewrites = Rewriter(chat, M=4).rewrite(prompt)    add_call
      │    → skills/repair/rewriter
      │
      ├─ ③ 初始图
      │    image = _generate_with_retry(best_rewrite() or prompt, times=2)
      │    → generate  #1                                        add_exec（exec=1）
      │    失败 → stop_reason = generate_failed，直接结束
      │
      └─ ④ _run_agent_loop(ws, image)                           src/agent/harness.py:114
```

### `_run_agent_loop` 详细树

```
_run_agent_loop(ws, image)                                      harness.py:114
│
├─ tools  = build_tools(ctx)          → 6 个工具                 tools/builtin.py:10
├─ loop   = AgentLoop(chat, tools)
│
├─ 首轮校验   vector = verify(image, constraints)               add_call
│   └─ is_empty() → stop_reason = verify_failed
│
├─ policy = LoopPolicy(action_budget = budget - 1)   ← 已用掉 1 次 generate
│   policy.observe(coverage_ratio, n_blocking)
│   policy.best_image = image
│
├─ diagnoses = verify_mod.diagnose(vector, constraints)
├─ ws.rounds.append(Round(0, image, ..., action={kind:"initial"}))
│
├─ if vector.full():  accepted = True; stop = "accepted"; return    ← 一次就中
│
├─ state = _render_state(prompt, constraints, vector, diagnoses, budget, image)
│    ├─ 原始提示 / 冻结约束 / 当前图url / 满足度向量 / 阻塞约束
│    └─ 根因诊断 / 预算{上限, 已用} / 「约束已冻结不可修改」说明
│
├─ judge_now(img, tool_name, args)    ← 在线判定回调（每次新图立刻校验）
│    ├─ img == cache → 复用，不重复判
│    ├─ verify → _maybe_override（受限存疑覆盖）→ 更新 cache
│    ├─ diagnose(v) → ws.rounds.append(Round(n, ..., action={kind:tool_name}))
│    ├─ ws.final_image = img
│    └─ if full(): ws.accepted = True
│
└─ out = loop.run(ws, state)          ★ 模型驱动循环，见下
     │
     ├─ if ws.accepted  → stop = "accepted"
     ├─ elif cache["vector"].full() → accepted（补最终确认，防缓存漏判）
     └─ else 交付历史最好（best_round / policy.best_image）
           └─ 与最后一次尝试不同 → errors.append("final_rollback: ...")
           stop_reason = out["stop_reason"]
```

### `AgentLoop.run` 内层循环树

```
AgentLoop.run(ws, state_text)                                  src/agent/loop.py:90
│
├─ LoopState(policy, messages=[user: state], current_image, known_images)
│
└─ while True:
   │
   ├─ policy.check_turn()           idle_turns ≥ 6 → BudgetExceeded("no_progress")
   ├─ clamp_context(messages, 12000)  超长就把最早的 tool 消息截成 {"truncated":true}
   │
   ├─ step = _ask_model(messages, ws)                             loop.py:227
   │    payload = { 可用工具: 6 个声明,
   │                当前状态: _status_text(policy, ws),   ← 覆盖率/最好/预算/停滞/可回滚轮次/已用思路
   │                最近交互: messages[-6:],
   │                提醒: "输出 JSON {thinking, tool_calls[]}" }
   │    → chat.complete_json(system, payload)                    loop.py:236
   │      system = director + tool-guide + reject-guide         loop.py:38
   │    返回 None → stop = "model_error"
   │
   ├─ calls = step["tool_calls"]
   │    └─ 空 → 有 thinking 记一条 note → stop = "model_finished"
   │
   └─ for call in calls:
        verdict = _call_tool(st, ws, name, args)  → 非 None 即终止     loop.py:123
        │
        ├─ 工具不存在 → 回 error，继续
        │
        ├─ _precheck（执行前四项）                                   loop.py:152
        │   ├─ ① _unknown_image：image/image_a/image_b 必须在 known_images
        │   │     → reject("invalid_image") + 附「可用图片」列表
        │   ├─ ② give_up 且 policy.tried_anything == False
        │   │     → reject("give_up_too_early")
        │   ├─ ③ policy.check_tool：costly 且 actions ≥ budget → exec_budget
        │   └─ ④ policy.before_tool：
        │        ├─ 只读工具同参数重复            → duplicate_call
        │        ├─ generate 且 generates ≥ 1      → generate_budget
        │        ├─ generate 且 未停滞未退化        → generate_too_early
        │        ├─ edit 指纹已存在                → edit_repeat
        │        └─ stalled 时还 edit              → stalled_no_edit
        │
        ├─ 被拒 → _tool_msg(reject) 回模型 + _count_reject
        │    ├─ exec_budget / read_budget → 立即终止
        │    └─ 其余累计，连续 4 次 → "too_many_rejects"
        │
        ├─ _execute(tool, args, ws)                                 loop.py:212
        │    └─ 可重试错误（timeout / 5xx）重试 1 次，间隔 1.5s；否则记 err → reject
        │
        ├─ 成功 → policy.after_tool(记账) → _absorb                     loop.py:176
        │    ├─ image → accept_image（登记 known_images）
        │    ├─ rollback 恢复的图 → note_idle（不算新进度）
        │    ├─ 新图 → note_progress + _track_progress
        │    │      └─ on_verdict → judge_now → policy.observe(cov, blocking)
        │    │         ├─ degraded（低于最好 20% 以上）→ 自动回滚到 best_image
        │    │         │    ws.errors.append("auto_rollback: ...")
        │    │         └─ cov ≥ best − 1e-9 → policy.best_image = image
        │    ├─ payload = _project(name, result)（inspect/compare 只回关键字段）
        │    ├─ payload["提示"] = budget_hint() + hint()
        │    └─ give_up 的 stop=True → "model_gave_up"
        │
        └─ policy.exhausted（actions == budget − 1）→ "budget_exhausted"
```

### 六个工具（loop 独有）

```
generate  costly  1 Exec │ prompt            → {image}                    重来整张
edit      costly  1 Exec │ image+instruction → {image}                    定向修改
inspect   readonly 0 Exec│ image+constraint_ids → {verdicts[]}            只判指定约束
compare   readonly 0 Exec│ image_a+image_b[+ids] → {a,b,better}           两图对比
rollback  readonly 0 Exec│ round_no          → {image, rollback_to}       回历史某轮
give_up   readonly 0 Exec│ reason            → {stop:true}                挑历史最好交付
```

### 七层保护（`loop_policy.py`）

```
① 图像预算      actions ≥ action_budget (=budget−1)          → exec_budget
② 只读预算      READ_COST 计量（inspect 1 / compare 2）；read_calls 只累加、不比较，
                无任何 read_budget 抛出点 → 实际未生效
③ 重复查询      used[(name, 排序参数)] ≥ 1                    → duplicate_call
④ 模型轮次      turns 计数；idle_turns ≥ 6                    → no_progress
⑤ 编辑语义去重  normalize_instruction → 前 4 实词指纹          → edit_repeat
                 （去停用词 + 去 ing/ed/es/s 后缀）
⑥ generate 配额 初始 1 + 逃生舱 1；未停滞不许用               → generate_too_early / generate_budget
⑦ 退化自动回滚  current < best − 0.2                          → auto_rollback
```

### 终止原因

```
accepted          全部 satisfied（首次判定或 judge_now 中置位）
model_finished    模型返回空 tool_calls
budget_exhausted  actions 用完
model_gave_up     give_up（且已至少执行过 1 次图像动作）
too_many_rejects  连续 4 次被拒
turn_budget       / read_budget 由拒绝码直接终止（同 _count_reject 分支）
no_progress       连续 6 轮没产出新图
model_error       模型决策本身失败
generate_failed   初始生成两次都失败
verify_failed     首轮判定为空
```

> 与 [`docs/DEVELOPMENT.md#L124`](DEVELOPMENT.md) 的表述有差异：文档写的是
> `turn_budget / read_budget` 作为独立终止原因，代码里 **`turn_budget` 不存在**对应常量
> （空转由 `no_progress` 接管），**`read_budget` 也永远不会被抛出**——
> `loop.py:171` 只是「预算类拒绝直接终止」的 case 分支，而 `src/` 里没有任何
> `BudgetExceeded(code="read_budget")` 的抛出点。重复查询真正被挡在 ③ `duplicate_call`。
> 另：`src/agent/loop_policy.py:20` 的空转上限是 **6 轮**，文档写的是 16。

### 轨迹落盘

```
Harness.save(ws, pid, method)                                    harness.py:296
├─ rounds 按「第几轮」镜像到 images/{pid}_r{n}.jpeg，写入 local 字段
├─ method = "agent"（runagent.py 未传 method，故默认为 agent，不是 mode）
├─ mode   = "loop"
└─ traj = { prompt_id, method, mode, atom_count, strategy:"model",
           config{budget,max_rounds,rewrites,max_repair,llm_diagnose,validate_final,ablation},
           ...ws.snapshot(), rounds[], final_local }
```

---

## 2.4 Agent-rule · 依赖感知规则策略

### 逻辑树（总）

```
Harness._loop                                        harness.py:79
├─ ① 解析并冻结（同 loop）
├─ ② 改写池（同 loop）
├─ ③ 初始图 generate #1（同 loop）
└─ ④ _run_rule_loop(ws, image)                      harness.py:200
```

### `_run_rule_loop` 详细树

```
for rnd in 1..max_rounds (=8):
│
├─ vector = verify(image, constraints)              add_call
│   └─ is_empty() → stop = verify_failed
│
├─ vector = _maybe_override(ws, image, vector)      ← 受限存疑覆盖（与 loop 共用）
│    └─ 连续 2 轮全 uncertain + 全属可复核类别 → 独立 auditor 裁决 → 翻 SAT（score ≥ 0.6）
│
├─ diagnoses = verify_mod.diagnose(vector, constraints)
│    └─ llm_diagnose=True 时 add_call
│
├─ action = repair_mod.run(ws, vector, diagnoses)   → RulePolicy.choose（①→⑦）
│    └─ 若 vector.full() 但 _validate 不过 → 强制 action = resample
│
├─ ws.rounds.append(Round(rnd, image, ..., action))
│
├─ if vector.full() and action.kind == "accept":
│      accepted=True; stop="accepted"; final_image=image; return
│
├─ if ledger.exec >= budget:  stop = "budget_exhausted"; break
│
├─ image = _step(ws, image, action)                 add_exec
│    ├─ edit     → gen.edit(image, instruction + PRESERVE)
│    └─ resample → gen.generate(best_rewrite() or prompt)
│                  + ws.record_rewrite(rewrite, geomean)
│    └─ 失败 → stop = "generate_failed"; break
│
└─ for-else: stop = stop or "max_rounds"

├─ best = ws.best_round()
└─ final_image = best.image      ← 任何非接受终止都交付历史最好
```

### `RulePolicy.choose` 七步决策树

```
choose(ws, verdicts, diagnoses)                               src/agent/strategy/rule.py:34
│
├─ ranked = rank_blocking(verdicts, ws.constraints)           strategy/base.py:25
│    key = ( SEVERITY[state],        violated(0) < uncertain(1)
│            FAMILY_RANK[type],      count(0) < spatial(1) < attribute(2) < action(3)
│            exists_bonus,           count/exist 额外 -1（存在性优先）
│            score,                  ↑ 升序，分数低者先修
│            constraint_id )
│    └─ 空 → Action("accept", "全部约束 satisfied")
│
├─ reason = _resample_reason(...)   ← 先问「该不该重来」
│    ├─ ① 修不完    blocking > budget_left                     → resample
│    │               （相等时正好每步修一条，仍可 edit）
│    ├─ ② 底图太差  ratio < 0.3 且 blocking > 1                → resample
│    │               （只剩一条待修时不算太差）
│    ├─ ③ 改不动    某约束在当前图上 edit ≥ max_repair(2)
│    │               且 score ≤ 编辑前最好 + 0.05
│    │               且连续 resample 未达上限(2)              → resample
│    └─ ④ 删实例    count 约束且证据含「多了/extra/too many」  → resample
│        命中任一 → Action("resample", ranked[0].id, reason)
│
├─ target = _pick_target(ws, ranked, cmap)
│    ├─ fresh = 当前图上还没试过的候选
│    ├─ pool  = fresh or ranked
│    └─ 优先返回「非 count 类型」的第一个（count 已在 ③④ 处理）
│
└─ return _edit(cid, c, d)                                     rule.py:131
     ├─ instruction = instructions.build(c, failure_type)      instructions.py:76
     │    ├─ count   + wrong_count → remove_object
     │    │          + 其他        → add_object
     │    ├─ attribute → change_attribute（按 color/material/pattern/shape/pose）
     │    ├─ action    → change_action
     │    ├─ spatial   → change_relation
     │    └─ 信息不足 / occluded → default_instruction
     │    每个模板都带 PRESERVE_SUBJECT + PRESERVE_TAIL（只改该改的）
     ├─ LLM 诊断给过 edit_instruction → 让位给诊断原文 + PRESERVE_TAIL
     └─ Action("edit", cid, instruction, reason="{cid} 诊断为 {why} → 定向编辑")
```

### `edit` 计数的关键细节

```
_edits_on_current_image(ws, cid)                              rule.py:85
└─ 只统计「最近一次 resample 之后」的 edit
   理由（源码注释）：一旦 resample 换了底图，之前的失败经验作废。
   否则新图上立刻被判「改不动」→ 陷入 resample 死循环。
```

### 终止原因

```
accepted            vector.full() 且 action.kind == "accept"（过了 _validate）
budget_exhausted    ledger.exec ≥ budget
max_rounds          跑满 max_rounds 仍未接受
generate_failed     _step 返回空图
verify_failed       vector.is_empty()
error               异常（classify 后记 ws.errors）
```

### 轨迹落盘

```
同一份 Harness.save：
mode = "rule"，strategy = "rule" | "planner" | "random"（消融时）
action.kind ∈ { accept, edit, resample }
```

---

# Part 3 · 关键代码（按方法归位）

## 3.1 B0 核心

```python
# src/baselines/baselines.py:4
def run_direct(gen, prompt, ledger, on_candidate=None):
    """直接提示：只生成一次。回调拿到 (候选号, 图, 判定)。"""
    img = gen.generate(prompt)
    ledger.add_exec()
    if on_candidate:
        on_candidate(1, img, [])
    return img
```

```python
# scripts/runbaseline.py:97
        if args.method == "b0":
            img, err = with_retry(run_direct, gen, it["prompt"], ledger)
            cands = [{"index": 1, "image": img, "verdicts": [], "satisfied": 0}] if img else []
```

```python
# scripts/runbaseline.py:108
        if args.method == "b0":
            verdicts, err = with_retry(
                lambda: [v.to_dict() for v in judge.verify(img, constraints)])
            ledger.add_call()
            ...
            ok = all(v["state"] == "satisfied" for v in final_verdicts)
            "stop_reason": "accepted" if ok else args.method + "_done",
```

## 3.2 B1 核心

```python
# src/baselines/baselines.py:13
def run_bestofn(gen, judge, prompt, constraints, n, ledger, on_candidate=None):
    """等预算 best-of-N：生成 n 张独立候选，按满足条数挑最高分。

    全部候选通过 on_candidate(序号, 图, 判定) 回调留给调用方保存，
    返回值同时给出被选中的序号 —— 选的是第几张本身就是实验结论。
    """
    cands = []
    for i in range(1, n + 1):
        img = gen.generate(prompt)
        ledger.add_exec()
        verdicts = judge.verify(img, constraints)
        ledger.add_call()
        sat = sum(1 for v in verdicts if v.state is State.SAT)
        cands.append({"index": i, "image": img, "verdicts": verdicts, "satisfied": sat})
        if on_candidate:
            on_candidate(i, img, verdicts)

    if not cands:
        return "", []
    best = max(cands, key=lambda c: (c["satisfied"], -c["index"]))
    return best["image"], cands
```

```python
# scripts/runbaseline.py:126
        else:
            rows, selected, selected_index = candidate_rows(cands, outdir, pid)
            # 候选已经判过一次，直接沿用那次结论。
            # 对同一张图再判一遍会因 VLM 抖动产生矛盾的结论（判过的 10/10 变成失败）。
            chosen = next(c for c in cands if c["index"] == selected_index)
            final_verdicts = [v.to_dict() for v in chosen["verdicts"]]
```

## 3.3 Agent 共用骨架

```python
# src/agent/harness.py:79
    def _loop(self, ws):
        # ① 约束解析（一次 → 冻结）
        ws.constraints = list(self.parse_mod.run(ws.prompt))
        ws.ledger.add_call()
        self.ctx["constraints"] = lambda: ws.constraints
        self.ctx["rounds"] = lambda: list(ws.rounds)

        if not self.acfg.ablation.no_rewrites:
            ws.rewrites = self._safe("rewrite", lambda: self.rewriter.rewrite(ws.prompt), [], ws)
            ws.ledger.add_call()

        image = self._generate_with_retry(ws, ws.best_rewrite() or ws.prompt)
        ws.ledger.add_exec()
        ws.final_image = image
        if not image:
            ws.stop_reason = "generate_failed"
            return

        if self.mode == "loop":
            self._run_agent_loop(ws, image)
        else:
            self._run_rule_loop(ws, image)
```

```python
# src/agent/harness.py:338
def _render_state(prompt, constraints, vector, diagnoses, budget, image=""):
    """给模型的初始状态：提示、冻结约束、满足度向量、诊断、当前图、预算。"""
    return json.dumps({
        "原始提示": prompt,
        "冻结约束": [c.to_dict() for c in constraints],
        "当前图url": image,
        "满足度向量": [...],
        "阻塞约束": vector.blocking_ids(),
        "根因诊断": [d.to_dict() for d in diagnoses],
        "预算": {"图像执行上限": budget, "已用": 1},
        "说明": ("约束已冻结不可修改。调用工具时必须使用上面「当前图url」里的真实地址，"
                 "不要自己编造 URL。把这张图修到全部满足。"),
    }, ensure_ascii=False)
```

## 3.4 Agent-loop 核心

```python
# src/agent/loop.py:90
    def run(self, ws, state_text):
        """返回 {actions, stop_reason, history, final_image}。"""
        st = LoopState(self.policy, messages=[{"role": "user", "content": state_text}],
                       current_image=ws.final_image)
        if ws.final_image:
            st.known_images.add(ws.final_image)
        stop_reason = "model_finished"

        while True:
            try:
                self.policy.check_turn()
            except BudgetExceeded as e:
                return _out(st, e.code)

            clamp_context(st.messages, self.policy.max_context_chars)
            step = self._ask_model(st.messages, ws)
            if step is None:
                return _out(st, "model_error")

            calls = step.get("tool_calls") or []
            if not calls:
                if step.get("thinking"):
                    st.history.append({"type": "note", "content": step["thinking"]})
                return _out(st, stop_reason)

            for call in calls:
                verdict = self._call_tool(st, ws, call.get("name", ""),
                                          call.get("arguments") or {})
                if verdict:
                    return _out(st, verdict)
```

```python
# src/agent/loop.py:194
    def _track_progress(self, st, ws, name, args, image):
        if not self.on_verdict:
            return
        try:
            cov, blocking = self.on_verdict(image, name, args)
        except Exception:
            return
        self.policy.observe(cov, blocking)
        if self.policy.degraded and self.policy.best_image:
            best = self.policy.best_image
            st.accept_image(best)
            ws.final_image = best
            ws.errors.append(f"auto_rollback: 覆盖率 {cov:.0%} 低于最好 "
                             f"{self.policy.best_coverage:.0%}，已回滚")
            self.on_verdict(best, "auto_rollback", {})
        elif cov >= self.policy.best_coverage - 1e-9:
            self.policy.best_image = image
```

```python
# src/agent/loop_policy.py:89
    def check_tool(self, tool, args):
        """唯一的硬预算：图像执行次数。只读查询不设上限，只记账。"""
        if tool.costly and self.actions >= self.action_budget:
            raise BudgetExceeded(f"图像执行预算已用完（{self.action_budget}）", "exec_budget")

    def before_tool(self, name, args):
        """领域规则，抛 HarnessError 即拒绝。"""
        key = (name, tuple(sorted((k, str(v)) for k, v in args.items())))
        if name in READ_COST and self.used.get(key, 0) >= 1:
            raise HarnessError(f"同样的查询已经做过，重复查不会有新信息", "duplicate_call")

        if name == "generate":
            if self.generates >= self.escape_generate:
                raise HarnessError("generate 配额已用完。修复必须用 edit 在现有图上改，...",
                                   "generate_budget")
            if not self.stalled and not self.degraded:
                raise HarnessError("generate 只在连续多轮编辑无进展时才允许。...",
                                   "generate_too_early")

        if name == "edit":
            instr = str(args.get("instruction", ""))
            if self.edit_ledger.get(normalize_instruction(instr), 0) >= self.max_edit_same_instruction:
                raise HarnessError("这条编辑思路已经试过了。...", "edit_repeat")
            if self.stalled:
                raise HarnessError(f"已经连续 {self.stall} 轮没有提升。...", "stalled_no_edit")
        return True
```

```python
# src/agent/loop_policy.py:170
def normalize_instruction(text):
    """把编辑指令归约成指纹，用于判断「换汤不换药」的重复编辑。"""
    words = re.findall(r"[a-z]+", (text or "").lower())
    stop = {"the", "a", "an", "and", ...}
    kept = []
    for w in words:
        if w in stop:
            continue
        for suf in ("ing", "ed", "es", "s"):
            if len(w) > 4 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        kept.append(w)
    return " ".join(kept[:4])
```

## 3.5 Agent-rule 核心

```python
# src/agent/harness.py:200
    def _run_rule_loop(self, ws, image):
        for rnd in range(1, self.acfg.max_rounds + 1):
            vector = self._safe("verify",
                                lambda: self.verify_mod.check(image, ws.constraints),
                                SatisfactionVector(), ws)
            ws.ledger.add_call()
            if vector.is_empty():
                ws.stop_reason = "verify_failed"
                return
            vector = self._maybe_override(ws, image, vector)
            diagnoses = self._safe("diagnose",
                                   lambda: self.verify_mod.diagnose(vector, ws.constraints),
                                   [], ws)
            if self.llm_diagnose and vector.blocking():
                ws.ledger.add_call()

            action = self.repair_mod.run(ws, vector, diagnoses)
            if vector.full() and not self._validate(ws, vector):
                action.kind = "resample"
                action.reason = "全 satisfy 但 final 校验未通过 → 继续重采样"

            ws.rounds.append(Round(rnd, image, vector.to_dicts(), action.__dict__,
                                   vector.blocking_ids(),
                                   [d.to_dict() for d in diagnoses], action.reason))

            if vector.full() and action.kind == "accept":
                ws.accepted = True
                ws.stop_reason = "accepted"
                ws.final_image = image
                return
            if ws.ledger.exec >= self.acfg.budget:
                ws.stop_reason = "budget_exhausted"
                break

            image = self._step(ws, image, action)
            ws.ledger.add_exec()
            if not image:
                ws.stop_reason = "generate_failed"
                break
        else:
            ws.stop_reason = ws.stop_reason or "max_rounds"

        best = ws.best_round()
        ws.final_image = best.image if best else image
```

```python
# src/agent/strategy/rule.py:34
    def choose(self, ws, verdicts, diagnoses=None):
        ranked = rank_blocking(verdicts, ws.constraints)
        if not ranked:
            return Action("accept", reason="全部约束 satisfied")

        reason = self._resample_reason(ws, verdicts, ranked)
        if reason:
            return Action("resample", ranked[0]["constraint_id"], reason=reason)

        cmap = {c.id: c for c in ws.constraints}
        dmap = {d.constraint_id: d for d in (diagnoses or [])}
        target = self._pick_target(ws, ranked, cmap)
        cid = target["constraint_id"]
        return self._edit(cid, cmap.get(cid), dmap.get(cid))
```

```python
# src/agent/strategy/rule.py:51
    def _resample_reason(self, ws, verdicts, ranked):
        blocking = len(ranked)
        total = len(verdicts)
        budget_left = max(self._budget_left(ws), 0)
        ratio = (total - blocking) / total if total else 0.0

        # ① 修不完：阻塞条数严格超过剩余预算（相等时正好每步修一条，仍可 edit）
        if blocking > budget_left:
            return (f"阻塞 {blocking} 条 > 剩余预算 {budget_left} 次，"
                    f"逐条编辑来不及 → 重采样换底图")
        # ② 底图太差：改动量超出编辑能力。只剩一条待修时不算太差
        if ratio < self.min_coverage and blocking > 1:
            return (f"覆盖率 {ratio:.0%} < {self.min_coverage:.0%} ... → 重采样")
        # ③ 改不动：同一张图上编辑达上限且无提升
        stuck = [v["constraint_id"] for v in ranked if self._stuck(ws, v)]
        if stuck and self._resample_budget_left(ws):
            return f"{stuck[0]} 在当前图上已编辑 {self.max_repair} 次无提升 → 重采样"
        # ④ 删实例风险高
        extra = [v["constraint_id"] for v in ranked if self._is_extra_count(ws, v)]
        if extra and self._resample_budget_left(ws):
            return f"{extra[0]} 数量过多，删除实例会破坏其它约束 → 重采样"
        return ""
```

```python
# src/agent/strategy/rule.py:131
    def _edit(self, cid, c, d):
        failure = d.failure_type if d else ""
        instruction = instructions.build(c, failure)
        if d is not None and d.source == "llm" and d.edit_instruction:
            instruction = f"{d.edit_instruction} {instructions.PRESERVE_TAIL}"
        why = failure or (c.type.value if c is not None else "unknown")
        return Action("edit", cid, instruction, reason=f"{cid} 诊断为 {why} → 定向编辑")
```

```python
# src/agent/strategy/base.py:25
def rank_blocking(verdicts, constraints):
    """阻塞约束排序：严重度 → 家族依赖序 → 存在性优先 → 分数 → id。

    family 优先于 score：主体都不存在时改属性毫无意义，
    哪怕属性分数更低也要先把 count 修好。
    """
    cmap = {c.id: c for c in constraints}
    bad = [v for v in verdicts if v["state"] != "satisfied"]

    def key(v):
        c = cmap.get(v["constraint_id"])
        fam = FAMILY_RANK.get(c.type, len(FAMILY_RANK)) if c is not None else 99
        exists_bonus = -1 if (c is not None and c.is_existence) else 0
        return (SEVERITY.get(v["state"], 9), fam, exists_bonus,
                float(v.get("score", 0.0)), v["constraint_id"])

    return sorted(bad, key=key)
```

## 3.6 三模块（两种 Agent 模式共用）

```python
# src/agent/modules/parse.py:14
    def run(self, prompt):
        constraints = self.parser.parse(prompt)
        return freeze(constraints)

# src/agent/modules/parse.py:28
class FrozenConstraints(tuple):
    """元组语义的约束集合：可迭代、可索引，但没有 append/remove。"""
```

```python
# src/agent/modules/verify_diagnose.py:22
    def check(self, image_ref, constraints):
        """逐条校验，返回满足度向量。"""
        verdicts = self.judge.verify(image_ref, constraints)
        return SatisfactionVector.from_verdicts(verdicts)

    def diagnose(self, vector, constraints):
        """只对失败分量做根因诊断；全满足时返回空。"""
        if not self.enabled:
            return []
        blocking = vector.blocking()
        if not blocking:
            return []
        blocked = [v.to_dict() for v in blocking]
        diagnosed = self.diagnoser.diagnose(blocked, list(constraints))
        ids = {v["constraint_id"] for v in blocked}
        return [d for d in diagnosed if d.constraint_id in ids]
```

```python
# src/agent/modules/repair.py:23
    def run(self, ws, vector, diagnoses):
        action = self.decider.choose(ws, vector.to_dicts(), diagnoses)
        if not isinstance(action, Action):
            raise TypeError(f"策略 {self.strategy} 返回了非法动作: {action!r}")
        return action
```

```python
# src/agent/diagnosis.py:45
class RuleDiagnoser:
    """按约束类型 + 证据关键词推断，不调 LLM。"""

    def diagnose(self, verdicts, constraints=None):
        cmap = {c.id: c for c in (constraints or [])}
        out = []
        for v in verdicts:
            if v["state"] == "satisfied":
                continue
            c = cmap.get(v["constraint_id"])
            ctype = c.type if c is not None else None
            failure, localizable = TYPE_DEFAULT.get(ctype, ("ambiguous", False))
            evidence = (v.get("evidence") or "").lower()
            if ctype is Type.COUNT:
                if any(w in evidence for w in EXTRA_WORDS):
                    failure, localizable = "wrong_count", False
                elif any(w in evidence for w in MISSING_WORDS):
                    failure, localizable = "missing_object", True
            ...
```

## 3.7 指标：为什么必须按 `final_image` 反查

```python
# src/eval/metrics.py:17
def final_verdicts(t):
    """取最终交付的那张图对应的判定。

    预算耗尽时 final_image 会回退到历史里最好的一轮，此时 rounds[-1] 是被丢弃的那张，
    直接取它会把分数算到错的图上。优先按 final_image 反查，查不到再退 rounds[-1]。
    """
    rounds = t.get("rounds") or []
    if not rounds:
        return []
    final = t.get("final_image")
    if final:
        for r in rounds:
            if r.get("image") == final:
                return r.get("verdicts") or []
    return rounds[-1].get("verdicts") or []
```

---

# Part 4 · 横向对比树

## 4.1 决策权的差别（唯一本质差别）

```
                    ┌──────────────────────────────────────────────┐
                    │ 谁决定「下一步生成什么」                       │
                    └──────────────────────────────────────────────┘
    ┌───────────────────┼──────────────────────┬────────────────────┐
 B0                  B1                    loop                  rule
「没有人」         「一次 argmax」         「模型」              「人写的规则」
 单次采样          8 个独立样本里         逐轮读状态+工具菜单    逐轮读诊断+七步表
 直接交付          挑满足条数最高           自由 inspect/compare   固定优先级排序
                                          /rollback/give_up
```

## 4.2 图像调用构成（等预算 Exec=8）

```
B0  ▇                                            1 Exec
B1  ▇▇▇▇▇▇▇▇                                     8 × generate（彼此独立）
loop ▇▇───────────────────────────── up to 8   1 generate + ≤7 edit（generate 仅逃生舱 1 次）
rule ▇▇─▇━▇━▇━━━━━━━━━━━━━━━ up to 8   1 generate + 后续 edit/resample 混合
```

| 维度 | B0 | B1 | Agent-loop | Agent-rule |
|---|---|---|---|---|
| 入口 | `runbaseline.py --method b0` | `runbaseline.py --method b1` | `runagent.py` + `config.yaml` | `runagent.py` + `config.rule.yaml` |
| 核心函数 | `run_direct` | `run_bestofn` | `Harness._run_agent_loop` → `AgentLoop.run` | `Harness._run_rule_loop` → `RulePolicy.choose` |
| 用约束生成？ | ✗（只用原始 prompt） | ✗（只用原始 prompt） | ✗（初始图用改写，非约束） | ✗（同左） |
| 用约束判定？ | ✓ | ✓ | ✓ 每轮 | ✓ 每轮 |
| 跨调用反馈 | 无 | 无 | 有（校验结果回灌模型） | 有（诊断 → 优先级） |
| 可回退 | ✗ | ✗（只能选已有候选） | ✓ `rollback` + 自动回滚 | △ `best_round` 只在结束时交付 |
| 可主动查询 | ✗ | ✗ | ✓ `inspect` / `compare` | ✗ |
| 停止理由 | accepted / b0_done | accepted / b1_done | 10 种 | 6 种 |
| `action.kind` 取值 | `b0` | `candidate` | `initial`/`generate`/`edit`/`auto_rollback` | `accept`/`edit`/`resample` |
| 消融开关 | — | — | —（mode 本身就是对照） | `random_policy` / `planner` |

## 4.3 记账口径

```
Exec（图像模型调用，等预算对齐项）
  B0   = 1
  B1   = n = 8
  Agent= 1(初始) + 后续每次 generate/edit，上限 budget = 8

Call（LLM/VLM 调用，完整记账但不设人为上限）
  B0   = 1 parse + 1 verify
  B1   = 1 parse + 8 verify
  Agent-rule = 1 parse + 1 rewrite + 每轮 verify(+ 每轮 diagnose 若 llm_diagnose)
  Agent-loop = 1 parse + 1 rewrite + 首轮 verify
               + 每轮 _ask_model + 每次新图的 verify(+diagnose) + 只读工具开销
```

> 文档 [`DEVELOPMENT.md#L266-272`](DEVELOPMENT.md) 写的是「B0 = 3 次解析 + 1 次最终判定 = 4」，
> 与代码不符：`Parser.parse` 内部 3 次 `complete_json` 只记 **1 次** `add_call`
> （[`scripts/runbaseline.py:91`](../scripts/runbaseline.py)）。实测 B0 的 `calls = 20`，
> 恰好等于 10 次 parse + 10 次 verify，印证了这一口径。写论文表格时以代码实际记账为准。

---

# Part 5 · 实测轨迹佐证

## 5.1 四次运行汇总

```
run                        | n  | accepted | exec | calls | stop_reason 分布
---------------------------|----|----------|------|-------|------------------------------
20261101-133226_b0_dev     | 10 |   5/10   |  10  |   20  | accepted 5, b0_done 5
20261101-134047_b1_dev     | 10 |   4/10   |  80  |  100  | accepted 4, b1_done 6
20261101-134050_main_loop  | 10 |   4/10   |  10  |  220  | accepted 4, turn_budget 2,
                           |    |          |      |       | read_budget 2, too_many_rejects 2
20261101-143009_main_rule  |  6 |   3/6    |  29  |   94  | accepted 3, budget_exhausted 3
```

## 5.2 loop 的动作构成（印证「默认是编辑」）

```
main_loop rounds 合计：initial 10 · edit 15 · generate 2 · auto_rollback 3
└─ 每次运行的 generate 仅 2 次 → 初始 1 次（exec 已用掉）+ 至多 1 次逃生舱，
   与 EscapeGenerate=1 的配额设计一致；修复主力确实是 edit。
└─ auto_rollback 3 次 → 第 ⑦ 层退化保护真实生效过。
```

## 5.3 loop 的预算没有被用满——一个值得注意的发现

```
main_loop: exec 总计仅 10，平均 1.0 Exec/prompt（上限 8）
  原因：大量轨迹在「首轮就全满足」或「被 reject 卡住后提前终止」中结束
        stop_reason 中 turn_budget 2 + read_budget 2 + too_many_rejects 2 = 6 条未接受，
        且这 6 条几乎没有消耗图像预算。

示例 ge2_0531（stop_reason = read_budget，来自历史运行，对应旧版代码的计数口径）：
  r0 initial  blocking 2
  r1 edit     blocking 1
  r2 edit     blocking 2
  r3 edit     blocking 2
  → 本轮运行在该条上提前终止，并 final_rollback 交付 r1 那张（覆盖率最高）
```

**这直接威胁「等预算对比」的成立前提**：B1 恒定花 8 Exec，loop 平均只花 1 Exec。
若按论文口径「每 prompt 图像调用严格对齐」，loop 的 `dP_per_exec` 会被高估。
建议在结果表里同时报告 `exec_avg`（已有列）与「**等预算** vs **实际花费**」两版，
或把「未用满预算」作为一条独立结论单列。

## 5.4 B1 的选择行为

```
ge2_0358  sats=[8,5,8,6,8,8,6,7]   → sel=c1   （8 条约束，只要 8 全中即接受）
ge2_0374  sats=[9,8,9,9,9,9,9,9]   → sel=c1   accepted
ge2_0450  sats=[6,7,7,6,4,7,6,6]   → sel=c2   （7/8，未接受）
ge2_0531  sats=[10,10,10,11,10,11,10,10] → sel=c4 （11/12，未接受）
ge2_0647  sats=[9,9,9,9,9,9,9,9]   → sel=c1   （9/10，9 个候选都卡在同一条约束上）
```

两处可写进分析的观察：

1. **平手取最早**：`-c["index"]` 让 c1 在平手时胜出，10 条里有 6 条选了 c1。
   这说明「多个候选同时满 9 条」是常态——**独立采样已到达天花板，靠再抽一张很难再涨**。
2. **ge2_0647 / ge2_0732 是 best-of-N 的结构性失败**：8 个候选的满足条数完全相同，
   失败的那条约束在所有独立样本里都没被解决。这正是「需要定向编辑」的证据，
   也是 Agent 方法要证明的假设。

## 5.5 rule 的决策链（印证七步表）

```
ge2_0531（stop_reason = budget_exhausted）
 r1 edit     c10  c10 诊断为 wrong_attribute → 定向编辑
 r2 edit     c10  c10 诊断为 wrong_attribute → 定向编辑
 r3 resample c11  c10 已编辑 2 次无提升 → 重采样        ← ③「改不动」触发
 r4 resample c4   c10 已编辑 2 次无提升 → 重采样
 r5 resample c10  c10 已编辑 2 次无提升 → 重采样
 r6 edit     c11  c11 诊断为 wrong_relation → 定向编辑   ← 换了底图，计数清零，重新 edit
 r7 resample c10  阻塞 2 条 > 剩余预算 1 次 → 重采样     ← ①「修不完」触发
 r8 resample c4   阻塞 4 条 > 剩余预算 0 次 → 重采样
```

规则链把每一条决策理由都写进 `rounds[].reason`，这是 rule 模式相对 loop 模式在**可归因性**上的优势：
报告里可以直接引用这几行解释「为什么它重采样了」。

---

## 附：需要留意的实现与文档差异清单

| # | 位置 | 现象 | 影响 |
|---|---|---|---|
| 1 | `scripts/runbaseline.py:90` | B0/B1 先 parse 再生成，但生成只用原始 prompt | 白花 1 次 parse Call；B0 语义仍正确 |
| 2 | `runbaseline.py:46` | B1 选择键是「满足条数」而非比例 | prompt 内自洽；跨 prompt 聚合需配合 `atom<K>` 分桶解读 |
| 3 | `baselines.py:13` | `on_candidate` 回调未被 `runbaseline.py` 接线 | 候选保存实际由 `candidate_rows` 完成；两套路径并存但只有一套生效 |
| 4 | `loop_policy.py` | `read_calls` 只累加不比较；源码里**没有任何** `read_budget` 抛出点（`loop.py:171` 只是终态处理的 case 分支） | 文档说的「只读预算 max_read_calls=4 / max_read_repeat=1」未生效；重复查询实际由 ③ `duplicate_call` 挡住 |
| 4b | 历史运行 | 旧版轨迹里 `stop_reason` 出现过 `turn_budget` / `read_budget`，当前代码已无法产生 | 重跑时这两个码不会再出现，对比新旧 run 时注意 |
| 5 | `loop_policy.py:20` | `MAX_IDLE_TURNS` 抛 `no_progress` | 文档写的 `turn_budget` 终止码在代码中不存在 |
| 6 | `harness.py:114` | `AgentLoop(...)` 先建一个 `LoopPolicy()` 再整体替换 | 无功能影响，但是两处预算来源易混淆 |
| 7 | `runagent.py:34` | `Harness.run` 未传 `method`，轨迹里 `method="agent"` | 区分 loop/rule 要看 `mode` 字段而非 `method` |
| 8 | `budget.py` | `RunBudget` 已实现但生产路径未使用（用 `Ledger` 事后记账） | 「先预占」的设计意图未落地到 Agent 路径 |
| 9 | 实测 | loop 平均仅 1.0 Exec/prompt，远低于 budget=8 | 等预算对比的前提需在论文里显式说明 |
| 10 | `DEVELOPMENT.md:266` | 写 B0 的 parse 记 4 Call，代码只记 1 | 成本表以代码为准 |
