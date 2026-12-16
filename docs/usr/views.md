# 多视图重建和外部生成服务 {#views_zh}

## 用对齐视图重建

```sh
voxelier build examples/scout.nut scout.vox
voxelier project scout.vox front.png front color
voxelier project scout.vox front-depth.png front depth
voxelier cutout photo.png clean.png 32
voxelier reconstruct views.json model.vox
voxelier compare model.vox views.json
voxelier correct model.vox views.json adjusted.vox
```

这些是独立命令示例。photo.png 是可选的不透明输入。用自己的图片或为每个方向分别执行 project，准备好所有图片后再重建。examples/views.json 提供六视图方案模板。图片和方案放在同一个目录，使用简单英文文件名。CLI 的计划参数是文件路径，MCP 的 plan 参数是内联对象。

```json
{
  "size": [9,7,16],
  "colors": 64,
  "views": {
    "front": {"image":"front.png","depth":"front-depth.png"},
    "right": {"image":"right.png"},
    "back": {"image":"back.png"}
  }
}
```

- 至少提供两个互相垂直的方向。正面和背面不能单独确定厚度。size 是 XYZ 体素尺寸，每轴 1–256。总占用上限 1048576。colors 默认为 255。
- 所有输入使用同一正交画布，保留透明留白。不要单独裁剪和居中。正面朝画面右侧为 +X，背面为 -X，右视图为 +Y，左视图为 -Y，以上四个方向画面向上为 +Z。顶视图向右为 +X，底视图为 -X，两者向上为 +Y。对向视图的左右留白也应镜像，尤其是相差一个像素时。
- project 按体素输出一格一个像素的颜色图或深度图。输入图按最近邻缩放到对应面。透明度小于 128 为空。深度图与对应颜色图尺寸必须相同，使用红通道，0 为最近，255 为最远，线性映射到该轴的体素层，透明处忽略深度。推荐无损 PNG。
- 在任意视图附加 tolerance（0–255）可启用背景分离。cutout 可单独预览。程序从四角选择代表色，仅移除与边界相连、RGB 欧氏距离不超过阈值的像素。如果角落已有透明像素则沿用透明度。均匀背景效果最佳。

## 评估和几何修正

重建取各视角轮廓的交集，排除位于测量深度前的空间。新模型优先采用靠近测量表面的颜色，无法观测的背面、封闭空腔和内部配色不保证还原。compare 报告各方向轮廓交并比、缺失和多余像素、深度不符数量、左上角为原点的误差像素包围盒。agreement 为所有视图中同时满足轮廓和已知深度的前景命中数除以前景并集数，不衡量颜色。

correct 要求模型与方案画布相同。它移除与约束冲突的体素，给未覆盖射线或缺失的深度表面补点，新增点使用原调色板中最接近的已用颜色。保留其他位置及材质。不会覆盖源文件或写出一致性下降的版本。结果可能仍有冲突，请检查 after 和实际渲染。

MCP 工具包括 voxelier_project（source、output、axis、channel）、voxelier_cutout（source、output、tolerance）、voxelier_reconstruct（plan、output）、voxelier_compare（source、plan）和 voxelier_correct（source、plan、output）。输出文件需使用新名称。投影与背景分离还会返回不超过 512 KiB 的 PNG 预览。Agent 可以循环比较、修改、重新投影。

## 可选的图像生成适配器

安装 Python 3 和 Pillow 后，按左上正面、右上右侧、左下背面、右下左侧排列一张正方形四宫格，四格等大，不要分隔线或文字。下面的离线命令要求 voxelier 在 PATH 中，也可通过 --voxelier 指定程序。

```sh
python tools/generate_views.py --sheet sheet.png --edge 64 --tolerance 32 new_project
```

仅在显式传入 --endpoint 时请求外部服务。用 --endpoint URL --model MODEL --prompt TEXT 替换 --sheet sheet.png。程序发送文本提示和固定参数 n=1、size=1024x1024、response_format=b64_json，要求 JSON 返回 data[0].b64_json。可通过环境变量 VOXELIER_IMAGE_KEY 设置 Bearer 凭据。仅允许 HTTPS 或本机回环 HTTP，不跟随重定向。远程服务可能收费。--prepare-only 仅准备图片和方案，便于先检查生成图的方向和对齐。
