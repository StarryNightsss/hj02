# HJ02 · Visual Director

AIMS5701 项目：参考 EPIC，把单张图片的场景描述解析为数量、属性、空间和动作约束，逐条校验并诊断，
再选择编辑或重采样；与直接生成 B0、等预算 best-of-N B1 对比满足度和成本。

## 安装与离线检查

```powershell
uv venv --python 3.12
.\.venv\Scripts\Activate.ps1
uv pip install -r requirements.txt
python -m pytest tests -q
```

复制 `config/.env.example` 为 `config/.env`，填写所需服务凭据。
模型、预算和数据划分统一配置于 `config/config.yaml`。

## 实验入口

在仓库根目录执行。`scripts/run.py` 是统一运行入口，`src/experiment.py` 负责组装四种方法。
流程为：划分数据 → 解析并冻结任务 → 运行 B0/B1/rule/loop → 汇总比较。

```powershell
python -m scripts.dataset
python -m scripts.prepare --taskset dev_v1 --split dev --limit 10
python -m scripts.run --taskset data/prepared/dev_v1 --method b0 --exp b0_dev
python -m scripts.run --taskset data/prepared/dev_v1 --method b1 --exp b1_dev
python -m scripts.run --taskset data/prepared/dev_v1 --method rule --exp rule_dev
python -m scripts.run --taskset data/prepared/dev_v1 --method loop --exp loop_dev
python -m scripts.summary --runs b0_dev b1_dev rule_dev loop_dev --baseline b1_dev
```

`dataset` 只做本地数据转换与划分；`prepare` 和 `run` 会调用配置的模型服务。
每个任务集准备一次，四种方法加载同一份冻结约束；任务集已存在时可直接运行，重新解析需换名称。
B0 每个任务最多请求 1 张图；B1、rule、loop 各自使用相同的 N 次预算，由配置控制。
失败和重试也计入图像请求次数，满足后可提前停止；共同的解析成本另计。

运行轨迹与图片保存在 `outputs/runs/`，汇总表和可比性检查保存在 `outputs/tables/`。

### 当前结果（seed 2026，25 条：dev 1–15 + H1 + H2）

| 方法 | accepted | 图像请求 | 总耗时 |
|---|---|---|---|
| loop | 22/25 (88%) | 66 | 8096 s |
| rule | 22/25 (88%) | 61 | 5897 s |
| b1（等预算 best-of-N，满足后提前停止） | 19/25 (76%) | 84 | 8921 s |
| b0（direct，1 张） | 11/25 (44%) | 25 | 2122 s |

逐任务表、分组汇总与轨迹/图片压缩包见 [docs/results/seed2026/README.md](docs/results/seed2026/README.md)。

## 当前目录与数据

```text
hj02/
├── config/                     公共配置与凭据模板
├── data/                       实际数据
│   ├── raw/geneval2_data.jsonl  唯一原始数据，800 条
│   ├── processed/              dataset 生成 dev.jsonl 和 test.jsonl
│   └── prepared/               prepare 时生成冻结任务集
├── scripts/                    数据准备、运行、汇总与人工标注入口
├── src/                        实现代码；skills/ 为运行时提示资产
├── tests/                      离线回归测试
├── tools/                      环境诊断与运行结果检查
├── docs/                       架构、实验协议与当前状态
├── outputs/                    运行和汇总时生成的结果
└── tmp/                        本地备份与临时文件
```

原始数据只保留一份，转换时不再另存完整副本；`processed/` 是当前固定子集，
`prepared/` 增加了解析后的约束和记录，供四种方法共用。
`src/data/` 存放解析、加载和约束代码，`tests/data/` 存放对应测试，不是数据副本。

当前实验输入（seed 2026，dev 100 / test 200）纳入版本控制：

- `data/processed/dev.jsonl`（100 条）、`data/processed/test.jsonl`（200 条）
- `data/prepared/dev_s2026_10_v1/`（dev 前 10 条），以及 25 条实验用到的
  `dev_s2026_5b_v1/`、`dev_s2026_11_15_v1/`、`dev_s2026_H1_v1/`、`dev_s2026_H2_v1/`
- 约束审计：`python -m tools.audit_extraction --taskset data/prepared/dev_s2026_H2_v1 --processed data/processed/dev.jsonl` → `aligned=True`
- 旧 seed 任务集（`dev_s132_v1/`、`dev_s7_100_v4/`、`dev_s2026_whole_v1/`）仍保留在仓库

`data/processed/`、`data/prepared/` 和 `tmp/` 中的其余内容仍由 Git 忽略。
25 条 seed 2026 实验的汇总表、轨迹和图片压缩包在 `docs/results/seed2026/`；
`outputs/runs/` 是本地运行目录，不纳入版本控制。

### 克隆时排除结果压缩包

如果不想下载结果压缩包，可以用稀疏检出：

```powershell
git clone --filter=blob:none --no-checkout https://github.com/StarryNightsss/hj02.git
cd hj02
git sparse-checkout init --no-cone
git sparse-checkout set "/*" "!/docs/results/seed2026/outputs_s2026_*.zip"
git checkout codex/whole-edit-s2026
```

`--filter=blob:none` 让 git 按需下载文件内容；排除压缩包后这些图片和轨迹不会被拉取。
之后需要时再运行 `git sparse-checkout add docs/results/seed2026/` 即可补回。

旧代码、旧数据划分、过时说明和历史实验资料保存在本地 `tmp/retired/`，不随仓库提交，运行也不依赖它们。

## 详细说明

- [架构与数据流](docs/ARCHITECTURE.md)：职责边界、Skill 和归档。
- [局部编辑](docs/LOCAL_EDITING.md)：区域编辑、像素保护、配置开关与实验边界。
- [实验协议](docs/EXPERIMENTS.md)：预算、指标、单样本及初图复用。
- [当前状态](docs/STATUS.md)：已有证据和待验证问题。
- [测试入口](tests/README.md)。
