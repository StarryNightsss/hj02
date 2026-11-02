# 判官优化方案与完成情况

日期：2026-11-02。依据完整单样本测试暴露的计数疑点及c10观察矛盾制定。所有改动保持通用，不写样本、物种或目标数量专用规则；本批不调用API、不新增付费复判。

## J01 / P0：原始响应与校验结果分开留存

- [x] 实现及离线验收。
- **问题细节**：原轨迹只有处理后的verdict，无法清楚区分模型原话、程序补齐/降级以及失败尝试。
- **要改进的代码文件位置**：src/verifier/judge.py::VLMJudge.verify；src/agent/harness.py::run；src/agent/runstate.py::Workspace。
- **该位置具体改进方案**：保存每次视觉请求的结构化响应、尝试状态、校验后结果、问题类别与决策来源；轨迹新增judge_traces，每次运行清空旧记录。记录脱敏且移除图像URL签名参数，不序列化客户端或环境。JSON解码失败前的原始文本仍不留存，只记录失败类型。
- **测试目标**：原响应不会被解析器改写；失败尝试有记录；密钥字段脱敏；轨迹落盘并跨run隔离。无额外请求。

## J02 / P0：事实与结论分工

- [x] 追随类事实模式实现及离线验收；其他动作仍保留模型检查模式。
- **问题细节**：模型重复填写facts、checks、state、score，容易互相冲突；不能把旧矛盾强改成SAT。
- **要改进的代码文件位置**：src/verifier/grounding.py::pursuit_expectation / derive_pursuit_checks；src/verifier/observation.py::validate_observation；judge/SKILL.md、references/action.md、references/observation-protocol.md。
- **该位置具体改进方案**：有对象的追随动词显式使用decision_mode=facts；模型报告角色锚点及方向/顺序/姿态，省略checks，顶层state/score可省略；程序先验证实体、坐标和几何一致性，再推导固定检查与最终状态。未知仍UNC，反向可VIO；混合两套模式拒绝。兼容旧检查模式，矛盾不自动修复或提升。派生记录decision_source。
- **测试目标**：正向、反向、未知、几何矛盾与混合模式；事实不可靠不能自动通过。此模式只减少重复判断，不保证视觉事实正确。

## J03 / P0：错误分类与完整诊断

- [x] 分类及多冲突定位实现、离线验收；不启用额外模型恢复。
- **问题细节**：此前只返回第一个冲突，且停止原因过于笼统；合法视觉违反与报告错误不应混为一谈。
- **要改进的代码文件位置**：src/verifier/grounding.py::_pursuit_issues；src/verifier/observation.py::issue_category / protocol_blocked；judge诊断记录。
- **该位置具体改进方案**：同时收集事实/检查冲突与几何/事实冲突；区分usable_observation、visual_uncertainty、evidence_conflict、report_error。有效观察不会仅因存在程序降级记录而被当作报告错误；保留无issue旧离线判官兼容。所有剩余阻塞均为报告错误/证据冲突时仍停止，不删除保护，不隐式复判。
- **测试目标**：当前保存观察回放可报告两项冲突，仍保持UNC及阻断；正常违例仍能进入现有修复流程。结构修复与重新看图必须区分。

## J04 / P1：同实体观察引用

- [x] 引用协议和校验实现、离线验收；像素层面计数正确性未解决。
- **问题细节**：同实体在不同约束中独立编实例，列表格式正确也可能把一个主体拆成多个实例。
- **要改进的代码文件位置**：src/verifier/judge.py::_participant_consistency；references/count.md、references/observation-protocol.md、judge/SKILL.md。
- **该位置具体改进方案**：每个实体先建立完整count清单，exist沿用已有shared机制；其他类型参与者通过count_source、instance_ids引用同实体有效complete清单。验证引用来源、实体、实例ID及重复；无清单不编引用，旧无引用回答兼容。保留独立bbox及可见依据，不凭重叠删主体、不把数量目标当观察。
- **测试目标**：合法引用通过，未知实例引用降级。格式校验不能识破所有视觉幻觉，不能声称已解决3数成4；独立主体证据仍需真实验证。

## J05 / P1：清理过度概括的skill

- [x] 文本调整及回归完成。
- **问题细节**：天然图案一律排除、站立一律四肢支撑、依目标推断固有色，泛化性不足。
- **要改进的代码文件位置**：references/attribute.md及references/count.md。
- **该位置具体改进方案**：按可见图案形状和任务范围判断，姿态匹配主体自身结构，光照影响无法分辨时报不确定；删除“第四个位置”的样本化措辞，统一为不按目标数量补造实例。
- **测试目标**：原有判官/agent回归通过；真实语义改善待单样本验证。

## 完成边界和下一阶段

后续真实单样本测试已完成一次：生成+编辑共2次图像、7次LLM，程序accepted；图片主体确有变化，但结构/朝向仍有误验收疑点；有效计数因顶层state被纠正而无法复用，需优先修复。详见[JUDGE_SINGLE_TEST_REPORT.md](JUDGE_SINGLE_TEST_REPORT.md)。下方为测试前的推荐与边界，不能解释为视觉有效性已完成验收。

459项离线测试通过，新增10项归入已有功能测试文件；compileall、diff检查通过。回放见JUDGE_REPLAY.json，报告见JUDGE_REPORT.md。

未实现：像素级实例真值验证、通用检测/分割模型、自动裁图复判、额外模型恢复、所有动作的确定性推导。R07别名仍待做。

下一阶段推荐先人工查看当前保存图及计数框对应关系，判断真实主体与框的错配类型；然后另行授权一次单样本完整管线测试，观察新事实模式服从度、是否进入有效编辑、实例数是否正确以及编辑是否改变主体。禁止用离线通过代替视觉验收，也不为追求跑通而取消不可信证据保护。
