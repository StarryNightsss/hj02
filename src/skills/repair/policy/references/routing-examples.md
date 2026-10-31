# 路由决策示例

## 示例 1：属性错误 → 编辑

```
阻塞：c7 "raccoons are striped" — violated, score 0.0
诊断：wrong_attribute, localizable=true
      证据"浣熊是天然灰黑毛色，没有条纹"
```

**决策**：`edit c7`
**理由**：图案是可以局部修改的属性，改花纹不影响其它物体。

## 示例 2：空间关系 → 重采样

```
阻塞：c11 "giraffes in front of horse" — violated, score 0.0
诊断：wrong_relation, localizable=false
```

**决策**：`resample c11`
**理由**：长颈鹿同时参与另一条关系约束（在浣熊上方），移动它会破坏已满足的约束。

## 示例 3：数量不足 → 编辑

```
阻塞：c1 "5 raccoons" — violated, score 0.0
      c2 "exist raccoon" — satisfied  ← 关键：已经有实例
诊断：missing_object, localizable=true
```

**决策**：`edit c1`，指令 "Add 3 more raccoons..."
**理由**：该类别已可见，只是差数量，加实例是安全的。

## 示例 4：主体完全缺失 → 重采样

```
阻塞：c1 "5 raccoons" — violated
      c2 "exist raccoon" — violated  ← 一个都没有
诊断：missing_object, localizable=false
```

**决策**：`resample`
**理由**：整个类别不存在，需要重新构图。

## 示例 5：编辑无进展 → 升级重采样

```
历史：
  round 3: edit c7 → score 0.0 → 0.0
  round 4: edit c7 → score 0.0 → 0.0
当前：c7 仍然 violated, score 0.0
```

**决策**：`resample c7`
**理由**：已编辑 2 次且分数没动，继续编辑是浪费预算。

## 示例 6：跳过刚重采样的目标

```
round 7: resample c11 → c11 score 仍为 0.0
当前阻塞：c7（属性）, c11（关系）
```

**决策**：`edit c7`
**理由**：c11 刚重采样过没效果，这一轮换 c7 试试。

## 反例（不该这么决策）

| 错误决策 | 为什么错 |
|---|---|
| 属性分数 0.05 比数量分数 0.9 低，先改属性 | 家族顺序优先于分数，物体都不在改属性没用 |
| 诊断说 localizable=false 还去 edit | 直接违反诊断结论 |
| 同一个约束连续 edit 5 次 | 超过 max_repair 应升级 |
| 上一轮刚 resample 这轮又 resample 同一约束 | 没有给图改变的机会 |
