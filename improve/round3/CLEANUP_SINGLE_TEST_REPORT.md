# 协议精简后单次单样本真实测试

日期：2026-11-04。样本ge2_0616，仅运行一次完整agent管线，不跑基线、不追加重跑或付费复判。本次仅测试、查看图片和整理文档，没有修改生产代码。

## 结果及成本

| 项目 | 实际结果 |
|---|---|
| 命令 | `.venv\Scripts\python.exe -m tools.oneprompt loop round3_cleanup_ge2_0616` |
| 运行目录 | outputs/runs/20261104-120416_round3_cleanup_ge2_0616 |
| 解析 | 成功，实体/约束绑定通过 |
| 图像请求 | 1次初始生成，0次编辑；未用完原预算上限8 |
| LLM请求 | 5次：解析4次、判官1次，无agent决策调用 |
| Token | 输入11741，输出2633，usage完整 |
| 记账耗时 | 95.29秒 |
| 结果 | accepted=false，observation_invalid，选round_0 |
| 轮次与动作 | 1轮，transitions及tool_history均为空 |
| errors | 空；阻断原因在c7/c8/c9的issues及协议失败事件 |

[初始图](../../outputs/runs/20261104-120416_round3_cleanup_ge2_0616/images/ge2_0616_r0.jpeg)

[完整轨迹与原始判官响应](../../outputs/runs/20261104-120416_round3_cleanup_ge2_0616/trajectories/ge2_0616.json)

## 本轮实际生效的变化

1. c1/c3/c5使用observe模式，没有顶层state/score，也没有observed_count；程序从清单推导4、1、4，再与冻结目标比较。所有数量项通过。
2. c2/c4/c6只提供shared观察，程序唯一选出同实体完整清单，生成来源并完成存在性判断。
3. c10只提供参与者和members，程序生成群体facts、检查与状态，并生成双方count_source/instance_ids，未再触发上次的缺引用错误。
4. c9缺roles，程序已生成合法ID绑定检查，没有再因incomplete_checks阻断。

这些规范化均在corrections留痕，原始响应保留，没有为该次实验增加模型调用。

## 当前阻断：缺省state被误当作显式结论冲突

模型对所有条目统一只返回constraint_id和observation。c7颜色、c8材质、c9空间检查本身为supported，但没有顶层state。

当前流程为：

```text
原始响应没有state
  ↓ Verdict.from_dict
缺省填入uncertain
  ↓ validate_observation根据合法checks计算
expected = satisfied
  ↓ 比较默认uncertain与expected
state_observation_conflict，最终UNC/invalid
```

这不是模型明确填了uncertain、否定了图片，也不是观察与结论实际相互矛盾，而是程序没有区分“未提供结论”和“明确表达不确定”。数量及事实模式已支持程序派生结论，一般检查模式仍采用旧规则。虽然skill要求后者顶层state必填，模型本次没有遵守；说明仅提醒字段必填尚未使精简后的混合输出稳定。

c7/c8/c9均因此成为协议阻塞。其余7项通过，所有剩余阻塞都是报告错误，protocol_blocked=true，Harness在agent决策前停止，故没有编辑。

## 直接查看图片

以下为助手直接查看本地图片的观察，不是独立检测或正式人工标注：能辨认4只鸟、1匹马、4把椅子；鸟头喙及马主要朝左，存在同向、前后位置及动态姿态线索。本次数量和主要方向与模型报告基本一致。肢体连接、遮挡及运动真实性仍需谨慎观察，不能据此宣称全部形态正常。

这张初始图与上次不同，不是对同一图片使用两种判官协议的受控对比。不能把本次数对直接归因于隐藏目标数量或协议精简；同样不能因为程序提前停止，就认定本次图片一定不满足任务。

本次没有进入编辑，不能评价新版agent最终编辑收益，也不能比较单次生成或best-of-n。

## 目标验收

| 目标 | 本次情况 |
|---|---|
| 模型采用精简后的数量/成员观察 | 已观察到 |
| 唯一共享来源、参与者引用及群体汇总自动生成 | 已验证本次实际生效 |
| 空间缺roles不再直接阻断 | 已验证补齐生效 |
| 完整管线能可靠越过格式问题 | 未完成，一般检查模式缺state仍阻断 |
| 数量与主要朝向看对 | 本次与助手观察基本一致，不代表整体准确率已提高 |
| agent实际编辑改善 | 未验证，0次编辑 |

## 下一步建议

优先离线修复“缺省结论与显式结论混淆”，不继续重跑API：

- 位置：state.py::Verdict.from_dict、judge.py::parse_output、observation.py::validate_observation及协议说明。
- 保留原始state是否存在；仅在观察、绑定、必需checks及其证据均通过检查后，从checks派生缺失结论并留痕。
- 显式UNC/VIO、未知状态、无效分数、缺少检查、错误引用及真实观察冲突不能当作“漏字段”覆盖，避免为了跑通直接改成SAT。
- 使用本次c7/c8/c9原始回答离线回放；新增“缺state、显式UNC、显式VIO、非法state、坏checks”边界测试，覆盖新旧模式。
- 统一观察与结论职责，避免继续要求模型重复输出可由程序确定的摘要。修复后再另行授权一次单样本测试，不在本次追加。

本次原始运行状态及图片保持不变，不能把后续离线修复后的结果回写成本次真实accepted。
