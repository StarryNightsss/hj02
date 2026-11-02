# 测试子目录与文件名整理

日期：2026-11-02。仅移动/重命名测试、整理文档，不修改生产逻辑，不增删测试场景，不调用API。

## 新结构

| 目录 | 内容 |
|---|---|
| tests/core/ | 错误分类、LLM客户端、账本、图像执行预算、运行目录、技能加载 |
| tests/data/ | 数据加载、约束解析/展开、深层冻结、实体绑定 |
| tests/verifier/ | 观察解析、严格验收、候选排序、质量复核、存疑复核、满足向量 |
| tests/agent/ | 实际编辑命令、模板、工具契约、诊断、规则策略、进展、工作区和模块接口 |
| tests/integration/ | 完整Harness、工具循环、异常恢复、生成基线 |
| tests/evaluation/ | 指标与报告、溯源与初图复用、改写隔离 |
| tests/manual/ | 显式运行的手动脚本，不纳入默认pytest收集 |

conftest.py、support.py、fakes.py留在根目录，确保所有子目录共享网络阻断和替身；新增包标记__init__.py，导入仍使用tests.support/tests.fakes。

## 主要重命名

- test_eval.py → evaluation/test_metrics_and_reports.py。
- test_provenance.py → evaluation/test_run_provenance.py。
- test_parser.py / test_expand.py / test_loader.py → data/test_constraint_parser.py / test_constraint_expansion.py / test_dataset_loader.py。
- test_observations.py → verifier/test_observation_parser.py。
- test_editing.py / test_instructions.py → agent/test_edit_commands.py / test_instruction_templates.py。
- test_harness.py / test_loop.py / test_recovery.py → integration/test_agent_harness.py / test_agent_loop.py / test_failure_recovery.py。
- test_execution.py → core/test_image_execution.py。
- 原test_core.py混放错误、账本、工具契约，分别归入core/test_errors.py、core/test_ledger.py、agent/test_tool_contracts.py。迁入账本的一项同名函数改为test_ledger_mixed_exec_and_llm_counts，防止同文件函数重名覆盖。

全部映射见[TEST_DIRECTORY_MAP.json](TEST_DIRECTORY_MAP.json)。历史阶段报告中的旧路径保留为当时记录，不代表当前目录。

## 手动脚本核对

原smoke.py实际使用假后端，已改名manual/legacy_mock_smoke.py，不能当作真实API测试；原parsecheck.py改为manual/inspect_parser_api.py，明确其显式执行会调用解析API。

本次仅移动这两个脚本，未执行，也未修改其行为。旧替身冒烟仍有历史工具协议与临时目录逻辑，不能代替当前pytest回归。

## 验证

- 整理前后均416个展开用例、328个测试函数，没有减少场景。
- 全套416项通过，3.51秒；每个保留测试函数正文和参数装饰器均作AST一致性比较，仅一项函数名称为避免重名而调整。
- src/scripts/tools的109个Python/技能文件哈希与整理前一致；没有移动或改写真实运行产物。
- 网络阻断仍由根tests/conftest.py自动作用到所有子目录；没有运行手动脚本或API。
- 编译、分目录收集及文档检查见[TEST_DIRECTORY_RESULTS.txt](TEST_DIRECTORY_RESULTS.txt)。

运行方法和按功能查找见[tests/README.md](../../tests/README.md)。下一步仍是2C/R04的离线协议改进，测试应放入现有功能子目录，不新建阶段混合文件。
