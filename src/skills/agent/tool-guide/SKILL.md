---
name: tool-guide
description: 每个可用工具的适用场景与参数说明。模型选工具前先读这个。
---

# 工具说明

## generate

**参数**：`{"prompt": "..."}`

**作用**：用一个新的提示词从头生成一张图。

**什么时候用**：
- 要求的主体完全不存在
- 数量多了要减少（删除实例风险高，整体重来更稳）
- 空间关系反了（布局问题）
- 上一次 edit 没有改善

**提示词怎么写**：
- 保留原始 prompt 的全部约束描述
- 尽量具体：光影、视角、景深
- 不要加原文没有的物体或属性

## edit

**参数**：`{"image": "url", "instruction": "..."}`

**作用**：在现有图上做局部修改，尽量保持其它内容不变。

**什么时候用**：
- 单个属性不对（颜色、材质、图案、形状、姿态）
- 数量少一点，该物体已经在画面里
- 动作/交互没做出来

**指令怎么写**（必须是英文，只描述改动）：

```
Change the {object} so that it is {value}. Keep the identity, placement and scale
of all other subjects unchanged. Use the input image as the foundation and change
only what is needed. Keep the existing subjects, framing, background and lighting consistent.
```

## inspect

**参数**：`{"image": "url", "constraint_ids": ["c1", "c2"]}`

**作用**：只对指定约束重新判定，返回每条的状态与分数。

**什么时候用**：
- 不确定某个失败是否还在
- 想让分数更可靠再决策
- 对比修改前后同一约束的变化

**优点**：不消耗图像预算（只读工具）。

## compare

**参数**：`{"image_a": "url", "image_b": "url", "constraint_ids": ["c1"]}`

**作用**：判两张图，返回各自的覆盖数、平均分、阻塞集，以及哪张更好。

**什么时候用**：
- 手上有两张候选，不知道用哪张继续修
- 想确认 resample 之后是否真的变好了

**注意**：会消耗 LLM 调用（两次判定），但不消耗图像预算。

## rollback

**参数**：`{"round_no": 3}`

**作用**：回到历史第 3 轮的图像，在那张图上继续。

**什么时候用**：
- 当前图比之前某轮更差
- 想回到某轮换一个方向修

## give_up

**参数**：`{"reason": "..."}`

**作用**：停止修复，返回历史中最好的一张。

**什么时候用**：
- 同一问题改了两次没进展
- 剩余问题都是布局级的，再改也解决不了
- 预算快用完且没有改善趋势

**必须有理由**，不要说"修不好了"这种空话，要说清楚卡在哪。

## 选择速查

| 症状 | 工具 |
|---|---|
| 颜色/材质/图案错 | `edit` |
| 主体不存在 | `generate` |
| 数量多了 | `generate` |
| 数量少了但主体可见 | `edit` |
| 空间关系错 | `generate` |
| 不确定失败是否还在 | `inspect` |
| 两张图拿不准 | `compare` |
| 当前图比之前差 | `rollback` |
| 改不动了 | `give_up` |
