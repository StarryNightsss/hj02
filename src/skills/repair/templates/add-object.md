---
name: add-object
description: 数量不足时的编辑指令模板。适用于该类别已有实例、只是数量差一点的情况。
---

# 加物体模板

## 适用条件

- 约束类型：`count`
- 失败类型：`missing_object`
- 前提：该类别在图里**已经存在至少一个实例**（存在性约束 satisfied）

如果类别完全不存在，应改用重采样。

## 模板

```
Add {n} more {object} so that there are {n} {objects} in total. {relation_hint}{preserve_subject}{preserve_tail}
```

## 槽位

| 槽位 | 取值 |
|---|---|
| `{n}` | 目标数量 |
| `{object}` | 单数名词 |
| `{objects}` | 复数名词 |
| `{relation_hint}` | 若该物体参与空间关系，追加位置要求 |
| `{preserve_subject}` | 固定：`Keep the identity, placement and scale of all other subjects unchanged.` |
| `{preserve_tail}` | 固定：保留现有主体/构图/背景/光照 |

## 示例

```json
{"n": 5, "object": "raccoon", "objects": "raccoons", "relation_hint": "Place the added raccoons so they are clearly below the giraffes. "}
```

```
Add 3 more raccoons so that there are 5 raccoons in total. Place the added raccoons
so they are clearly below the giraffes. Keep the identity, placement and scale of all
other subjects unchanged. Use the input image as the foundation and change only what is
needed. Keep the existing subjects, framing, background and lighting consistent.
```

## 不要做的

- 不要要求重画整张图
- 不要改动已有实例的数量
- 不要改变已有实例的位置
