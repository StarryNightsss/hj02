# 空间关系提取细则

## subject 与 reference 的确定

**以句子语序为准，先出现的名词是 subject。**

```
five raccoons under three giraffes
     ↑ subject              ↑ reference
→ {"subject": "raccoon", "relation": "below", "reference": "giraffe"}
```

## 方向测试用例

| prompt 片段 | subject | relation | reference |
|---|---|---|---|
| cat to the left of dog | cat | left_of | dog |
| dog to the left of cat | dog | left_of | cat |
| vase above table | vase | above | table |
| table below vase | table | below | vase |
| horse in front of house | horse | in_front_of | house |
| house behind horse | house | behind | horse |
| fish inside bowl | fish | inside | bowl |
| cup near plate | cup | near | plate |

## 方向不能互推

`A left_of B` **不等于** `B right_of A`。

两者语义等价，但 benchmark 只标注了一种。**按字面写的那个方向输出**，不要自作主张补反向。

## 链式结构

```
a penguin under a violin under a green umbrella
```

有两组主语-谓语：
1. `a penguin under a violin` → penguin below violin
2. `a violin under a green umbrella` → violin below umbrella

**不产出** `penguin below umbrella`（传递推断，不是字面）。

## 并列关系

```
a cat and a dog to the left of a house
```

如果两个主体共享同一个关系：
```json
{"subject": "cat", "relation": "left_of", "reference": "house"}
{"subject": "dog", "relation": "left_of", "reference": "house"}
```

## 常见错误

| 错误 | 正确 |
|---|---|
| 把 `under` 记成 above | under → below |
| 把 `in front of` 记成 near | in front of → in_front_of |
| 把 `on` 记成 inside | on → above（接触但不在内部） |
| 生成反向关系 | 只输出字面方向 |
| 生成传递关系 | 只输出直接相邻的 |
