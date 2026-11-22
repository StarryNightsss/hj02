---
name: tool-guide
description: 六个工具的参数、适用范围与执行回执；实际schema及预算为准。
---

# 工具说明

## edit

image、constraint_id必填，strategy为pose/layout/emphasize。可提供plan，真正要执行的细节不能只写在thinking中。instruction仅历史建议，不直接执行。

plan只允许operation、target_role、scope、可选reference_role。target_role当前仅subject。scope含mode=all/subset，subset含当前父图有效完整清单的唯一instance_ids；all不填ID。operation为adjust_pose、adjust_relation、adjust_count、clarify_property或repair_structure，必须匹配目标类型。关系操作的reference_role必须匹配冻结角色（空间reference、动作object）；无对象姿态操作不填关系角色。不允许重写动词、关系词、数量、对象或输入任意新坐标。显式计划的操作/策略须一致：adjust_relation、adjust_count、repair_structure使用layout或emphasize；adjust_pose使用pose或emphasize；clarify_property可用三种策略。冲突会拒绝，不默默替换策略。

一次编辑绑定一条约束，允许修该约束中一组或部分成员，但复判仍检查完整冻结目标。目标必要的姿态/位置可以改变，保护其他约束，不要求全体姿态位置绝对不变。有可靠数量清单时可尝试有界删除；融合或来源不可靠时不要编造可删实例。结构歧义可用整体repair_structure，不从不可靠清单选择成员。

工具返回validated_plan、executed_instruction、plan_adjustments和plan_source。未提供plan时沿用受控strategy路径并标为legacy_strategy；不要把thinking中的意图当作执行结果。工具不替模型偷偷改一个不合法计划，而会拒绝并说明原因。

## generate

用固定原始任务换底图，prompt建议不改变冻结要求。局部路线缺证据、已尝试无收益或全局布局难修时可评估，是否允许及额度以实际状态为准；数量过多不自动意味着必须重生成。

## inspect / compare

inspect(image,constraint_ids)重新检查指定约束，compare(image_a,image_b,constraint_ids可选)对比候选；分别消耗1/2次视觉LLM请求，即使不计图像预算也不是免费。不要重复检查相同信息。compare的覆盖率比较不是独立质量真值，最终仍检查完整任务。

## rollback / give_up

rollback(round_no)恢复已有候选。明显回归时优先保留较可靠历史图，不在坏图叠加编辑。give_up(reason)说明已尝试路线和继续无益的依据；无可执行目标、报告错误或预算限制不应通过强制修图凑尝试次数。模型也可返回空tool_calls结束，最终选择由系统完成。

## 额外边界

图片引用必须来自状态。repairable依据所选父图；report_errors不是图片缺陷。details仅允许schema列出的枚举，不能覆盖冻结目标；参数、计划成员范围改变不自动清空策略失败或新增预算。
