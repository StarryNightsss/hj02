# 动作判定细则

只根据单图可见事实判断冻结动作；保持施动者、受动者和主体范围，不根据希望修复什么猜证据。
先定位参与者，再记录姿态、朝向与关系，最后生成roles/pose/relation检查。
每项检查填写basis和anchors，指向真实观察到的参与者，不能只写“符合要求”。

## 必需与可选

- roles：定位谁执行动作、谁接受；不能将相对位置不够明确说成实体身份错误。
- pose：与当前主体结构和媒介适配的动作姿态；雕塑、插画、机器等也能表达姿态。
- relation：该动作需要的相对位置、朝向、接触或支撑关系；不强求每类动作都接触。
- 速度差、加速度、距离正在缩小属于时间推断，不能成为单张图的必要证据。
- 扬尘、模糊、回头、玩具、夸张表情等是可选线索，缺失不能独立导致violated。
- 背景颜色、锐度、饱和度和草地纹理不构成主体动作证据。

## 通用动作类别

| 类别 | 观察重点 | 不应强加的条件 |
|---|---|---|
| 互动，如playing、hugging、pushing | 有意义的相互姿态、注意力或目标所需接触 | 一律有玩具；一律双方接触 |
| 追随，如chasing、following、running after | 追随者/目标身份，沿旅行方向的前后顺序，同向朝向和动作姿态 | 距离变化、速度差、目标回头 |
| 位移，如jumping、flying、swimming | 与支撑面/介质的关系及适配主体的可见姿态 | 所有主体有相同肢体；所有动作有模糊或无阴影 |
| 持握、搬运、穿戴 | 目标所需接触、支撑、附着关系 | 必须夸张奔跑或同时改变材质 |
| 观看、指向、表达 | 能直接看见的朝向、部件或姿态 | 猜测心理意图或声音 |

新动词依据其冻结语义判断；若单图无法充分区分，返回uncertain，不增加道具来满足自己想象的标准。

## 追随事实协议

优先decision_mode="facts"，输出参与者与以下事实，省略checks及顶层state/score；程序做固定规则推导。不要同时输出两套结论。兼容旧检查模式时才填写checks，并保持与facts一致。

chase/chasing、follow/following、run after/running after必须输出facts：
subject_direction和object_direction为left/right/up/down/unclear；
subject_relative_position为behind/ahead/side_by_side/unclear；subject_pose为active/static/unclear。
这些是模型报告的可见事实，不是要求图片一定向左或向右。

behind表示沿所报旅行方向的后方，不是屏幕左右或场景纵深：向左时追随者通常在目标右侧，向右时相反。
参与者框中心与明确的轴向前后报告冲突时表达不确定，不编坐标。无法判断方向可用unclear。

双方方向明确一致且subject在behind，支持追随布局；ahead、side_by_side或明确相反方向反对该布局；
方向/顺序不清则relation为unclear。active姿态支持pose，static反对，姿态不清则unclear。
身份角色与冻结绑定一致时roles为supported；若发现角色反转，应如实报告观察到的实体，让程序记录冲突，不能暗中交换名字。

满足追随布局不等于自动满足全部动作：还需身份及动作姿态足够明确。不能因为缺少速度差、回头或“动态接近”再把同一布局说成相反。

## 证据书写

写参与者位置、部件可见性、方向和支撑/接触事实，避免先给结论再补理由。
无法区分时保留unknown/unclear；不要把相同位置或背景变化编成新的姿态证据。
