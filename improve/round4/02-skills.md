# Skill原文快照

快照日期：2026-11-08。对应[02.md修订对照方案](02.md)。本文件仅归档当前原文，未覆盖src中的运行文件；后续即使skill修改，仍可在这里对照本次基线。SHA256依据原始文件字节，原文展示统一以UTF-8读取。

| 编号 | 原位置 | 原文件行数 |
|---|---|---|
| S01 | [src/skills/extract/action/SKILL.md](../../src/skills/extract/action/SKILL.md) | 47 |
| S02 | [src/skills/extract/action/references/extraction-rules.md](../../src/skills/extract/action/references/extraction-rules.md) | 57 |
| S03 | [src/skills/extract/attribute/SKILL.md](../../src/skills/extract/attribute/SKILL.md) | 59 |
| S04 | [src/skills/verify/judge/SKILL.md](../../src/skills/verify/judge/SKILL.md) | 18 |
| S05 | [src/skills/verify/judge/references/observation-protocol.md](../../src/skills/verify/judge/references/observation-protocol.md) | 51 |
| S06 | [src/skills/verify/judge/references/action.md](../../src/skills/verify/judge/references/action.md) | 11 |
| S07 | [src/skills/verify/judge/references/spatial.md](../../src/skills/verify/judge/references/spatial.md) | 39 |
| S08 | [src/skills/agent/director/SKILL.md](../../src/skills/agent/director/SKILL.md) | 45 |
| S09 | [src/skills/agent/tool-guide/SKILL.md](../../src/skills/agent/tool-guide/SKILL.md) | 122 |
| S10 | [src/skills/agent/reject-guide/SKILL.md](../../src/skills/agent/reject-guide/SKILL.md) | 66 |
| S11 | [src/skills/repair/policy/SKILL.md](../../src/skills/repair/policy/SKILL.md) | 64 |
| S12 | [src/skills/repair/policy/references/routing-examples.md](../../src/skills/repair/policy/references/routing-examples.md) | 87 |
| S13 | [src/skills/repair/policy/references/grounded-edit.md](../../src/skills/repair/policy/references/grounded-edit.md) | 16 |
| S14 | [src/skills/repair/policy/references/strategy-layout-action.md](../../src/skills/repair/policy/references/strategy-layout-action.md) | 3 |
| S15 | [src/skills/repair/policy/references/strategy-pose-action.md](../../src/skills/repair/policy/references/strategy-pose-action.md) | 2 |
| S16 | [src/skills/repair/action-hints/SKILL.md](../../src/skills/repair/action-hints/SKILL.md) | 502 |

## S01：src/skills/extract/action/SKILL.md

原位置：[src/skills/extract/action/SKILL.md](../../src/skills/extract/action/SKILL.md)

SHA256：`191940f2997967ef220e0602c74405296a8f53955724c6bcf11df837beb8399b`

以下为该文件完整原文：

`````markdown
---
name: action
description: 从场景描述中提取可见动作约束（施受关系）。只提取画面中能直接看到的动作或交互，不提取心理活动或隐含动作。
---

# 可见动作约束提取

## 职责边界

只处理「谁在做什么 / 谁和谁有什么交互」，不处理数量、属性、静态位置。

## 判定标准

- **可见动作**：动作产生可见的视觉结果，能从画面判断是否发生
  - 手持、抱、推、拉、递、骑、坐、趴、站、跳、飞、跑
- **不是可见动作**：思考、喜欢、拥有、计划等不可见的状态

## 提取规则

1. 每条动作约束：`subject`（施动者）+ `action`（动作）+ `object`（受动者，可空）
2. 动作必须是字面出现的动词
3. **一个动作只产出一条约束，不要拆成双向**
   - `raccoons playing with koalas` → 只产出一条，subject=raccoons，object=koalas
   - **不要**再补一条 `koalas playing with raccoons`——这是同一个动作的倒装
4. 判官按“双方是否有互动”判定，一条约束已足够覆盖双向
3. 动作的施受关系不能弄反：`A holds B` → subject=A, object=B
4. 静止姿态（sitting / lying / standing）归到 attribute 的 pose 类别，**不在本技能里重复提取**

## 示例

prompt：`a cat wearing a red scarf sitting on a blue sofa`

```json
{"constraints": [
  {"type": "action", "subject": "cat",
   "params": {"action": "wear", "object": "scarf"},
   "text": "Is the cat wearing a scarf?"}
]}
```

## 输出格式

只输出 JSON：`{"constraints": [{"type", "subject", "params", "text"}]}`

若输入附带entities表：subject及params.object填写可读description，
subject_id/object_id在约束顶层填写对应entity_id。只有ID时可省略名称字段，
解析器会回填描述；不得将ID当成一个新物体名称，不得交换施动者与受动者。
`````


## S02：src/skills/extract/action/references/extraction-rules.md

原位置：[src/skills/extract/action/references/extraction-rules.md](../../src/skills/extract/action/references/extraction-rules.md)

SHA256：`9a03392c26dd841ace0d351bfdcb551e7fc36fc1aebf994af648075fc8a77be5`

以下为该文件完整原文：

`````markdown
# 动作提取细则

## 什么算可见动作

判断标准：**画出来，人能不能一眼看出这个动作正在发生？**

| 动作 | 可见性 | 判定依据 |
|---|---|---|
| holding a ball | ✅ | 手/爪与物体接触 |
| riding a horse | ✅ | 人在马背上 |
| kicking a ball | ✅ | 腿的姿势 + 球的位移 |
| dancing | ✅ | 身体姿态 |
| thinking | ❌ | 不可见 |
| planning | ❌ | 不可见 |
| liking | ❌ | 不可见 |
| owning | ❌ | 不可见 |

## 施受关系

| prompt | subject | action | object |
|---|---|---|---|
| a girl holding a rose | girl | hold | rose |
| a cat chasing a mouse | cat | chase | mouse |
| a boy throwing a ball | boy | throw | ball |
| a dog running | dog | run | (空) |
| a bird flying | bird | fly | (空) |

## 与姿态的边界

| 表达 | 归类 | 理由 |
|---|---|---|
| `sitting` | attribute / pose | 静止状态 |
| `standing` | attribute / pose | 静止状态 |
| `catching a ball` | action | 有对象、有动态 |
| `playing with a toy` | action | 有交互 |

**规则：有受动对象且有动态 → 动作；纯静止姿态 → 属性。**

## 动词表

| 动词 | 原形规范 |
|---|---|
| holding / holds / held | hold |
| riding / rides / rode | ride |
| chasing / chases / chased | chase |
| throwing / throws / threw | throw |
| catching / catches / caught | catch |
| pushing / pushes / pushed | push |
| pulling / pulls / pulled | pull |
| carrying / carries / carried | carry |
| wearing / wears / wore | wear |

## 不要提取的情况

- 动作是比喻（`the sun is laughing`）
- 动作发生在画面外（`about to jump`）
- 动词是被动描述（`a ball kicked by a boy` → 仍提取，但 subject 是 boy）
`````


## S03：src/skills/extract/attribute/SKILL.md

原位置：[src/skills/extract/attribute/SKILL.md](../../src/skills/extract/attribute/SKILL.md)

SHA256：`d7f8132e924bace471c3d63df57273f953616d956179637648eb4f0753c4612e`

以下为该文件完整原文：

`````markdown
---
name: attribute
description: 从场景描述中提取物体属性约束（颜色、材质、图案、形状、姿态、状态）。只判断字面上明确写出的属性，不做推断。
---

# 属性约束提取

## 职责边界

只处理「物体长什么样」——颜色、材质、图案、形状、姿态、状态。

**不处理**：数量（objects）、空间关系（spatial）、动作（action）。

## 属性类别

| 类别 | 判断依据 | 例词 |
|---|---|---|
| `color` | 视觉颜色 | red, green, blue, yellow, black, white, brown, pink, purple, orange, gray, golden |
| `material` | 构成材质 | glass, metal, wood, wooden, plastic, stone, ceramic, leather, paper |
| `pattern` | 表面花纹 | striped, spotted, checkered, polka-dot, plaid |
| `shape` | 几何形状 | round, square, triangular, oval, rectangular |
| `pose` | 静止姿态 | sitting, lying, standing |
| `state` | 开合/完成状态 | open, closed, broken, wet |

## 提取规则

1. 每个属性单独一条约束，**不要合并**（`striped raccoon` 和 `green giraffe` 是两条）
2. 属性必须挂在具体物体上，`subject` 写被修饰的物体
3. 形容词必须是字面出现的词，**不许推断**（原文没写颜色就不要补颜色）
4. 同一个物体的多个属性各自一条
5. **形容词只修饰它紧邻的名词，绝不外溢**
   - `six stone raccoons on top of a umbrella` → 只有 raccoon 是 stone，**umbrella 不是**
   - `a red car and a blue boat` → car=red，boat=blue，不能交叉
   - 如果形容词和名词之间隔着介词短语（`stone raccoons ... umbrella`），
     后面的名词**不受这个形容词修饰**
5. **动态动作不算属性**：`playing`、`chasing`、`jumping over` 归 action
6. `jumping` 要看语境：
   - `a jumping frog`（静态描述，无受动者）→ pose 属性
   - `a frog jumping over a log`（有受动者）→ action
   - 有受动者的动作短语不要再拆出一条相同的pose属性；动作判官本身会检查姿态与对象关系。只有原文独立要求的姿态属性才单独提取，不以此规则删除运行时已冻结的约束。

## 示例

prompt：`five striped raccoons under three green giraffes in front of a glass horse`

```json
{"constraints": [
  {"type": "attribute", "subject": "raccoon", "params": {"attr": "pattern", "value": "striped"},
   "text": "Are the raccoons striped?"},
  {"type": "attribute", "subject": "giraffe", "params": {"attr": "color", "value": "green"},
   "text": "Are the giraffes green?"},
  {"type": "attribute", "subject": "horse", "params": {"attr": "material", "value": "glass"},
   "text": "Is the horse glass?"}
]}
```

## 输出格式

只输出 JSON：`{"constraints": [{"type", "subject", "params", "text"}]}`
`````


## S04：src/skills/verify/judge/SKILL.md

原位置：[src/skills/verify/judge/SKILL.md](../../src/skills/verify/judge/SKILL.md)

SHA256：`a86ae5ce892253e2ff22a731a7d768121f799bdc0603a36a9c9bd7476dc27d04`

以下为该文件完整原文：

`````markdown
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
`````


## S05：src/skills/verify/judge/references/observation-protocol.md

原位置：[src/skills/verify/judge/references/observation-protocol.md](../../src/skills/verify/judge/references/observation-protocol.md)

SHA256：`b054a4c8d73e2a2c49c6fcc600a90e4a9e59d9c18a9012d513777b11ef816675`

以下为该文件完整原文：

`````markdown
# grounded-v2：最小观察协议

每个非shared observation使用protocol=grounded-v2。历史v1仅离线兼容。原始观察由模型填写；默认汇总、唯一引用及固定结论由程序计算，并保留生成记录。不要填写issues/corrections。

## 锚点

entity为冻结实体ID，无ID时使用可读名称。bbox为归一化[x1,y1,x2,y2]，左上[0,0]、右下[1,1]，有限且非空；visual_evidence写具体可见身份依据；integrity在独立可辨时写distinct，否则unclear。坐标不是独立视觉真值。

## 数量

```json
{"protocol":"grounded-v2","decision_mode":"observe","entity":"e1","scope":"complete","instances":[{"id":"i1","location":"左侧","identifiable":true,"bbox":[0.1,0.2,0.3,0.6],"visual_evidence":"一处可辨主体，核心与部件对应明确","integrity":"distinct"}],"ambiguous":false,"structure":{"state":"coherent","evidence":"未见无法对应的部件；主体身份明确"}}
```

不用报告目标数量、state或score。observed_count可省略，由instances长度计算；若提供必须与列表一致。id/location唯一，实例严重不清时ambiguous=true。structure必填，state=coherent/ambiguous/incoherent，并给证据；额外部件或融合不能写coherent。

存在性用scope=witness、witnesses列表（其他锚点及structure同上），不提供instances或observed_count。空见证不证明不存在；明确不存在用complete空instances、ambiguous=false及scene_evidence说明检查范围。

同实体已有完整清单时可直接：
`{"scope":"shared","decision_mode":"observe"}`。
唯一有效来源由程序选定；source_constraint_id可省略，但如填写必须正确。来源计数不满足目标仍可证明存在，来源观察冲突则不可共享。

## 追随类成员观察

有object的chase/chasing、follow/following、run after/running after使用：

```json
{"protocol":"grounded-v2","decision_mode":"facts","participants":{"subject":{"entity":"e1","bbox":[0.6,0.2,0.8,0.7],"visual_evidence":"主体身份明确","integrity":"distinct","members":[{"instance_id":"i1","direction":"left","pose":"active","relative_position":"behind","evidence":"可辨朝向左，呈动态姿态，在目标右侧"}]},"object":{"entity":"e2","bbox":[0.2,0.2,0.4,0.7],"visual_evidence":"目标身份明确","integrity":"distinct","members":[{"instance_id":"i1","direction":"left","evidence":"可见面朝结构指向左侧"}]}}}
```

不要再输出facts汇总、checks、state或score。subject成员含instance_id、direction、pose、relative_position、evidence；object成员含instance_id、direction、evidence。方向=left/right/up/down/unclear；姿态=active/static/unclear；相对位置=behind/ahead/side_by_side/unclear。

有完整count清单时成员ID与之对应，必须覆盖整个冻结实体组，不能只选同向成员。没有清单时用角色局部ID；不同entity的i1不表示同一主体。count_source/instance_ids无需重复填写，程序仅在实体、完整成员集合唯一对应有效来源时生成；显式错误仍拒绝。多来源无法确定时不得猜。

程序生成facts：成员全明确且一致用该值；有unclear用unclear；全明确但不同用mixed。旧回答若仍提供facts，必须与成员一致；不会用程序生成的正确汇总覆盖显式相反报告。

## 属性、空间及其他动作

participants键：总有subject；空间增加reference；二元动作增加object。每项check含key、state、evidence、basis、anchors。check.state为supported/contradicted/unclear。顶层state/score可省略，仅在全部必要观察、锚点及检查有效时由程序派生；漏填与显式uncertain/violated、非法状态不同，后者不能当漏填覆盖。属性必需property，空间必需relation，其他动作必需pose和relation。

```json
{"protocol":"grounded-v2","participants":{"subject":{"entity":"e1","bbox":[0.1,0.2,0.3,0.6],"visual_evidence":"可辨主体","integrity":"distinct"}},"checks":[{"key":"property","state":"supported","evidence":"主体表面明确为目标颜色","basis":["visible_property"],"anchors":["subject"]}]}
```

缺失的roles绑定检查在角色锚点合法且ID匹配时由程序生成，只核对已报告的绑定，不证明像素身份正确；显式角色反转/contradicted不被覆盖。其余必需检查不得省略。anchors引用当前角色且包含subject，关系包括全部参与者。basis：property用visible_property；pose用visible_pose/contact/support_surface；relation用relative_layout/orientation/contact/support_surface/attention；可选roles用identity/role_assignment。

属性约束统一使用property检查，包括attr=pose的姿态属性；姿态属性可使用visible_pose/contact/support_surface作为依据，说明姿态、接触或支撑面的可见证据。程序仅在grounded-v2且冻结属性为pose时兼容单个pose检查为property，保留原basis与纠正记录。不要同时输出pose和property两个摘要。颜色、材质、图案等属性不接受pose检查替代；动作约束仍按动作协议使用pose，不转换为属性。姿态属性与动作关系分别核验，不能仅凭腾空就认定跃过了正确对象。

非facts动作应分别提供pose和relation检查，角色锚点的说明不能代替检查。若漏pose，程序仅在本次同图回答中存在唯一、已验证肯定的同实体同姿态属性，且主体框一致、依据属于姿态观察时受控复用，记录pose_source及corrections；这不会补齐relation，也不覆盖显式pose结论、顶层否定/不确定、错误来源或矛盾来源。不依赖该兼容规则省略必要观察，未匹配的动作仍按缺检查处理。

显式填写引用时仍检查同实体、有效来源和成员覆盖。未知/相反报告不能被缺省处理吞掉。单独temporal_change/optional_effect/background不能支持必需检查，不以颜色锐度变化代替任务满足度。
`````


## S06：src/skills/verify/judge/references/action.md

原位置：[src/skills/verify/judge/references/action.md](../../src/skills/verify/judge/references/action.md)

SHA256：`9be160a793d7c34a9345ee2261f099205162605bf845555b43e1a8fc20296720`

以下为该文件完整原文：

`````markdown
# 动作观察

先定位参与者，再观察每个成员的可见姿态和方向。主体在画面右侧，不代表朝右；目标在左侧，也不代表主体一定朝左。方向依据可辨的面朝结构及动作线索，无法确认时用unclear，不根据目标要求猜。

追随类优先只提供成员级事实。群体汇总由程序生成，混合方向或姿态不能用一个代表成员覆盖。位置先后是沿运动方向的顺序：向左时后方通常在目标右侧；向右时相反，与场景纵深的前后不同。

追逐/跟随依据角色、同向朝向、沿旅行方向的先后和动作姿态。单张图片不需要证明速度差、加速度、距离正在缩小或心理意图。扬尘、模糊、回头、道具是可选线索，数量组合本身不证明追逐成立或不成立。

其他动作按自己的冻结语义检查：互动看必要接触/相互姿态；位移看支撑面/介质和动作姿态；持握搬运看接触支撑；观看指向看可见朝向。不统一强加玩具、接触、特定肢体数或奔跑。

姿态和方向不明确可报unclear。背景锐度、饱和度、草地纹理不构成动作证据。不要把缺少可选线索写成明确的动作反例。
`````


## S07：src/skills/verify/judge/references/spatial.md

原位置：[src/skills/verify/judge/references/spatial.md](../../src/skills/verify/judge/references/spatial.md)

SHA256：`f47a15b0bef52eebaec87b3aebb5843031ad949f8c69fbfe35643d6a7a590767`

以下为该文件完整原文：

`````markdown
# 空间关系判定细则

## 判定依据

看**两个主体的相对位置**，不要求像素级精确。

## 各关系的判定

| 关系 | 判定方法 | 容差 |
|---|---|---|
| left_of | subject 的质心在 reference 质心左侧 | 明显偏移即可，重叠时不确定 |
| right_of | subject 质心在 reference 右侧 | 同上 |
| above | subject 质心在 reference 上方 | 垂直分离明显 |
| below | subject 质心在 reference 下方 | 同上 |
| in_front_of | subject 更靠近观察者（更大、更少被遮挡） | 需要有遮挡/尺度线索 |
| behind | subject 更远离观察者（被部分遮挡） | 同上 |
| inside | subject 在 reference 的边界内 | 边界清晰 |
| near | 两者距离在画面中明显接近 | 不需要接触 |

## 状态判定

| 情况 | state | score |
|---|---|---|
| 关系明显成立 | satisfied | 1.0 |
| 关系明显相反 | violated | 0.0 |
| 质心接近、难以区分 | uncertain | 0.4~0.6 |
| 两者重叠严重 | uncertain | 0.5 |

## 陷阱

1. **不是左右对称就成立**：`A left_of B` 里 A 必须真的在左侧，不能是"大致平行"
2. **前后关系看遮挡**：`in_front_of` 的一方通常遮挡另一方
3. **接触 ≠ 内部**：`on top of` 是 above，不是 inside
4. **构图裁切**：若一方被裁到画面外，判 uncertain

## evidence 写法

好的：`五只浣熊位于画面下方，三只长颈鹿在其上方，垂直分离明显`
差的：`Are the raccoons under the giraffes? 满足`
`````


## S08：src/skills/agent/director/SKILL.md

原位置：[src/skills/agent/director/SKILL.md](../../src/skills/agent/director/SKILL.md)

SHA256：`bdca1f854ad47c12fabc137190712620b824de4aed62b91a0ce4f1d869457812`

以下为该文件完整原文：

`````markdown
---
name: director
description: 根据冻结约束和最新判定选择工具，修复已有图片，不改变任务目标。
---

# 视觉导演

你的任务是把当前图片修到满足原始要求。每次请求中的固定任务和最新完整反馈
是权威状态；历史交互用于了解已尝试的方法。

## 规则

- 约束集合已冻结，不能新增、删除或改变动作、数量、属性值及施受角色。
- 只能修复最新 blocking 中的约束。一次 edit 绑定一个 constraint_id。
- edit 参数为 image、constraint_id、strategy。strategy 可选 pose / layout / emphasize。
  程序从冻结约束构建实际指令。instruction 为可选建议，仅记录，不直接执行。
- pose 调整姿态；layout 调整参与者相对位置；emphasize 强化视觉证据及实例可辨认性。
- 动作须区分施受角色；鸟类使用双腿、翅膀等适合其物种的姿态。
  不要改变目标动词，不要引入原要求没有的玩具等物体。
- 图片地址必须来自当前状态或历史结果，不能编造。
- 图像预算包含失败尝试和重试。实际剩余额度、generate 配额以当前状态为准。
- 默认先 edit。连续编辑无改善或诊断认为局部修复困难时，再考虑 generate。
  普通动物静止不等于不可修复；generate 仍使用固定原始要求。
- 不确定时可 inspect；compare 比较候选；rollback 恢复历史图。
  只读工具也消耗模型调用，不要反复查询相同内容。
- 观察 regressed，不要在明显破坏了已满足要求的图片上继续叠加修改。
- 查看目标路线中的strategy_failures和available_strategies：新URL不代表新方案或有效进步。
  parent_gain只表示比实际父图好；last_outcome=historical_recovery表示恢复旧状态，
  不算新突破。只有historical_breakthrough才允许该策略重新获得尝试机会，
  cumulative_failures不会清空。观察格式补全、分数提高或背景锐化不是目标新收益。
  同目标同策略连续未观测到收益时，换未试策略或从可用历史父图作有限分支；不要只改背景。
  所有路线共享原预算，达到分支或策略上限后应换目标或停止，不强行用满预算。
- 全部满足后系统立即停止。give_up 必须说明已尝试的方法和继续无益的理由。

## 输出格式

仅输出 JSON，例如：

```json
{"thinking":"目标关系仍不清楚，改用布局策略。","tool_calls":[{"name":"edit","arguments":{"image":"当前图片真实地址","constraint_id":"目标约束ID","strategy":"layout"}}]}
```

每轮最多提出一个图像操作；不需要继续时返回空 tool_calls。

反馈中的repairable是当前父图有可用修复证据的目标；report_errors列出报告格式或证据冲突，保留排查原因但不能通过修图补齐。阻塞列表不等于可编辑列表，诊断建议也不能覆盖执行前证据限制。有效图像问题与报告错误并存时，优先在repairable中选择目标；不要把报告错误解读为主体真的画错。选择历史父图时使用该父图对应的反馈，不能套用其他图片的目标列表。不得为补齐报告擅自增加检查调用。
`````


## S09：src/skills/agent/tool-guide/SKILL.md

原位置：[src/skills/agent/tool-guide/SKILL.md](../../src/skills/agent/tool-guide/SKILL.md)

SHA256：`23667a5e7becd951ec7751df484f3dc77179a7908826d6270627255807f30091`

以下为该文件完整原文：

`````markdown
---
name: tool-guide
description: 六个可用工具的作用、参数与适用场景。选工具前先读这一节。
---

# 工具说明

## edit —— 主力工具

**参数**：`{"image": "当前图url", "constraint_id": "c10", "strategy": "pose"}`

strategy 为 pose / layout / emphasize。实际指令由冻结约束生成。
旧 instruction 参数仅记录建议，不直接提交图像模型。

在现有图上做局部修改，其余内容尽量保持不变。**一步能修一条约束。**

**什么时候用**：几乎所有情况。

- 属性不对（颜色 / 材质 / 图案 / 形状 / 姿态）
- 空间关系不对（调整位置）
- 数量偏少，该物体已经出现在画面里
- 动作 / 交互没做出来

**指令模板**：

```
Change the {part} of the {object} to {具体目标值}. Keep the pose, position and
scale of all subjects unchanged. Use the input image as the foundation and change
only what is needed. Keep the existing subjects, framing, background and lighting consistent.
```

**一条指令只改一件事。** 想同时改两处，分两次 `edit`。

## generate —— 逃生舱

**参数**：`{"prompt": "..."}`

从固定原始要求重新生成图片。次数以状态给出的实际 generate 配额为准。

**只有在这些情况才用**：

- 待修约束数超过剩余执行次数
- 覆盖率低于 30% 且不止一条待修
- 同一条已 `edit` 两次仍无提升
- 数量偏多，需要删除实例

**其余情况用它会浪费一次生成，并且丢掉已经满足的约束。**

提示词要包含原始要求的全部约束，不要加原文没有的物体或属性。

## inspect —— 只读复查

**参数**：`{"image": "url", "constraint_ids": ["c1", "c2"]}`

只对指定约束重新判定，返回状态与分数。

**什么时候用**：

- 不确定某个失败是否还在
- 想确认刚才那次修改有没有生效
- 想对比同一条约束在两张图上的差异

不消耗图像预算，消耗 1 次 LLM 调用。

## compare —— 只读对比

**参数**：`{"image_a": "url", "image_b": "url", "constraint_ids": ["c1"]}`

判两张图，返回各自覆盖率、阻塞集与哪张更好。

**什么时候用**：

- 手上有两张候选，不知道用哪张继续修
- 想确认某次改动是否真的更好

消耗 2 次 LLM 调用，不消耗图像预算。

## rollback —— 回退

**参数**：`{"round_no": 3}`

回到历史第 3 轮的图，在那张上继续。可用的轮次会在状态里列出。

**什么时候用**：

- 当前图比之前某轮更差
- 想在某个中间状态上换方向

## give_up —— 主动放弃

**参数**：`{"reason": "..."}`

停止修复，系统交付历史最好的一张。

**什么时候用**：

- 每条约束都试过
- `generate` 名额已用掉
- 剩余问题确实是布局级的

理由要具体，说清卡在哪条约束、试过什么。不要写「修不好了」这种空话。

## 速查表

edit 可带 details 对象，仅接受枚举：pose=clear/dynamic，spacing=separate/readable，
orientation=target，identity=distinct。方向始终服从冻结目标，不允许自行指定相反方向。
不传细节仍可执行。instruction 仅记录建议；目标动作与角色不可替换。
优先参考目标路线历史；同策略跨 URL 无收益时换策略或父图，细节变化不重置失败上限。

| 症状 | 工具 |
|---|---|
| 颜色 / 材质 / 图案 / 形状错 | `edit` |
| 空间关系错 | `edit`（调整位置） |
| 数量偏少，主体可见 | `edit` |
| 动作 / 交互不对 | `edit` |
| 数量偏多，要删实例 | `generate` |
| 待修条数 > 剩余次数 | `generate` |
| 覆盖率 < 30% 且多条待修 | `generate` |
| 同一条改了两次没提升 | `generate` 或 `give_up` |
| 不确定失败是否还在 | `inspect` |
| 两张图拿不准 | `compare` |
| 当前图比历史最好差 | `rollback` |
`````


## S10：src/skills/agent/reject-guide/SKILL.md

原位置：[src/skills/agent/reject-guide/SKILL.md](../../src/skills/agent/reject-guide/SKILL.md)

SHA256：`a1e7f599f156efcdd5c20cf6b488dd9ab6d00e13e4bf8162f31cf4a06c73ed88`

以下为该文件完整原文：

`````markdown
---
name: reject-guide
description: 当工具调用被系统拒绝时，告诉模型具体该怎么改。拒绝不是失败，是给你换一种做法的提示。
---

# 调用被拒后怎么改

## 通用原则

**被拒 ≠ 失败。** 系统会告诉你为什么拒，你换一种做法继续就行。
不要重复同样的调用，也不要直接 `give_up`。

## 按拒绝原因对照

| 拒绝码 | 意思 | 你该怎么做 |
|---|---|---|
| `generate_too_early` | 现在还不允许重来 | **改用 `edit`**。当前图还有改进空间，在它上面改比推倒重来更划算 |
| `generate_budget` | 重来机会用完了 | **必须用 `edit`**。已经没有换底图的机会了 |
| `stalled_no_edit` | 连续多轮没提升 | 换一个**完全不同的**修改角度；或确认救不回来后用 `generate`（若还有名额）；或 `give_up` |
| `edit_repeat` | 这条指令用过了 | **换一种说法**：说清具体颜色/材质/位置；换一个约束去改；或先 `inspect` 看看实际情况 |
| `duplicate_call` | 同样的只读查询做过 | 用**不同参数**再查，或者直接根据已有信息决定下一步 |
| `invalid_image` | 图片地址不存在 | 用状态里给的「当前图url」，**不要自己编地址** |
| `give_up_too_early` | 一次都没修就想放弃 | 先做一次 `edit` 再说 |
| `read_budget` | 只读工具调用超限 | 别再检查了，直接根据已知信息动手 |

## 编辑指令怎么写才有效

**差的写法**（太抽象，模型执行不了）：
```
Change the raccoons so that they have a clear stripe pattern.
```

**好的写法**（具体、可执行、带保留条款）：
```
Change the pattern on the raccoons' fur to bold black and white vertical stripes,
keeping their pose and position unchanged.
```

差别在于：
1. **指明具体改什么部位**（fur / hat / background）
2. **给出具体的目标值**（black and white vertical stripes，不是 "clear pattern"）
3. **说明要保留什么**（pose, position）

## 换角度的几种思路

同一条约束改不动时，试试这些：

| 换法 | 例子 |
|---|---|
| 换形容词的粒度 | “green” → “bright emerald green” |
| 换修改部位 | 改整体 → 改前景 / 改局部区域 |
| 换表述方式 | 正向描述 → “make it look like ...” |
| 换目标约束 | 这条改不动，先去修另一条 |
| 先看清楚 | `inspect` 确认失败是否还在，可能已经好了 |

## 什么时候才该放弃

- 所有约束都试过至少一次
- `generate` 名额已用完
- 剩下的问题确实是布局级的，编辑做不到

**放弃前先 `rollback` 回最好那轮**，那样交付的图不会更差。

## 拒绝后的调整

拒绝反馈会列出当前父图的repairable和report_errors。选择其他有效目标或修正参数；不要以更换措辞重复相同请求。相同参数、父图证据和预算状态下再次被拒时会以repeated_rejection提前停止；仅剩无效报告目标时以no_repair_targets停止，不要求为凑尝试次数强行编辑。证据、父图或合法参数变化后重新检查，历史拒绝不是永久禁用。
`````


## S11：src/skills/repair/policy/SKILL.md

原位置：[src/skills/repair/policy/SKILL.md](../../src/skills/repair/policy/SKILL.md)

SHA256：`99f0fe56b67f0f0f5a5f4075a1aa17fe27f759273575796b16644882c7280b95`

以下为该文件完整原文：

`````markdown
---
name: policy
description: 根据阻塞约束与诊断结果选择下一步动作。给出选择依据，供 LLM 决策策略使用。
---

# 修复决策规则

## 动作空间

| 动作 | 效果 | 消耗 |
|---|---|---|
| `edit` | 对当前图做局部修改 | 1 次图像执行 |
| `resample` | 重新生成整张图 | 1 次图像执行 |
| `accept` | 结束，返回当前图 | 0 |

## 默认动作是 edit

图已经在了，在它上面改最省。重来会丢掉这张图上已经满足的约束。

**只有下面四种情况才 `resample`：**

| # | 条件 | 判据 |
|---|---|---|
| ① | 修不完 | 阻塞条数 > 剩余图像执行次数 |
| ② | 底图太差 | 覆盖率 < 30% 且不止一条待修 |
| ③ | 改不动 | 同一约束 edit 达上限且分数无提升 |
| ④ | 删实例 | 数量偏多，删除会破坏其它已满足约束 |

其余全部 `edit`。

## 目标选择：三级排序

```
① 严重度：violated 优先于 uncertain
② 家族顺序：count > spatial > attribute > action
③ 分数：低分优先
```

**家族顺序是依赖性的**：

| 顺序 | 原因 |
|---|---|
| count 最先 | 物体都不存在，改属性毫无意义 |
| spatial 第二 | 重排布局会移动实例，可能作废之前的属性编辑 |
| attribute 第三 | 局部精修，依赖物体已就位 |
| action 第四 | 同样依赖物体 |

## 「无提升」的判定

```
当前分数 ≤ 编辑前的分数 + 0.05
```

比较基准是**编辑发生之前那一轮**的分数，不是编辑之后。

## 输出

```json
{"kind": "edit", "constraint_id": "c2", "instruction": "...", "reason": "..."}
```

`reason` 写清为什么选这个动作，会进轨迹。

参考：`references/routing-examples.md`
`````


## S12：src/skills/repair/policy/references/routing-examples.md

原位置：[src/skills/repair/policy/references/routing-examples.md](../../src/skills/repair/policy/references/routing-examples.md)

SHA256：`8290d4cb8d4be40f08839ece66bc8e3b9c4c2de08ef10a7aa3422b12ef709d83`

以下为该文件完整原文：

`````markdown
# 路由决策示例

以下示例都基于同一条默认规则：**能改就改，改不动才重来。**

## 示例 1：属性错误 → 编辑

```
阻塞：c7 "raccoons are striped" — violated, score 0.0
诊断：wrong_attribute, localizable=true
```

**决策**：`edit c7`
**理由**：图案是局部可改的属性，改花纹不影响其它物体。

## 示例 2：空间关系错 → 先编辑

```
阻塞：c11 "giraffes in front of horse" — violated
诊断：wrong_relation
覆盖率：75%（11 条里 3 条未满足）
```

**决策**：`edit c11`，指令描述如何调整位置关系
**理由**：默认先试一次位置调整。只有编辑过仍不成立、或阻塞条数超过剩余预算时才重来。

## 示例 3：数量不足 → 编辑

```
阻塞：c1 "5 raccoons" — violated
      c2 "exist raccoon" — satisfied   ← 已经有实例
诊断：missing_object
```

**决策**：`edit c1`，指令 "Add 3 more raccoons..."
**理由**：该类别已可见，只是差数量，加实例是安全的。

## 示例 4：待修条数超过剩余预算 → 重采样

```
阻塞：8 条 constraint violated
剩余图像执行：3 次
```

**决策**：`resample`
**理由**：一次编辑最多修一条，3 次修不完 8 条，换底图更有机会。

## 示例 5：底图覆盖率过低 → 重采样

```
阻塞：6 条（总 8 条，覆盖率 25%）
剩余图像执行：8 次
```

**决策**：`resample`
**理由**：覆盖率低于 30% 且待修不止一条，改动量超出编辑能力。

## 示例 6：编辑多次无进展 → 重采样

```
历史：
  round 3: edit c7 → score 0.0（前 0.0）
  round 4: edit c7 → score 0.0（前 0.0）
当前：c7 仍 violated, score 0.0
```

**决策**：`resample c7`
**理由**：已达编辑次数上限且分数没动，继续编辑是浪费预算。

## 示例 7：数量偏多 → 重采样

```
阻塞：c1 "exactly 3 raccoons" — violated
证据："图中画了 5 只"
```

**决策**：`resample`
**理由**：删除实例会破坏其它依赖这些实例的约束，换底图更稳。

## 反例

| 错误决策 | 为什么错 |
|---|---|
| 属性只需改一次就 resample | 图已经在手，重来会丢掉已满足的约束 |
| 空间关系一错就 resample | 先试一次位置编辑，多数情况改得动 |
| 上一轮刚 resample 这轮又 resample 同一约束 | 没有给图改变的机会 |
| 属性分数 0.05 比数量分数 0.9 低就先改属性 | 家族顺序优先于分数，物体都不在改属性没用 |
| 同一约束连续 edit 5 次 | 达到上限就该升级为 resample |
`````


## S13：src/skills/repair/policy/references/grounded-edit.md

原位置：[src/skills/repair/policy/references/grounded-edit.md](../../src/skills/repair/policy/references/grounded-edit.md)

SHA256：`42bdfc525dae689fe038afd59e66c284e97c4ac9b06aaecafb8b41598440c7c9`

以下为该文件完整原文：

`````markdown
Edit the supplied image to satisfy ONLY this target requirement:
{target}

Concrete visual guidance:
{hint}
{strategy}

Preserve these other requirements, including the target subjects' own counts,
colors and materials unless the target explicitly changes that property:
{preserve}

Keep the existing subjects identifiable. Do not introduce toys, balls, extra
animals or props unless explicitly required by the target. Keep the background,
lighting and framing consistent. For action or spatial edits, allow necessary
pose and position changes of the participants without breaking the preserved
relations. Keep every required instance separately visible and countable.
`````


## S14：src/skills/repair/policy/references/strategy-layout-action.md

原位置：[src/skills/repair/policy/references/strategy-layout-action.md](../../src/skills/repair/policy/references/strategy-layout-action.md)

SHA256：`34e11c2305dfa7fefaa429e52f39ce9ec3fb960ea93f0edf65ad2e0b855f0b88`

以下为该文件完整原文：

`````markdown
Arrange the action participants so that the specified interaction and roles are legible.
For a pursuit action, use a coherent travel direction with followers behind along that direction.
For other actions use their own required contact or layout, without adding pursuit.
`````


## S15：src/skills/repair/policy/references/strategy-pose-action.md

原位置：[src/skills/repair/policy/references/strategy-pose-action.md](../../src/skills/repair/policy/references/strategy-pose-action.md)

SHA256：`5fc17a0bf94a35b2bb394c3939f6ab2d83e0eb55a8f502619125598ad144de86`

以下为该文件完整原文：

`````markdown
Adjust the participants' pose and orientation only as needed for the specified action,
using their existing structure. Preserve required counts, identities and spatial relations.
`````


## S16：src/skills/repair/action-hints/SKILL.md

原位置：[src/skills/repair/action-hints/SKILL.md](../../src/skills/repair/action-hints/SKILL.md)

SHA256：`d8557a23ef7abb33ed603ff7293937ae8fb32be3910563735aff861c7cc2da72`

以下为该文件完整原文：

`````markdown
---
name: action-hints
description: 动作类约束的编辑指令写法。按动词给出模型能直接执行的画面改动，代码从这里读取。
---

# 动作编辑提示

## 为什么单独维护

动作不是「换个颜色」那样的一对一映射，需要同时描述**姿态 + 接触关系 + 动态感**。
泛泛写 `make them playing` 对图像模型没有信息量。

本文件按**动词**给出英文指令片段，`src/agent/instructions.py` 读取后拼接成完整指令。
换数据集时只需增删这里的条目，不用改代码。

## 格式

每个动词以 `## <原形>` 开头（play / chase / jump），下一段是英文指令正文。
动词的 -ing 变形由代码 `VERB_KEYS` 映射到原形。

## 写作原则

1. 写清**画面要变成什么样**，不要复述动词
2. 一条指令只改**一个动作要素**（朝向 / 接触 / 离地 / 速度感）
3. 保留任务指定的材质与表现媒介，用可见姿态表达动作，不强行改成有生命材质

---

# 互动类

## play

Change the participants' poses and orientation to show reciprocal playful
interaction appropriate to their existing structure. Use only objects required
by the target. Keep the same material and surface finish on every subject.

## fight

Change the pose so that the two subjects lean into each other with limbs raised
in a clash, bodies overlapping slightly and neither standing still.

## hug

Change the pose so that the two subjects wrap limbs around each other with their
bodies pressed together and heads close.

## kiss

Change the pose so that the two faces tilt toward each other with mouths meeting
and bodies leaning in.

## dance

Change the pose so that the subjects are caught mid-motion with limbs raised and
bodies turned, one off-balance step visible.

## shake hands

Change the pose so that one limb from each subject meets in the middle and grips
the other, with both arms extended forward.

## push

Change the pose so that the palms press against the other subject and the body
leans forward with legs braced behind.

## pull

Change the pose so that the hands grip the other subject and the body leans back
with weight on the rear legs.

## wrestle

Change the pose so that the bodies are tangled with limbs interlocked and one
subject is off balance.

## talk

Change the pose so that the two subjects face each other with mouths open and
heads slightly tilted, as if mid-conversation.

## look at

Change the pose so that the head and eyes of one subject turn toward the other,
with the gaze clearly directed at it.

## feed

Change the pose so that one subject extends food toward the other's mouth, with
the food touching the muzzle.

# 追逐类

## chase

Change the pose so that one subject leans forward mid-stride behind the other,
with both facing the same direction and a clear gap between them, and add motion
using movement poses appropriate to each participant's existing structure.

## follow

Change the pose so that one subject moves behind the other along the same heading,
with the rear one leaning forward and facing the leader.

## flee

Change the pose so that the leading subject leans away in mid-stride while looking
back over its shoulder, with the pursuer behind it.

## hunt

Change the pose so that the subject crouches low with the body flattened and the
head thrust forward, eyes locked on the target.

## escape

Change the pose so that the subject breaks away from the surrounding group with
the body twisted toward open space and limbs extended.

# 位移类

## jump

Lift the subjects fully off the ground with all limbs extended in mid-air,
removing any ground contact shadows directly beneath them, and tilt the bodies
upward to read as a leap.

## fly

Raise the subjects fully into the air with wings or limbs spread and no ground
contact, and remove any shadow directly beneath them.

## hover

Lift the subjects in the air with limbs spread and hold them perfectly still
without any support beneath, removing ground contact shadows.

## fall

Tip the body backward or downward in mid-air with limbs flailing and no ground
contact, adding motion blur along the direction of travel.

## swim

Place the subjects in water with the surface around their bodies and their limbs
in a paddling stroke, and remove the ground contact beneath them.

## dive

Angle the body head-first downward into water with limbs streamlined along the
sides.

## run

Change the pose so that one or both feet are off the ground, the body is leaning
forward and the limbs are stretched in mid-stride, adding motion blur at the edges.

## walk

Change the pose so that one foot stays on the ground while the other is lifted,
with the body upright and the limbs positioned as in mid-step.

## climb

Change the pose so that the limbs grip a vertical surface, with the body angled
against it and no ground contact.

## crawl

Lower the body close to the ground with limbs planted and the torso dragging
forward, well below standing height.

## slide

Tilt the body along the sloped surface with limbs spread for balance and motion
blur behind.

## roll

Turn the body mid-rotation with limbs tucked, showing the side or back instead
of an upright front view.

## spin

Rotate the body mid-turn with radial motion blur around it and limbs pulled in.

## float

Suspend the subject on the surface with the body level and no contact beneath.

## sink

Lower the subject below the surface with only the upper part remaining visible.

## land

Keep the body pitched forward with limbs just touching the ground and knees
bent from the impact.

## take off

Lift the body with limbs pressed down and the torso rising, the feet barely
leaving the ground.

## stand up

Catch the subject mid-rise with the torso lifting and the limbs straightening
from a crouch.

## lie down

Lower the body toward the ground with limbs folding and the torso already
close to the surface.

## sit down

Lower the hips toward the support with knees bent and the torso tilting forward
for balance.

## get up

Shift the weight forward over the limbs with the rear lifting off the ground.

## turn

Rotate the head or body away from a straight-on view so the face is seen at an
angle.

# 持握类

## hold

Change the pose so that the subject's limbs clearly wrap around or support the
object, with the object resting against the body and no gap between them.

## carry

Change the pose so that the object is lifted and supported by the subject while
both move together, keeping the object in contact with the body.

## lift

Raise the object clearly off its support surface with the limbs extended
underneath it.

## raise

Lift the limb or object high above the head with the arm fully extended upward.

## grab

Close the fingers or claws tightly around the object with visible contact on
all sides.

## touch

Extend one limb until it meets the object's surface, closing the gap between them.

## point

Extend one limb toward the target with the digit aimed at it and the gaze
following the same direction.

## reach

Extend the limb toward the object with a visible gap remaining, as if about to
take it.

## catch

Change the pose so that both arms reach out toward the incoming object with the
hands open, and the object is close to or touching them.

## pick up

Bend or crouch down with one limb gripping the object on the ground and the
body starting to rise.

# 穿戴类

## wear

Change the pose so that the item sits on the correct part of the body and follows
its contours, instead of floating beside it.

## dress in

Cover the whole body with the garment so it follows every limb, with no part of
the body left uncovered where the garment should reach.

## put on

Catch the garment halfway onto the body, one limb through and the rest still
being drawn into place.

## take off

Pull the garment away from the body with part of it already clear of the limb.

# 饮食类

## eat

Change the pose so that the object reaches the mouth and part of it is inside or
just bitten, with the head tilted toward it.

## bite

Bring the teeth onto the object with the jaw visibly closed on it.

## drink

Change the pose so that the container is tipped against the mouth with the head
tilted back, instead of merely being held.

## sip

Touch the rim of the container to the lips with the head only slightly tilted.

## lick

Extend the tongue until it touches the object's surface.

## chew

Close the jaw repeatedly on food already inside the mouth, cheeks working.

## taste

Bring the food up to the mouth with the lips parted and the head tilted toward it.

# 骑乘类

## ride

Change the pose so that the subject sits astride the back of the other, with its
limbs on either side and clear body contact.

## sit on

Press the body's weight down onto the support with the hips resting on it and
the limbs draping over the edge.

## drive

Seat the subject behind the controls with both limbs extended to the wheel and
the eyes facing forward.

# 投掷类

## throw

Change the pose so that the arm is drawn back and extended, with the object
already leaving the hand and a visible gap between hand and object.

## kick

Change the pose so that one leg is extended toward the object with the body
balanced on the other, and the object shows the impact.

## hit

Bring the limb or tool onto the target with contact visible and the target
deformed or recoiling.

## punch

Extend the fist straight into the target with the shoulder driving behind it.

## shoot

Level the weapon at the target with the limb steady and the aim lined up.

## pass

Send the object through the air toward the other subject, with it already clear
of the passer's limbs.

## dribble

Keep the ball low beside the subject with a limb repeatedly meeting it and the
body leaning over it.

# 制造与使用

## write

Press the tip of the pen onto the paper with the hand steady above it and marks
forming on the page.

## draw

Press the tool against the surface with strokes visible and lines appearing
where it touches.

## paint

Press the brush onto the surface with pigment trailing behind it and colour
spreading along the stroke.

## cook

Stand the subject over the heat with ingredients in the pan and steam rising
from it.

## cut

Press the blade into the object with the two halves beginning to separate along
the line.

## chop

Raise the blade above the object mid-swing with the arms extended and the food
already scored.

## stir

Turn the tool through the contents with a swirl forming on the surface.

## pour

Tilt the container so its mouth points down toward the target with the contents
flowing out in a stream.

## open

Draw the lid or door partway back so the interior is partly visible instead of
fully closed.

## close

Bring the lid or door partway toward the frame, leaving a narrow gap.

## knock

Bring the knuckles against the door surface with the arm drawn back ready to
strike again.

## dig

Drive the tool into the ground with soil breaking loose and piling beside the
hole.

## build

Stack the components so they rise into a partial structure, with one piece
being placed on top.

## plant

Set the roots into the soil with the stem upright and the ground freshly
disturbed around it.

# 感知与发声

## read

Tilt the head down toward the pages with the eyes following the text and the
hands holding the book open.

## watch

Turn the head and eyes toward the object being observed, keeping the body
angled toward it.

## listen

Angle the ears or head toward the source of the sound with a still, attentive
posture.

## sing

Open the mouth wide with the head lifted and the chest expanded, as if mid-note.

## shout

Open the mouth wide with the neck extended forward and the brow lowered.

## cry

Show tears on the cheeks with the face crumpling and the shoulders drawn in.

## laugh

Lift the corners of the mouth with the head tipped back and the eyes crinkled.

## smile

Turn the corners of the mouth upward with the cheeks raised and the eyes soft.

## sleep

Close the eyes with the body settled low and the limbs relaxed and folded.

## wake

Open the eyes with the limbs stretching and the body still partly settled.

## smell

Bring the nose close to the object with the nostrils flared and the head tilted
toward it.
`````
