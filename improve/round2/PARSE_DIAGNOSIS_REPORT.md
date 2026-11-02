# R06 解析诊断完善与单样本真实复查

日期：2026-11-02。只诊断解析，不改名称匹配规则，不实施R07别名放宽。

## 结论

此前真实运行的 `entity_label_mismatch: e1` 来自 `EntityTable.resolve`：显式ID存在，但该字段名称经大小写及空白归一后，既不等于对象提取的label，也不等于description。旧轨迹没有四路响应，无法追溯具体名称及字段，不能认定一定是单复数问题。

本次补全日志后，仅对ge2_0616进行一次真实解析复查，结果通过，未复现错误。规则没有放宽，因此不能把本次通过解释为名称兼容性已修复；只能确认本次响应在现有规则下可接受。旧错误的具体输入仍未知。

## 修改位置与内容

| 问题细节 | 代码位置 | 具体改进 |
|---|---|---|
| 错误只包含ID，无法知道冲突在哪个字段 | src/data/entities.py：EntityBindingError、resolve、bind | 保持ValueError兼容及原匹配规则；名称冲突记录actual_label、expected_label、expected_description、约束索引/类型、subject或params.object/reference字段路径 |
| 四路响应被过滤/绑定后无法还原 | src/data/parser.py：parse、_request | 保存complete_json返回的结构化响应、每次请求阶段和状态、实体表、绑定前约束；失败仍保留记录，每次parse清空旧记录；敏感字段脱敏 |
| 解析失败后轨迹无诊断上下文 | src/agent/runstate.py、src/agent/harness.py | 新增parse_trace并随成功/失败轨迹保存；复用约束时明确标记，不混入上次响应 |
| 仅排查解析也可能继续消耗图像额度 | tools/oneprompt.py：--parse-only | 单样本解析完成或失败即落盘退出，不构造图像生成器、不调用判官、不进行图像生成/编辑 |

响应记录是JSON解析成功后的结构化内容，不是HTTP原始报文；complete_json内部发生JSON解码错误时仅能记录失败类型，不能保存该次未返回的原始文本。没有记录客户端、请求头或环境密钥。

## 离线检查

新增3项测试，合并到已有功能测试文件，不新建阶段测试文件：

- tests/data/test_constraint_parser.py：失败保留四路响应、字段及实际/预期名称；下次parse不会残留错误；响应敏感键脱敏及早期失败状态。
- tests/integration/test_agent_harness.py：动作object字段绑定错误随失败轨迹保存，图像调用为0。

定向测试33项通过；全量449项通过（3.37秒）。compileall与git diff --check通过。完整命令/结果见PARSE_DIAGNOSIS_TEST_RESULTS.txt。

## 一次真实复查

命令：`.venv\Scripts\python.exe -m tools.oneprompt loop round2_parse_diagnosis_ge2_0616 --parse-only`

记录目录：`outputs/runs/20261102-171812_round2_parse_diagnosis_ge2_0616`。

- 样本：ge2_0616，仅1个样本、1次运行；没有追加重跑或基线。
- 结果：parse_only_completed；3个实体、10条约束；errors为空。
- 成本：4次LLM请求，5483输入token、263输出token，记账9.89秒；0次图像请求。
- objects返回flamingo、horse、chair；属性/空间/动作中的名称与之保持一致。
- 动作显式主体e1/flamingo、对象e2/horse，绑定通过；空间关系为horse位于chair左侧。
- accepted=false表示未进行图像验收，并非解析失败。

## 下一步

R06诊断机制已完成；历史失败的具体名称尚不能确定，R07仍待实施。建议先检查实体提取协议的一致性，再基于明确且唯一的别名设计离线回归，保留不同组及角色冲突检查。不要仅凭这次通过移除校验，也不要为复现错误连续请求API。本次未测试生图、判官计数或主体编辑效果，视觉有效性仍待验收。
