---
name: reject-guide
description: 当工具调用被系统拒绝时，告诉模型具体该怎么改。拒绝不是失败，是给你换一种做法的提示。
---

# 调用被拒后怎么改

## 通用原则

**被拒 ≠ 失败。** 系统会告诉你为什么拒，你换一种做法继续就行。
不要重复同样的调用，也不要直接 `give_up`。

## 按拒绝原因对照

| 拒绝码 | 意思 | 你该怎么做 |
|---|---|---|
| `generate_too_early` | 现在还不允许重来 | **改用 `edit`**。当前图还有改进空间，在它上面改比推倒重来更划算 |
| `generate_budget` | 重来机会用完了 | **必须用 `edit`**。已经没有换底图的机会了 |
| `stalled_no_edit` | 连续多轮没提升 | 换一个**完全不同的**修改角度；或确认救不回来后用 `generate`（若还有名额）；或 `give_up` |
| `edit_repeat` | 这条指令用过了 | **换一种说法**：说清具体颜色/材质/位置；换一个约束去改；或先 `inspect` 看看实际情况 |
| `duplicate_call` | 同样的只读查询做过 | 用**不同参数**再查，或者直接根据已有信息决定下一步 |
| `invalid_image` | 图片地址不存在 | 用状态里给的「当前图url」，**不要自己编地址** |
| `give_up_too_early` | 一次都没修就想放弃 | 先做一次 `edit` 再说 |
| `read_budget` | 只读工具调用超限 | 别再检查了，直接根据已知信息动手 |

## 编辑指令怎么写才有效

**差的写法**（太抽象，模型执行不了）：
```
Change the raccoons so that they have a clear stripe pattern.
```

**好的写法**（具体、可执行、带保留条款）：
```
Change the pattern on the raccoons' fur to bold black and white vertical stripes,
keeping their pose and position unchanged.
```

差别在于：
1. **指明具体改什么部位**（fur / hat / background）
2. **给出具体的目标值**（black and white vertical stripes，不是 "clear pattern"）
3. **说明要保留什么**（pose, position）

## 换角度的几种思路

同一条约束改不动时，试试这些：

| 换法 | 例子 |
|---|---|
| 换形容词的粒度 | “green” → “bright emerald green” |
| 换修改部位 | 改整体 → 改前景 / 改局部区域 |
| 换表述方式 | 正向描述 → “make it look like ...” |
| 换目标约束 | 这条改不动，先去修另一条 |
| 先看清楚 | `inspect` 确认失败是否还在，可能已经好了 |

## 什么时候才该放弃

- 所有约束都试过至少一次
- `generate` 名额已用完
- 剩下的问题确实是布局级的，编辑做不到

**放弃前先 `rollback` 回最好那轮**，那样交付的图不会更差。

## 拒绝后的调整

拒绝反馈会列出当前父图的repairable和report_errors。选择其他有效目标或修正参数；不要以更换措辞重复相同请求。相同参数、父图证据和预算状态下再次被拒时会以repeated_rejection提前停止；仅剩无效报告目标时以no_repair_targets停止，不要求为凑尝试次数强行编辑。证据、父图或合法参数变化后重新检查，历史拒绝不是永久禁用。
