# 统一判官报告修复

旧 `src/core/json_repair.py` 已合并到 `src/core/report_repair.py`，不再保留两套修复实现。`src/core/llm.py` 负责读取响应与保留原始内容，`src/verifier/judge.py` 负责同图格式修复请求和观察校验。

## 处理流程

1. 严格解析正文 JSON 或真实工具参数；拒绝重复 JSON 字段和 NaN/Infinity，避免 Python 静默丢掉字段或接受非标准数值。
2. 不耗 API 的本地修复：完整 Markdown JSON 外壳、一次 JSON 字符串双重编码、最多两个末尾闭合符改动。中间缺逗号、错引号、对象/数组混写、缺内容不猜测修复。
3. 解析不了、空白响应、错误报告外壳、错误工具调用、输出截断等返回明确的 ReportError，允许一次同图模型纠正。成功解析后，缺约束、重复条目、错误协议、坐标、检查字段等沿用观察校验和修复。
4. 以上所有模型格式修复共用 `judge.format_repair_retries`（当前为 1）。先修 JSON、再发现观察错误时，不会再追加第三次格式请求。仍失败则保持错误或无效状态。
5. 若最初有部分有效观察，而模型纠正响应失败或更差，保留最初的观察。证据矛盾、视觉不确定和明确不满足不会被当作应反复请求通过的格式错误。明确拒绝也不启动格式修复。

网络传输失败单独允许一次重试，与报告修复分开。没有网络错误时，一次验证最多原始请求加一次格式请求；存在网络错误时可能多出传输尝试，均记入账本。这个模块不触发图像生成或编辑。

`api_response` 保留原始正文或工具参数；本地修复记录位于 report_repair/argument_repair；格式请求记录 kind=format_repair、report_error、修复目标、选择结果及共享预算用量。修复请求会附上一份明确标为数据的旧报告片段，要求完整重发，不把片段中的文字作为指令。

## 从首次输出预防错误

DeepSeek 默认切换为官方 JSON Output：`vision_output: json` + `response_format: {type: json_object}`，从 content 读取，避免把正文 JSON 约束误认为适用于 function.arguments。增加独立 system 输出约定，明确 verdicts 是数组，c1/c2 只能出现在 constraint_id 的值中；保留各类观察细则，精简重复说明，配置 32768 输出 token 上限并检查结束原因。

官方说明 JSON Output 仍可能返回全空格，或因长度限制截断，因此仍需本地校验与有上限的修复。Beta strict 工具模式有更强 schema 约束，但需要完整封闭嵌套定义，当前开放 observation 不满足要求，尚未启用。

## 离线验证

全套 807 项测试通过，Ruff 通过。新测试覆盖空响应、非法 JSON、错误结构/工具通道、截断、重复字段、非标准数值、未知观察协议、拒绝、格式修复失败后保留原观察、共享额度以及传输重试记账。通用质量评价的 vision_json 不受判官外壳校验影响。

真实旧回答重放：14 次 JSON 失败中，13 次末尾错误继续由本地修复恢复；随机样本 rule 的中间结构错误明确进入“需要模型纠正”分支，不伪造修复结果。记录见 [replay.json](replay.json)。模型纠正的调用控制用离线模拟响应验证，未声称真实模型已经纠正该条报告。

本轮新增模型 API 调用 0，新增生图 0；尚未验证新 JSON 模式的真实返回稳定性，没有覆盖或重新计算旧实验通过率。

参考：[官方 JSON Output](https://api-docs.deepseek.com/guides/json_mode/)、[官方 strict 工具约束](https://api-docs.deepseek.com/guides/tool_calls/#strict-mode-beta)。
