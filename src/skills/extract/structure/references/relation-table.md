# 方位词规范化对照表

## 标准关系名

| 标准名 | 英文写法 | 方向含义 |
|---|---|---|
| `left_of` | to the left of, left of, on the left of | subject 在 reference 左侧 |
| `right_of` | to the right of, right of, on the right of | subject 在 reference 右侧 |
| `above` | above, over, on top of | subject 在 reference 上方 |
| `below` | below, under, underneath, beneath | subject 在 reference 下方 |
| `in_front_of` | in front of | subject 离观察者更近 |
| `behind` | behind | subject 离观察者更远 |
| `inside` | inside, in, within | subject 在 reference 内部 |
| `near` | near, next to, beside, close to | subject 在 reference 附近 |

## 方向敏感性

**这是最容易出错的地方：**

- `A under B` → subject=A, relation=`below`, reference=B ✅
- `A under B` → subject=B, relation=`above`, reference=A ❌ 方向反了

判断方法：**以句子语序为准，第一个出现的名词是 subject**。

```
five raccoons under three giraffes
     ↑ subject                ↑ reference
```

## 链式关系

`a penguin under a violin under a green umbrella`

拆成两条：
1. penguin under violin
2. violin under umbrella

**不要**生成 penguin under umbrella（传递关系是推断，不是字面）。

## 易混淆

| 表达 | 正确处理 |
|---|---|
| `on top of` | above（不是 near） |
| `resting on` | above |
| `in the background` | 不算空间关系（是场景描述） |
| `next to` | near |
| `facing` | 不算空间关系（是朝向/动作） |
