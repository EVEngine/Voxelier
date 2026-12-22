# Agent 原生创作 {#agent_zh}

工作室主路径是配方或参考图、可编辑 JSON 场景、检查、渲染和导出。`voxelier scene` 写出扁平 VOX，`voxelier graph` 写出 MagicaVoxel 场景图。下文的 Saltwind、Atlas 和物理章节是可选世界工具。

## 拆分、独立建模与组装

Agent 先把需求整理成布局 JSON。用以下命令生成港口示例。输出目录需使用新名称。tower 和 ship 两项可以在不同工作区并行运行。修改 port.json 后执行最后一行以复用未变化的模型。

```sh
python examples/harbor.py port.json
python tools/world.py port.json --plan
python tools/world.py port.json tower --target spire6 --voxelier ./voxelier
python tools/world.py port.json ship --target cog0 --voxelier ./voxelier
python tools/world.py port.json town --reuse tower --reuse ship --jobs 4 --voxelier ./voxelier
python tools/world.py port.json revision --reuse town --voxelier ./voxelier
```


- size 指定世界大小，Z 轴向上。assets 中的每个资产定义 size、palette（也可继承全局十六进制 RGB 数组）和 boxes。每条记录依次是起点 XYZ、终点 XYZ（含端点）与从 1 开始的色号。也可以通过 source 引用同目录下的单模型 VOX（须带 RGBA）、文本配方或原生场景 JSON。
- nodes 的键为实例名。asset 指向模型，at 为局部网格顶点，turns 是绕 Z 轴逆时针旋转的直角数。省略 asset 可创建组，parent 引用父组。template 可引用 templates 中的局部节点表。展开后实例名使用双下划线连接。
- anchors 在资产内命名局部网格顶点。snap 取代 at，用 from 指定自身锚点，target 和 to 指定目标实例和锚点，offset 沿目标局部轴偏移。旋转继承自父组。
- plan.json 列出任务、依赖、可并行的批次和阻塞项。缺少源文件时，仍能单独编译已就绪的模型。复用时核对源内容、编译器和产物哈希。每次重新组装全场景并检查占用、越界与垂直接触，接触检查不模拟受力。chunks.json 按 128 × 128 网格索引实例。
- manifest.json 记录世界变换。world.vox 使用场景节点和统一调色板，world.glb 使用共享网格与 Y 向上坐标。overview.png 是俯视图。上限为 256 个资产、4194304 个库体素、32768 个节点、3200 万个实例体素、255 种 VOX 材质和 16777216 个俯视像素。

### 自动拼接模块

完成上面的港口构建后，运行以下命令拼接 20 段栈桥和 2 段城墙。

```sh
python examples/harbor_stitch.py port.json coast.json links.json
python tools/world.py coast.json joined --stitch links.json --reuse town --voxelier ./voxelier
```

在资产的 ports 下引用同名 anchors。每个接口定义 kind、face（0、1、2、3 分别对应 +X、+Y、−X、−Y）与可选 role（in、out 或 both）。带接口的吸附会占用两端，根据相反的朝向自动旋转，要求锚点处有体素面接触，不允许 offset。普通锚点仍沿用原来的规则。

--stitch 读取步骤数组。MCP 使用 voxelier_stitch，传入 source、output 和 steps。每步必填 key 与 asset，可用 near [x,y,z] 按世界距离排序，也可指定 target、from 与 to。目标可引用先前步骤。最多 128 步，共尝试 4096 对接口，遇到碰撞、接缝悬空、越界或缺少垂直支撑时会回溯。report.json 记录选择和重试次数。可继续编辑 scene.json 中的吸附关系。

### 自动铺设道路、城墙和桥梁

完成上方港口拼接示例后运行以下命令。示例只指定端点、行进朝向和候选模块，没有提供中途拐点。

```sh
python examples/harbor_routes.py joined/scene.json island.json routes.json
python tools/world.py island.json paved --route routes.json --reuse joined --voxelier ./voxelier
```

MCP 工具 voxelier_route 接收 source、全新的 output JSON 和 routes 数组。每条请求包含 key、kind、modules（候选资产名）、pitch（偶数边长）、start 和 end（首尾模块中心的 XYZ，Z 为底部高度）。可选 startFace 和 endFace 限定行进方向，编号与接口相同。省略方向时端点使用朝向自由的直段。

模块为正方形，entry 和 exit 接口位于对边或邻边的中点，类型与 kind 一致。中央两格应在同一接缝高度有实体。建议提供直段、左转、右转三种模块。A* 每段计 1，转弯额外计 1。搜索检查实际体素占用、边界和垂直支撑，按请求顺序预留空间。任一路径失败都不会发布输出。report.json 中的 routes 记录中心点、模块变换、搜索量和候选被拒原因。生成的 scene.json 保留可编辑的吸附关系。

一批最多 32 条路线，每条路线最多 120 段、展开 50000 个状态。同一路线保持水平，桥墩需包含在桥梁模块内。规划器不计算结构承载、坡道或交叉口。

### 自动生成共享路网

以上方拼接后的港口为输入，连接城门、市政厅、摊位、市集和码头。本示例和独立路径示例分别从同一场景开始。

```sh
python examples/harbor_network.py joined/scene.json district.json network.json
python tools/world.py district.json streets --network network.json --reuse joined --voxelier ./voxelier
```

MCP 调用 voxelier_network，传入 source、新的 output JSON 和 network。key 指定唯一前缀，pitch 为 4 到 32 之间的偶数格宽。entrances 将入口名映射到世界 XYZ 路面中心或 {target, anchor} 引用。入口应位于门前可铺路的空地，同高且坐标差为 pitch 的整数倍。links 是主干道两端的入口名对。工具自动连通分离的主干道，并为其他入口就近铺支路。任一入口无法到达时不发布结果。

water 列出水面资产名。跨水段需要下方整格为水面，并能直线连接两岸。clearance 为预留净空，默认 4。colors 中的 main、branch、border、junction、deck、post 分别指定主干道、支路、路沿、路口、桥面和桥柱色号，从 1 开始。工具按四方向连接生成可编辑资产，并在编译后验证路面连通性。report.json 的 network 记录路线、路口、入口、桥跨和可达路面格数，方向掩码为东 1、北 2、西 4、南 8。重新规划时修改原请求，用 --reuse 引用上次输出。

### 地形与分层道路

基于上面的街区添加山地场景。highland/report.json 中可检查坡段逐排地高 sampledGround、高差 rise、净空、开挖实例、上下重叠格数和已验证的中心线格数。

```sh
python examples/harbor_heights.py streets/scene.json heights.json grade.json
python tools/world.py heights.json highland --network grade.json --reuse streets --voxelier ./voxelier
```

在 voxelier_network 或 --network 请求中加入 terrain 即可选择分层模式。terrain.ground 列出可承托道路的资产名，terrain.excavate 只接受允许开挖的实例名。这些实例需要直接定义、没有旋转且使用盒体配方。开挖会为受影响的实例生成独立资产，保留原始配方。

pitch 取 6 到 16 的偶数。clearance 含路面在内为 3 到 32 格。colors 中指定 main、border、ramp、stairs、tunnel、deck、post 的色号。入口可用有支撑的道路平台中心或 target 与 anchor 引用。XY 需对齐，Z 可不同。各入口都需参与连通的 links，例如 `{"from":"inn","to":"eastGate","mode":"foot"}`。默认 road 模式每个坡段允许升降 1 或 2 格。foot 模式还可使用升降 3 或 4 格的阶梯。转弯和汇合使用平地平台。

按请求顺序在入口海拔范围内搜索，最多展开 75000 个状态。坡面横向每排需平整。编译后检查中心线路面、高差和净空，平面位置相同的不同高度不会自动连接。该验证不模拟桥梁承重或车辆动力学。

### 快速生成自然资源

第一条命令独立生成山谷，第二条命令在指定地块补种。第三条命令扩建上方的山地港口示例。

```sh
python tools/world.py - valley --nature examples/valley.json --voxelier ./voxelier
python tools/world.py valley/scene.json grove --nature examples/replant.json --reuse valley --voxelier ./voxelier
python tools/world.py highland/scene.json reserve --nature examples/nature.json --reuse highland --voxelier ./voxelier
```

MCP 调用 voxelier_nature，传入 landscape 和新的 output JSON。省略 source 从空场景开始。landscape 包含 area [起点 X, 起点 Y, 宽, 深]、可选唯一前缀 key、32 位无符号种子 seed 和下列任意图层。expand 设为 true 可扩大 XY 正方向边界。保留已有实例的变换，发生重叠时不会发布结果。

- mountains 用 peaks（1 到 24）、height（起伏尺度，最多 220）和 snow（雪线高度）控制山形。山体由表面、垂直侧壁和稀疏内部支撑组成，不适合作为实心山体直接开挖。
- river 生成向 Y 较小一侧流出的单条静态河道和两岸。mouth 为从 0 起算的四格列索引，河宽为 4 × (2 × radius + 1) 格，drop 为总落差。报告检查水体列连通性和下游水面是否保持不升高。
- plants 用 count 和 species 指定数量与种类。可选 fir、oak、birch、maple、shrub、flowers、reeds、boulder。单独补种时通过 ground 指定现有地面资产名，避开已有物体。report.json 列出请求数和实际放置数。
- clouds 用 count、scale（1 到 4）和 altitude（最低高度）控制。仅可复现的云团几何免除落地检查，仍会检查重叠和越界。

地形宽深应为 4 的倍数，每边 16 到 768 格，总面积不超过 262144 格，仍需满足场景资产库限制。调整种植数量不会改变山形和河道，可用 --reuse 复用未变资产。

### 生物群系与水体

`voxelier_nature` 的 `landscape.biomes` 与 CLI 使用同一个配置。沿用上一步生成的 reserve 即可扩展港口。

```sh
python tools/world.py reserve/scene.json delta --nature examples/biomes.json --reuse reserve --voxelier ./voxelier
```

- `base: "auto"` 根据海拔、温度 temperature 和湿度 moisture（均以 0–100 设置气候）划分群系。也可以指定 forest、meadow、alpine、desert、swamp 或 beach，用 zones 的 kind、center、radius 指定椭圆区域。beachDepth 控制低 Y 边的沙滩宽度。
- 相对 area 原点，水平位置、半径、洞长和沙滩宽度以 4×4 体素格计。lakes 的 level 为水位，fall 为瀑布落差。caves 从 entrance 向正 Y 延伸 length 格，clearance 控制净高。垂直单位为体素。湖泊与洞穴需要留出边界和互不重叠的空间。水体是静态几何。
- 设置 plants.count 开启散布。biomes.density 按群系设置候选点通过率（0–100），species 可缩小各群系的资源列表，例如 `{"desert":["cactus","megalith"]}`。间距和地形会限制实际数量。查看 report.json 的 nature.plants 和 nature.biomes 获取实际放置数、覆盖格数、水体连通和洞穴检查结果。

### 侵蚀、水系与自动选址

```sh
python tools/world.py delta/scene.json reach --nature examples/evolution.json --reuse delta --voxelier ./voxelier
```

在 MCP 的 landscape.biomes.evolution 中使用相同参数。区域至少 32×32 体素，低 Y 侧三行格子为海。自动水系不能与手绘 river、lakes 或 caves 同用。只分析新区域，已有实例仍参与最终碰撞检查。

- iterations（0–20）控制降雨侵蚀轮数。每轮根据四邻域排水方向、坡降和上游汇水量搬运泥沙。catchment 指成河所需的上游格数，每格 4×4 体素。过高会导致无水系并返回错误。洼地按溢流高度蓄水，导出为静态模型。
- blend（0–5 格）按邻域占比随机混合群系，0 为硬边界。plants.count 先分配乔木和林下层，再用地表资源补足，三层共享占地限制。
- sites 可选 town、farm、port，依次优先为港口、聚落、农田寻找互不覆盖的地块。港口要求临海，农田要求近水且至少半数为草甸或森林。无合适地块时生成失败。示例放置小型建筑组，不自动接路。
- report.json 中的 nature.evolution 包含泥沙收支、排水边 edges、各层数量和 sites。at 为世界体素坐标，land 为用地矩形，grade 为平整前高差，waterDistance 以格为单位，earthwork 为各格高度改变量绝对值之和。

### 按人口规划港口街区

```sh
python tools/world.py reach/scene.json borough --nature examples/settlement.json --reuse reach --voxelier ./voxelier
```

在 MCP 的 landscape.biomes.evolution 中用 population（1–500）替代 sites。区域每边 80–256 体素。示例在人口 60 时按每户 5 人、每街区至多 4 户、每 40 人一块农田、每 60 人一间作坊向上取整，另建码头、市场和城门各一处。

规划器在新地块内比较街网偏移和统一路面高度，避开淹水地块，优先选择草甸和森林耕作，权衡平整成本、跨水和市场距离。住宅等占据 16×16 体素地块。街道宽 4 体素，跨水时架桥。地形或资产预算不足会返回错误。不会改建或自动接入源场景的旧路。

在 report.json 的 nature.evolution.settlement 下读取 blocks（用地）、buildings（每栋的 door 和 street 世界坐标）、roads（路面格原点）、bridges（跨水格数）、capacity、gateClear 和 verifiedEntrances。公共设施共享 civic 模型。入口验证到门前，建筑内部不可导航。

### 河湾城防与增量扩建

```sh
python tools/world.py borough/scene.json rivergate --nature examples/urban.json --reuse borough --voxelier ./voxelier
python tools/world.py rivergate/scene.json ramparts --nature examples/growth.json --reuse rivergate --voxelier ./voxelier
```

MCP 使用 voxelier_nature，第一轮以 borough 的场景为 source，第二轮用第一轮的输出为 source。两轮都将对应示例作为 landscape，使用新的 output。urban 是独立模式。示例中的海面复用 Saltwind 已有的 64×64 水面模型。其他场景可以省略 sea。

- 规划单元固定为 104×104 体素。urban.links 是按世界 Y 递增的两个已有路面坐标 [x,y,z]，分别在区域南北侧。预留无障碍桥位，起点到区域边界 4–152 格，终点到区域边界 4–250 格。检查路面存在、冲突、净空和一级台阶连通性。接点由调用方指定。
- 用 seed 生成地形，或提供 26 个整数的断面序列。coast 和 ridge 分别按 Y 指定海岸、山脊的 X 格（1–3、18–20），river 按 X 指定河流的 Y 格（10–14），相邻值最多相差 1。每格 4 体素。地形与道路共享断面，不能直接读取任意已有山地。
- population 仅指新城区人口，每户 5 人。保持 key、区域、断面和接点不变，提高人口可在原住宅模型末尾追加建筑。保留 scene.json 内的 boroughs。用地或模型预算不足时会失败。报告 nature.urban 包含 lot、facing、street、gates、roads、retained 和 reachable。当前扩建使用城墙内预留地，住宅内部不可通行。

### 分区世界与空间查询

```sh
python tools/world.py ramparts/scene.json atlas --atlas examples/atlas.json --reuse ramparts --voxelier ./voxelier
python tools/world.py atlas --spatial examples/access.json
python tools/world.py atlas/scene.json updated --atlas examples/local_edit.json --reuse atlas --voxelier ./voxelier
```

普通单文件模式仍保留原上限。分区模式接受最多 4096 个资产、16777216 个库体素，仍限制 32768 个节点及 3200 万个实例体素。用空对象 {} 将已有世界分区。每块覆盖 128×128 体素和完整高度。跨界模型在旋转后按实际体素裁剪。每页最多 256 个模型和 255 种材质。按 atlas.json 中的 origin 加上分区局部坐标还原世界。整图使用 world.glb，超过 16 兆像素时省略俯视图。

- MCP 的 voxelier_atlas 接受 source、output、request。首次 source 为项目根目录场景 JSON，后续可传上轮的目录名以复用缓存。output 为新目录名。libraries 以库名和局部名称嵌套定义预制件，用 库名_局部名 引用。各区 library.json 记录共享资产和实例，spatial.json 记录占地和分类依据。
- area 为 [x,y,宽,深]。put 新增或替换独立实例，remove 删除独立实例，generate 接收局部自然生成参数。变更前后模型边界必须在区域内。全局校验、索引和 GLB 仍整图处理，按哈希复用已编译资产和未改变的 VOX 分页。
- voxelier_spatial 接受 source 目录名与 query。例如 `{"area":[1152,768,128,128],"kind":"building","limit":20}`。支持 offset。按实际 XY 占地查询，返回实例而非建筑内部部件。分类参考标签、生成器、端口、名称与形状。可以用 tags 按资产覆盖为 road、building、terrain、water、vegetation、cloud 或 prop。
- query 增加 to 矩形时，按路缘方向、净空、平面距离和高差返回候选接点。surveyed 单独列出历史接点。候选需交给寻路器验证全程通行性。

### 分区流式读取与多编辑者版本

将上一节的 updated 作为 workspace/Origin。所有版本均为工作区下的独立目录，输出名必须尚未使用。前两条可以并行执行。

```sh
python tools/world.py workspace --revision examples/atlas_west.json --voxelier ./voxelier
python tools/world.py workspace --revision examples/atlas_east.json --voxelier ./voxelier
python tools/world.py workspace --revision examples/atlas_merge.json --voxelier ./voxelier
python tools/world.py workspace --stream examples/atlas_stream.json
python tools/world.py workspace --revision examples/atlas_restore.json --voxelier ./voxelier
```

- MCP 的 voxelier_stream 和 voxelier_revision 使用上述文件内的 JSON 作为参数。历史与差异查询分别使用 `{"source":"Union","query":{"action":"history"}}` 和 `{"source":"Union","query":{"action":"diff","against":"Origin"}}`。
- 流式读取只打开清单和 steps 中点到的分区。capacity 限制驻留分区数量，budget 限制 VOX、索引和清单原始字节数，不含解释器等开销。每次请求有自己的 LRU 缓存，持续读取可在 Python 中复用 atlas_stream.Stream 并调用 load、release 和 stats。旧图集首次写入会补建索引指纹。
- edit 使用 Atlas patch。merge 对比共同祖先及左右版本，按节点、资产、库归属、标签逐键合并。同键不同修改、删除与修改冲突，或合并后发生碰撞时，检查 published 和 conflicts。CLI 冲突退出码为 2。restore 从祖先创建新版本。保留所有父目录及外部源文件，避免手工修改快照。
- `{"source":"Union","query":{"action":"seams","against":"Origin"}}` 直接读取 VOX 边界。检查道路四格净空及一级高差，河流检查同高水体相接，地形检查相接或一级台阶。丢失已有接触位置会阻止提交。只比较语义分类对应的边界接触，不证明整条路径可达或水流方向正确。
- 活跃分区可按需读取。提交仍生成完整磁盘快照、全局校验模型、检查边界和导出整图。索引按几何、语义、道路邻格占用失效。合并报告的 changed 和 indexChanged 相对于最后一个复用来源，完整改动请查询 diff。

`--projects` MCP

`voxelier_plan` → `voxelier_tasks` → `voxelier_prefab` → `voxelier_anchor` → `voxelier_place` → `voxelier_snap` → `voxelier_stitch` → `voxelier_route` → `voxelier_network` → `voxelier_nature` → `voxelier_compose` → `voxelier_validate_world` → `voxelier_overview` → `voxelier_export_world`

## 批处理、版本和资产检索

创建空的 workspace 目录，把 examples/scenes/village.json 复制进去。第一条命令只需 Python 标准库和可执行文件。后两条生成带项目工具的 MCP 配置，项目功能无需 CLIP。Windows 下将 ./voxelier 换成 ./voxelier.exe。

```sh
python tools/workspace.py --voxelier ./voxelier --root workspace batch examples/batch.json
python -m pip install mcp==1.30.0
python tools/mcp_server.py config --projects --voxelier ./voxelier --root workspace
```

- voxelier_batch 接受 examples/batch.json 的内容。1 到 24 步组成一个版本，至少一个输出。tool 可以省略 voxelier_ 前缀，arguments 使用原有工具参数，as 给产物绑定别名，tags 用于检索。后续步骤可在输入字段使用 `@village`。重复运行要换新的 output 文件名并更新 revision。单批输入及输出合计上限 256 MiB，不支持外部网格附属文件。配置 --model 后批处理中也可用 vision。
- voxelier_session 的 action 可选 list、status、undo、redo。除 list 外还要传 project。写入时建议传入上次返回的 revision，以防覆盖其他客户端的操作。project 和别名以小写字母开头，可含小写字母、数字、下划线、短横线，最多 40 字符。
- voxelier_search 支持 query、offset、limit。指定 project 时按当前版本文件名、别名和标签搜索。不指定时按工作目录文件名搜索，包括历史文件。CLI 使用 project 或 search 子命令，末尾传包含相同参数的 JSON 文件。
- MCP 请求附带 progressToken 时按步骤报告进度，最后一条 committed 表示已提交。CLI 在标准错误流报告进度，标准输出仅返回 JSON。

例如，调用 voxelier_session 并传入下列参数可以撤销示例批次。重做时用 redo 和返回的新版本号。

```json
{"action":"undo","project":"garden","revision":1}
```

撤销切换逻辑别名，不删除文件。撤销后新建批次会清空重做分支。请保留隐藏的 .voxelier-项目名.json 及其引用的文件。单次直接工具调用不计入历史。常规错误回滚本批新增文件，断电或强制终止不保证跨文件原子性。出现遗留锁时先确认没有写入进程并检查新增文件，再清理对应的 .lock 空目录。仅在可信目录使用。

## 接入前检查

先创建专用目录 workspace。用实际可执行文件路径替换 ./voxelier，Windows 可用 `./voxelier.exe`。config 只打印配置，不改写客户端设置。复制 mcpServers 中的条目到客户端，移动目录后重新生成。原生服务不需要 Python。

```sh
./voxelier doctor
./voxelier tools
./voxelier tools iterate
python tools/mcp_server.py config --voxelier ./voxelier --root workspace
```

先调用 voxelier_doctor 查看可用能力。vulkanCompiled 只代表编译选项。voxelier_files 按文件名排序返回前 256 个符合规则的素材文件，排除链接和子目录。文件后缀不能保证内容有效。使用 voxelier_models 查看 VOX 中的局部模型，用 voxelier_extract 按从零开始的 index 提取。voxelier_pack 按 sources 顺序打包 2 至 256 个调色板及材质相同的模型。每次写入必须选用新文件名。原生工具错误包含 error、hint 和 required。

支持资源的客户端可读 `voxelier://guide/catalog` 和 `voxelier://guide/workflows`。提示词 review_voxel 接受 source 文件名，生成只读审查请求，交由客户端执行。

## 统一视觉服务

使用 Python 3.12 虚拟环境和引擎版。将 benchmark/v1/courier.png 复制到 workspace，执行下列命令。使用生成的配置替换原生配置，再以示例参数调用 voxelier_vision。

```sh
python -m pip install -r tools/requirements-mcp.txt
python tools/fetch_clip.py clip32
python tools/mcp_server.py check --voxelier ./voxelier --root workspace --model clip32
python tools/mcp_server.py config --voxelier ./voxelier --root workspace --model clip32
```

```json
{"source":"courier.png","output":"courier.vox","category":"character","goal":"A delivery robot with glowing eyes","edge":48,"rounds":2}
```

统一服务共 51 个工具。可选 tone 为 warm 或 cool。视觉工具返回 PNG、决策、评分和 reviewHoldout，只将最终 VOX 写入工作目录。若留出视角降分，先用 voxelier_preview 从其他角度复核。导出 GLB 时调用 voxelier_game，参数为 source、output、lod 0 与 rig 空数组。需要所有候选文件时见 @ref vision_zh 。权重缺失时 check 返回非零，服务仍可提供原生工具。配置文件包含本机路径，不要跨机器直接复用。

## 运行和接入

```sh
voxelier scene examples/scenes/village.json village.vox
voxelier analyze village.vox
voxelier build examples/courtyard.nut courtyard.vox
voxelier mcp --root examples/scenes
```

最后一条命令供 MCP 客户端启动。进程等待标准输入，每行一条 JSON-RPC。下例适用于使用 mcpServers 的客户端，请替换两个绝对路径。核心版有 29 个工具，启用 EVEngine 的版本共有 33 个。更多用法见 @ref pro_zh "专业体素创作"。

```json
{
  "mcpServers": {
    "voxelier": {
      "command": "C:/Voxelier/voxelier.exe",
      "args": ["mcp","--root","C:/Voxelier/examples/scenes"]
    }
  }
}
```

选择专用的本地可信目录。网格和 PNG 工具另支持相应扩展名。普通文件名限英文字母、数字、下划线、短横线与单个扩展名 .json 或 .vox。拒绝路径、链接和覆盖。MCP 不执行传入的脚本。请勿在不可信进程可以同时改写的目录使用。单条请求与单个 JSON 文件各限 1 MiB。

## 把旅店改成绿色屋顶

1. 调用 voxelier_catalog 获取生成器参数范围、命令和示例。新建时用 voxelier_create 传入 scene 与 output。
2. 用 voxelier_inspect 查看 village.json 的实例名、组件体素数、世界包围盒、覆盖计数和源文档。实例计数包含被遮挡的部分，场景总数只计可见位置一次。
3. 调用 voxelier_patch 传入下方参数。也可保存为 patch.json 后执行 `voxelier call voxelier_patch patch.json --root examples/scenes`。对象按键合并，数组整体替换，null 删除键。修改 parts.house 会影响所有引用，下面只改变 inn。

```json
{
  "source":"village.json",
  "output":"spring.json",
  "patch":{"instances":{"inn":{"remap":{"5":9,"6":10}}}}
}
```

4. 用 voxelier_analyze 检查 spring.json。六个面相邻才连通。floating 统计没有任何体素接触 Z=0 的连通区域，singletons 统计单体素区域。details 最多 128 项，含来源实例。悬空灯饰可能符合设计意图。确认后再用 voxelier_repair 给出 source、output 和 max_size，仅移除不超过上限的悬空区域，输出新 VOX。清空模型会失败。
5. 用 voxelier_preview 指定 source 和 view，例如 three-quarter，可收到 320 像素 CPU PNG。用 voxelier_export 指定 source 和新的 .vox 输出。JSON 保留所有编辑信息，VOX 合并可见图层并保留材质。对外部多模型 VOX 先用 extract 提取局部模型。

## 坐标和复用

场景 size 每轴 1–256，Z 向上。最多 64 个图层、64 个组件、512 个实例、1048576 个可见体素。组件局部画布每轴 64。palette 可定义 color、metal、glass、emit。默认色号 7 为发光暖黄。组件 generator 为 custom 时在 edits 数组中绘制，例如 `[["box",0,0,0,4,4,2,3]]`。每组最多 256 条命令，参数见 @ref user_zh "命令参考"。

先执行组件 edits，再执行实例 edits。turns 每次绕 Z 轴逆时针旋转 90 度，然后将占用包围盒最小角对齐到 at。remap 按色号替换。图层按数组顺序，同层按实例名排序，后者覆盖前者。visible 为 false 时仍校验边界。至少保留一个可见体素。

## Squirrel 标准库

```js
size(40,32,32);
vx.palette();
vx.house(0,10,0);
vx.tree(26,10,0,4);
vx.planter(7,4,0,8,42);
```

可信脚本可直接调用 vx.house、vx.tree、vx.pine、vx.table、vx.bench、vx.lamp、vx.planter。前三个参数为原点，后续位置参数对应 catalog 的 args。花箱最后一个参数是 0–65535 的种子。库源文件位于 stdlib/voxelier.nut，构建时嵌入。

## Atlas 实时预览

准备包含 Union/atlas.json 和 regions 的 workspace。需要 EVEngine 构建、glslc 和 Vulkan 1.1 设备。

```powershell
cmake --build build --config Release --target voxelier_live
New-Item -ItemType Directory -Force preview
Copy-Item examples/camera.json,examples/live.html preview
build/Release/voxelier_live.exe workspace preview --watch
```

打开 preview/live.html，修改 camera.json 的 atlas、eye 和 target。坐标以体素为单位，Z 向上。监听器每 100 毫秒检查相机和清单。先写分页，最后原子发布带新 SHA-256 的清单。仅替换 VOX 不会触发更新。也可以去掉 --watch，每行输入一个 JSON 请求，读取一行统计和 preview/frame.png。settle=false 时重复请求直到 pending 为零。监听模式会主动重复。

velocity 是世界坐标下每秒移动的体素数，lookahead 默认 0.8 秒。以目标点到分区的水平距离决定 radius 和 detail。距离达到 detail 和两倍 detail 时分别合并 2×2 和 4×4 的水平采样，保留高度。视锥外的预测分区仅预载。cpuBytes 和 gpuBytes 各默认 64 MiB，限制常驻网格缓存。预算不足时优先保留可见近景，limited 表示未绘制的受限分区数。工作线程、上传暂存、固定附件和驱动开销另计。heapUsage 是驱动估算值。

将两个可执行文件放在同一目录，用 --projects 启动 MCP。调用 voxelier_live 时传 source、camera 对象和 follow=true。沿该来源发布 voxelier_revision 或 voxelier_atlas 后，响应附带同一相机的新 PNG。如果返回 previewError，版本已发布，可单独重试预览。

## 共享世界编辑器

使用包含 manifest.json 和 assets 的完整 Atlas 快照。仅有渲染分页的预览包缺少对象信息。确保两个 Release 可执行文件同目录，并安装 Python 3.12 和 Vulkan 驱动。

```powershell
python tools/editor.py workspace Origin --voxelier build/Release/voxelier.exe --browser
```

人机协作时直接使用带 --projects 的 MCP 服务，调用 voxelier_editor，传入 {"action":"open","source":"Origin"}。在本机浏览器打开返回的专属链接。持有链接的本机用户可提交修改，请勿公开链接。另行启动的编辑器不共享会话。关闭 MCP 会结束会话，之后可用已发布的版本名重新打开。

- WASD 漫游，Q/E 升降，Shift 加速，拖动主视角转向，滚轮前后移动。任一视图点击拾取，搜索实例或资产名后点击结果定位。
- 青绿色表示选中范围，橙色表示最近一次修改前后所有变更对象的合并包围盒。Frame changes 定位变更区域。俯视和东侧视图使用透视投影，飞行时定期刷新，停下时补齐。
- 修改独立对象的整数坐标后点击 Publish move。校验通过才发布到新版本目录。若出现 previewError，版本已写入，可单独重试预览。
- Agent 用 state 获取当前 seq，search 按 query 查询，frames 返回主视图、俯视图、东侧视图。携带 seq 调用 locate 或 changes 定位，camera 设置 eye、target，pick 传视图 view、帧号 frame 和左上角起算的归一化 u、v，move 传选中对象 id、坐标 at 和新版本名 output。过期操作会被拒绝。同一服务内从当前版本发布的 voxelier_revision 会自动推进共享会话。
- 三个视图各用一个常驻原生进程，网格预算分别计算。编辑器保留对象清单和拾取缓存，以目标点为中心加载 460 个体素半径内的全精度网格。浏览器接收分帧 PNG。

安装 Edge、Playwright 和 MCP SDK 后，在仓库根目录执行 `python tests/editor_e2e.py build/Release/voxelier.exe workspace`。测试复制 Saltwind Origin 到临时目录，截图写入 workspace。

### 重力摆放

选择 Saltwind 的 cargo0_266，把释放坐标设为 [245,391,40]，保留新副本名，点击 Preview drop from XYZ。三视图展示临时版本，Confirm 发布，Cancel 丢弃。物件沿世界负 Z 轴移动，保留朝向。移动独立物件时清空副本名，锚定物件需要复制。原有 Publish move 仍是直接坐标编辑。

Agent 可先运行以下只读命令检查落点，输出 placement 和 Atlas patch。正式预览还会校验世界几何与接缝。

```powershell
python tools/placement.py workspace Origin cargo0_266 245 391 40 --copy Stack
```

在 voxelier_editor 中先定位，再用最新 seq 发送以下请求。查看 placement、三张 PNG 后，携带返回的新 seq 调用 confirm 或 cancel。预览期间共享会话可调整相机。若同源版本被其他提交推进，预览失效。

```json
{"action":"drop","seq":2,"id":"cargo0_266","copy":"Stack","at":[245,391,40],"output":"CargoDrop"}
```

以每个占用体素等质量计算重心。逐列扫描至首次接触，以接触格顶面的凸包计算水平稳定余量 margin，单位为体素。重心投影在边界上或外侧时拒绝。contacts 和 footprint 分别表示接触列数与占用列数。Z=0 是世界底板。按 Atlas 分类拒绝水体和云层支撑。只判定当前物件在固定环境中的静态平衡，不模拟翻滚、反弹、浮力或下层承载破坏。

### Jolt 批量投放

EVEngine 构建通过其 eve_add_jolt 函数编译固定版本的双精度 Jolt，生成 voxelier_rigid。将它与 voxelier、voxelier_live 放在同一目录。单独模拟不需要 GPU。以下命令从完整的 Saltwind Origin 开始，输出名和轨迹文件名要未被占用。

```powershell
cmake --build build --config Release --target voxelier_rigid voxelier_live voxelier
python tools/dynamics.py workspace Origin examples/rigid_harbor.json --voxelier build/Release/voxelier.exe --trace trace.json --output Baked
python tools/rigid_replay.py workspace Origin trace.json examples/rigid_camera.json frames --voxelier build/Release/voxelier.exe
```

省略 --output 只求解并报告结果。编辑器里展开 Jolt · Batch drop，加载 examples/rigid_harbor.json，点击 Simulate & preview。Agent 可以在已打开的 voxelier_editor 会话中调用 simulate，传入最新 seq、新 output 和 batch 对象。检查 placement 及三视图后，用返回的 seq 调用 confirm 或 cancel。发布后搜索 Drop2 等实例可单独编辑。编辑器会将轨迹保存在新版本的 rigid.json。

- area 为 [x,y,宽,深]，最大 128×128。预留滚动空间。library 为新资产库前缀。每次新增 1 至 64 个刚体，单个预制件各轴不超过 24 格。id 是新实例名，asset 是原场景资产名，at 是未旋转包围盒最小角的整数坐标。初始包围盒不允许互穿。
- velocity 为格每秒，spin 为弧度每秒，mass 为千克，friction 为摩擦系数，bounce 为恢复系数。每格对应 0.2 米，世界负 Z 方向重力为 9.81 米每二次方秒。每秒求解 120 步。局部静态体素合并成盒，投放体采用凸包。云、水不提供支撑，没有浮力模拟。
- 超出局部范围、20 秒仍未休眠、无法消除穿插或重心不稳定会拒绝烘焙。连续姿态以 10 Hz 采样并补录最后一帧，每个姿态依次为 XYZ 和四元数 XYZW。回放使用原始姿态。烘焙按最终朝向重新采样 RGB 体素，保留独立实例。phase 记录四分之一格的采样偏移，adjustment 记录各轴最多两格的位置修正。原资产的锚点和特殊材质不会自动转移。
- 安装 MCP SDK、Playwright 和 Edge 后，可运行 python tests/editor_e2e.py build/Release/voxelier.exe workspace --rigid 验证人机协作、堆叠与单独编辑。

### 程序化物理场景

从包含完整资源的 Saltwind Origin 创建一个独立的行会住宅，再在新版本里模拟坍塌。已含 GuildQuay 的演示包可跳过第一行。

```powershell
python tools/world.py workspace --revision examples/quay_house.json --voxelier build/Release/voxelier.exe
python tools/dynamics.py workspace GuildQuay examples/harbor_effects.json --voxelier build/Release/voxelier.exe --output After --trace trace.json
python tools/rigid_replay.py workspace GuildQuay trace.json examples/effects_camera.json frames --voxelier build/Release/voxelier.exe
```

编辑器打开 GuildQuay，展开 Jolt 面板并选择 harbor_effects.json。MCP 沿用 simulate，batch 传入该文件的 JSON 内容。携带最新 seq 调用 effect，id 取 House、Freight、Timber 或 Stones，不传 id 回到总览。确认前检查 placement.removed 和每组成员。confirm 发布，cancel 丢弃。

- effects 与 bodies 二选一。area、library 和 Jolt 限制沿用批量摆放。所有组一起求解，合计最多 64 个刚体。seed 和组 id 决定初始扰动，实例名为组名加下划线和序号。
- rubble 以两列倾倒碎石，cargo 分层释放货箱，logs 分行散布并旋转落木。每组指定 id、kind、asset、整数释放坐标 at 和 count。strength 调整速度和角速度，范围为大于零且不超过 3。
- collapse 可以通过 target 指向独立实例，在新版本中将其替换为碎块。也可以提供 asset 和 at 临时生成一栋建筑再拆分。chunk 为切块最大边长，默认 12 格。按网格切块后向下层施加更强的向外初速度。根据最终最高点检查高度是否至少降低 15%。该模型没有计算材料断裂或梁柱受力。
- attempts 为 1 到 8，默认 1。休眠超时、越界、无稳定落点或坍塌高度不达标时递增种子重试。查看 placement.seed 和 retries。道路接缝上方预留四格净空，最终发布仍需通过独立接缝审计。回放必须以模拟前的版本为背景。
- 在已有 Origin 和 GuildQuay 的工作区，用 python tests/editor_e2e.py build/Release/voxelier.exe workspace --effects 测试四组预览、发布与单独移动落木。

## 定点破坏与承重关系

从中世纪港口 Origin 创建 TimberQuay。对照试验使用 break_panel.json 和不同的输出名。最后一条命令需要 Edge、Playwright 和 MCP。

```powershell
$cli = "build/Release/voxelier.exe"
python tools/world.py workspace --revision examples/quay_structure.json --voxelier $cli
python tools/dynamics.py workspace TimberQuay examples/break_column.json --voxelier $cli --output Broken --trace chain.json
python tools/rigid_replay.py workspace TimberQuay chain.json examples/structure_camera.json frames --voxelier $cli
python tests/editor_e2e.py $cli workspace --structure
```

在 voxelier_editor 中用 pick 返回的 picked 世界体素坐标填写 batch.structure.hit，或勾选 Use picked voxel 以覆盖文件中的坐标。用 simulate 预览，检查 placement.structure，按构件 ID 用 effect 定位，最后 confirm 或 cancel。原版本保持不变。

- members 映射 1–64 个独立实例到 role（column、wall、beam、roof）、weight（默认体素数）与 capacity（默认 1e9）。单件每轴最多 24 格，单次最多释放 64 块。未列入的场景对象作为固定环境。
- 半径 radius 为 0–32 格。球内有体素就判整个构件失效，半径决定切除范围。请把需要独立破坏的墙段拆开建模。完全抹除构件、未命中、初始失稳和循环支撑都会报错。
- 按实际上下接触面积分配竖向荷载，用载荷中心和支撑凸包判断倾覆。检查 supports、baseline、load、lost、reason 和 wave。每轮间隔 delay 为 1–120 个 1/120 秒步长，默认 18。direction 为水平冲量方向，strength 大于 0 且不超过 2，调节碎片初速度。
- 先推算失效顺序，再用 Jolt 模拟分批释放、碰撞和堆积。超载构件压碎底层。默认不计算撞击引起的二次损伤。

### 邻接结构的碰撞反馈

从 TimberQuay 增建摊位，使用重新编译的 voxelier_rigid。

```powershell
python tools/world.py workspace --revision examples/quay_booth.json --voxelier $cli
python tools/dynamics.py workspace QuayBooth examples/chain_booth.json --voxelier $cli --output BoothAfter --trace BoothTrace.json
python tests/editor_e2e.py $cli workspace --feedback
```

将邻接建筑也列入 members。在可撞断的构件上设置 impactLimit（1e-6 至 1e9 N·s）。Jolt 在新接触时估算单个接触流形的法向冲量，达到阈值后，在同一次模拟内释放该构件、重算承重并安排后继失效。受击块沿法线获得近似初速度。已安排失效的构件不会重复触发。此模型没有材料应力或疲劳累积，多点同时碰撞的估算可能偏离实际值。

用 placement.structure 检查 tick、striker、impulse 和 peakImpulse。对照试验仅把 Stand.impactLimit 从 4 改为 4000，比较相同 seed 下的横梁和棚顶。启用反馈时 64 个刚体的上限包含待命构件，易碎构件按最大边长 3 格预切分，未失效的实例保留原样。
