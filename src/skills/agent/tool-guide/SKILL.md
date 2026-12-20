---
name: tool-guide
description: 六个工具的职责、证据范围和执行回执；参数以每轮 schema 与允许计划为准。
---

# 工具说明

## edit

绑定 image 和 constraint_id，选择 strategy，可提供结构化 plan。
每轮“允许计划”由实际校验代码产生，列出目标可用的 operation、strategy 和 reference_role；不自行发明组合。
plan 只能选择执行方式，不能改目标值、关系、对象或坐标。target_role 为 subject。

scope=all 不填实例 ID；subset 必须使用当前父图有效完整清单中的实例。
结构歧义不支持猜测局部成员；有可靠数量清单时可执行有界增减，不因数量过多一律重采样。
details 只使用 schema 里的枚举。自由 instruction 仅留痕；实际执行查看 executed_instruction、validated_plan、plan_source。

调用层级示例（operation/target_role/scope 必须在 plan 内，details 与 plan 并列）：

```json
{"name": "edit", "arguments": {
  "image": "<当前图>", "constraint_id": "c1", "strategy": "layout",
  "plan": {"operation": "adjust_count", "target_role": "subject", "scope": {"mode": "all"}},
  "details": {}}}
```

执行回执中的 local_edit 说明实际使用 crop_composite 还是 whole_image。局部执行由程序按当前父图构建区域，不允许模型提供 mask 路径或猜测跨图实例 ID。当前局部能力限于属性及可靠多余实例删除；复杂位置/动作或不安全区域可能在 auto 模式使用有记录的整图路径，required 模式则拒绝。局部合成成功不表示任务通过；新完整图片仍需全任务验证。local_geometry_changed、local_context_changed 和 local_no_change 表示该候选已拒绝，已发送的图像请求仍计入预算。

## generate

基于固定原始要求换底图。是否允许以状态中的配额和路线为准，不用改写 prompt 绕过冻结要求。

## inspect / compare

inspect 返回指定约束的判定；compare 比较两个候选。程序在完整任务上下文中验证后才筛选返回值，保留数量、实体和共享证据依赖。
两者分别发起一次或两次视觉校验，每次请求的失败重试也有成本；不计图像生成预算不代表免费。
局部结果不代替完整任务验收，也不自动刷新主候选判定。

## rollback / give_up

rollback 恢复已验证历史图及其匹配反馈，不重新判图。give_up 说明停止依据。
模型也可以返回空 tool_calls 结束；最后交付哪张图及是否接受由系统决定。

拒绝时读具体错误和 allowed_plan，修正真实参数，不只改 thinking 或措辞。
