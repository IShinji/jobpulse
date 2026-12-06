# M6 C++ 内核基准（services/simcore-cpp）

> 只在开发机上测过。目标机（Oracle A1，arm64）**未测**，下面的数字不能代表目标机。

## 机器与条件
- 机器：Apple M4 Max（16 核，arm64，macOS），Apple clang，`-O3`（CMake Release），C++20。
- 负载：基准运行时 `uptime` 的 load average 是 12.4–14.3（16 核机器，同时有别的 agent 和项目在跑），所以数字偏保守、有噪声。基准在共享互斥锁内运行，期间没有其他持锁的编译任务。
- numpy 2.5.5（uv 安装的 pip wheel，矩阵乘法走它自带的 BLAS），Python 3.12。
- 日期：2026-12-06。

## 命令
```sh
cd services/simcore-cpp
cmake -S . -B build-bench -G Ninja -DSIMCORE_TESTS=OFF -DSIMCORE_BENCH=ON && cmake --build build-bench
./build-bench/simcore_bench --benchmark_repetitions=5 --benchmark_report_aggregates_only=true
uv sync && uv run python bench/bench_numpy.py
```

## 向量 top-10 内积检索（float32，n×d，单查询）
Google Benchmark 取 5 次重复的中位数；numpy 和 Python 调用取 30 次里的中位数。

| n × d | 标量 C++ | NEON C++ | NEON 经 Python 调用 | numpy（`data @ q` + argpartition） |
|---|---|---|---|---|
| 10k × 384 | 2783 µs | 221 µs | 218 µs | 104 µs |
| 100k × 384 | 27423 µs | 2694 µs | 2308 µs | 1671 µs |
| 10k × 768 | 6252 µs | 466 µs | 427 µs | 107 µs |

- NEON 对比标量快 **10–13 倍**。NEON 版用 4 组独立累加器、`vfmaq_f32`，每轮处理 16 个 float（`src/topk.cpp`）。标量基线是严格 IEEE 的单累加器，编译器不会把它自动向量化，代码里也显式禁止了向量化，所以它是真正的标量。
- **numpy 比我们的 NEON 内核还快 1.4–4.3 倍**：本机 numpy 的 BLAS 是 Apple Accelerate（`numpy.show_config()` 实测），Accelerate 的矩阵乘法可利用 Apple 芯片的矩阵协处理器与多线程；具体是哪一项贡献了差距未做对照。我们的内核是单线程、逐行做点积。结论：单查询暴力检索的场景里，自写内核没有超过 numpy。它的价值在于：不依赖 numpy/BLAS 也能嵌入到 C++ 服务里，带标量回退，并且在 GIL 释放的情况下返回 top-k。多线程和 int8 量化还没做。
- 经 Python 调用的 NEON 有时比纯 C++ 基准还快，原因是两边测量方式不同（随机数据、计时器不同），在噪声范围内，不作解读。

## 近重复检测：单篇 400 词文本
| 实现 | 时间 |
|---|---|
| SimHash，纯 Python（逐位累加） | 1342 µs |
| SimHash，simcore 经 Python 调用 | 18.8 µs（约快 71 倍） |
| SimHash，C++ | 18.0 µs |
| MinHash 128 个排列，C++ | 120 µs |

## 真实数据：tt-job-watch 备份上的近重复统计
- 数据：`jobs-2026-12-05.db.gz`，解压到临时目录后只读打开（`immutable=1`），数据不进仓库。JD 文本 = `desc_ids`/`req_ids` 指向的 `paras` 段落拼接，只保留至少 200 字符的文本，共 56,898 篇（包含已下线的岗位）。
- 命令：`uv run python scripts/near_dup_report.py <jobs.db>`，总耗时 7.1 s。

| 指标 | 数值 |
|---|---|
| 文本完全相同的对 | 36,810 |
| SimHash（64 位，3-gram，汉明距离 ≤3）的对 | 41,421（签名 1.31 s，配对 0.03 s） |
| MinHash 128 + LSH 32×4，估计 Jaccard ≥0.8 的对 | 52,300（签名 4.53 s，配对 0.46 s） |
| 其中文本不完全相同（真正的近重复） | 15,490（标题也相同的 4,016 对） |
| 两种方法都发现的对 | 41,377 |

抽查（随机种子 42，从 MinHash 找到的非完全相同对里抽 10 对，计算精确的 3-gram Jaccard）：10 对的精确 Jaccard 都在 0.88–0.99 之间，都是**同一模板的岗位换了地区、团队或级别**。例如：「Client Solutions Manager - Big Box」对比「… Media & Entertainment」（0.990）；「区域客户销售经理（华东大区）」对比「（大湾区）」（0.882）；「【实习】AI 芯片架构…」对比正式岗位（0.891）。按文本判断是真重复。但它们在业务上是不同的岗位，所以下游应该把它们当作「同模板」聚合，不能直接删掉。
- 召回没有评估（没有人工标注的完整集合）。SimHash 的配对在汉明距离 ≤3 时，按 4 段 16 位分桶，用鸽巢原理保证不漏检（单测和暴力枚举对比过）；LSH 是概率方法，存在漏检。
