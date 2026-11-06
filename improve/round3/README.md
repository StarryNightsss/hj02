> 最新测试：[18.md](18.md)，完整管线1生成+7编辑，预算耗尽未通过，选r2；判官内部矛盾使8/9不能直接作为质量增益。摘要：[18-summary.json](18-summary.json)。下一份19.md。

> 最新：[15.md](15.md)，新样本ge2_0442解析名称绑定失败，0次图像；O/P建议合批离线修复。摘要：[15-summary.json](15-summary.json)。下一份16.md。

> 最新：[14.md](14.md)，旧图计数及诊断正常，决策因图片base64进入文本而超长；未编辑。摘要：[14-summary.json](14-summary.json)。下一份15.md。

# 第三轮文档索引

最新实施：[17.md](17.md)，R3-P空间来源校验完成，620项离线通过；附件：[17-tests.txt](17-tests.txt)、[17-replay.json](17-replay.json)。下一份18.md。

最新实施：[16.md](16.md)，R3-O单复数统一，604项离线通过；R3-P待改。附件：[16-tests.txt](16-tests.txt)、[16-replay.json](16-replay.json)。下一份17.md。

最新实施：[13.md](13.md)，修复复用测试中的计数文字与动作姿态缺项；582项离线通过，真实编辑待验证。附件：[13-tests.txt](13-tests.txt)、[13-replay.json](13-replay.json)。下一份为15.md。

更新日期：2026-11-06。H/I/J/K代码及离线收尾完成，559项测试通过；真实编辑收益未验证。当前计划见[plan.md](plan.md)。

| 报告 | 内容 | 合并前编号 |
|---|---|---|
| [01.md](01.md) | 初批实现与离线验收 | 01 |
| [02.md](02.md) | 初批真实测试 | 02 |
| [03.md](03.md) | 冗余与实验分析 | 03 |
| [04.md](04.md) | 协议精简、真实测试、缺省状态修复 | 04、05、06 |
| [07.md](07.md) | 新样本ge2_0562真实测试 | 07 |
| [08.md](08.md) | H姿态属性与I诊断执行边界修复 | 08、09 |
| [10.md](10.md) | J拒绝后调整、K数量证据与离线收尾 | 10 |
| [11.md](11.md) | 新样本单次真实测试：初图11项通过，0次编辑 | 11 |

报告合并保留各次内容、计数和限制；附件沿用原报告编号，如06-tests.txt的说明在04.md中。编号不重排，下一份为13.md。旧05.md、06.md定位到04.md；旧09.md定位到08.md。

## 附件

- [01-replay.json](01-replay.json)
- [01-tests.txt](01-tests.txt)
- [02-summary.json](02-summary.json)
- [03-replay.json](03-replay.json)
- [04-audit.json](04-audit.json)
- [04-replay.json](04-replay.json)
- [04-tests.txt](04-tests.txt)
- [04-view.html](04-view.html)
- [05-summary.json](05-summary.json)
- [06-replay.json](06-replay.json)
- [06-tests.txt](06-tests.txt)
- [07-input-backup.json](07-input-backup.json)
- [07-summary.json](07-summary.json)
- [08-replay.json](08-replay.json)
- [08-tests.txt](08-tests.txt)
- [09-replay.json](09-replay.json)
- [09-tests.txt](09-tests.txt)
- [10-replay.json](10-replay.json)
- [10-tests.txt](10-tests.txt)

命名规则：报告为编号.md，计划为plan.md，附件为编号加用途；具体日期和样本写正文。

- [11-summary.json](11-summary.json)：本次真实测试摘要。

- [12.md](12.md)：单次复用旧图测试；计数文字重复/动作缺检查导致报告错误止损，未编辑。
- [12-summary.json](12-summary.json)：复用测试摘要及图片哈希核验。
