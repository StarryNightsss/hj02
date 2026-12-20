# DeepSeek 判官

当前 judge 使用 `provider: deepseek`、`model: deepseek-v4-flash`、`endpoint: https://api.deepseek.com`。在 `config/.env` 自行填写 `DEEPSEEK_API_KEY`，密钥不入库。解析及 Agent 决策仍使用 Qwen，图像生成仍使用 Seedream。

官方当前说明旧名称 `deepseek-v4-flash` 为兼容别名，实际请求转向最新 V4.1 Flash。不能将配置名视为旧版模型被固定；判官 trace 的 `api_response.model` 记录实际返回名称。参见 [官方说明](https://api-docs.deepseek.com/)、[视觉输入](https://api-docs.deepseek.com/guides/vision/)。

当前默认 `vision_output: json`、`supports_json_mode: true`，发送官方 `response_format: {type: json_object}`，从 message.content 读取报告，保留思考模式。`max_tokens: 32768` 是输出上限，不是固定输出长度。图片使用本地 Base64 输入。新的调用模式尚未进行真实 API 验证。

可选 `vision_output: tool` 仍支持 submit_judgment，但正文 JSON Output 不约束工具 arguments。官方 Beta strict 要求 `/beta` 端点、`strict: true` 以及每层对象都封闭且字段全部必填；现有开放 observation 不满足要求，当前未启用。

单判官适配：已保存的 ge2_0423 实际调用成功，返回模型 `deepseek-flash`，枚举出六把椅子。属性和空间报告曾误填追随动作专用的 `decision_mode: facts`。提示词与工具参数说明现已明确区分适用类型；对 grounded-v2 的属性和空间报告，仅在实体锚点有效、检查名称正确且未混入动作 facts 或成员内容时，移除这一冗余标签并记录 corrections，之后仍执行完整的证据校验。不会改写 supported/contradicted/unclear 或图像证据，也不对数量和动作进行此项兼容。

使用原始 DeepSeek 工具参数离线重放：9/9 报告有效，结果为 satisfied；`outputs/rejudge/20261220-160532-885746_ge2_0423/replay.json` 保存结果。此次修复未新增 API 调用，原始 result.json 保留不变。

seed 31415 的旧 GLM-5.4 批次已中断；保存的旧结果不会覆盖或混入新判官的实验。切换后应使用新实验名，继续复用已有冻结约束，避免重复解析。

旧 json_repair 已合并到 `src/core/report_repair.py`。正文和工具参数共用严格解析、安全本地修复，以及最多一次模型格式修复；与原有缺字段、重复条目、坐标/协议错误修复共享 `format_repair_retries` 额度。保留原始回答和修复记录，不保证验收通过，不反复请求改变视觉否定或不确定结论。普通质量评价仍使用通用 vision_json，严格判官报告使用 vision_report_json。

`python -m tools.rejudge` 继续最多一次 API 请求。要允许报告错误时再纠正一次，使用 `python -m tools.rejudge --format-repair`，最多两次 API 请求；该专用工具不自动重试传输。正式实验使用 config 中的格式额度，并独立允许一次网络重试。

[统一修复报告](results/report_repair/README.md) · [官方 JSON Output](https://api-docs.deepseek.com/guides/json_mode/) · [官方 strict 模式](https://api-docs.deepseek.com/guides/tool_calls/#strict-mode-beta)
