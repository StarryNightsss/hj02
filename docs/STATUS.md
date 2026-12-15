# 当前状态

更新日期：2026-12-12。

## 当前实现

- 统一准备和运行入口；四种方法共用持久化冻结任务，不各自重新解析。
- 约束解析：四路 LLM 提取 + 确定性展开与兜底——
  count 强制展开 exact/exist 并在 objects 漏数词时从 prompt 恢复；
  attribute 校验原文有源与就近，并用闭词表补回 LLM 漏掉的词表属性（`attribute_fallback`）；
  spatial/action 保留原文核对，不支持的 action 介词丢弃而不让任务失败；
  pose 属性被同主语同义动作覆盖时丢弃（`pose_action_dedupe`）。
- 约束审计 `tools.audit_extraction.py`：对照数据集自带的 `vqa_list`，报告多生成/漏生成、
  数量偏差、属性值缺失和解析失败（`aligned=False` 时退出非 0）。
- 公共验证保留完整依赖上下文；公共请求重试避免嵌套放大。
- B1 不因后续判定失败丢失已有可靠候选；最终引用与验收统一保存。
- loop 的非法计划反馈携带合法组合；无效候选恢复可靠父图后有限继续。
- 观察记录定位非法框的字段和值，不猜测坐标系；原始响应继续保存。
- 实验汇总拒绝把不同约束或缺失协议的运行当作可控比较。
- Skill 目录按需加载，编辑模板参与真实指令构造；退役实现保存在本地 `tmp/retired/`。

上述内容通过离线回归验证。离线通过不能证明模型一定服从或真实图片质量提高。

## 当前实验输入

- seed 132：**dev 100 / test 200**（`config/config.yaml`）；`data/processed/dev.jsonl`（100 条）、
  `test.jsonl`（200 条）已纳入版本控制。
- 冻结任务集：`data/prepared/dev_s132_v1/`（dev 100 前 5 条，5/5 解析成功；含
  `tasks.jsonl`、`manifest.json`、`parse_traces.jsonl`），审计 aligned=True。
- 上一版 seed 7 的完整 dev-100 任务集 `data/prepared/dev_s7_100_v4/` 仍保留在仓库
  （审计 aligned=True：count 532/532、attribute 161/161、spatial 87/87、action 11/11），
  对应 seed 7 切分。

## 已有实验证据

- seed 132 五样本冒烟（dev 100 前 5 条，见 `docs/results/smoke_s132/README.md`）：
  rule 5/5、loop 5/5、b1 5/5、b0 1/5；rule 用 8 次图像请求最少。约束审计 aligned=True；
  图片与轨迹见 `docs/results/smoke_s132/outputs_s132.zip`。
- seed 7 五样本冒烟（旧 dev 20 切分，见 `docs/results/smoke_s7/README.md`）：
  loop 5/5、rule 4/5、b1 4/5、b0 4/5；loop 是唯一通过 9 约束难题 `ge2_0533` 的方法。
  注意：该冒烟使用的是旧的 dev 20 切分。
- 历史五样本测试（旧版本）：最终接受 3/5，初始接受 2/5，新增通过来自颜色修复；
  共 10 次图像请求、41 次模型请求。同批没有独立基线，不能据此声称优于 B1。
  见 [历史版本的测试摘要](https://github.com/StarryNightsss/hj02/blob/d41dc902cceae6730d8613a34d8dd6e80e859361/improve/round4/05-summary.json)。

## 后续验证

- 局部编辑在真实实验中尚未被触发（此前 18 次编辑均为整图），局部编辑效果尚无证据。
- 判官对同一空间关系的判定存在前后不一致（如接触伞面的考拉），需要证据留存与一致性检查。
- 退出恢复路径的轨迹记录、`observation_invalid` 处理和预检查默认策略待补。
- 人工复核自动接受及不确定样本，记录判官误判，避免只报告通过率。
- 使用新的 dev 100 / test 200 运行 B0/B1/rule/loop，分开报告准备成本与运行成本。

入口见 [README](../README.md)，实施边界见 [架构](ARCHITECTURE.md)，评测口径见 [实验协议](EXPERIMENTS.md)。
