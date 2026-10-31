---
name: change-relation
description: 空间关系错误时的编辑指令模板。默认不使用，仅作为重采样失败后的兜底。
---

# 改关系模板

## 适用条件

- 约束类型：`spatial`
- 失败类型：`wrong_relation`

## 默认策略：不用本模板

空间关系**默认路由到重采样**，原因：

1. 移动一个实例会同时影响它与**所有**其它实例的关系
2. 已满足的关系约束可能被破坏
3. 自然语言编辑对位置的控制力很弱

只有以下情况才尝试编辑：
- 该实例**只参与一条**空间关系
- 其它约束都不引用它

## 模板

```
Move the {objects} so that they are clearly {relation} the {references}.
Do not add or remove any subjects. {preserve_tail}
```

## 示例

约束：`Are the raccoons under the giraffes?` → violated

```
Move the raccoons so that they are clearly below the giraffes.
Do not add or remove any subjects. Use the input image as the foundation and change
only what is needed. Keep the existing subjects, framing, background and lighting consistent.
```

## 使用前检查

```
if 该实例参与的关系约束数量 > 1:
    → 必须 resample，不能用本模板
if 该实例被属性约束引用:
    → 编辑可能改变外观，慎用
```

## 不要做的

- 不要同时移动多个实例
- 不要改变实例的数量或大小
- 不要动背景
