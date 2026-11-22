# 动作提取细则

## 什么算可见动作

判断标准：**画出来，人能不能一眼看出这个动作正在发生？**

| 动作 | 可见性 | 判定依据 |
|---|---|---|
| holding a ball | ✅ | 手/爪与物体接触 |
| riding a horse | ✅ | 人在马背上 |
| kicking a ball | ✅ | 腿的姿势 + 球的位移 |
| dancing | ✅ | 身体姿态 |
| thinking | ❌ | 不可见 |
| planning | ❌ | 不可见 |
| liking | ❌ | 不可见 |
| owning | ❌ | 不可见 |

## 施受关系

| prompt | subject | action | object |
|---|---|---|---|
| a girl holding a rose | girl | hold | rose |
| a cat chasing a mouse | cat | chase | mouse |
| a boy throwing a ball | boy | throw | ball |
| a dog running | dog | run | (空) |
| a bird flying | bird | fly | (空) |

## 与姿态的边界

| 表达 | 归类 | 理由 |
|---|---|---|
| `sitting` | attribute / pose | 静止状态 |
| `standing` | attribute / pose | 静止状态 |
| `catching a ball` | action | 有对象、有动态 |
| `playing with a toy` | action | 有交互 |

**规则：有受动对象且有动态 → 动作；纯静止姿态 → 属性。**

## 动词表

| 动词 | 原形规范 |
|---|---|
| holding / holds / held | hold |
| riding / rides / rode | ride |
| chasing / chases / chased | chase |
| throwing / throws / threw | throw |
| catching / catches / caught | catch |
| pushing / pushes / pushed | push |
| pulling / pulls / pulled | pull |
| carrying / carries / carried | carry |
| wearing / wears / wore | wear |

## 不要提取的情况

- 动作是比喻（`the sun is laughing`）
- 动作发生在画面外（`about to jump`）
- 动词是被动描述（`a ball kicked by a boy` → 仍提取，但 subject 是 boy）

没有对象的可见动态动作也属于action。jumping over某物必须保存action=jump、action_relation=over及对象；looking at、running after等保留关系词。不凭常识补对象或关系。
