# 不联网测试说明

测试按功能子目录组织，不再为每轮改进新建混合测试文件。当前514个用例。历史报告保留当时路径和数量；目录迁移见[目录映射](../improve/round2/TEST_DIRECTORY_MAP.json)。

## 如何运行

pytest.ini将默认收集范围限定为tests，避免Windows下把improve中的TEST_RESULTS.txt等报告识别为文本测试。CI的默认pytest命令与下列命令均使用这514项代码测试。

在项目根目录运行完整回归：

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --basetemp=.test_tmp_checks
```

后续完整回归固定复用`.test_tmp_checks`，避免每次新建带阶段后缀的目录；pytest会在下次运行前清空该目录，不能在其中放手写文件。不同测试进程不可同时使用同一basetemp。测试结束后可以删除这些临时目录，正式报告在`improve/`，真实实验在`outputs/runs/`。`.test_tmp*/`已由Git忽略。

开发某个功能时先运行对应文件，例如：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/verifier tests/agent/test_target_progress.py -q -p no:cacheprovider --basetemp=.test_tmp_focused
```

只查看收集到的用例，不执行测试：

```powershell
.\.venv\Scripts\python.exe -m pytest --collect-only -q -p no:cacheprovider
```

根目录conftest.py为所有pytest子目录自动启用网络阻断。manual中的脚本不以test_开头，默认pytest不收集；本次没有执行它们。

## 目录与文件名

```text
tests/
├─ conftest.py          # 全局网络阻断
├─ support.py           # 公共工厂和脚本化Chat
├─ fakes.py             # 基础替身
├─ core/                # 错误、调用、账本、预算执行、运行目录、技能加载
├─ data/                # 数据加载、解析、展开、实体绑定、冻结约束
├─ verifier/            # 观察解析、验收、质量、选图、复核、满足向量
├─ agent/               # 指令、工具契约、诊断、策略、进展、状态、模块接口
├─ integration/         # Harness、完整循环、故障恢复、基线
├─ evaluation/          # 统计报告、实验溯源、改写隔离
└─ manual/              # 显式运行的手动检查脚本
```

| 功能 | 文件 |
|---|---|
| 实体ID、名称与角色绑定 | data/test_entity_bindings.py；data/test_constraint_parser.py |
| 冻结约束、语义去重、展开 | data/test_constraints.py；data/test_constraint_expansion.py |
| 数据加载 | data/test_dataset_loader.py |
| 观察解析、计数/存在性/共享 | verifier/test_observation_parser.py |
| 历史目标进展、停滞、状态往返 | agent/test_target_progress.py |
| 候选选图 | verifier/test_candidate_ranking.py |
| 实际编辑命令、模板 | agent/test_edit_commands.py；agent/test_instruction_templates.py |
| 工具参数与调用契约 | agent/test_tool_contracts.py |
| 验收、满足向量、存疑复核 | verifier/test_final_acceptance.py；test_satisfaction_vector.py；test_uncertainty_auditor.py |
| 图像执行预算、账本 | core/test_image_execution.py；core/test_ledger.py |
| 错误分类、模型客户端 | core/test_errors.py；core/test_llm_client.py |
| 运行目录、技能加载 | core/test_run_directories.py；core/test_skill_registry.py |
| 异常、保存与恢复 | integration/test_failure_recovery.py |
| 动作前后记录、工作区 | agent/test_action_transitions.py；agent/test_workspace.py |
| 完整编排、工具循环、生成基线 | integration/test_agent_harness.py；test_agent_loop.py；test_generation_baselines.py |
| 规则决策、诊断、模块接口 | agent/test_rule_policy.py；test_diagnosis.py；test_pipeline_modules.py |
| 可选质量复核 | verifier/test_quality_review.py |
| 统计口径、溯源和改写 | evaluation/test_metrics_and_reports.py；test_run_provenance.py；test_rewrite_isolation.py |

同一行未重复目录前缀的文件，属于该行首个文件所在目录。也可直接在对应子目录搜索test_文件。

## 手动脚本

- `manual/inspect_parser_api.py`：原parsecheck.py，显式运行会调用真实解析API；只允许输入一条任务，不在本次执行。
- `manual/legacy_mock_smoke.py`：原smoke.py，使用假生成器/判官/Chat的历史替身脚本，并非真实生图测试。它仍有旧工具协议和临时目录逻辑，未在本次适配或执行；正式不联网验收以pytest为准。

从项目根目录使用模块形式执行手动脚本（例如`python -m tests.manual.inspect_parser_api --help`查看参数），不要因目录迁移自动运行真实检查。

## 公共测试数据

- `fakes.py`：基础假生成器、判官、解析器。
- `support.py`：配置与约束工厂、观察数据、轨迹数据、脚本化Chat和专用质量Chat。
- `conftest.py`：自动生效的pytest夹具；不再作为普通工厂函数的导入来源。

测试文件不互相导入。共享数据应由工厂函数新建，避免一个测试修改另一个测试的数据；特定故障或路径专用替身可留在当前测试中。

## 后续新增原则

1. 在对应功能子目录和文件添加回归，不按改进阶段另开混合文件。各目录的__init__.py确保使用明确包路径，公共导入仍为tests.support/tests.fakes。
2. 优先覆盖不同逻辑分支、真实出现的失败及接口连接；相似的单元与完整管线测试可同时保留。
3. 参数化覆盖有意义的输入差异，避免无实现分支依据的类别×格式全排列。
4. 删除或合并回归时写明保留在哪里，不以降低用例数为目标。
5. 真实图片模型复判不属于这些离线测试，另行安排单次单样本与API额度。
