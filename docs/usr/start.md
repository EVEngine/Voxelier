# 用 Squirrel 制作发光灯塔 {#user_zh}

需要 C++20 与 CMake 3.24+。在仓库根目录运行以下 PowerShell 命令。

```powershell
cmake -S . -B build/core -DVOXELIER_WITH_EVENGINE=OFF
cmake --build build/core --config Release
$cli = "./build/core/Release/voxelier.exe"
& $cli build examples/beacon.nut day.vox
& $cli edit day.vox examples/night.nut night.vox
& $cli inspect night.vox
```

请使用新输出路径。灯塔尺寸为 64 × 64 × 64，实际占用 23135 个体素。夜景使用 12 个色号，其中 594 个体素使用发光材质。成功输出 JSON。处理失败返回 1，用法错误返回 2。

## 脚本接口

使用可信的 UTF-8 Squirrel 3.1 源码（最多 1 MiB）。每次执行使用独立虚拟机。未链接系统和文件库，但没有执行时间或内存隔离。调用方运行外部脚本时应提供隔离和超时。

```js
size(32,32,32);
color(1,0x305080);
color(2,0xffbb44);
sphere(15,15,15,12,1);
mode(SUBTRACT);
cylinder(15,15,0,6,32,1);
mode(UNION);
box(14,14,14,16,16,16,2);
emit(2,70,1);
```

参数均为整数。坐标从零开始，Z 向上，范围包含两端。轴常量为 X、Y、Z。建模时先调用一次 size，编辑脚本直接使用输入模型。

| 调用 | 含义 |
| --- | --- |
| size(x,y,z) | 各轴 1–256，最多 1048576 个占用体素 |
| color(id,rgb) | 色号 1–255，颜色为 0xRRGGBB |
| box(x,y,z,x2,y2,z2,id) | 实心盒，两个端点相同即单个体素 |
| sphere(x,y,z,r,id) / ellipsoid(x,y,z,rx,ry,rz,id) | 中心及正半径 |
| cylinder(x,y,z,r,h,id) / cone(x,y,z,r,h,id) | 底面中心、半径、高度，沿正 Z 轴 |
| line(x,y,z,x2,y2,z2,id) | 一格宽线段 |
| curve(x0,y0,z0,x1,y1,z1,x2,y2,z2,x3,y3,z3,id) | 三次贝塞尔，两个中间控制点 |
| mode(UNION / SUBTRACT / INTERSECT) | 持续生效。并集覆盖颜色，交集保留原色。减法和交集仍需有效色号 |
| select(x,y,z,x2,y2,z2) / all() | 限制后续操作区域或恢复全选。图元必须在画布内 |
| clear() / paint(id) | 清除选区或为其中已有体素改色 |
| mirror(axis,copy) | 绕选区中心反射。1 保留原件，0 移动 |
| rotate(axis,turns) | 绕选区中心按右手规则旋转，单位 90°。奇数次要求旋转平面为正方形 |
| extrude(axis,distance) | 沿轴挤出，允许负数和超出选区，保留已有体素，越出画布报错 |
| gradient(axis,first,last) | 按选区位置分配连续色号，需事先逐个定义 |
| shade(id) / outline(id) | 为上表面改色，或在选区内沿六邻域添加一层轮廓 |
| emit(id,strength,power) | 该色号全局发光。亮度 1–100，功率 0–4，亮度 0 清除该色号材质 |
| quantize(n) | 全局加权中位切分，最多 n 色，重新编号。带材质的已用色号独占名额，名额不足报错 |

## 文件兼容性

读取 VOX 150/200，含默认调色板和显式 RGBA。支持单模型及共享调色板与材质的 PACK。扁平导出为 VOX 150。`voxelier graph scene.json out.vox` 与 MCP `voxelier_graph` 写出 VOX 200 场景图，保留实例、图层和烘焙后的旋转。
可用 inspect 查看多模型，再用 extract scene.vox 0 part.vox 提取零基索引的局部模型。提取保留颜色和 MATL，忽略实例变换、图层、显示顺序、相机与其他场景信息。直接编辑带场景元数据的文件将报错。
pack pair.vox a.vox b.vox 创建同调色板、同材质的模型包，最多 256 个模型，合计最多 4194304 个体素。读取 MAIN 内容上限 64 MiB。
完整引擎构建还支持 surface input.vox output.obj，输出无颜色的外露面，不保留发光。旧版文本配方见 examples/cabin.txt。

## 无窗口渲染

使用完整引擎构建。命令行不需要显示窗口。将示例中的 night.vox 放在当前目录。

```powershell
./voxelier.exe render night.vox --renderer pathtrace --device gpu --size 1024 --samples 512 --view three-quarter --sun 0.34 --sky 0.13 --bloom 0.11 --output lighthouse.png
./voxelier.exe render day.vox --views front,back,left,right,top,iso --output day.png
```

多视图会在扩展名前添加视角名（例如 day-front.png）。仅接受单个本地模型，含场景元数据的文件请先 extract。输出目录需存在，已有文件不会覆盖。

| 参数 | 含义 |
| --- | --- |
| --renderer | preview 默认 8 次采样，短程环境遮蔽。pathtrace 默认 64 次采样，最多 8 段路径 |
| --device | auto 优先 Vulkan，失败时使用 CPU。cpu 或 gpu 强制对应后端 |
| --size / --samples | 正方形 PNG 边长 16–2048 像素。每像素 1–4096 次采样 |
| --view / --views | 正交视图 iso、three-quarter、front、back、left、right、top、bottom，逗号分隔 |
| --sun / --sky | 太阳光和环境光倍率 0–16。均为零时可单独观察发光材质 |
| --exposure | 线性色调映射前倍率 0.01–16 |
| --denoise / --bloom | on 或 off 控制保边降噪，辉光强度 0–1，设为 0 关闭 |

脚本用 metal(id,roughness) 和 glass(id,roughness) 设置金属与玻璃，粗糙度取整数 0–100。每个色号仅一种材质。玻璃默认折射率 1.5，支持直线透光阴影，不计算焦散。发光材质可照亮其他表面，辉光属于后处理。局部光源采样有亮度限制。算法不复刻 MagicaVoxel 的色调映射或摄影机设置。
