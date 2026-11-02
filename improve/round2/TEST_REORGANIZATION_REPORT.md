# 不联网测试整理记录

日期：2026-11-02。范围：测试目录结构、公共工厂与重复回归整理。不属于2C实现，不修改生产逻辑，不运行真实样本或API。

## 整理结果

| 项目 | 整理前 | 整理后 |
|---|---|---|
| pytest展开用例 | 427 | 416 |
| 测试函数 | 330 | 328 |
| 阶段混合文件 | round1、phase2a、b1、bremaining、phase2c、round2a、round2b | 7个文件的144个保留函数迁入功能文件；2个重复检查合并 |
| 测试间共享数据 | 从conftest或其它test文件导入 | 28个公共工厂/替身集中在support.py，基础后端仍在fakes.py |
| 全套执行 | 先前427项通过 | 416项通过，3.87秒；耗时波动不作为优化效果 |

按功能拆分后文件数增加，但每个功能有固定入口，不再因新阶段持续增加混合文件。目标是可定位、可复用和可维护，不是追求最少文件或最少用例。

## 实际减少了什么

1. 合并`test_wrong_explicit_entity_binding_rejected`：其“名称与显式ID不匹配”的路径已由`test_entity_bindings.py::test_conflicting_or_unknown_id_cannot_create_pseudo_entity`的person/e2参数覆盖；新测试还检查不会新增伪实体。
2. 合并`test_genuine_gain_resets_route_but_regression_does_not`：由`test_target_progress.py`的历史突破/累计失败用例，以及other_regression参数用例覆盖；保留真实证据、策略隔离与退化不重置要求。
3. 实体类型×输出格式的16组全排列改为7组：同一实体对覆盖names、aliases、id_only、mixed四种格式，另外三类主体覆盖实际出错的aliases形式。保留全部格式和类别，减少9个没有独立类别分支依据的交叉组合。

以上合计减少11个展开用例。不是把旧失败改成通过，也没有删除此次实验暴露的实体伪注册、否定指令、存在性冲突、背景/分数伪收益或A→B→A停滞回归。

## 现在在哪里找

实体绑定看test_entity_bindings.py，观察协议看test_observations.py，历史收益看test_target_progress.py，选图看test_candidate_ranking.py，实际命令看test_editing.py，预算看test_execution.py，故障恢复看test_recovery.py。其余测试归入原有对应功能文件。

目录与运行命令见[tests/README.md](../../tests/README.md)。详细函数迁移见[TEST_REORGANIZATION_MAP.json](TEST_REORGANIZATION_MAP.json)。

## 保留验证

- 全套416项不联网测试通过，没有新API调用。
- 对328个保留测试函数比较AST：除共享辅助名称、导入路径及一项明确记录的参数矩阵调整外，断言与控制流保持一致。
- 对整理前后src/scripts/tools中的109个Python/技能文件作哈希比较，全部不变；原实验产物未移动或改写。
- 测试文件不再导入其它test模块或从conftest导入工厂；网络阻断夹具仍自动生效。
- 检查结果见[TEST_REORGANIZATION_RESULTS.txt](TEST_REORGANIZATION_RESULTS.txt)。历史报告中的347/385/427计数保留为当时事实。

## 累计工作与下一步

第一轮A/B建立受控执行、反馈和策略，C补齐评测与复现；第二轮2A修复实体/指令，2B修复观察语义与历史停滞。本次只整理这些回归的维护结构，没有新增生图能力或视觉质量证明。

下一步仍推荐2C/R04：在功能测试文件中补实例可定位、角色/朝向一致和必需/可选线索的离线回归，再另行安排一次、一个样本真实验证。不要为了恢复427这个数字补重复测试，也不因本次数字下降认为功能退化。
