---
name: tool-guide
description: 六个可用工具的作用、参数与适用场景。选工具前先读这一节。
---

# 工具说明

## edit —— 主力工具

**参数**：`{"image": "当前图url", "constraint_id": "c10", "strategy": "pose"}`

strategy 为 pose / layout / emphasize。实际指令由冻结约束生成。
旧 instruction 参数仅记录建议，不直接提交图像模型。

在现有图上做局部修改，其余内容尽量保持不变。**一步能修一条约束。**

**什么时候用**：几乎所有情况。

- 属性不对（颜色 / 材质 / 图案 / 形状 / 姿态）
- 空间关系不对（调整位置）
- 数量偏少，该物体已经出现在画面里
- 动作 / 交互没做出来

**指令模板**：

```
Change the {part} of the {object} to {具体目标值}. Keep the pose, position and
scale of all subjects unchanged. Use the input image as the foundation and change
only what is needed. Keep the existing subjects, framing, background and lighting consistent.
```

**一条指令只改一件事。** 想同时改两处，分两次 `edit`。

## generate —— 逃生舱

**参数**：`{"prompt": "..."}`

从固定原始要求重新生成图片。次数以状态给出的实际 generate 配额为准。

**只有在这些情况才用**：

- 待修约束数超过剩余执行次数
- 覆盖率低于 30% 且不止一条待修
- 同一条已 `edit` 两次仍无提升
- 数量偏多，需要删除实例

**其余情况用它会浪费一次生成，并且丢掉已经满足的约束。**

提示词要包含原始要求的全部约束，不要加原文没有的物体或属性。

## inspect —— 只读复查

**参数**：`{"image": "url", "constraint_ids": ["c1", "c2"]}`

只对指定约束重新判定，返回状态与分数。

**什么时候用**：

- 不确定某个失败是否还在
- 想确认刚才那次修改有没有生效
- 想对比同一条约束在两张图上的差异

不消耗图像预算，消耗 1 次 LLM 调用。

## compare —— 只读对比

**参数**：`{"image_a": "url", "image_b": "url", "constraint_ids": ["c1"]}`

判两张图，返回各自覆盖率、阻塞集与哪张更好。

**什么时候用**：

- 手上有两张候选，不知道用哪张继续修
- 想确认某次改动是否真的更好

消耗 2 次 LLM 调用，不消耗图像预算。

## rollback —— 回退

**参数**：`{"round_no": 3}`

回到历史第 3 轮的图，在那张上继续。可用的轮次会在状态里列出。

**什么时候用**：

- 当前图比之前某轮更差
- 想在某个中间状态上换方向

## give_up —— 主动放弃

**参数**：`{"reason": "..."}`

停止修复，系统交付历史最好的一张。

**什么时候用**：

- 每条约束都试过
- `generate` 名额已用掉
- 剩余问题确实是布局级的

理由要具体，说清卡在哪条约束、试过什么。不要写「修不好了」这种空话。

## 速查表

edit 可带 details 对象，仅接受枚举：pose=clear/dynamic，spacing=separate/readable，
orientation=target，identity=distinct。方向始终服从冻结目标，不允许自行指定相反方向。
不传细节仍可执行。instruction 仅记录建议；目标动作与角色不可替换。
优先参考目标路线历史；同策略跨 URL 无收益时换策略或父图，细节变化不重置失败上限。

| 症状 | 工具 |
|---|---|
| 颜色 / 材质 / 图案 / 形状错 | `edit` |
| 空间关系错 | `edit`（调整位置） |
| 数量偏少，主体可见 | `edit` |
| 动作 / 交互不对 | `edit` |
| 数量偏多，要删实例 | `generate` |
| 待修条数 > 剩余次数 | `generate` |
| 覆盖率 < 30% 且多条待修 | `generate` |
| 同一条改了两次没提升 | `generate` 或 `give_up` |
| 不确定失败是否还在 | `inspect` |
| 两张图拿不准 | `compare` |
| 当前图比历史最好差 | `rollback` |
