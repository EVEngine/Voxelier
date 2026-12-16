# 专业体素创作 {#pro_zh}

## 从网格到游戏资产

在项目根目录运行，使用未占用的输出名。render 和 sheet 需要 EVEngine 版。最后打开 examples/player.html 播放生成的图集。

```sh
voxelier build examples/highlands.nut highlands.vox
voxelier render highlands.vox --output hills.png --renderer pathtrace --fog 0.0015 --warmth 0.24 --azimuth 15
voxelier voxelize examples/gem.obj gem.vox 64 solid
voxelier call voxelier_process examples/jade.json
voxelier animate examples/walk.json walk.vox
voxelier extract walk.vox 3 pose.vox
voxelier sheet examples/walk.json examples/ranger.png three-quarter 256 4
```

voxelize 根据最长轴等比缩放到 2–256 格。surface 在三角形和体素相交处着色。solid 从外部沿六邻域遍历空白，剩余封闭空间填入第一个色号。开口会漏填，封闭的内腔也会填满。网格文件最多 32 MiB、50 万个三角形，复杂网格可降低分辨率。

- OBJ 采用 Z 向上，支持正负索引，凸多边形按扇形拆分。支持 vt 和 MTL 漫反射贴图。
- glTF 和 GLB 读取活动场景、节点变换、三角形和最多 255 种基础色。Y 向上转换为 Z 向上。支持内嵌缓冲区与同目录简单文件名的 .bin，缓冲合计上限 64 MiB。请先烘焙蒙皮、形变和实例，解压几何，转换稀疏访问器。贴图采样详见 @ref game_zh "资产管线"。
- 请使用可信本地资产。MCP 沿用 @ref agent_zh "工程目录约束"。

## 雕刻与材质

```js
size(64,64,40);
vx.palette();
ramp(21,30,0x284f53,0xc8d881);
terrain(21,30,23,72,20);
select(0,0,0,63,63,3);
texture(8,10,8,45);
all();
stroke(20,24,2,32,24,28,6,13);
mode(SUBTRACT);
stroke(21,18,16,32,32,16,3,13);
mode(UNION);
smooth(1);
quantize(12);
```

以下命令可用于 Squirrel 或 JSON 命令数组。ramp 和 dielectric 写在 palette 中，其余造型操作写在 edits 中。

| 命令 | 参数和行为 |
|---|---|
| stroke(x,y,z,X,Y,Z,r,id) | 球头笔刷，半径 1–32，受选区和布尔模式约束 |
| smooth(n) | 同步更新 1–8 次。六邻域中少于三个邻居的体素被移除，至少四个邻居的空格被填入 |
| erode(n,min) | 迭代 1–8 次，删除邻居少于 min 的体素，min 为 1–6 |
| terrain(first,last,scale,seed,height) | 三层值噪声生成选区内起伏，height 为最大厚度 |
| texture(first,last,scale,seed) | 三维噪声给已有体素换色。两种噪声都接受尺度 1–256 和种子 0–65535 |
| ramp(first,last,rgbA,rgbB) | 在两个 RGB 端点之间按通道平方插值，生成连续色带 |
| dielectric(id,roughness,ior100) | 玻璃粗糙度 0–100，折射率乘 100 后取 100–250 |
| quantize(n) | 依据使用频率压缩调色板，保留材质。对完整模型执行 |

新生成器 vx.tower、vx.rock、vx.island、vx.ranger、vx.cart 和 vx.crystal 的参数范围见 voxelier_catalog。CPU 和 Vulkan 共用雾密度 --fog、暖色混合 --warmth（均为 0–1）及太阳旋转 --azimuth（正负 360 度）。雾按光程指数衰减，玻璃阴影使用直线透光近似，金属采用视角相关反射。

## 组件和逐帧动画

参考 examples/walk.json。scene 是基础工程。fps 为 1–60，frames 含 1–64 个相对基础工程的独立合并补丁，空对象沿用基础姿势。tracks 按实例名指定关键帧数组，每个元素是 [帧号,x,y,z,turns]。从第 0 帧开始，位置线性插值后取整，旋转保持到下一关键帧。逐帧补丁最后应用，可改变组件参数、局部 edits 或图层可见性。

所有帧共享画布、调色板和材质，合计最多 1048576 个占用体素。多帧导出为 VOX PACK，按序存放模型。播放速度和轨道保留在 JSON。sheet 使用整段动画的包围盒及固定相机，按行输出透明 PNG，每格 16–512 像素，最长边 8192，最多 16777216 像素。

## 新增 MCP 工具

- voxelier_voxelize 接收 source、resolution、fill 和 output。
- voxelier_process 接收 source、program 和 output。program 可含 palette、edits、colors，最后一项是全局量化目标。参考 examples/jade.json。
- voxelier_animate 接收内联 clip 和 output。voxelier_sheet 另需 view、size 和 columns。
- voxelier_render 接收 source、view、light 和 output，保存并返回 320 像素 CPU 光追 PNG。light 可设 fog、warmth、azimuth、sun 和 sky。高分辨率及 GPU 出图使用 render 命令。
