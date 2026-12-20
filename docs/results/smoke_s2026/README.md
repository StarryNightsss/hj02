# 冒烟测试：seed 2026，Agent显式选路

日期：2026-12-16至17。采用组员的dataset → prepare → audit → 四方法run → summary流程。每方法5条，各运行一次，不额外重跑失败任务；程序内部配置的传输重试和判官格式修复按原机制执行并记账。

## 设置及审计

- 数据划分：dev 100 / test 200，data.seed=2026；该seed不是生图seed，生图未显式固定。
- 冻结任务集：data/prepared/dev_s2026_routes_v1。prepare仅运行一次，5/5完成；共同准备成本不混入四组运行成本。
- 审计aligned=True：数量26/26、属性9/9、空间5/5、动作0/0。没有动作样本，不能评价动作修复能力。
- 后端doubao-seedream-5-0-flash-260915，判官qwen3-vl-plus，format_repair_retries=1。
- B0图像上限1，其余上限8；local_edit.mode=auto，显式选路协议版本2。当前工作区含未提交的选路代码，四组运行期间未修改生产代码。
- config/config.yaml及data/processed/dev.jsonl、test.jsonl已更新为2026划分；没有覆盖旧冻结任务集或旧smoke结果。

| 样本 | 原文 |
|---|---|
| ge2_0743 | two croissants on top of seven plastic giraffes in front of five checkered rabbits |
| ge2_0340 | three sparkling cows in front of three zebras |
| ge2_0423 | a blue donut, and a bicycle to the left of six glass chairs |
| ge2_0782 | two plastic kangaroos in front of five sparkling monkeys, and two white candles |
| ge2_0150 | a sparkling truck and four dogs |

## 结果

以下均为程序判官的最终验收，尚未逐张人工复核，不能当作所有视觉缺陷都消失。

| 方法 | 通过 | 图像请求 | 模型调用 | 记账耗时 |
|---|---|---|---|---|
| loop | 3/5 | 13 | 45 | 1172.29秒 |
| rule | 4/5 | 17 | 21 | 1057.63秒 |
| B1 | 4/5 | 40 | 53 | 5854.11秒 |
| B0 | 4/5 | 5 | 6 | 236.26秒 |

| 样本 | loop | rule | B1 | B0 |
|---|---|---|---|---|
| ge2_0743 | 未通过，turn_budget | 通过 | 未通过 | 通过 |
| ge2_0340 | 通过 | 通过 | 通过 | 通过 |
| ge2_0423 | 未通过，turn_budget | 未通过，budget_exhausted | 通过 | 未通过 |
| ge2_0782 | 通过 | 通过 | 通过 | 通过 |
| ge2_0150 | 通过 | 通过 | 通过 | 通过 |

共75次图像请求、125次运行阶段模型调用；共同解析费用另计。B1的token_usage_complete=false，已记录token只是下界，不据此计算精确token费用。四组20条轨迹的checkrun均通过；comparison.json对比状态均matched_tasks。此状态说明任务及协议匹配，不说明初图相同或统计显著。

## 这次真正验证了什么

1. loop确实使用了新参数：成功执行的7次编辑中，5次请求whole，2次省略参数沿用auto；全部实际为whole_image。模型也提交过local请求，但存在参数层级错误，未形成合法局部执行。
2. loop发生14次invalid_arguments、1次edit_repeat、1次target_stalled。典型错误是把operation/target_role/scope直接放在工具参数外层，或把details放进plan内部。两条任务达到决策轮数上限，图像额度尚未用满。新增选路接口能被调用，但复杂嵌套计划的真实服从仍不稳定。
3. 两组Agent都没有local_edits局部合成回执，不能证明局部编辑提升质量。loop自动路线回退原因包括需要添加或无法可靠删除；rule的10次编辑中7次为此原因，另3次因目标与受保护对象框重叠而退回整图。
4. loop的ge2_0340通过来自重新generate，不是局部编辑成功。rule在该条由一次整图编辑通过；ge2_0743由4次整图编辑后通过。
5. ge2_0423最终主要卡在c8：椅子是否为玻璃。loop和rule均未修好，B1在独立候选中找到通过图。说明至少在本条上，定向修复没有体现出优于独立采样的效果。
6. 判官格式修复请求在loop/rule/B1/B0分别触发3/4/12/1次。这些属于模型调用成本，不是新图像请求，不能忽略。

## 结论与下一步

本批没有显示loop优于B0/B1；rule与B1最终通过数相同，但B0也同样4/5且图像请求最少。n=5、初图独立随机且样本复杂度不同，不能推广为整体排名，也不能把与seed 132的变化单独归因于选路代码。

优先离线分析工具参数层级错误与拒绝反馈，减少在未执行图像操作前消耗决策轮数；核对候选图片中玻璃属性和复杂数量/空间关系的判官判断。要验证局部编辑，应另行授权适合局部路径的受控样本，不能将这次未触发局部执行的实验当作局部算法效果试验。运行中不临时放宽区域保护条件来追求触发率。

本次不追加API，不改生产代码、不提交Git。新结果不覆盖组员的其他seed记录。

## 命令

```bash
python -m scripts.dataset
python -m scripts.prepare --taskset dev_s2026_routes_v1 --split dev --limit 5
python -m tools.audit_extraction --taskset data/prepared/dev_s2026_routes_v1 --processed data/processed/dev.jsonl
python -m scripts.run --taskset data/prepared/dev_s2026_routes_v1 --method loop --exp loop_s2026_routes
python -m scripts.run --taskset data/prepared/dev_s2026_routes_v1 --method rule --exp rule_s2026_routes
python -m scripts.run --taskset data/prepared/dev_s2026_routes_v1 --method b1 --exp b1_s2026_routes
python -m scripts.run --taskset data/prepared/dev_s2026_routes_v1 --method b0 --exp b0_s2026_routes
python -m scripts.summary --runs loop_s2026_routes rule_s2026_routes b1_s2026_routes b0_s2026_routes --baseline b1_s2026_routes --out docs/results/smoke_s2026
```

这批已完成，不要为查看结果重复prepare或run。现有任务集不可覆盖；再次运行会产生新付费请求。

[汇总](summary.csv) · [可比性](comparison.json) · [设置](setup.json)

原始轨迹与图片目录：

- outputs/runs/20261216-233910_loop_s2026_routes
- outputs/runs/20261216-235844_rule_s2026_routes
- outputs/runs/20261217-001623_b1_s2026_routes
- outputs/runs/20261217-015359_b0_s2026_routes