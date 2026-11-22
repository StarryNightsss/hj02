# 空间关系判定细则

## 判定依据

看**两个主体的相对位置**，不要求像素级精确。

## 各关系的判定

| 关系 | 判定方法 | 容差 |
|---|---|---|
| left_of | subject 的质心在 reference 质心左侧 | 明显偏移即可，重叠时不确定 |
| right_of | subject 质心在 reference 右侧 | 同上 |
| above | subject 质心在 reference 上方 | 垂直分离明显 |
| below | subject 质心在 reference 下方 | 同上 |
| in_front_of | subject有更靠近观察者的纵深线索 | 综合地面透视、遮挡、相对尺度等，不固定要求单一线索 |
| behind | subject有更远离观察者的纵深线索 | 同上 |
| inside | subject 在 reference 的边界内 | 边界清晰 |
| near | 两者距离在画面中明显接近 | 不需要接触 |

## 状态判定

| 情况 | relation check.state | 最终含义 |
|---|---|---|
| 关系明显成立 | supported | 满足 |
| 关系明显相反 | contradicted | 不满足 |
| 所需空间关系难以区分 | unclear | 不确定 |
| 重叠导致所需关系不可辨 | unclear | 不确定 |

## 陷阱

1. **不是左右对称就成立**：`A left_of B` 里 A 必须真的在左侧，不能是"大致平行"
2. **前后不同于上下**：画面y坐标不能单独证明或否定纵深；无遮挡不自动违反，固有大小不同也不能单凭尺度判断距离
3. **接触 ≠ 内部**：`on top of` 是 above，不是 inside
4. **构图裁切**：若一方被裁到画面外，判 uncertain

## evidence 写法

好的：`五只浣熊位于画面下方，三只长颈鹿在其上方，垂直分离明显`
差的：`Are the raccoons under the giraffes? 满足`

难以区分纵深使用unclear，明确相反才用contradicted；不要把“不是上方”或“必须遮挡”作为behind的定义。质心和严重重叠的通用规则不能机械替代纵深观察。
