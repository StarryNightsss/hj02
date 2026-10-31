---
name: objects
description: 从场景描述中提取物体清单与各自数量。这是全部约束的第一层：先确定有哪些物体，后续数量、属性、关系、动作都挂在这些物体上。
---

# 物体清单提取

## 职责

只回答两件事：**图里该有哪些物体**、**每种各几个**。

不判断属性、位置、动作。

## 规则

1. 每个物体一条记录，`label` 用**英文单数名词**（raccoon，不是 raccoons）
2. `count` 用阿拉伯数字。英文数量词必须换算：
   - `a` / `an` / 无数量词 → 1
   - `two` → 2，`five` → 5，`seven` → 7
   - 详见 references/numeral-table.md
3. 同一个物体在句子中出现多次，**只记一条**，数量取实际要求的那个
4. 复合名词要拆开：`a glass horse` 是物体 horse，属性 glass
5. 抽象名词不算物体（`the scene`、`the background`）

## 输出

只输出 JSON：

```json
{"objects": [{"label": "raccoon", "count": 5}, {"label": "giraffe", "count": 3}]}
```

## 示例

输入：`five striped raccoons under three green giraffes in front of a glass horse`

输出：
```json
{"objects": [
  {"label": "raccoon", "count": 5},
  {"label": "giraffe", "count": 3},
  {"label": "horse", "count": 1}
]}
```

参考：`references/numeral-table.md`
