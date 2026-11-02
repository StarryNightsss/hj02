# 判官优化实施报告

日期：2026-11-02。方案及逐项位置见[JUDGE_OPTIMIZATION_PLAN.md](JUDGE_OPTIMIZATION_PLAN.md)。本批没有API调用、没有生成或编辑图片，没有改写历史实验。

## 已完成

1. 判官请求原始结构化响应、失败尝试、校验后结果、问题类别与决策来源随judge_traces保存；跨运行重置，敏感字段脱敏。
2. 新增追随动作显式facts模式。模型观察事实，程序校验后推导固定检查，减少重复判断；角色/坐标不一致和旧格式矛盾仍拒绝。其它动作不套用追随规则。
3. 可同时报告facts/checks与geometry/facts两类冲突；有效反馈、视觉未知、证据冲突、报告错误分开分类。保留协议失败停止机制，不新增付费恢复。
4. 参与者支持引用同实体count实例清单，非法/跨实体/未知实例引用降级；存在性继续复用shared。旧无引用回答兼容。
5. 更新判官skill、动作/数量/观察协议；清理属性规则中的统一肢体数、天然图案一概排除及目标颜色推断。

## 验证

新增10项测试归入tests/verifier/test_observation_parser.py、tests/integration/test_agent_harness.py，未新建阶段测试文件。覆盖事实推导的正向/未知/反向/几何冲突、旧格式多重冲突及混合模式拒绝、清单引用合法/非法、原始响应不变与脱敏、失败尝试、轨迹落盘及跨run隔离。

命令：`.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --basetemp=.test_tmp_judge_final`

结果：459 passed in 3.44s。compileall和git diff --check通过。原始测试输出见[JUDGE_TEST_RESULTS.txt](JUDGE_TEST_RESULTS.txt)。开发过程中错误分类一度影响旧离线FakeJudge，已恢复无issue legacy观察的兼容，最终回归全部通过。

## 本次真实记录的离线回放

对20261102-172315_round2_full_ge2_0616保存的处理后observation进行回放，不声称还原了未保存的原始回答。没有改写旧轨迹，结果另存[JUDGE_REPLAY.json](JUDGE_REPLAY.json)。

c10仍为uncertain、evidence_conflict，protocol_blocked=true，但现在能同时定位：

- pursuit_fact_check_conflict：facts支持的布局与checks结论冲突。
- pursuit_geometry_fact_conflict：报告向右且subject在behind，但所报subject框中心在object右侧。

旧案例不会因为新代码而自动变成通过。新事实模式只有在后续模型明确使用该模式且报告事实自洽时才做程序推导，不能补写“正确方向”绕过旧冲突。

## 效果与限制

已验证的是记录完整性、协议分工、冲突发现与引用校验。尚未验证模型会更准确地看图；不同框仍可能对应同一真实主体；count_source/instance_ids主要约束引用，不证明清单真实。不能宣称已解决计数误识别、形态缺陷或背景无效编辑。

当前仍无自动模型恢复：反馈不可信时停止；不会因本批优化增加API调用。judge.py原有网络重试逻辑保持不变。

## 下一阶段推荐与测试目标

建议下一步另行安排一次ge2_0616完整管线真实测试，先检查facts模式和清单引用的服从情况，再看判官是否数对、是否允许有效修复、主体是否确实变化及已有满足项是否退步。仍只一个样本一次运行，不跑基线、不自动重跑。本批不执行该测试。
