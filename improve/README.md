# 项目改进总览与组员同步

更新日期：2026-11-22。本文汇总第一至第五轮的累计改进，供提交前对齐进度。**第一至第四轮已有代码实现；第五轮只有问题分析与计划，尚未实施。** 同一文件可能跨多轮修改，下表列主要位置，精确历史清单见各轮报告。

## 当前结论

我们主要在解决三个实际问题：**程序有没有把用户要求传对、判官有没有给出可信的检查结果、Agent有没有根据结果改对地方。** 例如，用户要求“跃过”，传到编辑工具时不能只剩“跳跃”；判官说看到了4只，就需要给出4只各自的位置；修颜色时不能顺便增减动物数量。已经修复多处代码错误，但**尚未证明Agent总体优于单次生成或Best-of-N**。

- 最近离线验收（2026-11-22）：659项测试通过；Ruff的CI指定规则通过。默认临时目录权限异常后，改用工作区临时目录通过；仍有pytest缓存权限警告。
- 最新真实实验：5个固定样本各一次Agent，共10次图像请求、41次LLM请求。初图2/5接受，最终3/5接受；新增通过来自牛的颜色修复，没有独立基线对照。
- 主要遗留：空间/群体动作修复收益不足、非法计划反馈未被有效利用、判官坐标格式失控、单个候选报告无效便终止任务。
- 本项目不训练或微调模型，主要改进代码、协议、Skill提示、策略和评估流程。可选独立画质评审默认关闭；约束通过不等于解剖、真实感和审美全部合格。

## 第一轮：先让管线可控、结果可追溯

归档范围包括最初核心修复及当时称为A/B/C的几个阶段；这里的A/B/C均属于round1，不是第五轮计划中的同名部分。

**这一轮为什么要改：先保证程序围绕原题运行，并把每次操作记清楚。**

- **编辑跑题：** 原题要求动物追赶，Agent给出的自由描述却可能把任务改成另一种活动。改后，每次编辑必须选中原题中的某一项要求，程序根据它生成实际编辑命令，并列出其他需要保留的要求。
- **最后一张不一定最好：** ge2_0616实验中，r2～r5被判为9/10，r6/r7反而降到7/10。程序最后选回r2，避免因为“最后生成”就交付更差的候选；但9/10本身仍可能含判官误判。
- **分数变高不一定是图变好：** 同一次实验里，判官先说有4个实例，却只列出1个；后来补齐列表，分数就提高了。为此开始记录判官具体回答和前后变化，便于区分图片改善与报告补全。
- **费用和成功率容易算错：** 例如，请求失败也可能消耗额度，不能只统计成功返回图片的次数；失败任务也不能从成功率分母里删掉。这两项是评估规则修复，不是生图能力提升。

下表保留对应代码位置，方便组员查找。上述实验现象来自第一轮报告；“失败次数如何统计”等例子用于解释修复规则，不代表每次真实测试都触发过该问题。

| 改进及解决的问题 | 主要修改文件 |
|---|---|
| 原任务、冻结约束和完整反馈持续进入决策上下文，避免多轮后忘记要求；编辑绑定constraint_id，实际命令围绕原目标及非目标保护生成，避免自由文本改写任务 | src/agent/harness.py、loop.py、instructions.py、tools/base.py、tools/builtin.py、skills/agent/director/SKILL.md及tool-guide/SKILL.md |
| 统一图像请求预占、失败计费和真实LLM记账，减少重复计数与超预算；成功立即停止，失败或退化恢复历史图 | src/core/execution.py、ledger.py、llm.py；src/agent/loop_policy.py、runstate.py |
| Agent、rule、B0/B1使用公共严格验收；空约束、缺项、重复ID和无效候选不能冒充成功；异常保存和最终图片/判定保持一致 | src/verifier/acceptance.py；src/agent/harness.py、runstate.py；src/baselines/baselines.py；scripts/runbaseline.py；tools/oneprompt.py |
| 引入观察校验、多维诊断、目标进展排序、有限分支和动作前后转换记录；任务分数与可选画质评分分开 | src/verifier/observation.py、ranking.py、quality.py；src/agent/diagnosis.py、strategy/rule.py、modules/verify_diagnose.py；config/config.yaml及config.rule.yaml |
| 深层冻结任务；建立实体群组和语义去重；默认原文生成，减少改写带来的目标漂移 | src/data/constraints.py、entities.py、parser.py、expand.py、semantic.py；src/agent/modules/parse.py、rewrite.py |
| 评估保留失败任务作分母，区分未知用量和零用量；保存配置、数据、源码与Skill溯源，改善实验可复现性和对比公平性 | src/eval/metrics.py、report.py、cost.py；src/core/provenance.py、rundir.py；scripts/runagent.py、runbaseline.py |

**取得的效果与限制：** 单样本能够完整执行、回滚并选历史候选，调用和最终引用更完整；离线验收推进到347项。但ge2_0616仍未通过，并暴露实体串组、指令否定语义和判官数错等问题。不能将分数上升直接归因于图像变好，部分上升来自报告格式补齐。

详细材料：[第一轮索引](round1/README.md)、[累计总结](round1/08.md)、[计划存档](round1/plan.md)。

## 第二轮：修复实体、指令和观察之间的信息错位

**这一轮为什么要改：同一个对象在不同环节竟然可能变成“另一个对象”，编辑命令也可能自相矛盾。**

- **同一群动物被当成两群：** 数量要求绑定的是e1，动作提取模型把名称直接写成“e1”，旧代码却把这个字符串注册成新实体。结果“要有几只”和“谁在追赶”没有指向同一群动物。改后，已知ID会还原成已有对象，真正冲突仍报错。
- **代码替换把句子改坏：** 原模板中的部件词经过全局替换后，出现了类似“不要肢体”的错误否定，同时又要求动物运动。改后删除这种替换，从模板本身改成通用且完整的描述。
- **看到1只不能证明总共4只：** 判官只指出一只动物，最多证明“有这个动物”，不能据此通过“恰好4只”。改后，检查数量必须完整列举；检查是否存在可以引用同一份可靠列表，避免两次各自编数。
- **重复尝试被误认为进步：** A图改坏成B图，再改回A图，不能每次都当作新突破、重新获得尝试机会。改后会记住历史已见结果，回到旧状态不清空所有失败记录。
- **报错太笼统：** 一次真实测试停在entity_label_mismatch: e1，没有保留当时具体名称，无法准确追查。改后保存提取模型原回答、冲突字段和出错阶段；后来的复查没有重现旧错误，因此没有假称查明了旧回答的具体内容。

| 改进及解决的问题 | 主要修改文件 |
|---|---|
| 把名称字段中的已知实体ID归一回真实实体，阻止e1/e2被注册成伪实体；显式名称冲突仍报错，不盲目信任ID | src/data/entities.py、parser.py、expand.py；src/skills/extract下相关Skill；src/agent/instructions.py |
| 删除会改变否定语义的全局词替换，改写通用动作模板，避免出现“要求运动却禁止必要肢体”等自相矛盾命令 | src/agent/instructions.py；src/skills/repair/policy/references/chase-edit.md及动作提示模板 |
| 区分完整计数complete、存在见证witness与共享引用shared；校验枚举、总数、实体来源和引用依赖，减少同一实体各自编数 | src/verifier/observation.py、judge.py |
| 观察加入实体ID、框、可见证据和结构完整性；拒绝无效框和高度重复区域，减少同一个体重复枚举；这仍不是独立视觉检测器 | src/verifier/grounding.py、observation.py；src/skills/verify/judge及references |
| 只把历史未见的新证据当突破，回到旧状态不能重置所有失败次数；无效观察补成合法格式不算图像改善，背景描述/原始score不能虚增收益 | src/agent/loop_policy.py、loop.py；src/verifier/observation.py、ranking.py |
| 保存四路提取原始响应、未绑定约束和字段级错误；失败时能知道在哪一阶段、哪个名称或角色冲突 | src/data/parser.py、entities.py；src/agent/harness.py、runstate.py |
| 判官增加事实与结论一致性、清单引用和诊断；暴露了“观察可靠性”和“结论纠正”混用的边界，后续转第三轮继续处理 | src/verifier/judge.py、observation.py、grounding.py及对应judge Skill |
| 测试按功能整合，公共样例集中，归入core/data/verifier/agent/integration/evaluation/manual，减少按改进阶段堆积文件 | tests/support.py、tests/fakes.py、tests下各功能目录及README.md |

**取得的效果与限制：** 离线验收推进到459项，实体和指令错误有明确回归覆盖，真实管线能进入实体编辑。一次实验程序accepted，但看图仍有额外头颈及群体方向疑点；严格协议也暴露observation_invalid阻塞，不能认为真实视觉可靠性已经解决。

详细材料：[第二轮索引](round2/README.md)、[任务表示改进](round2/01.md)、[观察与记忆](round2/04.md)、[实体证据](round2/05.md)、[判官改进](round2/09.md)、[真实实验](round2/10.md)。

## 第三轮：区分报告错误和真实违例，完善解析及修复路线

**这一轮为什么要改：判官写错报告，不等于图片需要重画；英文名称的小变化也不应让整条流程停掉。**

- **“数出3只，却说满足4只”：** 这类回答可以根据可信计数纠正结论；但如果“数出几只”这份观察本身也有冲突，就不能直接拿来修图。改后把“图片有可信问题”和“判官报告无法使用”分开，避免为了修报告而付费编辑图片。
- **漏填最终状态：** 判官可能把必要检查写全，却漏掉最终state字段。改后只在检查及来源都合法时推导结论，不再把所有缺state都当作失败；如果已有明确矛盾，仍然不能通过。
- **单复数导致绑定失败：** 一个环节写elephant，另一个写elephants，旧名称匹配会把它们判为冲突。改后在限定范围内统一单复数，同时保留“白色大象”和“黑色大象”的区别，不能把两组混在一起。
- **模型给原题加要求：** ge2_0442原文没有要求“大象在猴子前面”，提取模型却补出了这项空间约束。改后检查关系是否来自原文，删除无依据的额外提取并记录原因；原题明确要求的关系漏掉时仍报错。
- **拒绝后不断原样重试：** 工具已经说明某个请求不合法，Agent仍可能继续提交。改后记录被拒请求，限制重复；第五轮测试表明这个机制还不够，仍需让反馈更具体。

这里的“数出3只却说满足4只”是用于解释观察与结论区别的代表性回答形态；各真实实验的具体数量和错误，以该次轨迹和报告为准。

| 改进及解决的问题 | 主要修改文件 |
|---|---|
| 精简判官协议及状态元数据：区分未提供state、显式错误state和校验后推导结论；避免已纠正的结论被旧标记无条件否决，也不把不可靠观察放行 | src/verifier/state.py、normalization.py、observation.py、judge.py |
| 完善群体结构/方向覆盖、策略与目标类型适配；受控兼容姿态属性的pose/property检查键，不扩大到颜色/材质等无关检查 | src/verifier/grounding.py、normalization.py；src/agent/instructions.py；src/skills/extract/attribute/SKILL.md及judge协议 |
| 分开repairable与report_errors，报告缺字段/冲突不能当作图片错误去编辑；诊断、rule和loop共用修复目标资格检查 | src/verifier/observation.py；src/agent/diagnosis.py、modules/verify_diagnose.py、modules/repair.py、harness.py、loop.py |
| 保存被拒请求并限制重复；有效完整清单允许数量过多时走局部删除，传递差值及候选框，而非一律重采样 | src/agent/loop.py、diagnosis.py、instructions.py、strategy/rule.py；src/verifier/grounding.py；src/skills/agent/reject-guide/SKILL.md |
| 计数不因重复位置文字直接否定；有限条件下复用同图已验证姿态证据，不默认新增付费判断 | src/verifier/grounding.py、normalization.py、observation.py、judge.py，具体范围见13.md |
| 受控统一单复数：保留限定词与同类群组差别，不粗暴去s，不做任意同义词合并；记录归一过程 | src/data/entities.py、parser.py；src/skills/extract/objects/SKILL.md |
| 空间约束必须有原文来源，剔除无来源的额外推断并留痕；明确关系漏提、角色反转或歧义阻断，避免悄悄弱化目标 | src/data/spatial.py、parser.py、expand.py；src/skills/extract/spatial/SKILL.md |

**取得的效果与限制：** 离线推进到620项，已保存响应能通过单复数与空间来源回放；真实实验可完整执行多轮主体编辑，但仍有动作介词丢失、证据文字与状态冲突、群体检查不完整。旧图复用试验暴露base64输入超长，用户已停止该路线，不能写成已解决或默认恢复。

详细材料：[第三轮索引](round3/README.md)、[协议收口](round3/04.md)、[诊断执行边界](round3/08.md)、[拒绝与数量修复](round3/10.md)、[单复数](round3/16.md)、[空间来源](round3/17.md)、[完整实验](round3/18.md)。

## 第四轮：动作语义保真与结构化编辑计划

**这一轮为什么要改：原题传到后面可能丢字，Agent说“我要改哪里”也不代表工具真的收到对应命令。**

- **“跃过”变成“跳跃”：** 原文jumping over中的over在后续重建文字时丢失，导致只检查跳没跳，没有完整检查跃过谁。改后保存完整动作关系，真实编辑命令中也保留jump over。
- **没有对象的动作不应强求对象：** 如果输入是“三只大象在跳跃”，只需要检查这三只的跳跃姿态，不要求它们必须跃过什么。这个分支已有离线测试，本轮真实样本没有单独验证它。
- **一只做好不代表全组做好：** 要求4只动物都做某动作，不能只看最明显的一只。改后要求逐个检查，并核对有没有漏成员；真实测试仍有判官漏填成员，因此格式服从尚未彻底解决。
- **把“想法”变成工具能检查的参数：** 例如“调整第3只动物相对目标的位置”，现在要提交操作、对象角色和成员范围。程序先检查第3只是否来自这张父图的有效清单，再生成实际命令、保存回执。这样能追查发了什么请求，但不保证图片一定照做。
- **真实成功例子：** ge2_0282初图中，兔子跃过牛的动作已通过，但牛的棕色不够明确。Agent只做了一次颜色编辑，牛的颜色明显加深，判官从6/7变为7/7。这是属性修复成功，不能写成动作修复成功。

| 改进及解决的问题 | 主要修改文件 |
|---|---|
| 保存动作介词和原文来源，用action_phrase重建完整目标，避免jump over在名称归一/文本重建后退化为jump | src/data/actions.py（新增）、spatial.py、parser.py、constraints.py、expand.py；src/skills/extract/action/SKILL.md及references/extraction-rules.md |
| 无对象动作仅要求角色和姿态；有对象动作保留关系检查，防止纯跳跃被要求不存在的交互对象 | src/verifier/observation.py；judge动作协议 |
| 增加有限的明确文字矛盾检查，检查状态与判断性证据冲突时不算通过或收益；不是完整语义推理器 | src/verifier/checks.py（新增）、observation.py |
| 普通群体动作逐成员检查，绑定有效数量清单并核对覆盖；单只改善不能代表全组完成，可记录可信部分进展 | src/verifier/grounding.py、normalization.py、judge.py、observation.py |
| 编辑接受结构化plan，执行前校验目标类型、操作、策略、角色、成员范围及来源；返回validated_plan和executed_instruction，让计划与实际命令可对照 | src/agent/plans.py（新增）、tools/builtin.py、instructions.py、loop.py、loop_policy.py |
| 清理导演、工具、拒绝、路由及单帧判断规则冲突；减少必须依赖完整时间轨迹或接触等不适用于所有图片的要求 | src/skills/agent/director、tool-guide、reject-guide；src/skills/verify/judge；src/skills/repair/policy及action-hints下相关Skill与references |
| 新增对应功能回归，不按阶段创建碎片化测试文件 | tests/data/test_constraint_parser.py、tests/agent/test_edit_commands.py、tests/verifier/test_observation_parser.py、tests/integration/test_agent_harness.py等 |

**取得的效果与限制：** 659项离线通过。真实请求中完整jump over和合法结构化计划已进入编辑命令；数量退步能被发现并回滚。五样本实验验证了一次颜色修复，但空间关系和群体动作收益不足，且仍有错误计划和观察格式失败。新plan证明请求符合约束，不保证图像模型按像素严格执行。

详细材料：[第四轮索引](round4/README.md)、[代码实施](round4/03.md)、[原Skill完整快照](round4/02-skills.md)、[首次单样本](round4/04.md)、[五样本测试](round4/05.md)、[测试摘要](round4/05-summary.json)。原始图片与轨迹保留在outputs/runs。

## 第五轮：已完成规划，代码尚未开始

**接下来要解决的，是这次五样本测试中实际卡住流程的几件事。以下都是待改，不是已解决。**

- **知道目标是位置，却选错工具操作：** “4只兔子在长颈鹿后面”需要调整相对位置，Agent却5次提交了属性澄清或姿态调整。程序正确拒绝了，但Agent没有有效改正。准备在反馈里明确告诉它哪个字段错、现在允许哪些操作。
- **图片还在，报告却全作废：** 马群样本中，判官写出[215,498,375,622]这样的框，而程序要求0～1范围。数量检查因此失效，引用数量列表的“是否存在”检查也跟着失效，最终出现0/7。图中动物并没有全部消失；准备先解决坐标格式和错误定位，不随便除以1000猜换算。
- **一份坏报告让整个任务提前结束：** 上述候选失效后，程序选回初图便停止。准备判断是否还有可靠父图和没试过的合法办法，再决定继续或止损，而不是一律停止或一律多花额度。
- **改了主体，但没有改对关系：** 兔子的位置经过3次编辑，behind仍未通过；追赶图里马向左、龟向右，意图也不清楚。需要把图片、实际命令、判官理由放在一起看，确认是命令没说明白、模型没改到位，还是判官看错，再决定怎么修。

| 优先级 | 问题 | 准备修改的位置与方向 |
|---|---|---|
| A | 空间目标仍被当属性/姿态来修，拒绝后反复空转 | src/agent/plans.py、loop.py、tools/builtin.py及导演/工具/拒绝Skill：统一合法操作来源，反馈具体错误字段与合法组合，保留拦截 |
| B | 判官输出数百量级框，而协议要求0～1；shared依赖随源观察失效 | src/verifier/grounding.py、judge.py、normalization.py及observation-protocol.md：明确坐标格式和根源错误，不猜分母自动转换 |
| C | 单个编辑候选报告无效便终止任务 | src/agent/loop.py、loop_policy.py、runstate.py：按可靠父图、剩余路线、预算和止损条件决定是否继续，不自动付费复判 |
| D | 关系修复无收益，部分遮挡解释存在因果疑点 | 编辑指令及空间/动作Skill、src/verifier/checks.py：先看已有图和实际命令再修，不能盲目放宽判定或物种特判 |
| E | 统计和文档需要收口 | 已修复五样本报告编码，5次拒绝与5条路由事件去重，总入口更新；原始运行记录不改写 |

建议A/B/C合批实施，已有响应离线回放优先；D按证据决定范围。新的真实测试须另行授权。目前没有第五轮代码效果可报告。

详细材料：[第五轮计划](round5/plan.md)、[第五轮问题分析](round5/01.md)、[索引](round5/README.md)。

## 提交和协作边界

截至本次Git核对，尚未提交的生产代码主要是第四轮动作保真、判官/群体检查与结构化编辑计划及对应Skill、测试；第一至第三轮是累计历史，不应全部称为本次新提交。第五轮提交内容目前仅为文档计划。

建议代码与文档分开提交：

- `feat: preserve action relations and validate structured repair plans`
- `docs: summarize agent experiments and plan round five improvements`

不提交.env、密钥、临时测试目录或无意加入的大体积运行产物；提交前检查暂存区。本次整理不会自动暂存、提交或推送。

## 目录和命名

| 目录/文件 | 用途 |
|---|---|
| [总方案历史](plan.md) | 累计方案记录；历史“最新”段落以日期为准，当前第五轮以本文及round5/plan.md为准 |
| round1～round4 | 已实施轮次的计划、报告和对应实验记录，不覆盖旧实验结论 |
| round5 | 当前改进规划与后续实施记录 |
| 各轮plan.md / README.md | 该轮方案与文件索引 |
| 01.md、02.md等 | 按本轮推进顺序编号的报告 |
| 02-tests.txt、02-replay.json、02-summary.json | 与对应报告同编号的日志、离线回放、实验摘要，仅按需创建 |

报告必须区分“已实现”“离线覆盖通过”“真实请求已执行”“视觉质量获得支持”，不将四者混为一谈。后续测试按授权样本和次数执行，不为凑通过率重跑，不恢复已放弃的旧图复用路线。
