---
name: change-attribute
description: 属性错误时的编辑指令模板。这是最安全的局部编辑，应优先使用。
---

# 改属性模板

## 适用条件

- 约束类型：`attribute`
- 失败类型：`wrong_attribute`
- 诊断：`localizable = true`

## 按属性类别分模板

### 颜色

```
Change the {object} so that it is {value}. {preserve_subject}{preserve_tail}
```

### 材质

```
Change the {object} so that it is clearly made of {value}. {preserve_subject}{preserve_tail}
```

### 图案

```
Change the {object} so that it has a {value} pattern. {preserve_subject}{preserve_tail}
```

### 形状

```
Change the {object} so that its shape clearly reads as {value}. {preserve_subject}{preserve_tail}
```

### 姿态

```
Change the {object}'s pose so that it is clearly {value}. {preserve_subject}{preserve_tail}
```

### 状态

```
Change the {object} so that its visible state clearly reads as {value}. {preserve_subject}{preserve_tail}
```

## 示例

约束：`Is the horse made of glass?` → violated（实际是塑料）

```
Change the horse so that it is clearly made of glass. Keep the identity, placement and
scale of all other subjects unchanged. Use the input image as the foundation and change
only what is needed. Keep the existing subjects, framing, background and lighting consistent.
```

## 关键点

属性编辑只影响**一个物体的一个属性**，这是最不容易破坏其它约束的操作。
因此只要诊断说 localizable，就应该优先选 edit 而不是 resample。
