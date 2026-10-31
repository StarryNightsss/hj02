---
name: count
description: 从场景描述中提取物体存在性与数量约束。提取器先把 prompt 解析成物体清单，本技能只负责把每个物体的数量展开成「数量」和「存在性」两条约束。
---

# 数量约束提取

## 职责边界

只处理「有多少个什么物体」，不处理属性、位置、动作。

## 数量判定规则

1. 英文数字词转数值：one=1, two=2, three=3, four=4, five=5, six=6, seven=7, eight=8,
   nine=9, ten=10, a/an=1, 无数量词=1
2. 每个物体产出两条约束：
   - **exact**：数量精确等于 N，text 写成 `How many <object> are in the image?`
   - **exist**：至少存在 1 个，text 写成 `Are there any <object> in the image?`
3. 同一物体只产出一次，不同物体各自两条

## 示例

输入物体清单 `[{"label": "raccoon", "count": 5}, {"label": "horse", "count": 1}]`

输出：
```json
{"constraints": [
  {"type": "count", "subject": "raccoon", "params": {"mode": "exact", "n": 5},
   "text": "How many raccoons are in the image?"},
  {"type": "count", "subject": "raccoon", "params": {"mode": "exist", "n": 1},
   "text": "Are there any raccoons in the image?"},
  {"type": "count", "subject": "horse", "params": {"mode": "exact", "n": 1},
   "text": "How many horses are in the image?"},
  {"type": "count", "subject": "horse", "params": {"mode": "exist", "n": 1},
   "text": "Are there any horses in the image?"}
]}
```

## 输出格式

只输出 JSON：`{"constraints": [{"type", "subject", "params", "text"}]}`
