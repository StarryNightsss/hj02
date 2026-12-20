# Seed 31415 冒烟测试

状态：用户要求更换判官，GLM-5.4 批次已中断。loop 与 rule 各 5 条已保存；B1 在第一条轨迹落盘前被终止，B0 未启动。B1 的在途请求用量未知，不包含在已保存轨迹的消耗汇总中。沿用 smoke_s2026 的 dataset → prepare → audit → loop/rule/B1/B0 → summary 流程，未完成全部四组。seed 31415 控制数据划分，生图 seed 未显式固定。

配置：Seedream 生图；GLM-5.4 判官，vision_output=tool；Qwen 文本解析及 Agent 决策。B0 图像预算为 1，其他方法为 8；判官格式修复与传输重试按现有配置记账。不同方法各自生成初图，无法排除初图随机性。

| 样本 | 原文 |
|---|---|
| ge2_0486 | five checkered lions jumping over a penguin, and two bagels |
| ge2_0310 | five pink motorcycles and seven wooden raccoons |
| ge2_0302 | a motorcycle behind a monkey behind a spotted bicycle |
| ge2_0111 | a striped dog chasing a turtle |
| ge2_0223 | a clock to the left of three glass pigs |

冻结任务集：`data/prepared/dev_s31415_glm54_v1`。prepare 完成 5/5，20 次解析调用单独计费。audit 对齐：数量 24/24、属性 6/6、空间 3/3、动作 2/2。

完整设置与命令见 [setup.json](setup.json)，审计见 [audit.json](audit.json)。所有方法运行期间不修改生产代码或配置。GLM-5.4 的返回结构已由离线测试验证，视觉识别仍需人工复核。本批不能与旧 Qwen 判官分数直接比较为代码改进效果。
