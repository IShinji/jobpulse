# ARM CPU 推理：PyTorch fp32 vs ONNX Runtime fp32 vs 动态 int8（Issue #15）

## 怎么复现
```sh
gunzip -c jobs-2026-12-05.db.gz > /某个临时目录/jobs.db   # tt-job-watch 备份，只读，不进仓库
cd services/ml-py && uv sync --extra onnx
HF_HUB_OFFLINE=1 uv run python scripts/bench_onnx.py --backup /某个临时目录/jobs.db \
  --queries ../../eval/retrieval/queries.json --workdir /某个临时目录/onnx --runs 3
```
ONNX 文件写到 `--workdir`（仓库外），汇总写 `services/ml-py/results/onnx.json`，下表抄自该文件。
实现：`services/ml-py/src/jobpulse_ml/onnx_infer.py`（TorchScript 导出 opset 17、动态 batch/seq；`quantize_dynamic` 权重 QInt8；ORT 端 mean pooling + L2 归一化，与 `twotower.py` 同口径）。

## 环境（只测本机，没测目标机）
- Apple M4 Max（16 核，arm64），macOS 27.0；torch 2.15.0（12 线程，默认）、onnxruntime 1.32.0（CPUExecutionProvider，默认线程）。
- **负载很高**：开始时 `uptime` load averages 21.55 / 33.04 / 54.66，结束时 25.09 / 31.15 / 47.04（16 核；同时有别的 agent 在跑）。绝对数字会偏慢、偏抖，三个配置轮流跑以减少系统性偏差。
- 模型：`intfloat/multilingual-e5-small` 未微调基线（#11 的微调权重没有落盘，没测微调版）。max_length 256。
- 每个配置在独立子进程中测，3 轮取中位数。单条 = 200 条短文本（30 条查询 + 岗位标题），逐条编码，先预热 10 条；批量 = 前 512 篇 JD（标题+正文，截到 256 token），batch 32。

## 性能（3 轮中位数）
| 配置 | 单条 P50 ms | 单条 P95 ms | 批量(32) P50 ms | 批量 P95 ms | 吞吐 篇/秒 | 峰值 RSS MB | 模型 MB |
|---|---|---|---|---|---|---|---|
| PyTorch fp32 | 8.4 | 11.0 | **276.8** | **299.0** | **114.2** | **1126** | 448.8 |
| ORT fp32 | 3.1 | 5.4 | 605.2 | 690.2 | 52.5 | 2135 | 448.5 |
| ORT int8 | **2.7** | **5.0** | 599.0 | 637.3 | 53.2 | 1554 | **112.7** |

各轮原始值：单条 P50 torch 8.2/8.6/8.4、ORT fp32 3.5/2.8/3.1、int8 2.8/2.7/2.7；吞吐 torch 110.3/117.1/114.2、ORT fp32 23.0/56.0/52.5、int8 51.9/53.2/57.5。
模型 MB：torch 为参数字节数，ORT 为 .onnx 文件大小。

**解读（如实）**
- 单条短查询（在线检索的查询编码）：ORT 比 PyTorch 快约 2.7×（P50 8.4 → 3.1 ms），int8 再快一点（2.7 ms）。
- 批量长文本（建索引）：**ORT 反而比 PyTorch 慢一倍多**（114 → 约 53 篇/秒），int8 在这台机器上也没加速批量。原因没查（猜测 PyTorch 在 macOS 上走 Accelerate 的矩阵乘，未验证）。所以本机上建索引应继续用 PyTorch，查询侧可用 ORT。
- 内存：ORT fp32 峰值 RSS 比 PyTorch 高约 1 GB，int8 也比 PyTorch 高约 430 MB（批量 256 长度时的中间张量/内存池，未细查）。int8 模型文件缩到 1/4。
- ORT fp32 第 1 轮吞吐 23.0 明显偏低，是高负载下的抖动，中位数已排除其影响，但说明数字精度有限。

## 质量（3,946 条 TikTok 在线岗位全量语料，30 条需求式查询，口径同 eval/RETRIEVAL.md，max_length 256）
| 配置 | 与 torch 余弦 均值/最小（文档） | 余弦 均值/最小（查询） | top-10 重合率 | R@1 | R@5 | R@10 | R@20 | NDCG@10 | MRR |
|---|---|---|---|---|---|---|---|---|---|
| PyTorch fp32 | — | — | — | 0.400 | 0.353 | 0.447 | 0.495 | 0.420 | 0.492 |
| ORT fp32 | 1.0000 / 0.99999988 | 1.0000 / 1.0000 | 1.000 | 0.400 | 0.353 | 0.447 | 0.495 | 0.420 | 0.492 |
| ORT int8 | 0.9883 / 0.9794 | 0.9929 / 0.9906 | 0.733 | 0.400 | 0.333 | 0.400 | 0.452 | 0.381 | 0.481 |

**解读**：ORT fp32 与 PyTorch 数值等价，指标逐位相同。**动态 int8 掉点**：向量余弦 0.988（最低 0.979），top-10 结果只有 73% 与 fp32 重合，NDCG@10 0.420 → 0.381（−0.039），R@10 0.447 → 0.400。30 条查询、单次运行，差距的显著性没检验，但方向一致（R@5/10/20、NDCG、MRR 都降）。
（这里的 fp32 绝对值低于 RETRIEVAL.md 的 vector 行，因为本表 max_length 256、直接在 numpy 里算余弦，RETRIEVAL.md 是 512 且走 pgvector + `search_jobs`。）

## 结论与未做
- 本机：查询编码换 ORT fp32 无损且单条快约 2.7×；int8 再省 4× 体积但检索掉点约 0.04 NDCG，不建议直接上线索引侧。
- 未做：微调版模型；ORT 图优化级别/线程数调参、静态量化、per-channel 量化、只量化 MatMul 之外的变体；目标机（Oracle ARM 等）实测；低负载下重测。
