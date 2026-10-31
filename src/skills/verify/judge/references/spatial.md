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
| in_front_of | subject 更靠近观察者（更大、更少被遮挡） | 需要有遮挡/尺度线索 |
| behind | subject 更远离观察者（被部分遮挡） | 同上 |
| inside | subject 在 reference 的边界内 | 边界清晰 |
| near | 两者距离在画面中明显接近 | 不需要接触 |

## 状态判定

| 情况 | state | score |
|---|---|---|
| 关系明显成立 | satisfied | 1.0 |
| 关系明显相反 | violated | 0.0 |
| 质心接近、难以区分 | uncertain | 0.4~0.6 |
| 两者重叠严重 | uncertain | 0.5 |

## 陷阱

1. **不是左右对称就成立**：`A left_of B` 里 A 必须真的在左侧，不能是"大致平行"
2. **前后关系看遮挡**：`in_front_of` 的一方通常遮挡另一方
3. **接触 ≠ 内部**：`on top of` 是 above，不是 inside
4. **构图裁切**：若一方被裁到画面外，判 uncertain

## evidence 写法

好的：`五只浣熊位于画面下方，三只长颈鹿在其上方，垂直分离明显`
差的：`Are the raccoons under the giraffes? 满足`
