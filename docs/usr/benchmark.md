# AI 创作与标准评测 v1 {#benchmark_zh}

```sh
voxelier author benchmark/v1/courier.png robot.vox character 48
voxelier part robot.vox head.vox character head
voxelier game robot.vox robot.glb 0
python tools/benchmark.py --voxelier ./voxelier --output run1
```

在 Windows 上将 ./voxelier 替换为实际 exe 路径。命令要求新的输出路径。MCP 依次调用 voxelier_author（source、output、category、edge）和 voxelier_part（source、output、category、label）。从 parts 选择标签。保留原坐标，可分别编辑。左右指正视图的左右。

输入为偶数宽高的 2×2 图，从左到右、从上到下为正、右、背、左。建议正交、纯色背景、四边留白、无阴影文字。category 可选 character、building、plant 或 prop，最长边 16 至 96 格。外部生成脚本 tools/generate_views.py 可加 --category 进入同一流程，默认仍按 @ref views_zh 处理。原生命令离线运行。

各格独立估计背景并裁剪，按相对高度配准并镜像背面和左面。相邻轮廓支持时允许单面推断，按最近方向取色并缩减至 32 色。inferredPixels 与 fallbackVoxels 记录推断量。材质和分区依赖颜色与位置规则。检查发光、金属、细孔及被遮挡的凹面。白色物体可能与白底混淆。

benchmark/v1/manifest.json 固定内置 image_gen 生成的四张原图、提示词、哈希、阈值与正面检查点。模型修订号未知。重跑读取原图。每张测 32、48、64 格。检查点以裁剪框左下为原点，归一化水平和高度，读取最前体素。每例四个部件点，部分点另查材质。点位来自人工观察，仅供回归。

summary.csv 中 meanIoU 是四个配准视图与重投影的轮廓交并比均值，viewIoU 取最差面。rawOppositeIoU 与 oppositeIoU 分别取配准前后两对相反视图的较低值。没有真实三维标注。木屋烟囱方向冲突、植物叶片连成块和提手开孔需人工检查。

--render --device gpu 另存 48 格路径追踪预览。--check 临时运行功能与异常测试。校验原图、重复输出、部件无重叠且拼合一致、GLB 三角形数。--strict 在质量复核项非空时返回 2。初次基线有三个复核项，48 格机器人眼灯和 32、48 格木屋窗户。
