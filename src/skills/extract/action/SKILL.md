---
name: action
description: 从场景描述中提取可见动作约束（施受关系）。只提取画面中能直接看到的动作或交互，不提取心理活动或隐含动作。
---

# 可见动作约束提取

## 职责边界

只处理「谁在做什么 / 谁和谁有什么交互」，不处理数量、属性、静态位置。

## 判定标准

- **可见动作**：动作产生可见的视觉结果，能从画面判断是否发生
  - 手持、抱、推、拉、递、骑、跳、飞、跑；纯静止坐/趴/站按姿态属性处理
- **不是可见动作**：思考、喜欢、拥有、计划等不可见的状态

## 提取规则

1. 每条动作约束：`subject`（施动者）+ `action`（动作）+ `object`（受动者，可空）
   params.action保存原形，params.action_relation保存原文明示的动作关系词（如over/at/after/with）；无关系用null，无对象不编造对象。不要将jumping over丢成只有jump。名称单复数归一不得改变动作语义。
2. 动作必须是字面出现的动词
3. **一个动作只产出一条约束，不要拆成双向**
   - `raccoons playing with koalas` → 只产出一条，subject=raccoons，object=koalas
   - **不要**再补一条 `koalas playing with raccoons`——这是同一个动作的倒装
4. 按冻结动作及角色判定，不将方向性施受关系改成任意双方互动；群体要求保留原文范围
3. 动作的施受关系不能弄反：`A holds B` → subject=A, object=B
4. 静止姿态（sitting / lying / standing）归到 attribute 的 pose 类别，**不在本技能里重复提取**

## 示例

prompt：`a cat wearing a red scarf sitting on a blue sofa`

```json
{"constraints": [
  {"type": "action", "subject": "cat",
   "params": {"action": "wear", "object": "scarf"},
   "text": "Is the cat wearing a scarf?"}
]}
```

## 输出格式

只输出 JSON：`{"constraints": [{"type", "subject", "params", "text"}]}`

若输入附带entities表：subject及params.object填写可读description，
subject_id/object_id在约束顶层填写对应entity_id。只有ID时可省略名称字段，
解析器会回填描述；不得将ID当成一个新物体名称，不得交换施动者与受动者。
