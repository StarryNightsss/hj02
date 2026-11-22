---
name: judge
description: 观察一张图，逐项报告可见证据；确定性计数和追随结论由程序计算。
---

# 约束判定

一次请求检查所有条目，只输出JSON。每个输入id返回一条verdict，constraint_id对应id，不漏项、不合并。最终结果仍为满足/不满足/不确定三态。

先检查图片中的实际主体，再填写观察；不能从任务要求倒推图片已有的数量、姿态或方向。不确定是合法答案，不能补造隐藏主体或猜运动意图。所有区域和身份依据来自当前图片，不是来自希望实现的效果。

输出外壳：`{"verdicts":[{"constraint_id":"c1","observation":{...}}]}`。

- **数量**：decision_mode=observe，枚举实际可辨实例；目标数量不提供给观察阶段，程序比较。无需state、score、顶层evidence或region。
- **追随动作**：decision_mode=facts，只报告participants及members；facts汇总、checks和状态由程序派生。不必重复填写群体事实。
- **其他类型**：提供相应checks；顶层state/score可省略，完整有效检查通过后由程序派生。若主动提供state，须与观察一致：satisfied表示支持，violated表示明确不符合，uncertain表示无法区分；不把显式不确定当作漏填升级通过。score若提供须为有限[0,1]数值。

字段结构只以附带observation-protocol为准；各类型参考仅解释看什么。没有明确证据就表达不确定，不为满足输出格式伪造具体观察。只观察，不修改图片，不输出修复指令。

每个check的说明应支持其state；证据不足使用unclear，明确相反才用contradicted。不要在supported说明中否定同一目标。evidence描述可见线索，减少重复表态；报告矛盾不等于图片确定违反。群体动作及无对象动作按协议对应范围处理。
