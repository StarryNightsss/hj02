---
name: change-action
description: 动作错误时的编辑指令模板。用于施受关系没有做出来的情况。
---

# 改动作模板

## 适用条件

- 约束类型：`action`
- 失败类型：`wrong_action`
- 诊断：`localizable = true`

## 为什么动作最难改

动作不是「换个颜色」那样的一对一映射，模型需要同时理解**姿态 + 接触关系 + 动态感**。
泛泛写一句 `make them playing` 对图像模型几乎没有信息量。

**所以模板按动词分别给出具体的画面改动**，实现见 `src/agent/instructions.py::ACTION_HINTS`。

## 三个高频动词的具体改法

### playing

```
Change the pose of every subject so that they face each other with front limbs
extended toward one another, leaning in as if mid-game, and place a small toy
between them. Replace any stiff statue look with soft, lively bodies in motion.
```

要点：**互相朝向 + 前肢伸展 + 中间有道具 + 身体不着"僵硬的雕像感"**。

### chasing

```
Change the pose so that one subject leans forward mid-stride behind the other,
with both facing the same direction and a clear gap between them, and add
motion cues such as lifted paws or dust kicked up.
```

要点：**一前一后 + 同向 + 有速度感**。

### jumping

```
Lift the subjects fully off the ground with all limbs extended in mid-air,
removing any ground contact shadows directly beneath them, and tilt the bodies
upward to read as a leap.
```

要点：**完全离地 + 无接触阴影 + 身体上倾**。这是和 `standing` 的分界。

## 其他动词

| 动词 | 关键画面要素 |
|---|---|
| hold | 肢体环绕/托住物体，无缝隙 |
| ride | 跨坐在背上，两侧有肢体 |
| throw | 手臂后拉前挥，物体已脱手 |
| carry | 物体被托起并随主体移动 |

## 无受动对象

```
Change the {subject} so that it is clearly {verb}ing. {preserve}
```

## 编辑一次仍无动作时

**这说明该约束落在生成器的能力边界外**，应当升级为重采样，而不是继续换措辞编辑。
诊断器会把这类情况标成 `localizable = false`。

## 不要做的

- 不要改变施动者或受动者的身份
- 不要改变它们的数量
- 不要改变场景
