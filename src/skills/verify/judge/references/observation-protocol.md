# 观察优先协议（必需）

一次请求内先列观察事实，再匹配约束，不新增单独观察调用。
数量不能照抄目标值。不可辨认或融合的实例不能用“可能被挡住”补足。
所有verdict增加observation字段，旧的state/score/evidence仍保留。

## 当前在线协议：grounded-v1

每个非shared observation必须含"protocol":"grounded-v1"。在线入口会拒绝缺失版本的旧形态；
历史轨迹读取不重判、不回填。所有区域均为模型观察，不是人工真值，不得为了凑数量编框。

框bbox为归一化[x1,y1,x2,y2]，左上为[0,0]、右下为[1,1]，坐标有限且区域非空。
实例/参与者锚点必须有visual_evidence（具体可见身份依据）、integrity="distinct"。
融合、无法辨别的部件或无法可靠定位时写unclear并让结论uncertain；不能把它改名为distinct通过校验。
两个几乎相同的框不能凭不同ID算两个实例。相似外观但位置分离的实例可分别计数。
ID使用冻结实体ID；无ID的旧约束使用输入中的可读名称。

## count

```json
{"protocol":"grounded-v1","entity":"e1","scope":"complete","observed_count":2,"instances":[{"id":"i1","location":"左侧","identifiable":true,"bbox":[0.1,0.2,0.3,0.6],"visual_evidence":"一个独立可辨的主体","integrity":"distinct"},{"id":"i2","location":"右侧","identifiable":true,"bbox":[0.6,0.2,0.8,0.6],"visual_evidence":"另一处独立可辨的主体","integrity":"distinct"}],"ambiguous":false}
```

observed_count只包含可区分的实例，必须与instances长度一致。每个实例有独立ID和
具体位置；头/身体/部件对应不清、融合或严重遮挡时ambiguous=true，不猜总数。
exact/at_least使用complete完整枚举。exist只需要至少一个明确实例，使用见证：

```json
{"protocol":"grounded-v1","entity":"e1","scope":"witness","witnesses":[{"id":"i1","location":"左侧","identifiable":true,"bbox":[0.1,0.2,0.3,0.6],"visual_evidence":"一个明确可辨的主体","integrity":"distinct"}],"ambiguous":false}
```

witness不能包含observed_count或instances，不声称列出总体数量；空见证不证明不存在。
如要判断完全不存在，用complete、observed_count=0、instances=[]且ambiguous=false。
同时填写scene_evidence，说明检查的画面范围与未找到主体的可见依据。
同一实体已有完整count观察时，exist可复用它，不另编实例：

```json
{"scope":"shared","source_constraint_id":"c1"}
```

shared只能引用同一实体的有效complete数量观察，不跨实体、不循环引用。存在一个明确见证
不代表exact数量正确。不要凭局部结构异常自动
修改目标数量，也不要把一种物体的部件当成额外完整实例。

## action / spatial / attribute

### 追随类优先使用事实模式

仅适用于有object的chase/chasing、follow/following、run after/running after：

```json
{"constraint_id":"c10","evidence":"两者朝左，主体处于目标右侧，主体呈动态姿态","observation":{"protocol":"grounded-v1","decision_mode":"facts","participants":{"subject":{"entity":"e1","bbox":[0.6,0.2,0.8,0.7],"visual_evidence":"可辨认的追随主体","integrity":"distinct"},"object":{"entity":"e2","bbox":[0.2,0.2,0.4,0.7],"visual_evidence":"可辨认的目标","integrity":"distinct"}},"facts":{"subject_direction":"left","object_direction":"left","subject_relative_position":"behind","subject_pose":"active"}}}
```

此模式不输出checks，顶层state/score可省略；程序仅按报告事实推导，不代表程序识别了像素。方向未知用unclear。方向、前后关系与框中心矛盾仍拒绝，不自动改方向或交换角色。不要把事实模式混入其他动作。

同次回答中存在该实体的有效完整count清单时，participants锚点附加count_source（该count约束ID）和instance_ids（参与本动作/属性/空间关系的清单实例ID）。保留bbox及可见证据；引用不替代真实观察。不得引用别的实体、未列出的实例或有歧义的清单。无count清单时不编引用。旧回答无引用仍兼容。

### 其他类型及兼容检查模式

```json
{"protocol":"grounded-v1","participants":{"subject":{"entity":"e1","bbox":[0.6,0.2,0.8,0.7],"visual_evidence":"可辨认的施动主体","integrity":"distinct"},"object":{"entity":"e2","bbox":[0.2,0.2,0.4,0.7],"visual_evidence":"可辨认的动作对象","integrity":"distinct"}},"facts":{"subject_direction":"left","object_direction":"left","subject_relative_position":"behind","subject_pose":"active"},"checks":[{"key":"roles","state":"supported","evidence":"角色与输入绑定一致","basis":["identity"],"anchors":["subject","object"]},{"key":"pose","state":"supported","evidence":"主体有明确动作姿态","basis":["visible_pose"],"anchors":["subject"]},{"key":"relation","state":"supported","evidence":"同向且主体在沿旅行方向的后方","basis":["relative_layout","orientation"],"anchors":["subject","object"]}]}
```

check状态仅为supported / contradicted / unclear，每项必须有可见证据。
action必须提供roles、pose、relation三项；单主体动作的relation描述与支撑面或
环境的关系，不强行增加另一个主体。spatial提供roles、relation；attribute提供property。
roles核对谁执行、谁接受；pose核对可见姿态；relation核对动作所需互动/相对布局。
依据对象的可见部件解释，不对不同对象规定统一肢体数。

participants键严格对应当前约束：总有subject；二元动作增加object；空间增加reference；
属性与单主体动作不要增加无关角色。每项check的anchors引用这些键并包含subject，
roles/relation须包含所有当前参与者。basis按检查选择：roles用identity/role_assignment；
pose用visible_pose/contact/support_surface；relation用relative_layout/orientation/contact/support_surface/attention；
property用visible_property。仅temporal_change、optional_effect、background不能支撑必需检查。
追随类facts按action细则填写；其它动作不强加追随事实。属性只提供property检查。

必需项全部supported且证据足够才能satisfied；出现contradicted则violated；
关键项不清则uncertain。扬尘、模糊、道具、回头、夸张表情等只是可选线索，
不能无条件成为必要条件。单张图片不必证明距离正在缩小、加速度或速度差。
没有这些时间证据不等于动作失败，也不应把缺少可选线索伪装成pose/relation矛盾。

观察事实与原文不符时应如实报告。score必须为有限的[0,1]数值；不要通过增加
背景锐度或饱和度提高某项约束分数。独立画质不在本协议中冒充任务满足度。
