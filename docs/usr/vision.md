# 视觉模型与艺术指导 {#vision_zh}

```sh
python -m pip install -r tools/requirements-vision.txt
python tools/fetch_clip.py clip32
python tools/vision.py --model clip32 --voxelier ./voxelier --category character --goal "a voxel robot with luminous eyes" --edge 48 benchmark/v1/courier.png robot-run
python tools/benchmark.py --vision clip32 --voxelier ./voxelier --steps 6 --output directed
python tests/vision.py
```

建议使用独立 Python 3.12 环境及带渲染器的 Voxelier。替换可执行文件路径并使用新目录。首次下载固定修订的 Xenova/clip-vit-base-patch32，来源见 https://huggingface.co/Xenova/clip-vit-base-patch32 。三个文件通过 SHA-256 校验后，推理使用 ONNX Runtime CPU。模型权重不随仓库分发。脚本不上传素材。

Agent 读取标准输出的 JSON 或 vision/vision.json。传入英文目标、category 和四视图。--rounds 为 1 至 3，默认 2。--tone warm 或 --tone cool 可排除相反方向的调色提案，实际颜色受现有调色板限制。model.vox 和 model.glb 是最终结果。保留 initial.vox 和每次尝试的模型或拒绝原因。

四视图的平均 CLIP 特征用于类别排序和外观约束。原生分区提供候选区域，取每个部件可见面积最大一面的颜色投影，单独识别类别并计算与目标的相似度。预测去除候选间共同的文本偏差，左右合并。局部 CLIP 预测可能出错，保留原生标签。遮挡假设由四个方向的首个可见标签投票产生，至少三票才记录。只在背后有一致支撑的位置尝试凹槽，另尝试补齐已有灯光区域和调整同材质颜色。保持四面轮廓和单连通落地结构，累计最多削去 2%。

选择标准为正面与三分之四视角的平均目标余弦相似度增加超过 0.0002，参考相似度相对初始下降不超过 0.005。iso 仅作留出验证。分数不是概率，也不能代替美术判断。遮挡测试隐藏表面点后对照原分区，内部无真实标注。fittedMAE 仅反映艺术调整前的 iterate 结果。

使用 @ref benchmark_zh 的原始检查点，并从 tools/vision_goals.json 读取固定的艺术目标。clipPartHits 是在初始候选区域上识别部件的命中数。hits 是最终模型用原几何规则检查的命中数。类别输入由调用者提供，独立的类别排序不改写该输入。每组重跑两次并比较模型和决策。
