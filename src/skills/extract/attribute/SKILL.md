---
name: attribute
description: 从场景描述中提取物体属性约束（颜色、材质、图案、形状、姿态、状态）。只判断字面上明确写出的属性，不做推断。
---

# 属性约束提取

## 职责边界

只处理「物体长什么样」——颜色、材质、图案、形状、姿态、状态。

**不处理**：数量（objects）、空间关系（spatial）、动作（action）。

## 属性类别

| 类别 | 判断依据 | 例词 |
|---|---|---|
| `color` | 视觉颜色 | red, green, blue, yellow, black, white, brown, pink, purple, orange, gray, golden |
| `material` | 构成材质 | glass, metal, wood, wooden, plastic, stone, ceramic, leather, paper |
| `pattern` | 表面花纹 | striped, spotted, checkered, polka-dot, plaid |
| `shape` | 几何形状 | round, square, triangular, oval, rectangular |
| `pose` | 静止姿态 | sitting, lying, standing |
| `state` | 开合/完成状态 | open, closed, broken, wet |

## 提取规则

1. 每个属性单独一条约束，**不要合并**（`striped raccoon` 和 `green giraffe` 是两条）
2. 属性必须挂在具体物体上，`subject` 写被修饰的物体
3. 形容词必须是字面出现的词，**不许推断**（原文没写颜色就不要补颜色）
4. 同一个物体的多个属性各自一条
5. **形容词只修饰它紧邻的名词，绝不外溢**
   - `six stone raccoons on top of a umbrella` → 只有 raccoon 是 stone，**umbrella 不是**
   - `a red car and a blue boat` → car=red，boat=blue，不能交叉
   - 如果形容词和名词之间隔着介词短语（`stone raccoons ... umbrella`），
     后面的名词**不受这个形容词修饰**
5. **动态动作不算属性**：`playing`、`chasing`、`jumping over` 归 action
6. `jumping` 要看语境：
   - `a jumping frog`（静态描述，无受动者）→ pose 属性
   - `a frog jumping over a log`（有受动者）→ action
   - 有受动者的动作短语不要再拆出一条相同的pose属性；动作判官本身会检查姿态与对象关系。只有原文独立要求的姿态属性才单独提取，不以此规则删除运行时已冻结的约束。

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
