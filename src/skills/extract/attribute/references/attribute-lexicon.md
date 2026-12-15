# 属性词表

## 颜色（color）

red, green, blue, yellow, black, white, brown, pink, purple, orange, gray / grey,
golden, silver, cyan, magenta, beige, navy, maroon, teal, olive

**判定要点**：颜色必须是**视觉可见的主色**，不是光照明暗造成的偏色。

## 材质（material）

glass, metal, wooden, wood, plastic, stone, ceramic, leather, paper, fabric,
rubber, concrete, marble, crystal, clay, cardboard

**判定要点**：
- `glass` 看**透明/折射**，不是"有玻璃质感"
- `metal` 看**反光与硬质感**
- `stone` 看**哑光表面与纹理**

## 图案（pattern）

striped, spotted, checkered, polka-dot, plaid, dotted, zigzag, floral,
marble-patterned, camouflage

**判定要点（最容易误判）**：
- `striped` 要求**明确的条纹**，不是自然毛色形成的颜色分块
- `spotted` 要求**离散斑点**，不是渐变或阴影
- 如果物体本身有天然纹理（如动物毛色），**不能等同于图案词要求的条纹/斑点**

## 形状（shape）

round, square, triangular, oval, rectangular, heart-shaped, star-shaped,
cylindrical, spherical, cubic

## 姿态（pose）

sitting, standing, lying, kneeling, jumping, flying, running, walking,
lying down, upside down

## 状态（state）

open, closed, broken, intact, wet, dry, full, empty, sparkling

## 判定陷阱汇总

| 约束 | 常见误判 | 正确判断 |
|---|---|---|
| striped | 把动物自然毛色当条纹 | 要有明确规则的条带 |
| spotted | 把阴影当斑点 | 要有离散、边界清晰的斑点 |
| glass | 把反光当透明 | 要看能否透过看到后面 |
| wooden | 把棕色当木头 | 要看木纹质感 |
| red | 把橙色/粉色当红色 | 主色调要明确属于红色系 |
