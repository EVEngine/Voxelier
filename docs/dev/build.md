# 开发与构建 {#dev_zh}

核心库按整数坐标排序写出，保证相同配方输出相同字节。测试覆盖边界色号、坐标、截断、长度、非法数据和小屋往返。

完整构建需要 Git、CMake 3.24+、C++20、Python 3、Vulkan SDK 与网络。CI 在 Windows、Linux 和 macOS 上编译核心与裁剪后的引擎。Linux 需安装 `glslc`、Vulkan 头文件，以及裁剪引擎窗口模块使用的 X11/Wayland 开发包。

```sh
git submodule update --init --recursive
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --target check_modules
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

父工程通过 cmake/EVEngine.cmake 读取模块清单，递归选择必需依赖。引擎在 build/engine 独立编译。CPU 格式工具不依赖 GPU。修改子模块指针前确认提交在上游可访问。

安装 Doxygen 后执行 cmake -S docs -B build/docs 和 cmake --build build/docs --target docs，打开 build/docs/html/index.html。

## MagicaVoxel 0.99.7.2 发光回归

用示例生成 day.vox 和 night.vox。在 Render 中选择夜景色号 11、12，确认 Emit 的 Emission / Power 分别为 70 / 1 和 100 / 2。在 Sun 0、Sky 45 下渲染，保持相机不变，将两槽分别切换为 Diffuse 再渲染。比较灯室下方平台和入口两侧墙面。不要覆盖原始模型。

Windows 实测可打开并渲染。15 个官方内置样例均通过 inspect。`voxelier graph` 写出带实例、图层和烘焙旋转的场景图；CTest 会把可见占用与扁平导出对照。py-vox-io 0.1 仅用于独立交叉测试，不是运行依赖。
