# 冒烟测试记录：seed 42，5 样本，四条路径

日期：2026-12-11。离线测试之外的第一批真实图像/判官调用，用于验证四条路径可完整运行并做初步对比。**n=5 且生成随机，不构成显著结论，只作为备案与后续实验的起点。**

## 设置

- seed 42，`dev` 切分 5 个样本（`data/prepared/dev_s42`）
- 生图：`doubao-seedream-5-0-flash-260915`（火山方舟）
- 判官：`qwen3-vl-plus`（DashScope），`judge.format_repair_retries: 1`
- 预算：b0 = 1；b1 / rule / loop = 8（`baseline.n == agent.budget == 8`）
- 运行顺序：loop → rule → b1 → b0

## 结果

| 方法 | 全任务通过 | 图像请求 | 模型调用 | 耗时 |
|---|---|---|---|---|
| loop | 3/5 (60%) | 13 | 27 | 18.6 min |
| rule | 5/5 (100%) | 7 | 9 | 9.1 min |
| b1 | 5/5 (100%) | 40 | 43 | 42.5 min |
| b0 | 2/5 (40%) | 5 | 5 | 4.9 min |

逐样本（✓ = 最终被接受）：

| 样本 | loop | rule | b1 | b0 |
|---|---|---|---|---|
| ge2_0374 | ✗（3 轮） | ✓ | ✓ | ✗ |
| ge2_0490 | ✓ | ✓ | ✓ | ✓ |
| ge2_0573 | ✓ | ✓ | ✓ | ✓ |
| ge2_0647 | ✗（4 轮） | ✓ | ✓ | ✗ |
| ge2_0732 | ✓ | ✓ | ✓ | ✗ |

## loop 两个失败样本的分析

### ge2_0374（penguins / violins / umbrellas）

- loop：初始 8/9，`c9`（violins below umbrellas，空间关系）violated；随后两次整图编辑（strategy=layout、emphasize）都没有修好 `c9`，触发 `repeated_rejection`。
- rule：初始生成就是 9/9，直接接受。
- 这一例主要是**初始生成的随机差异**；但也说明 loop 对空间关系（depth/ordering）的整图修复不可靠。

### ge2_0647（bicycles / flamingos / sheeps）

- 两者初始都 `c7`（flamingos made of stone，属性）violated。
- rule：1 次针对性编辑（规则诊断 `wrong_attribute`）修好 `c7`，9/9 接受。
- loop：3 次编辑（strategy=layout → emphasize → pose）不仅没修好 `c7`，还把 `c1/c5/c6/c8` 改成 violated/uncertain（自行车数量、羊数量、羊存在、羊颜色），回退到最优候选后 `c7` 仍 violated，`model_gave_up`。
- 根因：loop 由模型自选策略与指令，对**属性类约束**挑了 layout/emphasize 这类不合适的策略，指令不够聚焦；整图编辑又破坏了其他约束。rule 用规则诊断直接给出 `wrong_attribute` 的针对性指令，一击即中。

## 结论

- 四条路径均完整跑通、无执行失败，接口与预算账本一致（`execution_failure_n = 0`）。
- loop 的「改一处坏另一处」问题真实存在：模型自选的编辑指令聚焦度不如规则诊断，容易在修一个约束时破坏计数和其他属性。这与海报 Case B 及此前单样本观察一致，为 Fix 2（联合区域编辑）提供了证据。
- n=5、生成随机，以上只用于冒烟验证，不能当作方法优劣的正式结论。

## 复现

原始运行在 `outputs/runs/2026*_{loop,rule,b1,b0}_s42`（不提交，可重跑）；本目录只保留汇总表与对比元数据。

```powershell
python -m scripts.dataset
python -m scripts.prepare --taskset dev_s42 --split dev --limit 5
python -m scripts.run --taskset data/prepared/dev_s42 --method loop --exp loop_s42
python -m scripts.run --taskset data/prepared/dev_s42 --method rule --exp rule_s42
python -m scripts.run --taskset data/prepared/dev_s42 --method b1  --exp b1_s42
python -m scripts.run --taskset data/prepared/dev_s42 --method b0  --exp b0_s42
python -m scripts.summary --runs loop_s42 rule_s42 b1_s42 b0_s42 --baseline b1_s42
```
