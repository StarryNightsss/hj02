# 冒烟测试记录：seed 132，5 样本，四条路径

日期：2026-12-15。dev 100 / test 200 切分（seed 132）中的前 5 条。
**n=5 且生成随机，只作冒烟与趋势参考，不是显著结论。**

## 样本（seed 132 的 dev 100 前 5 条）

| ID | Prompt |
|---|---|
| ge2_0730 | four striped trumpets, and six blue donuts to the left of three yellow bagels |
| ge2_0047 | six checkered guitars |
| ge2_0140 | a trumpet under six cookies |
| ge2_0074 | four spotted koalas |
| ge2_0702 | five white penguins on top of five green suitcases to the right of a white sheep |

冻结任务集：`data/prepared/dev_s132_v1`（5 条）。

## 约束审计

`python -m tools.audit_extraction --taskset data/prepared/dev_s132_v1 --processed data/processed/dev.jsonl`

- `aligned=True`，5/5 解析成功
- count 20/20、attribute 8/8、spatial 4/4、action 0/0（无多生成/漏生成/数量偏差）

## 结果

| 方法 | 通过率 | 图像请求 | 模型调用 |
|---|---|---|---|
| **rule** | **5/5 (100%)** | **8** | **10** |
| loop | 5/5 (100%) | 9 | 15 |
| b1 | 5/5 (100%) | 40 | 46 |
| b0 | 1/5 (20%) | 5 | 5 |

逐样本（数字为图像请求次数，✗ 表示未通过）：

| 样本 | loop | rule | b1 | b0 |
|---|---|---|---|---|
| ge2_0730 | ✓ 4 | ✓ 1 | ✓ 8 | ✗ 1 |
| ge2_0047 | ✓ 1 | ✓ 1 | ✓ 8 | ✗ 1 |
| ge2_0140 | ✓ 1 | ✓ 3 | ✓ 8 | ✓ 1 |
| ge2_0074 | ✓ 1 | ✓ 1 | ✓ 8 | ✗ 1 |
| ge2_0702 | ✓ 2 | ✓ 2 | ✓ 8 | ✗ 1 |

## 附件

- `summary.csv`、`comparison.json`：四组汇总与可比性记录。
- `outputs_s132.zip`：四组运行的图片（62 张）与轨迹 JSON（含 `meta.json`、`summary.csv`、`comparison.json`）。
  解压后结构：`loop_s132/`、`rule_s132/`、`b1_s132/`、`b0_s132/`，各含 `images/`、`trajectories/`。

## 复现

```powershell
python -m scripts.dataset                                # dev 100 / test 200, seed 132
python -m scripts.prepare --taskset dev_s132_v1 --split dev --limit 5
python -m tools.audit_extraction --taskset data/prepared/dev_s132_v1 --processed data/processed/dev.jsonl
python -m scripts.run --taskset data/prepared/dev_s132_v1 --method loop --exp loop_s132
python -m scripts.run --taskset data/prepared/dev_s132_v1 --method rule --exp rule_s132
python -m scripts.run --taskset data/prepared/dev_s132_v1 --method b1  --exp b1_s132
python -m scripts.run --taskset data/prepared/dev_s132_v1 --method b0  --exp b0_s132
python -m scripts.summary --runs loop_s132 rule_s132 b1_s132 b0_s132 --baseline b1_s132
```
