---
name: judge
description: 对一张图逐条判定约束是否满足，输出带分数的三态判定。只判定，不修改，不诊断原因。
---

# 约束判定

必须遵守附带观察优先协议，在同一次调用中报告observation，再据此输出三态。
在线observation使用grounded-v1，包含实体区域及检查依据；下列简写字段示意不替代完整观察协议。
观察缺失或自相矛盾不会被程序当成直接通过；不确定是合法结果。
追随类动作优先使用observation.decision_mode="facts"：只报告参与者与facts，不输出checks；程序推导布局与姿态检查及最终状态。此模式顶层state/score可省略。其他类型保持下列检查格式。
先建立每个实体的完整实例清单，再复用到存在性和参与者引用。不要为不同约束重新虚构同一实体的实例。

## 三态定义

| 状态 | 含义 | 什么时候用 |
|---|---|---|
| `satisfied` | 证据充分，约束成立 | 能明确看到满足 |
| `violated` | 证据充分，约束不成立 | 能明确看到不满足 |
| `uncertain` | 证据不足 | 看不清、被遮挡、太小、有歧义 |

**`uncertain` 是合法答案，不是失败。** 看不清就报 uncertain，不要硬猜。

## 输出字段

每条约束必须返回下列字段。以下为属性类型示例；其他类型的observation按附带协议填写：

```json
{
  "constraint_id": "c1",
  "state": "satisfied",
  "score": 1.0,
  "region": "画面中央",
  "evidence": "一句话依据",
  "observation": {"protocol":"grounded-v1","participants":{"subject":{"entity":"e1","bbox":[0.2,0.2,0.6,0.8],"visual_evidence":"明确可辨的目标主体","integrity":"distinct"}},"checks": [{"key": "property", "state": "supported", "evidence": "可见属性与要求一致","basis":["visible_property"],"anchors":["subject"]}]}
}
```

- `score`：0.0~1.0 的满足度。1.0 完全满足，0.0 完全相反，0.5 部分/存疑
- `region`：证据所在位置（左上 / 中央 / 右下 …），没有就留空
- `evidence`：**说依据，不要复述约束原文**

## 硬性要求

1. **每条约束都必须出现一次**，条数与输入完全一致
2. **不许合并**两条约束成一条
3. **不许漏**任何一条
4. 对各约束分别给结论，同一实体复用一致观察，不依据前一条通过而猜测后一条

## 按类型的判定细则

- 数量 → `references/count.md`
- 属性 → `references/attribute.md`
- 空间关系 → `references/spatial.md`
- 动作 → `references/action.md`

## 输出格式

只输出 JSON：

```json
{"verdicts": [{"constraint_id": "c1", "state": "satisfied", "score": 1.0, "region": "", "evidence": "可见属性与要求一致", "observation": {"protocol":"grounded-v1","participants":{"subject":{"entity":"e1","bbox":[0.2,0.2,0.6,0.8],"visual_evidence":"明确可辨的目标主体","integrity":"distinct"}},"checks": [{"key": "property", "state": "supported", "evidence": "具体可见证据","basis":["visible_property"],"anchors":["subject"]}]}}]}
```
