# 第一个体素模型 {#user_zh}

从仓库根目录运行。示例使用 Visual Studio 与 PowerShell。

```powershell
cmake -S . -B build/core -DVOXELIER_WITH_EVENGINE=OFF
cmake --build build/core --config Release
./build/core/Release/voxelier build examples/cabin.txt cabin.vox
./build/core/Release/voxelier inspect cabin.vox
```

两条命令都应返回尺寸 [24,20,20]、3426 个体素、9 个已用色号。输出文件必须是新路径。

每行一条命令，整行注释以 # 开头。坐标从零开始，Z 向上。
- size X Y Z 定义尺寸，各轴 1–256。
- color I RRGGBB 定义十六进制颜色，色号 1–255。
- box X Y Z X2 Y2 Z2 I 填充含两端的范围，后画覆盖前画。

把小屋配方的第 4、5 号颜色换成深蓝和浅蓝，再写到另一个文件即可改变屋顶。成功时标准输出为 JSON，处理失败返回 1，用法错误返回 2。

仅接受 VOX 150 单模型，依次含 SIZE、XYZI 和 RGBA。多模型、额外场景块和省略调色板的文件会被拒绝。上限为 1048576 个体素和 4194304 次填充。

完整引擎构建另有 voxelier surface cabin.vox cabin.obj，使用 EVEngine 体素面解码，输出无颜色、Z 向上的外露四边形。
