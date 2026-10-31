---
name: change-action
description: 动作错误时的编辑指令模板。用于施受关系没有做出来的情况。
---

# 改动作模板

## 适用条件

- 约束类型：`action`
- 失败类型：`wrong_action`
- 诊断：`localizable = true`

## 有受动对象

```
Change the scene so that the {subject} is clearly {verb}ing the {object}.
{preserve_subject}{preserve_tail}
```

## 无受动对象

```
Change the {subject} so that it is clearly {verb}ing. {preserve_subject}{preserve_tail}
```

## 示例

约束：`Is the girl holding the roses?` → violated

```
Change the scene so that the girl is clearly holding the roses.
Keep the identity, placement and scale of all other subjects unchanged.
Use the input image as the foundation and change only what is needed.
Keep the existing subjects, framing, background and lighting consistent.
```

## 难点

动作编辑需要模型理解**姿态 + 接触关系**，比属性编辑难得多：

| 难度 | 动作 |
|---|---|
| 低 | 姿态类（sitting → standing） |
| 中 | 接触类（holding） |
| 高 | 交互类（throwing, catching） |

如果编辑一次后动作仍然没出现，应考虑升级为重采样。

## 不要做的

- 不要改变施动者或受动者的身份
- 不要改变它们的数量
- 不要改变场景
