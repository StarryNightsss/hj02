---
name: policy
description: 根据阻塞约束与诊断结果选择下一步动作。给出选择依据，供 LLM 决策策略使用。
---

# 修复决策规则

## 动作空间

| 动作 | 效果 | 消耗 |
|---|---|---|
| `edit` | 对当前图做局部修改 | 1 次图像执行 |
| `resample` | 用改写提示重新生成整张图 | 1 次图像执行 |
| `accept` | 结束，返回当前图 | 0 |

## 目标选择：三级排序

```
① 严重度：violated 优先于 uncertain
② 家族顺序：count > spatial > attribute > action
③ 分数：低分优先
```

**家族顺序是依赖性的**，不是随便排的：

| 顺序 | 原因 |
|---|---|
| count 最先 | 物体都不存在，改属性毫无意义 |
| spatial 第二 | 重排布局会移动实例，可能作废之前的属性编辑 |
| attribute 第三 | 局部精修，依赖物体已就位 |
| action 第四 | 同样依赖物体 |

## 路由规则

```
诊断 localizable = true  → edit
诊断 localizable = false → resample
```

空间关系失败**默认 resample**，即使诊断说可修 —— 布局问题局部改容易越改越糟。

## 历史升级

```
同一约束 edit 过 max_repair 次，且分数没有提升 → resample
```

「没有提升」判定：当前分数 ≤ 历史最好分数 + 0.05

## 重复保护

```
上一轮刚对某约束做过 resample，且分数没有改善
→ 本轮跳过该约束，换下一个目标
```

## 输出

```json
{"kind": "edit", "constraint_id": "c2", "instruction": "...", "reason": "..."}
```

`reason` 必须写清为什么选这个动作，会写进轨迹。

参考：`references/routing-examples.md`
