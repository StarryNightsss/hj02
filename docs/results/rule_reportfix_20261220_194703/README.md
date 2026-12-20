# ge2_0703：统一修复后 rule 单次测试

仅对上次 rule 失败的 ge2_0703 执行一次测试。复用 `data/prepared/smoke_one_20261220_183943` 的十条冻结约束，重新生成初图。DeepSeek 使用官方 JSON 正文模式，启用统一报告修复；不重新解析、不重跑其他方法。

结果：初图通过 10/10，accepted，按要求提前结束，没有进入编辑。图像请求 1 次、判官请求 2 次，记账耗时 42.15 秒，输入 13285 tokens、输出 8843 tokens，用量记录完整。轨迹完整性检查通过。

两次判官响应均为合法 JSON，finish_reason=stop，没有工具调用，没有触发本地括号修复。第一次报告在空间约束 c9、c10 上出现 incomplete_checks，统一流程消耗一次格式修复额度；第二次完整报告通过全部协议检查和任务约束，format_repair_resolved=true，未追加第三次请求。

此次真实验证了 JSON 正文调用和观察字段修复可以跑通，但不是中间语法错误经模型修复的真实复现，也不是编辑能力验证。初图为本次重新生成，不能将与旧图的差异全部归因于代码。

[逐条结果](results.json) · [设置](setup.json) · [调度记录](jobs.json)

原始轨迹：`outputs/runs/20261220-195141_rule_reportfix_20261220_194703/trajectories/ge2_0703.json`。
