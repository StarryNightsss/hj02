# 数量约束的展开规则

## 为什么要用代码展开

LLM 拆解时容易漏条。实测同一个 prompt：
- LLM 自由拆解 → 5 条
- 按规则展开 → 11 条（与 benchmark 标注完全一致）

所以「每个物体必须产出哪几条约束」这件事由代码保证，不交给 LLM。

## 每个物体固定产出两条

| 顺序 | mode | 含义 | text 模板 |
|---|---|---|---|
| 1 | `exact` | 数量精确等于 N | `How many <plural> are in the image?` |
| 2 | `exist` | 至少存在 1 个 | `Are there any <plural> in the image?` |

**顺序不能反**：先判精确数量，再判存在性。存在性失败时说明物体整体缺失，精确数量的判定没有意义。

## 参数结构

```json
{"mode": "exact", "n": 5}
{"mode": "exist", "n": 1}
```

`n` 用于修复时生成指令（"Add 5 more raccoons"）。

## 复数规则

| 单数结尾 | 复数 | 例 |
|---|---|---|
| s / ch / sh / x / z | 加 es | box → boxes, dish → dishes |
| 辅音 + y | y → ies | berry → berries |
| 其他 | 加 s | raccoon → raccoons |

## 数量为零的情况

如果 prompt 明确说 "no cats" / "without a hat"，属于**排除约束**，不产出 count 约束。
当前实现把它们当作不存在处理，不在四类之内。
