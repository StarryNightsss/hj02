# 属性提取细则

## 到底算不算属性

| 情况 | 算不算 | 说明 |
|---|---|---|
| `a green backpack` | ✅ color=green | 明确颜色 |
| `a glass horse` | ✅ material=glass | 明确材质 |
| `a striped raccoon` | ✅ pattern=striped | 明确图案 |
| `a big cat` | ❌ | 大小无参照，不收 |
| `a beautiful woman` | ❌ | 主观评价，不收 |
| `a happy dog` | ❌ | 情绪不可见，不收 |
| `a sitting cat` | ✅ pose=sitting | 可见姿态 |

## 一个物体多个属性

`two green striped bears` → 两条属性约束

```json
{"subject": "bear", "attr": "color", "value": "green"}
{"subject": "bear", "attr": "pattern", "value": "striped"}
```

**不要合并成一条**，否则判官无法逐条判定。

## 属性归属

形容词修饰最近的名词：

```
a green giraffe in front of a glass horse
   ↑ 绿色属于 giraffe        ↑ glass 属于 horse
```

如果句子有歧义，按语法就近优先。

## 与动作的边界

| 表达 | 归类 |
|---|---|
| `a sitting cat` | pose 属性 |
| `a cat sitting on a mat` | pose 属性（sitting）+ 空间关系（on） |
| `a cat holding a ball` | 动作（holding），不是属性 |

## 不要产出属性约束的情况

- 颜色/材质是常识不必说（`the sun is yellow`）
- 属性词其实在修饰别的东西
- 属性词是比喻（`a heart of stone`）
