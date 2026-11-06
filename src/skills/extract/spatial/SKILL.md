---
name: spatial
description: 从场景描述中提取空间关系约束。只提取明确写出的方位关系，方向必须保留（A 在 B 左边 ≠ B 在 A 左边）。
---

# 空间关系约束提取

## 职责边界

只处理「谁和谁在哪」——方位、包含、支撑关系。

**不处理**：数量（objects）、属性（attribute）、动作（action）。

**边界判断**：
- `in front of`、`on top of` → 空间关系（spatial）
- `holding`、`riding` → 动作（action），不是空间关系
- `sitting on` 如果是静态描述可算 spatial，若是动作过程则算 action

## 支持的方位词

| 规范化名 | 英文写法 |
|---|---|
| left_of | to the left of, left of, on the left of |
| right_of | to the right of, right of |
| above | above, over, on top of |
| below | below, under, underneath, beneath |
| in_front_of | in front of |
| behind | behind |
| inside | inside, in, within |
| near | near, next to, beside |

## 提取规则

1. 每条关系三元组：`subject` + `relation` + `reference`
2. **方向不能反**：`A under B` → subject=A, relation=below, reference=B
3. 只提取字面出现的关系，不推断传递关系（A under B, B under C **不**自动生成 A under C）
4. 同一条关系只输出一次
5. 关系两侧的物体必须来自物体清单
6. 每条关系增加`source_text`，原样引用包含两侧实体和关系词的连续原文；不要用你生成的问题text充当来源。不要凭动作常识增加前后/上下关系，`jumping over`等动作的参与者关系由action负责，不能再推断成独立in_front_of。
7. 程序会核对关系短语及角色顺序；明确的原文空间要求不能遗漏。语义不明或组别不清时不要猜测，不得为了通过检查伪造引用。

## 示例

prompt：`five striped raccoons under three green giraffes in front of a glass horse`

```json
{"constraints": [
  {"type": "spatial", "subject": "raccoon",
   "params": {"relation": "below", "reference": "giraffe"},
   "text": "Are the raccoons under the giraffes?"},
  {"type": "spatial", "subject": "giraffe",
   "params": {"relation": "in_front_of", "reference": "horse"},
   "text": "Are the giraffes in front of the horse?"}
]}
```

## 输出格式

只输出 JSON：`{"constraints": [{"type", "subject", "params", "text"}]}`
