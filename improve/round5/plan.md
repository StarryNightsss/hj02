# 第五轮改进计划

日期：2026-11-20。状态：分析与计划完成，代码尚未实施。依据见[01.md](01.md)。

原则：泛化改进，保留可靠校验，不写物种专用规则；优先已有响应离线重放。所有新API测试另行授权。

| 优先级 | 问题细节 | 要改进的代码文件位置 | 该位置具体改进方案 | 离线验收目标 |
|---|---|---|---|---|
| A | 空间目标反复选择属性/姿态操作，收到拒绝仍空转 | src/agent/plans.py；src/agent/loop.py；src/agent/tools/builtin.py；src/skills/agent/tool-guide/SKILL.md；src/skills/agent/reject-guide/SKILL.md；src/skills/agent/director/SKILL.md | 统一目标类型、允许operation/strategy/reference_role的来源；拒绝反馈给出具体不合法字段及当前合法组合；导演按目标选择操作。保留拦截，不静默改写意图；重复记忆考虑错误原因而非只改scope就绕过 | 回放本批5次错误请求均被拦截；反馈明确指向adjust_relation/reference；合法关系计划通过，重复错误有界停止且无图像请求 |
| B | 框坐标格式失控，源观察和shared依赖一起无效 | src/verifier/grounding.py；src/verifier/judge.py；src/verifier/normalization.py；src/skills/verify/judge/references/observation-protocol.md | 明确0～1及正反例，检查实际请求中的协议是否完整；保留原响应和分字段错误。仅在坐标系、尺寸都有明确证据时讨论可审计转换，否则拒绝，不猜分母；标明根源错误与依赖错误 | 本批数百量级框能准确定位；合法框仍通过；shared不能绕过无效来源；没有依据的坐标不被自动修成有效 |
| C | 单个候选报告无效直接结束整个任务 | src/agent/loop.py；src/agent/loop_policy.py；src/agent/runstate.py | 区分候选失效和任务终止；恢复可靠父图后，仅在预算、未尝试合法路线和止损条件允许时继续；无有效父图或重复失败仍停止。无效候选不得参与验收或收益计算，不自动增加付费复判 | 无效候选不获SAT、不计收益；历史图保留；可继续和必须停止两条分支明确、有界，预算不超支 |
| D | 空间/追赶修复无收益，解释存在疑点 | src/agent/instructions.py；src/skills/repair/policy/references/grounded-edit.md；src/skills/repair/policy/references/routing-examples.md；src/skills/verify/judge/references/spatial.md；src/verifier/checks.py | 先对照已有图片、执行回执和证据；将关系修复写成通用可见布局目标并保护数量属性。审查遮挡因果解释，必要时增加范围明确的冲突保护；不普遍强制遮挡，不把所有不同朝向追赶直接判错 | 已有反例回放可解释；不把纵向位移等同纵深；不把文字冲突直接反转为通过；合法关系目标不丢失 |
| E | 事件重复统计、无效报告误读及文档编码 | improve/round4/05.md；improve/round5；后续实验汇总入口 | 报告区分tool_rejected和路由事件、候选失效和视觉违例，保存可复查摘要；以UTF-8写入并读回检查中文，更新总入口 | [x] 本次文档与去重口径已修正；后续报告继续遵守 |

- [ ] A/B/C建议合批实现，共用一次相关离线回归及必要全量检查。
- [ ] D先完成证据对照，按确认原因纳入同批或独立小修，不盲目扩大范围。
- [x] E的既有报告修正及第五轮归档。
- [ ] 真实验证待实施和离线通过后申请；不自动重复本批5条。

离线测试优先补充现有tests/agent、tests/verifier、tests/integration对应功能文件，不按轮次新增碎片测试。不得宣称假模型可验证真实模型一定服从；真实收益必须另行观察。

下一份实施报告02.md；仅创建实际需要的附件。
