---
name: judge
description: 对一张图逐条判定约束是否满足，输出带分数的三态判定。只判定，不修改，不诊断原因。
---

# 约束判定

## 三态定义

| 状态 | 含义 | 什么时候用 |
|---|---|---|
| `satisfied` | 证据充分，约束成立 | 能明确看到满足 |
| `violated` | 证据充分，约束不成立 | 能明确看到不满足 |
| `uncertain` | 证据不足 | 看不清、被遮挡、太小、有歧义 |

**`uncertain` 是合法答案，不是失败。** 看不清就报 uncertain，不要硬猜。

## 输出字段

每条约束必须返回：

```json
{
  "constraint_id": "c1",
  "state": "satisfied",
  "score": 1.0,
  "region": "画面中央",
  "evidence": "一句话依据"
}
```

- `score`：0.0~1.0 的满足度。1.0 完全满足，0.0 完全相反，0.5 部分/存疑
- `region`：证据所在位置（左上 / 中央 / 右下 …），没有就留空
- `evidence`：**说依据，不要复述约束原文**

## 硬性要求

1. **每条约束都必须出现一次**，条数与输入完全一致
2. **不许合并**两条约束成一条
3. **不许漏**任何一条
4. 逐条独立判断，前一条的结论不影响后一条

## 按类型的判定细则

- 数量 → `references/count.md`
- 属性 → `references/attribute.md`
- 空间关系 → `references/spatial.md`
- 动作 → `references/action.md`

## 输出格式

只输出 JSON：

```json
{"verdicts": [{"constraint_id": "c1", "state": "satisfied", "score": 1.0, "region": "", "evidence": ""}]}
```
