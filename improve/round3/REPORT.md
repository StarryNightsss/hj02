# 第三轮实施与离线验收报告

日期：2026-11-04。R3-A、R3-B、R3-C与R07受控别名已实施并通过离线验收。本批没有调用真实生图、判官或agent API，没有训练/微调，没有修改旧实验产物，没有提交或推送Git。

## 修改位置及行为

| 项目 | 主要位置 | 修改与作用 |
|---|---|---|
| R3-A：纠正与问题分开 | verifier/state.py、observation.py | Verdict新增corrections，保留原状态、处理后状态及理由；已纠正的负面结论不再混入未解决issues。事实模式的状态派生也留痕 |
| R3-A：统一使用条件 | 新增verifier/evidence.py；judge.py、grounding.py、ranking.py | usable_observation统一控制共享、参与者引用、同实体一致性、进展、候选数量比较及编辑框使用。旧count记录仅在已校验、可证明是负面数字纠正时保守兼容；其他冲突不放行 |
| R3-A：依赖顺序 | verifier/judge.py | 先检查独立计数间的一致性，再解析shared；复核后向依赖项传递无效来源，避免回答顺序造成不同结果 |
| R3-B：结构说明 | verifier/grounding.py、observation.py、判官skill及count协议 | 在线grounded-v2要求count包含structure.state/evidence，结构含糊或异常则保留UNC，不按部件数机械推断缺失主体；旧v1不冒充新协议完成验收 |
| R3-B：群体覆盖 | grounding.py、judge.py、action/观察协议 | 追随双方列members，主体成员分别报告方向/姿态/沿运动方向的位置；汇总支持mixed/unclear，并与成员核对。存在完整清单时必须引用并覆盖全部实例，不能用一个代表成员支持整组动作 |
| R3-B：结构修复落点 | agent/diagnosis.py、instructions.py、新增structure-edit.md | 明确报告结构歧义时，诊断为ambiguous，编辑指导聚焦部件对应，不按“额外部件”推断缺少整只主体或继续补孤立部件 |
| R3-C：类型适配 | instructions.py、strategy-layout/pose/emphasize及新增动作专用片段 | 通用策略不再强加追随；只有动作目标附加动作指导。非动作目标过滤不适用的pose/orientation细节，保留其他冻结要求；可靠观察确认数量过多时使用移除指导 |
| R07：受控别名 | data/entities.py、extract/objects/SKILL.md | 接受实体提取明确声明且唯一的aliases，归一到原描述；歧义、错误ID、名称冲突、把ID声明为alias仍拒绝。不自动推断单复数或任意同义词；提取优先复制description或只给ID |
| 新协议保护 | agent/harness.py、auditor.py、core/rundir.py | v1/v2都不能被旧布尔复核绕过，新meta标记第三轮及grounded-v2；不启用额外调用 |
| 回放中发现的日志问题 | verifier/judge.py::redact_response | 旧通用脱敏误把语义检查项key当密钥。现在仅保留observation.checks中受控的roles/pose/relation/property名称，真正key/api_key等仍脱敏，防止后续记录无法回放 |

## 协议兼容边界

在线VLMJudge入口要求grounded-v2；旧grounded-v1可通过明确的离线兼容入口读取/回放，但缺少结构和成员检查的旧回答不能成为新在线验收。未覆盖新格式时仍可能提前observation_invalid停止，不为“跑通”自动补写事实。

structure与members仍来自同一次模型观察。代码能拦截“已报告的异常、漏覆盖和内部冲突”，不能独立识别像素或保证模型不会继续谎报coherent/全同向；本批不能宣称已解决真实计数和形态质量。

## 离线证据

全套从459项增至485项，新增26项合并进已有功能测试文件，没有新建阶段测试文件。旧动作测试的替身数据补齐v2成员信息，结论纠正断言改为验证corrections。新增内容覆盖：

- 纠正后的数量观察可供存在性/属性引用、编辑框及目标进展使用，纠正记录可序列化；旧记录的未知issue仍拒绝。
- 相反返回顺序下，矛盾来源仍会使shared及参与者同步降级。
- 缺少、含糊、异常、非法结构说明；成员朝向/姿态不同及未知；漏清单引用/漏成员；旧v1在线拒绝且离线保留兼容。
- 纯数量策略不注入方向/姿态，真实过量使用移除、结构异常不误判为缺少主体，动作策略仍保留适用指导。
- 唯一声明别名、跨组歧义、名称冲突、非法声明及ID冒充。
- 日志保留语义check key但不泄漏真正密钥字段。

最终检查：

```text
python -m pytest -q -p no:cacheprovider --basetemp=.test_tmp_checks
485 passed in 4.07s

python -m ruff check src scripts tools tests --select E9,F63,F7,F82,F401,F841
All checks passed!

CI同款导入检查、compileall、git diff --check：通过
```

完整pytest输出见[TEST_RESULTS.txt](TEST_RESULTS.txt)。继续复用.test_tmp_checks，不创建多个阶段临时目录。

## 第二轮记录的离线回放

来源为20261102-175826_round2_judge_ge2_0616中两轮judge_traces及同轮已保存的observation。结果另存[REPLAY.json](REPLAY.json)，未改原轨迹。

旧脱敏已经隐藏了每轮4个checks.key，不能称当前输入为完全原样的原始响应。仅在检查项evidence相同且条目顺序、数量对应时，从同轮已保存的规范化observation恢复这些key；每个恢复项及来源均在REPLAY.json列出。不猜图像事实，不补写结构或成员。

- r0的c1仍VIO，观察validated、issues为空、corrections保留SAT→VIO。
- c2存在性SAT；c7属性及c10动作引用不再因来源结论纠正而无效。c10依照旧模型报告的static事实派生VIO，不代表本批重新看图证明它静止。
- 在旧v1兼容回放中，数量目标距离3→4可比较，distance_delta=1。不是把最终图中的部件异常判成正确。
- 同一旧响应进入严格v2入口时保留UNC，不凭空视为完成结构及群体检查。

## 下一阶段建议与测试目标

代码与离线阶段已完成；下一步建议另行授权一次ge2_0616完整测试，仅一个样本一次管线，不跑基线、不自动追加重跑，不开启额外质量/裁图/复判。

重点观察：新v2结构说明和成员覆盖能否实际输出；初始数量违例纠正后能否正常共享；额外部件、融合、混合方向能否被模型报告；编辑是否作用于主体且保护其他约束；最终accepted是否与直接看图一致。若协议不合格则分析已保存记录，不靠重复请求追求通过。一次样本仍不能证明整体优于单次生成或best-of-n。
