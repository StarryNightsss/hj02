# 改进记录目录

从2026-11-02起按“改进轮次”归档。这里的轮次是整理文档的工作批次，区别于旧方案的第一阶段/第二阶段A、B、C，也区别于单次运行的图片r0～r7。

| 目录/文件 | 用途 | 状态 |
|---|---|---|
| [round1/](round1/) | 截至ABC实现及最新单样本实验的全部既有报告、测试日志与摘要 | 已归档；发现的问题不视为已解决 |
| [round1/SUMMARY.md](round1/SUMMARY.md) | 第一轮累计改进、真实效果与遗留问题总结 | 历史总结 |
| [round3/IMPROVEMENT_PLAN.md](round3/IMPROVEMENT_PLAN.md) | 当前方案：观察复用、群体结构/方向、策略类型适配及声明式别名 | 2026-11-04实现与离线验收完成；真实效果待验证 |
| [round3/REPORT.md](round3/REPORT.md) | 第三轮修改位置、485项离线证据、旧记录回放和限制 | 无真实API调用，下一步单样本验收待授权 |
| [round3/SINGLE_TEST_REPORT.md](round3/SINGLE_TEST_REPORT.md) | 第三轮后续授权的真实单样本测试 | 1次生图、5次LLM，协议漏项提前停止；数量/方向误识别仍存在 |
| [round3/REDUNDANCY_AND_EXPERIMENT_ANALYSIS.md](round3/REDUNDANCY_AND_EXPERIMENT_ANALYSIS.md) | 代码/协议重复职责清单、实验因果分析与精简顺序 | 只读检查及离线诊断；D01—D10尚未实施 |
| [round3/CLEANUP_REPORT.md](round3/CLEANUP_REPORT.md) | 后续D/G：确定性规范化、计数目标隔离、观察规则精简、本地图像/框核对 | 500项离线通过，无新增真实API；视觉准确性待验证 |
| [round3/CLEANUP_SINGLE_TEST_REPORT.md](round3/CLEANUP_SINGLE_TEST_REPORT.md) | 精简协议后的最新单样本真实验证 | 1次生图、5次LLM；自动引用生效，一般检查缺state仍阻断；0次编辑 |
| [round3/STATE_FIX_REPORT.md](round3/STATE_FIX_REPORT.md) | 后续缺省state修复及提交前验收 | 514项离线通过，原响应回放通过；无新增API，原实验结果保留 |
| [round2/IMPROVEMENT_PLAN.md](round2/IMPROVEMENT_PLAN.md) | 第二轮改进及测试计划 | 2A/2B/2C已离线验收；真实效果待验证 |
| [round2/PHASE2A_REPORT.md](round2/PHASE2A_REPORT.md) | 实体ID与执行指令修复记录 | 385项离线测试通过；无API |
| [round2/PHASE2B_REPORT.md](round2/PHASE2B_REPORT.md) | 观察范围与历史进展修复记录 | 全套427项通过；本批无API |
| [round2/TEST_REORGANIZATION_REPORT.md](round2/TEST_REORGANIZATION_REPORT.md) | 按功能归类测试、共享工厂与去重 | 整理后416项通过；未改生产逻辑 |
| [round2/TEST_DIRECTORY_REPORT.md](round2/TEST_DIRECTORY_REPORT.md) | 测试分子目录与文件重命名 | 仍为416项；无API；最新文件路径见目录映射 |
| [round2/PHASE2C_REPORT.md](round2/PHASE2C_REPORT.md) | 实例定位、方向事实与协议止损 | 当前全套446项通过；本批无API |
| [round2/SINGLE_TEST_REPORT.md](round2/SINGLE_TEST_REPORT.md) | 第二轮早期单样本真实验证 | 历史解析失败，R06后已补诊断；R07转第三轮待办 |
| [round2/JUDGE_SINGLE_TEST_REPORT.md](round2/JUDGE_SINGLE_TEST_REPORT.md) | 第二轮最近一次完整真实测试 | 生成+编辑共2次图像、7次LLM，程序accepted；仍有视觉误验收疑点 |
| [IMPROVEMENT_PLAN_TEMP.md](IMPROVEMENT_PLAN_TEMP.md) | 活跃总入口，指向当前计划和历史记录 | 后续继续更新 |

`round1/ROUND1_REPORT.md`保留原文件名，它记录的是早期第一阶段，不代表归档目录中全部工作的总结；完整累计总结看`round1/SUMMARY.md`。

从2026-11-04起，第三轮新方案、报告与测试日志存入`round3/`，前两轮报告保留在原目录。原始实验图片、meta和轨迹仍在`outputs/runs/`，本次没有移动或覆盖它们。历史条目的测试计数表示当时结果，最近一次离线全量为514项通过。
