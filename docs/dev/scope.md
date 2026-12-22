# 功能边界与路线 {#scope_zh}

Voxelier 是 Agent 体素资产工作室。外部 Agent 负责推理。Voxelier 负责确定性建模、检查、渲染反馈、场景图回写和游戏导出。EVEngine 负责运行时。世界生成、共享编辑器和 Jolt 物理作为可选能力保留。Avatelier 通过标准文件交换资产，无直接依赖。

- 0 工程基础。子模块裁剪、Windows / Linux / Mac 核心与引擎 CI、双语文档。
- 1 已实现稀疏模型、默认与显式调色板、多模型 PACK、发光材质和场景局部提取。`graph` 与 `voxelier_graph` 写出 MagicaVoxel 场景图。
- 2 已实现图元、曲线、选区、布尔操作、镜像、旋转、挤出、量化与表面着色。
- 3 Squirrel 建模与编辑已可用，内置 stdio MCP 服务，花箱支持种子。
- 4 反馈。已实现 CPU、Vulkan 正交多视图与离线光追，支持连通性分析和悬空组件清理。
- 5 已实现组合。命名组件、图层、实例和静态场景。建筑、植物等生成器由脚本库提供。
- 6 已支持静态网格体素化、组件轨道、逐帧补丁、VOX PACK 和透明精灵图。

主路径是工作室闭环：配方或参考图 → 可编辑场景 → 检查与渲染 → 扁平 VOX、场景图 VOX、GLB 与 EVEngine 包。不规划传统建模 GUI 或内置模型训练。刚性蒙皮和 EVEngine 打包已可用。Saltwind、Atlas 与物理烘焙见 Agent 指南中的可选章节。
