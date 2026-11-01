# 动作动词库

## 数据来源与覆盖范围

**GenEval2 实测**：800 条 prompt 中只有 86 个 verb 问句，仅三个动词——`playing`(30)、`chasing`(28)、`jumping`(28)。

**本表覆盖约 150 个动作**，按语义分成 10 类，保证换数据集（GenEval v1、T2I-CompBench、HRS-Bench、自建集）时无需改代码。新动词只要按同一套判定逻辑归类即可。

## 一、互动类（interaction）

两个主体之间必须有**双向**的接触或朝向关系。**雕像陷阱**：材质是 stone / metal / bronze / marble 且姿态僵硬时，摆在一起也不算做动作。

| 动词 | 判定要点 | 常见失败 |
|---|---|---|
| **playing** | 互相朝向 + 前肢伸展相向 + 有玩具或游戏动作 | 各自静止站着，只是挨在一起 |
| fighting | 肢体对抗、身体冲撞 | 只是站得近 |
| hugging | 肢体环绕对方，身体贴合 | 只是并排 |
| kissing | 面部贴近，嘴部接触 | 只是面对面 |
| dancing | 成对或同步的动态姿态 | 静止摆拍 |
| shaking hands | 前肢/手部互相握住 | 手伸向彼此但未接触 |
| helping | 一方伸手扶持另一方 | 只是靠近 |
| pushing | 手掌压在对方身上且身体前倾 | 只是挨着 |
| pulling | 手抓住对方且身体后倾 | 只是接触 |
| wrestling | 双方纠缠、肢体交叠 | 并排站立 |
| hugging each other | 双臂互相环绕 | 单方向伸手 |
| talking to | 面对面 + 口部张开 | 背对 |
| looking at | 头部朝向对方 | 视线朝别处 |
| feeding | 一方把食物递到另一方嘴边 | 只是拿着食物 |

## 二、追逐类（pursuit）

必须有**前后关系 + 同向运动**，最好有速度感（抬爪、扬尘、飘动的毛发）。

| 动词 | 判定要点 | 常见失败 |
|---|---|---|
| **chasing** | 一前一后 + 同向前进 + 速度感 | 并排站立 |
| following | 后者朝前者方向移动 | 两者背对 |
| fleeing | 前方主体有回头或躲避姿态 | 静止 |
| running after | 后方主体前倾冲刺 | 只是站着看 |
| hunting | 潜伏接近 + 注意力集中 | 静止观望 |
| escaping | 从包围或束缚中脱离 | 原地不动 |

## 三、位移类（locomotion）

判断**是否离地 / 是否接触支撑面 / 处于什么介质**。

| 动词 | 判定要点 | 常见失败 |
|---|---|---|
| **jumping** | 完全离地 + 脚下无接触阴影 + 身体上倾 | 站着、走路、只抬头 |
| jumping over | 离地 + 横跨在一个物体上方 | 只是站在旁边 |
| flying | 在空中 + 翅膀展开或有升力姿态 | 站在地上 |
| hovering | 悬停在空中 + 无支撑 | 停在地面 |
| falling | 向下运动 + 身体失重 | 静止 |
| swimming | 在水中 + 划水姿态 | 站在水里 |
| diving | 头朝下入水 | 站着 |
| running | 一足或双足离地 + 前倾 | 走路 |
| walking | 单足着地、另一足抬起 | 四足并拢站立 |
| sprinting | 全身伸展 + 大幅离地 | 慢走 |
| climbing | 肢体抓握垂直面 | 站在其旁 |
| crawling | 身体贴近地面 + 四肢支撑 | 站立 |
| sliding | 身体沿斜面移动 | 静止 |
| rolling | 身体旋转、姿态翻转 | 静止 |
| standing up | 从低姿态起身的中途瞬间 | 已经站直 |
| lying down | 身体贴地、四肢舒展 | 半蹲 |
| sitting down | 身体下沉接近支撑面 | 已经坐稳 |
| getting up | 重心前移、支撑离地 | 静止 |
| turning | 身体或头部朝向偏转 | 正面直视 |
| spinning | 有明显旋转动感（模糊、拖影） | 静止 |
| floating | 在水面或空中无接触 | 沉在底部 |
| sinking | 向下没入介质 | 漂浮 |
| landing | 刚接触地面、身体仍前倾 | 已站稳 |
| taking off | 刚要离地、身体向上 | 已飞起 |

## 四、持握类（holding）

必须有**主动的支撑或抓握关系**，物体与身体之间无缝隙。

| 动词 | 判定要点 | 常见失败 |
|---|---|---|
| holding | 肢体环绕/托住物体，无缝隙 | 物体悬在旁边 |
| carrying | 物体被托起并随主体移动 | 物体放在地上 |
| lifting | 物体明显离开支撑面 | 只是扶着 |
| raising | 肢体或物体举高过头 | 只是抬起一点 |
| grabbing | 手指/爪紧扣物体 | 只是碰到 |
| touching | 肢体接触物体 | 有距离 |
| pointing at | 手指朝向目标 | 手垂着 |
| reaching for | 肢体伸向尚未接触的物体 | 已经握住 |
| catching | 双手伸出迎向飞行物 | 手垂着 |
| picking up | 弯腰或蹲下抓取地面物体 | 已经拿着 |

## 五、穿戴类（wearing）

物件必须**贴合身体正确部位**，并随身体形态变化。

| 动词 | 判定要点 | 常见失败 |
|---|---|---|
| wearing | 物件贴合身体且在正确部位 | 物件飘在旁边 |
| dressed in | 全身被衣物覆盖 | 只穿一件 |
| putting on | 正在穿上、动作中途 | 已穿好 |
| taking off | 正在脱下 | 仍穿着 |
| wearing glasses | 镜架在鼻梁、镜腿在耳侧 | 眼镜浮在脸上 |
| wearing a hat | 帽子在头顶且贴合 | 帽子飘在上方 |

## 六、饮食类（ingestion）

| 动词 | 判定要点 | 常见失败 |
|---|---|---|
| eating | 食物进入口部或正在咬 | 只是看着 |
| biting | 牙齿接触物体 | 只是靠近 |
| drinking | 容器贴近口部 + 头部后仰 | 只是拿着 |
| sipping | 容器边缘接触嘴唇 | 距离较远 |
| licking | 舌头接触物体 | 只是靠近 |
| chewing | 口部有咀嚼动作 | 张口不动 |
| tasting | 食物接近嘴部 | 只是拿着 |

## 七、骑乘类（riding）

| 动词 | 判定要点 | 常见失败 |
|---|---|---|
| riding | 跨坐在背上，两侧有肢体 | 站旁边 |
| sitting on | 身体重量压在支撑面上 | 悬空 |
| mounted on | 跨坐且有控制姿态 | 只是站在上面 |
| riding a bicycle | 双手握把 + 双脚在踏板 | 只是站在车旁 |
| driving | 坐姿 + 双手握方向盘 | 站在车外 |

## 八、投掷类（projection）

| 动词 | 判定要点 | 常见失败 |
|---|---|---|
| throwing | 手臂后拉前挥 + 物体已脱手 | 只是握着 |
| catching | 双手伸出迎向飞行物 | 手垂着 |
| kicking | 腿伸出 + 物体受力位移 | 只是抬腿 |
| hitting | 肢体或工具接触目标 + 冲击感 | 挥空 |
| punching | 拳臂伸展至目标 | 收拳 |
| shooting | 有武器/器具 + 发射姿态 | 只是握着 |
| passing | 物体在空中朝另一主体移动 | 仍在自己手中 |
| dribbling | 手/脚反复接触球 + 球在低位 | 只是抱着球 |

## 九、制造与使用（manipulation）

| 动词 | 判定要点 | 常见失败 |
|---|---|---|
| writing | 笔尖接触纸面 | 只是握笔 |
| drawing | 工具接触画面 + 有痕迹 | 只是拿着 |
| painting | 刷子接触表面 + 有颜料 | 只是举着 |
| cooking | 食材在容器中 + 有热源 | 只是站在厨房 |
| cutting | 刃具接触被切物 + 有分离 | 只是拿着刀 |
| chopping | 刃具抬起下落的中途 | 静止放置 |
| stirring | 工具有搅拌动作 + 液体有涡流 | 只是插着 |
| pouring | 容器倾斜 + 液体流出 | 容器直立 |
| opening | 盖子/门处于打开中途 | 已完全打开 |
| closing | 正在合拢 | 已关闭 |
| knocking | 拳/指接触门面 | 只是站着 |
| digging | 工具插入地面 + 土被翻起 | 只是立着 |
| building | 构件堆叠中 | 只是零件 |
| planting | 手把植物放入土中 | 只是拿着 |

## 十、感知与发声（perception / vocalization）

| 动词 | 判定要点 | 常见失败 |
|---|---|---|
| reading | 视线朝下对着文字 + 手持有 | 只是拿着书 |
| watching | 视线朝向被看对象 | 背对 |
| listening | 耳朵/头部朝向声源 | 无朝向关系 |
| singing | 口部张开 + 表演姿态 | 闭嘴 |
| shouting | 口部大张 + 身体前倾 | 静立 |
| crying | 面部有泪痕或表情 | 表情平静 |
| laughing | 嘴角上扬 + 头部后仰 | 面无表情 |
| smiling | 嘴角上扬 | 面无表情 |
| sleeping | 闭眼 + 卧姿 | 睁眼躺着 |
| waking up | 睁眼 + 伸展姿态 | 完全清醒 |
| dreaming | 闭眼 + 睡眠姿态 | 清醒 |
| breathing | 胸腔起伏（难判，通常 uncertain） | — |
| smelling | 鼻子接近物体 | 只是靠近 |
| tasting | 食物接触嘴部 | 只是看着 |

## 判定三态

| 情况 | state |
|---|---|
| 动作姿态明确、要素齐全 | satisfied |
| 动作明显没有发生 | violated |
| 姿态像但关键细节不清（手部模糊、接触点不可辨、动态模糊干扰） | uncertain |

## 编辑时怎么改

具体改法放在 `src/skills/repair/action-hints/SKILL.md`（21 个高频动词）与
`src/agent/instructions.py` 的兜底模板。核心原则：

1. **写出画面要变成什么样**，不要复述动词
2. **一次只改一个动作要素**（先改朝向，再改接触，再加速度感）
3. **改一次仍无动作**，说明超出生成器能力，应升级为 `generate`，不要反复换措辞

## 与姿态的区分

`pose` / `state` 类（sitting、standing、lying、open、closed）归 **attribute**，
不在这里处理。本技能只处理**需要两个主体或需要运动轨迹**的动作。

**边界情况**：`lying down` 是动作（躺下的过程），`lying` 是姿态（已经是躺姿）。
如果问句是 `Is the cat lying?` → attribute；`Is the cat lying down?` → action。

## evidence 写法

**写清看到了什么具体互动**，不要复述问题。

| 差 | 好 |
|---|---|
| `playing 满足` | `两只浣熊前爪相抵，头部朝向彼此，中间夹着一个球` |
| `jumping 不满足` | `四只企鹅双脚着地，脚下有明确接触阴影` |
| `chasing 不满足` | `六只石雕狗与马并排站立，朝向一致但无前后关系和速度感` |
