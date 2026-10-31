---
name: structure
description: 把场景描述标注成「物体-属性」和「物体-关系」两类结构。只做语法层标注，不判断约束是否成立。
---

# 语法结构标注

## 职责

把一句话拆成两种结构：

1. **属性结构**：哪个形容词修饰哪个物体，属于哪一类
2. **关系结构**：谁的什么方位在谁的旁边

不处理：数量（objects 技能负责）、动作（action 技能负责）、判定。

## 属性类别

| 类别 | 判断依据 | 例词 |
|---|---|---|
| color | 视觉颜色 | red, green, blue, yellow, black, white, brown, pink, purple, orange, gray, golden |
| material | 构成材质 | glass, metal, wood, wooden, plastic, stone, ceramic, leather, paper |
| pattern | 表面花纹 | striped, spotted, checkered, polka-dot, plaid |
| shape | 几何形状 | round, square, triangular, oval, rectangular |
| pose | 静止姿态 | sitting, lying, standing, jumping, flying |
| state | 开合/完成状态 | open, closed, broken, wet |

## 关系规范化

方位词必须换算成标准名（详见 references/relation-table.md）：

```
left_of, right_of, above, below, in_front_of, behind, inside, near
```

## 规则

1. 属性必须**字面出现**，不许推断
2. 关系必须**方向正确**：`A under B` → subject=A, relation=below, reference=B
3. 只标字面关系，不推断传递（A under B, B under C 不生成 A under C）
4. 静止姿态归属性（pose），不算空间关系
5. 动作（holding / riding / pushing）不在这里处理

## 输出

只输出 JSON：

```json
{
  "attributes": [{"subject": "raccoon", "attr": "pattern", "value": "striped"}],
  "relations": [{"subject": "raccoon", "relation": "below", "reference": "giraffe"}]
}
```

参考：`references/relation-table.md`、`references/attribute-lexicon.md`
