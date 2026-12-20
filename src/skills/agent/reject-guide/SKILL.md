---
name: reject-guide
description: 根据具体拒绝原因修正计划或选择可靠路线，避免重复请求和无依据修图。
---

# 拒绝后的调整

拒绝不等于已经修图，查看事件和实际剩余额度。

| 原因 | 下一步 |
|---|---|
| invalid_edit_plan | 对照 allowed_plan 的操作、策略及角色，修正被拒字段；再检查父图和成员范围 |
| invalid_arguments | 按工具 schema 补齐参数，不使用自由 instruction 绕过校验 |
| unreliable_target_feedback / no_repair_targets | 查看 report_errors；无可用目标时停止，图片编辑不能补判官字段 |
| edit_repeat / target_stalled | 在累计路线限制内选择不同的合法策略或目标；换措辞、scope 或 URL 不自动清空失败 |
| generate_too_early / generate_budget | 查看实际配额；仅在有可靠目标时继续编辑 |
| invalid_image / unverified_parent | 使用已有可靠父图及其对应实例 ID |
| duplicate_call / read_budget | 使用已有信息，不重复查询 |
| give_up_too_early | 有可执行路线时尝试；报告错误或资源限制不要求强行编辑 |

同证据、同状态下重复无效请求可能以 repeated_rejection 结束。新证据或合法参数可重新检查。
候选观察无效后若系统恢复了父图，使用恢复后的反馈决定下一步，不继承无效候选的评分。

显式local因local_region_unavailable被拒且image_attempted=false，表示没有发送本次图像请求。根据allowed_edit_modes可选择whole、另一目标或停止，不猜坐标。edit_route_not_allowed表示与全局配置冲突，按allowed_edit_modes调整。后端请求后的local_context_changed、local_geometry_changed等错误已经消耗图像额度，不能当作免费拒绝或同次偷偷补做整图。切换edit_mode不清空策略失败和总预算。