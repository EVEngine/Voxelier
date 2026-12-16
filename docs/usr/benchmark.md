# AI 创作与标准评测 v1 {#benchmark_zh}

```sh
voxelier author benchmark/v1/courier.png robot.vox character 48
voxelier part robot.vox head.vox character head
voxelier game robot.vox robot.glb 0
python tools/benchmark.py --voxelier ./voxelier --output run1
```

## 从渲染反馈修正模型

```sh
voxelier iterate benchmark/v1/courier.png fitted.vox character 48 6
python tools/benchmark.py --voxelier ./voxelier --steps 6 --output fitted-run
```

MCP 调用 voxelier_iterate，参数与 voxelier_author 一致，另传 steps（1 至 6）。每次从原图重新构建，输出到新文件。Agent 可读取 feedback.before、after 和 trials。每轮依次尝试修剪颜色冲突的凸角、仅修剪相邻表面颜色兼容的凸角、重着色、仅重着色单视图表面。首个符合条件的候选进入下一轮。无改善时停止。

用四个正交深度缓冲定位可见体素，以无光照调色板颜色对比配准原图。rgbMAE 为四面等权平均的通道绝对误差，范围 0 到 255，只统计双方均有前景的像素。每面误差不得增加，平均值必须下降。几何修改还必须保持四面轮廓完全不变、单连通且落地。日志内 removed 和 repainted 为本次尝试的数量，只有 accepted 为真才计入修改。保持轮廓也会保留原有轮廓错误。无法由这四面确定的内部结构、材质语义和光照效果仍需另行检查。

--render 另外生成 GPU 或 CPU 路径追踪预览。算法评估用的是同一组参考视图，不能用颜色误差替代独立的三维精度测试。tests/views.py 用已知削角立方体单独验证体素坐标。原有 author 和基线评测命令保持不变。

## 输入与评测

在 Windows 上将 ./voxelier 替换为实际 exe 路径。命令要求新的输出路径。MCP 依次调用 voxelier_author（source、output、category、edge）和 voxelier_part（source、output、category、label）。从 parts 选择标签。保留原坐标，可分别编辑。左右指正视图的左右。

输入为偶数宽高的 2×2 图，从左到右、从上到下为正、右、背、左。建议正交、纯色背景、四边留白、无阴影文字。category 可选 character、building、plant 或 prop，最长边 16 至 96 格。外部生成脚本 tools/generate_views.py 可加 --category 进入同一流程，默认仍按 @ref views_zh 处理。原生命令离线运行。

各格独立估计背景并裁剪，按相对高度配准并镜像背面和左面。相邻轮廓支持时允许单面推断，按最近方向取色并缩减至 32 色。inferredPixels 与 fallbackVoxels 记录推断量。材质和分区依赖颜色与位置规则。检查发光、金属、细孔及被遮挡的凹面。白色物体可能与白底混淆。

benchmark/v1/manifest.json 固定内置 image_gen 生成的四张原图、提示词、哈希、阈值与正面检查点。模型修订号未知。重跑读取原图。每张测 32、48、64 格。检查点以裁剪框左下为原点，归一化水平和高度，读取最前体素。每例四个部件点，部分点另查材质。点位来自人工观察，仅供回归。

summary.csv 中 meanIoU 是四个配准视图与重投影的轮廓交并比均值，viewIoU 取最差面。rawOppositeIoU 与 oppositeIoU 分别取配准前后两对相反视图的较低值。没有真实三维标注。木屋烟囱方向冲突、植物叶片连成块和提手开孔需人工检查。

--render --device gpu 另存 48 格路径追踪预览。--check 临时运行功能与异常测试。校验原图、重复输出、部件无重叠且拼合一致、GLB 三角形数。--strict 在质量复核项非空时返回 2。初次基线有三个复核项，48 格机器人眼灯和 32、48 格木屋窗户。
