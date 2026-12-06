# services/simcore-cpp

M6 C++ 内核（C++20 + CMake + pybind11）：
- SimHash（64 位，词 3-gram，按 4 段 16 位分桶找汉明距离 ≤3 的对）、MinHash + LSH 近重复检测。
- 向量 top-k 内积/余弦检索：ARM NEON（AArch64 上编译期启用）+ 标量回退；运行时可用 `backend=auto|scalar|neon` 选择，`-DSIMCORE_FORCE_SCALAR=ON` 可在编译期禁用 NEON。

```sh
cmake -S . -B build -G Ninja && cmake --build build && ctest --test-dir build   # GoogleTest
cmake -S . -B build-asan -G Ninja -DCMAKE_BUILD_TYPE=Debug -DSIMCORE_SANITIZE=ON  # ASan+UBSan
uv sync && uv run pytest -q                                                     # pybind11 与 numpy 一致性
```
基准与真实数据统计见 `bench/cpp-kernels.md`。依赖（googletest、benchmark、pybind11）都通过 CMake FetchContent 获取。
