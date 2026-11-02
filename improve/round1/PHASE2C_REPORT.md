# 第二阶段C实施与收尾报告

日期：2026-11-02。范围：N10评测、N11约束与实体表达、N12复现与改写隔离。

## 修改位置及内容

| 问题细节 | 代码文件位置 | 本轮具体改进 |
|---|---|---|
| 失败任务被过滤，成功率分母偏小 | src/eval/metrics.py::aggregate / atomicity_buckets | 保留所有任务；输出n、valid_n、invalid_n、prompt_rate、valid_prompt_rate、failure_rate和execution_failure_n。前者为全任务成功率；failure_rate为无效最终判定占比，不与执行故障混为一谈 |
| 最终图片判定可能借用末轮；同URL多次判定有歧义 | metrics.py::resolve_final / final_verdicts | 明确round_id优先，核对图像、完整判定及保存的final_validation；旧数据只允许唯一URL匹配；异常返回明确原因，报告引用错误，不借用其它图成绩 |
| 效率随样本量变化；任务集合不一致仍比较 | src/eval/report.py::efficiency / build_report | 用成功率差除每任务平均调用成本；检查prompt ID、文本、重复任务、初图协议及复用图片哈希；不匹配时保留各自成绩但不输出增益效率 |
| 缺失和失败用量被算成精确零 | src/eval/cost.py；src/core/ledger.py、llm.py | 区分观察到的累计量与未知均值；真实LLM请求失败/缺少usage标记token_usage_complete=false；token效率留空，历史没有完整性声明也不冒充精确统计 |
| tuple外层冻结，但对象和嵌套参数可改 | src/data/constraints.py；src/agent/modules/parse.py | 冻结dataclass及嵌套dict/list；序列化导出独立可变副本，保留现有JSON接口 |
| 同类不同实体混淆，属性和角色容易串组 | src/data/entities.py；parser.py；expand.py；extract/objects/SKILL.md | 每prompt实体/群组ID、原文区分描述；后三路提取复用对象表。绑定错误/歧义显式失败；引用到遗漏实体标referent，数量未知，不编造count。维持四路请求，不增加解析调用 |
| 问题文本相同就合并不同参数；类型分布不能检验语义 | expand.py::dedupe；src/data/semantic.py；tests/parsecheck.py | 按实体、类型、角色及规范化参数去重；数量和单组属性冲突显式抛出。语义比较核对参数与绑定；parsecheck加main保护、单任务限制及可选expected JSON，不再自动调用API或声称类型一致即语义正确 |
| CLI生成器覆盖未反映到元数据，源码/数据难追溯 | src/core/provenance.py、rundir.py；scripts/runagent.py、runbaseline.py；tools/oneprompt.py | 实际provider/model与CLI覆盖；精确prompt IDs；配置、数据、源码、技能、requirements哈希及Python/依赖版本；密钥与URL认证信息脱敏，不读取.env内容做哈希 |
| 初图不同，无法区分修复贡献；历史URL会过期 | provenance.py::load_initial_trajectory；Harness.run；core/images.py；运行入口 | 显式复用历史首轮图及冻结约束，优先已保存本地图片；本地图编码/镜像支持离线验证。只允许单任务CLI复用；复用初图预留一个对照槽位但实际请求记0，预算和初图来源分别记录 |
| 自由改写可能改变目标，且贡献与修复混合 | src/agent/rewrite.py；harness.py；两份config | 默认rewrite_policy=original，跳过改写调用。guarded可记录候选，但仅执行词项/词序一致的大小写/空白变化，其余回退原文。记录候选、拒绝原因、实际初图提示；不把词汇锚点齐全当作角色语义正确 |

## 验证结果与效果边界

- 全套347项不联网测试通过，B收尾时为311项，本轮新增36项；网络连接由测试夹具阻断。
- 编译及diff检查结果见[PHASE2C_TEST_RESULTS.txt](PHASE2C_TEST_RESULTS.txt)。
- 原两次真实运行仅作保存结果的只读审计：[PHASE2C_OLD_RUN_AUDIT.json](PHASE2C_OLD_RUN_AUDIT.json)。两者最终引用有效，全任务成功率均0；没有重新判图或改写原轨迹。
- 证明了统计、冻结、绑定校验、参数溯源和复用机制的预期行为；不能证明真实解析准确率、生图质量或Agent总体优势。
- 新实体协议要求模型返回一致ID；遇同类歧义时宁可明确失败，真实服从程度尚待验证。
- 属性冲突检查按同组同属性不同值作保守处理；合法复合属性应由解析输出一个完整复合值或拆成不同实体组，不静默取其中之一。关系/动作的全部逻辑冲突并未实现通用定理证明。
- guarded不是通用同义改写校验器，其表达自由度有意受限；默认原文避免额外调用与改写贡献混入。
- 同图复用仅隔离初图及冻结目标，后续模型仍可能随机、API仍可能拒绝或超时；真实端点对本地图编码的支持需真实测试确认。
- 历史账本缺少用量完整性声明，不回填为“完整”；观察到的token总量仍可查阅，但相关精确效率不计算。

## 下一阶段推荐：一次、一个样本的真实验证

现在可以进入真实管线观察；本轮未执行，也不自动扩展测试。

建议先继续ge2_0616，使用data/processed/one.jsonl的一条记录，运行一次默认loop：图像请求上限8，质量复核关闭，rewrite_policy=original。

待执行命令（本报告没有执行）：

```powershell
.\.venv\Scripts\python.exe -m tools.oneprompt loop phase2c_ge2_0616
```

测试目标及观察点：

1. 解析能否产出完整且正确绑定的数量、属性、关系和动作角色；不能只数约束条数。
2. 判官能否输出有效观察，观察数量/实例证据与结论是否一致；不以“最终通过”掩盖明显错判。
3. 实际执行的details与冻结目标一致；连续无观测收益后是否换策略/父图或停止。
4. transitions的真实输入输出、预算、最终轮次、最终判定及保存图片是否一致。
5. 人工观察初图、最优候选和最终图的数量、关系、结构自然性；若仅背景饱和度/锐度改变，不能记作目标修复成功。

一次运行不等于一次API调用；允许预算内多轮修复，不自动重跑、运行基线、批量复判或开启质量额外请求。当前阶段先观察故障与收益来源，单个样本成功不能证明总体提升。

如后续专门隔离修复贡献，可另行选择--initial-trajectory复用历史首轮和冻结约束；这种修复专用实验不应直接与包含初图生成成本的完整管线混比。
