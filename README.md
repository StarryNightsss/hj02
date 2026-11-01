# HJ02 · Visual Director for Constraint-Satisfying Story Images

AIMS5701 学期项目：把场景描述转成可逐条校验的约束，用闭环 agent 把图修到全部满足，
并与直接提示（B0）、等预算 best-of-N（B1）对比。

## 快速开始

```powershell
uv venv --python 3.12
.\.venv\Scripts\Activate.ps1        # PowerShell；cmd 用 .venv\Scripts\activate.bat
uv pip install -r requirements.txt

python -m tools.doctor              # API 自检，5 项全 PASS 才能开跑
python -m pytest -q                 # 160 个用例，不联网
```

跑实验：

```powershell
python -m scripts.dataset                                        # GenEval2 -> dev 20 / test 80
python -m scripts.runbaseline --exp b0_dev --split dev --method b0 --limit 10
python -m scripts.runbaseline --exp b1_dev --split dev --method b1 --limit 10
python -m scripts.runagent    --exp main_loop --split dev --limit 10
python -m scripts.runagent    --exp main_rule --split dev --limit 10 --config config/config.rule.yaml
python -m scripts.summary     --runs b0_dev b1_dev main_loop main_rule --baseline b0_dev
```

`--limit N` 只跑前 N 条。每次运行产生带时间戳的独立目录，不会覆盖之前的实验。

## 配置

`config/config.yaml`

| 字段 | 取值 |
|---|---|
| `generator.provider` | `seedream` / `qwenimage` |
| `judge.provider` | `dashscope` |
| `agent.mode` | `loop`（模型自主）/ `rule`（规则策略） |
| `agent.budget` | 每 prompt 图像调用上限，`baseline.n` 与之严格对齐 |

`config/config.rule.yaml` 是 `mode: rule` 的副本，用于跑规则策略对照组。
`config/.env`：`DASHSCOPE_API_KEY`、`VOLC_ARK_API_KEY`（已 gitignore）

## 目录

```
src/core/        配置 · 错误 · 预算 · LLM 客户端 · 记账 · 图片下载 · 运行目录
src/skills/      ★ 所有 prompt 外置（14 个 SKILL.md + 17 references + 5 模板）
src/data/        约束定义 · 确定性展开 · 数据加载 · 解析编排
src/gen/         生成器工厂 + seedream/qwenimage
src/verifier/    三态判定 · 满足度向量 · 判官
src/agent/       modules（提案三模块）· loop（模型驱动）· tools（六工具）
                 strategy（规则策略）· auditor（存疑复核）· harness · 诊断
src/baselines/   B0 / B1
src/eval/        指标 · 成本 · 报告
scripts/         实验入口          tools/  辅助工具          tests/  测试
docs/DEVELOPMENT.md  开发文档（架构 · 实验协议 · 运行手册）
```

## 核心设计

**约束冻结**：解析一次即固定，迭代中不可修改 —— 这是本方案与迭代式重写方案的关键差异。

**满足度向量**：每条约束返回 `state`（三态）+ `score ∈ [0,1]`，用于排序、接受门与回退排名。

**根因诊断**：输出 `failure_type` + `localizable`，修复决策完全依赖后者。

**默认是编辑，不是重来**：图已经在手，在它上面改最省。只有四种情况才重采样
（修不完 / 底图太差 / 改不动 / 删实例）。

**两种修复模式**：
- `loop`：模型通过六个工具自主决策（`generate`/`edit`/`inspect`/`compare`/`rollback`/`give_up`）
- `rule`：人预先规定的编辑/重采样边界

两者约束冻结、满足度向量、诊断完全相同，只有「谁决定下一步动作」不同。

详见 [开发文档](docs/DEVELOPMENT.md)。
