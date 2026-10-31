---
name: rootcause
description: 对未满足的约束推断失败根因，并判断它能否靠局部编辑修复。这是修复决策的唯一依据。
---

# 失败根因诊断

## 两件事

1. `failure_type`：为什么失败
2. `localizable`：能不能只改局部就修好

**第二条最重要。** 修复决策只看这一个布尔量。

## failure_type 取值

| 值 | 含义 | 典型证据 |
|---|---|---|
| `missing_object` | 要求的主体不存在 | "图中没有猫" |
| `wrong_count` | 数量不对 | "只有 2 只，要求 5 只" |
| `wrong_attribute` | 属性错误 | "帽子是红色不是蓝色" |
| `wrong_relation` | 空间关系错误 | "在右边而不是左边" |
| `wrong_action` | 动作/交互错误 | "没有抱着花" |
| `occluded` | 存在但看不清 | "被前景遮挡" |
| `ambiguous` | 证据不足 | — |

## localizable 判定

| 情况 | localizable | 理由 |
|---|---|---|
| 颜色不对、换色即可 | `true` | 只改局部属性 |
| 缺一个可见类别的小物体 | `true` | 加一个实例 |
| 姿态/动作没做出来 | `true` | 调整姿态 |
| 数量多了要删 | `false` | 删实例风险高，可能破坏其它约束 |
| 空间关系反了 | `false` | 需要重排布局 |
| 主体整体缺失 | `false` | 需要重新构图 |
| 场景/背景不对 | `false` | 改背景会大幅影响其它物体 |

详见 `references/localizability.md`

## 输出

```json
{"diagnoses": [{"constraint_id": "c2", "failure_type": "wrong_attribute",
                "localizable": true, "edit_instruction": "...", "reason": "..."}]}
```

`edit_instruction` 用英文，写**可执行的编辑动作**，不复述约束。

参考：`references/taxonomy.md`
