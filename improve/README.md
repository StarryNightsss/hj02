# 改进记录目录

从2026-11-02起按“改进轮次”归档。这里的轮次是整理文档的工作批次，区别于旧方案的第一阶段/第二阶段A、B、C，也区别于单次运行的图片r0～r7。

| 目录/文件 | 用途 | 状态 |
|---|---|---|
| [round1/](round1/) | 截至ABC实现及最新单样本实验的全部既有报告、测试日志与摘要 | 已归档；发现的问题不视为已解决 |
| [round1/SUMMARY.md](round1/SUMMARY.md) | 第一轮累计改进、真实效果与遗留问题总结 | 当前阅读起点 |
| [round2/IMPROVEMENT_PLAN.md](round2/IMPROVEMENT_PLAN.md) | 第二轮改进及测试计划 | 2A/2B/2C已离线验收；真实效果待验证 |
| [round2/PHASE2A_REPORT.md](round2/PHASE2A_REPORT.md) | 实体ID与执行指令修复记录 | 385项离线测试通过；无API |
| [round2/PHASE2B_REPORT.md](round2/PHASE2B_REPORT.md) | 观察范围与历史进展修复记录 | 全套427项通过；本批无API |
| [round2/TEST_REORGANIZATION_REPORT.md](round2/TEST_REORGANIZATION_REPORT.md) | 按功能归类测试、共享工厂与去重 | 整理后416项通过；未改生产逻辑 |
| [round2/TEST_DIRECTORY_REPORT.md](round2/TEST_DIRECTORY_REPORT.md) | 测试分子目录与文件重命名 | 仍为416项；无API；最新文件路径见目录映射 |
| [round2/PHASE2C_REPORT.md](round2/PHASE2C_REPORT.md) | 实例定位、方向事实与协议止损 | 当前全套446项通过；本批无API |
| [round2/SINGLE_TEST_REPORT.md](round2/SINGLE_TEST_REPORT.md) | 第二轮单样本真实验证 | 解析失败，4次LLM、0次图像，未重跑；R06/R07待修 |
| [IMPROVEMENT_PLAN_TEMP.md](IMPROVEMENT_PLAN_TEMP.md) | 活跃总入口，指向当前计划和历史记录 | 后续继续更新 |

`round1/ROUND1_REPORT.md`保留原文件名，它记录的是早期第一阶段，不代表归档目录中全部工作的总结；完整累计总结看`round1/SUMMARY.md`。

以后第二轮新报告与测试日志存入`round2/`。原始实验图片、meta和轨迹仍在`outputs/runs/`，本次整理没有移动或覆盖它们。
