---
name: attribute
description: 从场景描述中提取物体属性约束（颜色、材质、图案、形状、姿态）。只判断字面上明确写出的属性，不做推断。
---

# 属性约束提取

## 职责边界

只处理「物体长什么样」，不处理数量、位置、动作。

## 属性类别

- **color**：red, green, blue, yellow, black, white, brown, pink, purple, orange, gray, golden
- **material**：glass, metal, wood, wooden, plastic, stone, ceramic, leather, paper
- **pattern**：striped, spotted, checkered, polka-dot, plaid
- **shape**：round, square, triangular, oval, rectangular
- **pose/state**：sitting, lying, standing, jumping, flying, open, closed

## 提取规则

1. 每个属性单独一条约束，**不要合并**（`striped raccoon` 和 `green giraffe` 是两条）
2. 属性必须挂在具体物体上，`subject` 写被修饰的物体
3. 形容词必须是字面出现的词，**不许推断**（原文没写颜色就不要补颜色）
4. 同一个物体的多个属性各自一条

## 示例

prompt：`five striped raccoons under three green giraffes in front of a glass horse`

```json
{"constraints": [
  {"type": "attribute", "subject": "raccoon", "params": {"attr": "pattern", "value": "striped"},
   "text": "Are the raccoons striped?"},
  {"type": "attribute", "subject": "giraffe", "params": {"attr": "color", "value": "green"},
   "text": "Are the giraffes green?"},
  {"type": "attribute", "subject": "horse", "params": {"attr": "material", "value": "glass"},
   "text": "Is the horse glass?"}
]}
```

## 输出格式

只输出 JSON：`{"constraints": [{"type", "subject", "params", "text"}]}`
