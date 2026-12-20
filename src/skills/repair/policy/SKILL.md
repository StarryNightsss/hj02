---
name: policy
description: 提供冻结目标的编辑指令及构图策略参考；规则与模型循环共用。
---

# 修复指令资源

编辑只改变冻结目标所要求的内容，保留其他约束；完整任务决定验收。
程序根据目标类型与已验证观察选择下列资源，不由模型重新定义目标。

- 每次编辑使用 [grounded-edit.md](references/grounded-edit.md)。
- 追随类动作使用 [chase-edit.md](references/chase-edit.md)；数量结构歧义使用 [structure-edit.md](references/structure-edit.md)。
- 策略分别读取 [pose](references/strategy-pose.md)、[layout](references/strategy-layout.md)、[emphasize](references/strategy-emphasize.md)。
- 动作目标需要时再读取 [pose-action](references/strategy-pose-action.md) 或 [layout-action](references/strategy-layout-action.md)。

是否编辑或重采样由 rule 或 loop 决定；合法操作、角色与策略组合以程序提供的计划约束为准。
不要从失败的观察报告猜测图片缺陷，不用格式修复冒充视觉改善。
