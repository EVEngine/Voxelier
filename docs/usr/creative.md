# 参考图与创作反馈 {#creative_zh}

## 月蛾实验

使用新文件名。完整版包含 sprite 和 refine，核心版可直接从已有 PNG 或 JPEG 开始。模型输入可用单模型 VOX 或场景 JSON。风格化和反馈修正会输出新的扁平 VOX，编辑工程应另行保留。

```sh
voxelier build examples/moth.nut moth.vox
voxelier sprite moth.vox front.png front 256
voxelier reference front.png volume.vox 64 14 round 16
voxelier style volume.vox lilac.vox orchid
voxelier score lilac.vox
voxelier refine lilac.vox tuned.vox three-quarter 4
voxelier build examples/scout.nut scout.vox
voxelier style scout.vox transferred.vox front.png
voxelier autorig scout.vox auto.json
voxelier game scout.vox actor.glb 0 auto.json
```

## 图像和颜色

sprite 将指定视角渲染到透明 PNG，边长 16–512。reference 先裁掉透明边缘，按最长轴缩放至 2–256 格，以像素中心最近邻取样。透明度低于 128 的位置留空。JPEG 的背景也会参与建模。图像对应 XZ 面，深度沿 Y，取值 1–256，总量不超过 1048576 个体素。颜色数范围 1–255。

- flat 等厚挤出，适合像素图标。
- relief 按亮度分配厚度，背面平齐。
- round 按到轮廓的距离向两侧鼓起。单视图无法确定遮挡处的实际几何。

style 支持 auto 自动拉开亮度并调整饱和度，以及 ember、lagoon、orchid、frost、forest 五套配色。传入图像文件名会提取最多 12 个代表色。预设和参考图按原有明暗顺序分配颜色。已有材质记录的槽位保持不变。

## 对称和自动绑定

Squirrel 和 JSON edits 中的 symmetry(mask) 影响后续绘制笔刷。X、Y、Z 分别是 1、2、4，相加同时开启多轴，0 关闭。镜像面在当前选区中心，镜像笔刷先合并再应用布尔操作。已有几何的变换和材质操作不会被重复执行。

autorig 用于朝负 Y、直立、双腿有间隙的双足角色。建议角色居中，双臂贴近躯干。程序沿高度查找双腿连接处，从肩部截面估算双臂并划分头部。输出身体、头、四肢六根骨骼，附带一秒循环旋转关键帧。请检查自动生成的包围盒和枢轴，披风、裙摆和非人形可能需要修改或手工绑定。参见 @ref game_zh "骨骼格式"。

## 分数和迭代

score 按落地接触 25 分、悬空区域 35 分、单体素区域 15 分和色板亮度范围 25 分计算。另列 X 轴几何对称率，不计入分数。悬浮装饰或单色模型可能符合设计意图。

refine 对至多 262144 个体素执行 1–6 轮，每轮最多比较三种明暗调整。使用固定视角的 128 像素 CPU 透明预览，统计前景像素。目标均值为 0.53、标准差为 0.22，对亮度小于 0.04 或大于 0.96 的像素另扣分。仅保留改善的候选，无改善即停止。输出包含 before、after 和 trials。几何和材质槽不变。此指标衡量指定视角的明暗分布，不代表艺术偏好。

## MCP 参数

- voxelier_reference 使用 source、resolution、depth、mode、colors、output。
- voxelier_style 使用 source、style、output。
- voxelier_autorig 使用 source、output，结果中的 rig 可传给 voxelier_game。
- voxelier_score 使用 source。
- voxelier_refine 使用 source、view、steps、output，并返回最终预览。

MCP 文件置于工程根目录。使用简短英文文件名，禁止覆盖。算法在本地执行，无需模型权重或远程推理。
