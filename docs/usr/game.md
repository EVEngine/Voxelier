# 游戏资产生产管线 {#game_zh}

## 从体素导出 GLB

```sh
voxelier build examples/scout.nut scout.vox
voxelier game scout.vox scout.glb 0 examples/rig.json
voxelier build examples/highlands.nut hills.vox
voxelier game hills.vox hills.glb 0
voxelier game hills.vox distant.glb 2
voxelier voxelize examples/gem.obj shell.vox 256 surface
```

game 读取单模型 VOX 或工程 JSON，生成自包含 glTF 2.0 二进制。体素单位为 1，坐标从 (X,Y,Z) 转换到 (X,Z,-Y)。同平面、同色号、同骨骼的外露面合成矩形。骨骼之间保留接触面，方便旋转。每个色号输出独立材质，玻璃使用透明混合近似，发光颜色保留，功率与光追效果需要在目标引擎调节。单个网格最多 50 万个四边形。

LOD 0–4 的分组边长为 1、2、4、8、16 个体素。每组以出现最多的非空材质和骨骼组合代表，边缘裁到原画布。较粗层级可能填平小孔、丢失小部件，角色建议先用 0 级。每级是独立文件，由游戏根据距离切换。

MCP 工具 voxelier_game 接收 source、output、lod 和 rig。静态模型传空数组。CLI 的 rig 文件与 MCP 的内联数组采用相同结构，参考 examples/rig.json。

## 刚性骨骼

骨骼按父节点在前的顺序排列，最多 128 根。每根有唯一 name、父索引 parent、体素空间的绝对旋转中心 pivot。根节点 parent 为 -1，接收未分配的体素。其他骨骼使用包含两端的 box [x,y,z,X,Y,Z]，后写的区域优先。每个体素绑定一根骨骼，权重为 1。keys 可选，每项为 [秒,qx,qy,qz,qw]，按时间递增，表示父空间中的局部旋转。支持一个旋转片段。导出包含逆绑定矩阵、关节、权重和动画轨道。

## 网格与贴图输入

最长轴 2–256 格，最多 1048576 个占用体素。实心填充超限时请降低分辨率或改用 surface。支持 OBJ 的 vt 和单个同目录 MTL 的 map_Kd，以及 glTF、GLB 的基础色贴图。支持 PNG、JPEG，解码总量上限 16777216 像素。同目录资源使用简单文件名。glTF 还支持内嵌图像。最近邻采样按三角形重心坐标插值，使用 RGB，忽略透明度和其他贴图通道。请先烘焙 UV 变换。超过 255 色时按体素频率进行中位切分。

## EVEngine 资产包

安装 Python 3 和提供 eve asset 的 EVEngine SDK。将 eve 与 voxelier 加入 PATH，或通过 --eve 和 --voxelier 指定路径。目标目录须尚不存在，父目录须存在。

```sh
python tools/cook.py hills.vox Hills --name demo.hills --levels 3
python tools/cook.py scout.vox Scout --name demo.scout --rig examples/rig.json --levels 1
```

脚本按资产名与 LOD 生成稳定 UUID。每级执行 import、validate、cook、validate。成功后生成 manifest.json、GLB、通用 .eva 及平台 .evpack。默认目标跟随当前平台：Windows 为 windows-x86_64-vulkan，Linux x86_64 为 linux-x86_64-vulkan，Apple Silicon 为 macos-arm64-vulkan。可用 --target 指定 SDK 支持的其他目标。资产名需在项目内保持唯一。
