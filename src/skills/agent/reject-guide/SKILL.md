---
name: reject-guide
description: 依据拒绝原因调整真实执行路线，不重复同参数请求或强行使用图像预算。
---

# 拒绝后的调整

拒绝不是图像修复失败，也不表示已消耗一次图像调用。查明原因，修正合法参数、选择另一可靠目标或停止，不能仅换措辞伪装新方案。

| 原因 | 下一步 |
|---|---|
| invalid_edit_plan / invalid_arguments | 核对父图、成员清单、操作及角色；不通过自由instruction绕过 |
| unreliable_target_feedback / no_repair_targets | 查看report_errors；图片编辑不能补齐判官字段，无有效目标时停止 |
| edit_repeat / target_stalled | 选择真正不同的合法操作/成员或父图，仍遵守累计路线限制；细节变化不等于收益 |
| generate_too_early / generate_budget | 仅在存在合法有效目标且预算允许时编辑，否则解释停止 |
| invalid_image / unverified_parent | 使用状态中的已验证父图，不能自己编地址或拿另一图片的实例ID |
| duplicate_call / read_budget | 使用已有信息，不为耗尽额度重复复查 |
| give_up_too_early | 有可执行路线时合理尝试；报告错误或资源限制不应强行编辑 |

相同请求、相同父图证据及执行状态下再次拒绝可能以repeated_rejection停止；新证据或合法修正重新检查，历史拒绝不是永久禁用。自由thinking仅解释，工具实际执行的操作写入受控plan。任务值始终来自冻结约束，不通过更强颜色、更改动作等方式改任务。
