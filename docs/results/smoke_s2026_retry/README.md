# seed 2026两个失败样本复测：rule与loop

日期：2026-12-20。代码32bcc9e，含参数层级归一及被拒调用不扣有效决策轮次。仅ge2_0743与ge2_0423，各运行一次loop、一次rule；没有B0/B1、额外重跑或重新解析。

复用data/prepared/dev_s2026_routes_v1的冻结要求，用scripts.run --id选择样本。保留data.seed=2026，未更换数据划分；生图seed仍未显式设置，全部重新生成初图。修改划分seed无法固定这两个样本的新初图。

## 结果

| 方法 | 样本 | 初图满足 | 最终 | 图像请求 | 模型调用 | 停止原因 |
|---|---|---|---|---|---|---|
| loop | ge2_0743 | 8/10 | 通过10/10 | 3 | 6 | accepted |
| loop | ge2_0423 | 8/9 | 未通过，最终c5数量违反 | 8 | 25 | budget_exhausted |
| rule | ge2_0743 | 9/10 | 通过10/10 | 3 | 3 | accepted |
| rule | ge2_0423 | 8/9 | 通过9/9 | 4 | 6 | accepted |

总计18次图像请求、40次模型调用；各运行token_usage_complete=true。loop两条记账193.25秒、860.8秒，rule分别191.47秒、352.57秒。结果为自动判官验收，本次尚未逐张人工审图。

4条checkrun全部通过；各样本新rule与loop的comparison均matched_tasks。旧实验代码和初图不同，不计算新旧受控增益。loop本批1/2、rule2/2，仅两个定向失败样本，不能估计总体优劣。

## 局部请求具体发生了什么

与旧实验不同，这次确有格式合法的local请求到达编辑服务，但都在付费图像请求之前被局部资格检查拒绝：

1. ge2_0743：loop要求删除长颈鹿i8、i9，operation=adjust_count，scope=subset。目标框与受保护对象重叠，返回target_overlaps_protected_object。随后选择whole，2次整图编辑通过。
2. ge2_0423：loop要求局部调整椅子数量，scope=all。返回count_requires_addition_or_ambiguous_removal：当前清单不支持可靠局部删除，或需要新增。随后进行了整图编辑和generate，仍未通过；最终阻塞是数量c5，不是把上次材质c8结论原样套用。
3. rule使用auto：ge2_0743两次因框重叠回退整图；ge2_0423三次分别因数量路径、重叠、数量路径回退整图，最后通过。

四条均无local_edits合成回执，局部后端未真正执行，不能评价裁剪合成的真实质量。显式local请求没有暗中回退：拒绝后由模型另行选择whole。

## 参数与成本

- 本批两条loop均无invalid_arguments，也没有tool_args_normalized事件，意味着本次模型直接写对了层级；不能据此声称自动归一分支已在真实请求中得到验证。提示例子的帮助与新初图差异也无法分离。
- loop ge2_0423仍有edit_repeat 1次、invalid_edit_plan 1次、target_stalled 3次。能正确填写JSON不等于计划可行或编辑有效。
- 该条还有一次edit超时，计入8次图像请求；轨迹中只有7张有判定的图（初图+5次编辑+1次generate），不能据图片数漏算超时请求。
- 局部资格拒绝不消耗图像额度，但生成这条请求的Agent决策仍有模型调用成本。被拒调用不扣有效决策轮次不等于免费。

## 下一步

优先查看重叠框是否因矩形定位过宽导致过度保护，以及椅子数量是否适合局部删除；不直接放宽保护或猜测实例。要验证局部执行器质量，需要另行授权一个有可靠、不重叠定位的属性错误案例。本批没有继续追加请求，也未修改生产代码或提交Git。

[结构化摘要](summary.json)；[ge2_0743汇总](ge2_0743/summary.csv)、[比较](ge2_0743/comparison.json)；[ge2_0423汇总](ge2_0423/summary.csv)、[比较](ge2_0423/comparison.json)。

## 执行方式

```bash
python -m scripts.run --taskset data/prepared/dev_s2026_routes_v1 --method loop --id ge2_0743 --exp loop_s2026_retry_ge2_0743
python -m scripts.run --taskset data/prepared/dev_s2026_routes_v1 --method loop --id ge2_0423 --exp loop_s2026_retry_ge2_0423
python -m scripts.run --taskset data/prepared/dev_s2026_routes_v1 --method rule --id ge2_0743 --exp rule_s2026_retry_ge2_0743
python -m scripts.run --taskset data/prepared/dev_s2026_routes_v1 --method rule --id ge2_0423 --exp rule_s2026_retry_ge2_0423
```

这四条已经完成，查看结果无需再次run。checkrun及summary使用带时间戳的完整运行目录名，避免当前find_runs对带ge2下划线实验名的查找失败。