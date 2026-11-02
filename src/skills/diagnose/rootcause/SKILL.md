---
name: rootcause
description: 根据可见证据分析失败类型、修复难度和路线建议。
---
# 失败根因诊断

分别输出失败类型、原始可见证据、修复难度和建议。诊断不能修改冻结约束。
failure_type: missing_object, wrong_count, wrong_attribute, wrong_relation,
wrong_action, occluded, ambiguous。详见失败类型分类表 references/taxonomy.md。

输出 JSON: {"diagnoses":[{"constraint_id":"c1","failure_type":"ambiguous",
"localizable":true,"difficulty":"unknown","confidence":0.0,
"edit_instruction":"...","reason":"visible evidence and uncertainty"}]}。

difficulty 为 low/moderate/high/unknown；confidence 为有限的 [0,1] 数值，
表示诊断依据的把握，不能冒充经验校准概率。证据不足时 unknown 和低置信度。
localizable 是兼容的路线偏好，false 不表示物理上无法修复。
静止、雕塑、材质或类别关键词不能单独证明动作不可通过编辑呈现。
edit_instruction 仅供参考，最终执行由冻结约束生成；不得替换动作、角色或添加道具。
连续无可观察收益时建议换策略或父图，不对修复能力作绝对断言。
