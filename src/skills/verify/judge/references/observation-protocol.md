# grounded-v2：最小观察协议

每个非shared observation使用protocol=grounded-v2。历史v1仅离线兼容。原始观察由模型填写；默认汇总、唯一引用及固定结论由程序计算，并保留生成记录。不要填写issues/corrections。

## 锚点

entity为冻结实体ID，无ID时使用可读名称。bbox为归一化[x1,y1,x2,y2]，左上[0,0]、右下[1,1]，有限且非空；visual_evidence写具体可见身份依据；integrity在独立可辨时写distinct，否则unclear。坐标不是独立视觉真值。

合法示例：[0.1,0.2,0.4,0.8]。像素坐标 [100,200,400,800]、反向框 [0.8,0.2,0.1,0.6] 和空框均无效。输出必须已经归一化；程序不会猜测图像尺寸或擅自除以1000。无效来源也不能通过 shared 引用变成有效证据。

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

participants键：总有subject；空间增加reference；二元动作增加object。每项check含key、state、evidence、basis、anchors。check.state为supported/contradicted/unclear。顶层state/score可省略，仅在全部必要观察、锚点及检查有效时由程序派生；漏填与显式uncertain/violated、非法状态不同，后者不能当漏填覆盖。属性必需property，空间必需relation，无对象动作只需pose，有对象动作需pose和relation；缺失原文要求的对象不能伪装成不适用。

```json
{"protocol":"grounded-v2","participants":{"subject":{"entity":"e1","bbox":[0.1,0.2,0.3,0.6],"visual_evidence":"可辨主体","integrity":"distinct"}},"checks":[{"key":"property","state":"supported","evidence":"主体表面明确为目标颜色","basis":["visible_property"],"anchors":["subject"]}]}
```

缺失的roles绑定检查在角色锚点合法且ID匹配时由程序生成，只核对已报告的绑定，不证明像素身份正确；显式角色反转/contradicted不被覆盖。其余必需检查不得省略。anchors引用当前角色且包含subject，关系包括全部参与者。basis：property用visible_property；pose用visible_pose/contact/support_surface；relation用relative_layout/orientation/contact/support_surface/attention；可选roles用identity/role_assignment。

属性约束统一使用property检查，包括attr=pose的姿态属性；姿态属性可使用visible_pose/contact/support_surface作为依据，说明姿态、接触或支撑面的可见证据。程序仅在grounded-v2且冻结属性为pose时兼容单个pose检查为property，保留原basis与纠正记录。不要同时输出pose和property两个摘要。颜色、材质、图案等属性不接受pose检查替代；动作约束仍按动作协议使用pose，不转换为属性。姿态属性与动作关系分别核验，不能仅凭腾空就认定跃过了正确对象。

非facts动作按有无对象提供必要检查，角色锚点的说明不能代替检查。若漏pose，程序仅在本次同图回答中存在唯一、已验证肯定的同实体同姿态属性，且主体框一致、依据属于姿态观察时受控复用，记录pose_source及corrections；这不会补齐relation，也不覆盖显式pose结论、顶层否定/不确定、错误来源或矛盾来源。不依赖该兼容规则省略必要观察，未匹配的动作仍按缺检查处理。

显式填写引用时仍检查同实体、有效来源和成员覆盖。未知/相反报告不能被缺省处理吞掉。单独temporal_change/optional_effect/background不能支持必需检查，不以颜色锐度变化代替任务满足度。

## 非追随类群体动作

若冻结主体数量大于1，subject.members须覆盖同实体的有效完整清单；不能用一只代表整组。每成员含instance_id及checks，无对象动作只含pose，有对象动作含pose/relation。成员check与一般check同字段：key/state/evidence/basis/anchors；pose锚点仅subject，relation锚点subject/object。不要重复顶层群体检查，程序按成员推导；若仍提供必须一致。

每项全组检查：任一成员明确违反则contradicted，否则有unclear则unclear，全部supported才supported。ID引用和完整覆盖由程序核对，可唯一确定时补计数来源，缺成员或无效来源不放行。这是同图成员范围，不是跨图身份追踪。部分编辑之后仍检查全部成员。

例：某成员的checks可以是：
```json
{"instance_id":"i1","checks":[{"key":"pose","state":"supported","evidence":"可见腾空姿态","basis":["visible_pose"],"anchors":["subject"]},{"key":"relation","state":"unclear","evidence":"相对于绑定对象的构型难以区分","basis":["relative_layout"],"anchors":["subject","object"]}]}
```
