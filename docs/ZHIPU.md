# 智谱判官接入

判官配置位于 `config/config.yaml` 的 `judge`：使用 `zhipu` / `glm-5.4`，开启思考模式和 JSON 输出。文本解析由 `parser` 配置控制，Agent 决策与可选质量评价由 `director` 控制；这两项沿用 Qwen。图像生成继续使用 Seedream。

在 `config/.env` 中自行添加 `ZHIPU_API_KEY=你的密钥`。不要提交密钥。`.env.example` 已提供空占位。

智谱接口沿用 OpenAI 兼容的图文消息结构。当前 `vision_output: tool` 使用一次真实的 `submit_judgment` 函数调用提交报告，从 `tool_calls[].function.arguments` 读取结果，不发送 `response_format`，不执行图像操作，也不进行工具执行后的第二次对话。`tool_choice: auto` 遵循官方接口支持；模型没有返回唯一、正确名称的调用会明确报错，不从正文中猜测提取。结果仍经过本地 JSON 解析、观察校验和已有格式修复流程。若要比较直接 JSON 模式，改为 `vision_output: json`，此时 `supports_json_mode: true` 才发送 `response_format: {type: json_object}`。若切回 GLM-4.6V-Flash，应设置 `thinking: disabled`、`supports_json_mode: false`、`vision_output: json`。两个客户端的调用和 token 均计入同一任务账本。

判官 trace 中每次尝试的 `api_response` 保存实际返回模型、结束原因、正文和工具参数；不保存请求密钥、图片 Base64 或推理过程。`output_schema_errors` 记录报告外壳校验错误。JSON 模式仍不保证字段结构正确；工具 schema 也不能保证识别准确。

旧配置没有 `parser` / `director` 时仍回退到 `judge`。新实验协议记录 director 配置，预解析任务清单记录实际 parser 配置；既有冻结任务可继续使用。更换判官后的分数不能直接视作生图质量提升。

参考：[模型说明](https://docs.bigmodel.cn/cn/guide/models/free/glm-4.6v-flash)、[接口参数](https://docs.bigmodel.cn/api-reference/模型-api/对话补全)。本次仅进行离线验证，尚未验证真实账户权限、图片接收及判官效果。
