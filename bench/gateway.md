# M6 ingestion 网关：Rust（axum + rdkafka）vs Go（net/http + franz-go）

脚本：`services/gateway-rs/bench/run.sh`；原始输出：`services/gateway-rs/bench/results-20261206.jsonl`。

## 环境与负载（2026-12-06）
- 机型：Apple M4 Max，16 核，128 GB，macOS；Kafka = `deploy/compose` 的 apache/kafka:3.9.0 单 broker（OrbStack 容器，acks=all）。
- **本机同时在跑其他任务**：压测期间 `uptime` 1 分钟负载 29.8–34.9（16 核），远高于核数，数字噪声大，只能作同机相对对比，**不代表目标 ARM 机的数字**（目标机未测）。
- 压测器：`services/gateway-go/cmd/loadgen`（Go 闭环），32 并发连接、每轮 20 s、每请求 20 条岗位（每条带 1.5 KB 描述，key 全局唯一，不触发去重），与网关同机。
- Rust、Go 交替跑（rs1, go1, rs2, go2…），各 3 轮，表中为中位数；全部请求 0 错误。
- 两边配置相同：`DEDUP_TTL_SECS=60`（默认）、不限流、release 构建（Rust thin LTO）。
- 场景 kafka：真实写 Kafka；场景 null：`SINK=null`，只测 HTTP + JSON 解析 + 校验 + 去重本身。

## 结果（3 轮中位数）
| 场景 | 实现 | 吞吐（岗位/s） | 请求/s | P50 ms | P99 ms | 峰值 RSS MB |
|---|---|---|---|---|---|---|
| kafka | Rust | 99,284 | 4,964 | 5.26 | 26.9 | 372 |
| kafka | Go | **186,997** | 9,350 | **2.83** | **10.5** | 796 |
| null | Rust | **431,659** | 21,583 | **1.12** | **5.83** | 1,431 |
| null | Go | 235,396 | 11,770 | 2.28 | 11.2 | 1,271 |

## 结论（只写实测）
- **写 Kafka 的完整链路上 Go 赢**：吞吐约 1.9 倍，P99 约为 Rust 的 0.4。原因未 profile；已知差异是 Rust 版每条消息一个 rdkafka delivery future（`linger.ms=1`），Go 版用 franz-go `ProduceSync` 一次提交整批，瓶颈很可能在生产者用法而不是语言，待做 profile 后再定（例如调 rdkafka `linger.ms`/`batch.num.messages`）。
- **只看网关本身（null sink）Rust 赢**：吞吐约 1.8 倍，P50/P99 约为 Go 的一半。
- **RSS 不可直接比**：两边都有 60 s 去重窗口，内存主要是去重表里的 key，和处理的岗位数成正比；吞吐越高的一方存的 key 越多（kafka 场景 Go 处理了约 1.9 倍的岗位，RSS 也约 2.1 倍）。单位内存效率未单独测；要比内存应关掉去重（`DEDUP_TTL_SECS=0`）或固定请求速率重测，未做。
- 单轮之间波动大（例如 Rust kafka 吞吐 7.6 万–13.7 万），与机器负载高一致。

## 复现
```
KAFKA_PORT=3581 docker compose -p gw14 -f deploy/compose/compose.yaml up -d --wait kafka
KAFKA_BROKERS=localhost:3581 bash services/gateway-rs/bench/run.sh > results.jsonl
```
