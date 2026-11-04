# 缺省判定状态修复与提交前离线验收

日期：2026-11-04。修复协议精简后c7/c8/c9漏顶层state而被当成明确不确定的问题。本批没有调用真实API、没有生成/编辑新图片，没有改写旧实验，也未执行Git提交或推送。

## 修改内容

| 位置 | 修改与用途 |
|---|---|
| src/verifier/state.py::Verdict | 新增state_provided，区分原始回答是否提供state，随记录读写并保留快照往返一致性；非法显式状态记录invalid_state，不与缺字段混淆 |
| src/verifier/judge.py::parse_output | 以原始item是否真的有state键决定来源标记，不接受模型自填state_provided=false来掩盖显式状态 |
| src/verifier/observation.py::validate_observation | 当前v2观察、必要检查、锚点等校验通过且无未解决问题时，允许派生缺失state及默认分数；记录missing_state_from_validated_checks，before=null，保留原回答。后续引用检查仍可拒绝错误来源，不绕过依赖校验 |
| 判官SKILL.md、观察协议 | 一般检查模式也允许省略顶层摘要，仍必须提供完整可见检查；显式不确定、否定、非法值与遗漏分别处理 |
| 现有verifier及harness测试 | 新增缺省/显式/非法值和坏观察边界用例，扩展已有集成用例，验证漏state不阻断合法编辑及复判 |

只对缺失state做上述补齐。一般checks模式的显式UNC/VIO不会因为checks支持就被当成漏填直接提升SAT；实际冲突按已有规则降级或纠正，原响应和来源保留。明确的observe/facts模式仍按原协议由程序派生状态，未被此次修改成另一种规则。

非法state（包括null/空串）、无效分数、缺少检查、错误实体/框、无效引用仍不通过。旧无grounding的观察不因缺state自动升级，新规则不重写历史实验结果。

## 本次原始响应回放

来源：outputs/runs/20261104-120416_round3_cleanup_ge2_0616/trajectories/ge2_0616.json中的原始judge_traces响应。原文件未写入，哈希及结果另存[MISSING_STATE_REPLAY.json](MISSING_STATE_REPLAY.json)。

- 原真实实验仍是accepted=false、observation_invalid。
- 修复后的离线解析中，c7/c8/c9均为SAT、state_provided=false、issues为空，并保留缺省派生记录。
- 全部10项SAT，protocol_blocked=false，离线判定表验收通过。
- 这是对同一份模型报告的代码重放，没有新看图或真实编辑，不能改称原实验已通过，也不能据此证明图像形态全部正常。

如果后续真实初图及判官响应全部满足要求，直接验收、不编辑是正确流程；不应为了使用agent而强制编辑已满足的图片。

## 最终检查

原有500项保持通过，新增14项边界用例，合并进已有功能测试文件，集成用例同时覆盖空间项漏state后的编辑/复判。

```text
python -m pytest -q -p no:cacheprovider --basetemp=.test_tmp_checks
514 passed in 3.65s

python -m ruff check src scripts tools tests --select E9,F63,F7,F82,F401,F841
All checks passed!

CI同款导入、compileall、git diff --check：通过
```

完整pytest输出见[STATE_FIX_TEST_RESULTS.txt](STATE_FIX_TEST_RESULTS.txt)。额外检查skill元数据与禁止硬编码SYS类提示词常量，结果随提交前检查确认。

## 提交范围与剩余目标

可以先提交第三轮阶段版，不必为提交再消耗API。当前工作区同时包含R3-A/B/C、R07、D/G及本次缺省state修复，不能把它描述为仅一行状态修复。

推荐英文标题：`refactor: simplify judge observations and normalize verdict metadata`。

提交范围应包含src、tests、pytest.ini、相关文档及improve记录；保留现有.env、outputs和.test_tmp*忽略规则。此次没有新增依赖。

R3-E/F的大范围管道/工具整理仍未实施；视觉准确性与真实编辑收益仍未完成验收。下一阶段建议先同步代码及报告，之后另行安排一次单样本真实测试，检查新兼容逻辑实际生效、数量/方向是否正确、是否需要编辑及最终图是否可靠；不自动重跑或扩大样本。
