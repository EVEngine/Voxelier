# 开发与构建 {#dev_zh}

核心库按整数坐标排序写出，保证相同配方输出相同字节。测试覆盖边界色号、坐标、截断、长度、非法数据和小屋往返。

完整构建需要 Git、CMake 3.24+、C++20、Python 3、Vulkan SDK 与网络。

```sh
git submodule update --init --recursive
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --target check_modules
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

父工程通过 cmake/EVEngine.cmake 读取模块清单，递归选择必需依赖。引擎在 build/engine 独立编译。CPU 格式工具不依赖 GPU。修改子模块指针前确认提交在上游可访问。

安装 Doxygen 后执行 cmake -S docs -B build/docs 和 cmake --build build/docs --target docs，打开 build/docs/html/index.html。
