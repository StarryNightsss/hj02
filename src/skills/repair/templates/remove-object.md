---
name: remove-object
description: 数量过多时的编辑指令模板。使用风险较高，多数情况下应改用重采样。
---

# 删物体模板

## 适用条件

- 约束类型：`count`
- 失败类型：`wrong_count`（实际数量 > 目标数量）

## 风险提示

**删除实例是高风险操作**：
- 可能删掉被其它约束引用的实例
- 可能破坏空间关系
- 可能导致其它物体的比例失衡

因此**默认路由到重采样**。只有在以下情况才使用本模板：
- 多出来的实例明显是背景里的次要重复
- 其它约束不引用这些实例

## 模板

```
Remove only the extra {object}, preferring a secondary or background instance,
so that {n} {objects} remain. Keep one clear {object} as the main subject.
{preserve_subject}{preserve_tail}
```

## 示例

```
Remove only the extra raccoon, preferring a secondary or background instance,
so that 5 raccoons remain. Keep one clear raccoon as the main subject.
Keep the identity, placement and scale of all other subjects unchanged.
Use the input image as the foundation and change only what is needed.
Keep the existing subjects, framing, background and lighting consistent.
```

## 不要做的

- 不要删除主体（最大、最清晰的那个）
- 不要删除参与空间关系的那几个
- 不要改变剩余实例的构图
