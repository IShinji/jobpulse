# services/gateway-rs

M6 高吞吐 ingestion 网关（Rust：tokio + axum + rdkafka）。Go 对照版在 `services/gateway-go`，两边接口与行为一致；压测结果见 `bench/gateway.md`。

## 接口
- `POST /v1/jobs`，body `{"jobs":[Job, ...]}`；Job 字段同 `contracts/proto/jobpulse/v1/job.proto`（JSON 用 snake_case 原名，时间为 RFC 3339 字符串）。
  - 校验：`source`、`source_job_id`、`title` 必填，`key` 必须等于 `source:source_job_id`；条数 1..`MAX_BATCH`。失败 400 `{"error": "..."}`。
  - 去重：批内同 key 只写一次；`DEDUP_TTL_SECS` 窗口内写入成功过的 key 不再写（只在 Kafka 写成功后才记住，失败可重试）。
  - 限流：每个 `source` 一个令牌桶（`RATE_PER_SEC`、`RATE_BURST`），整批不够扣时 429，不部分写入。
  - 写 Kafka：key = Job.key，value = Job JSON，acks=all，整批 delivery 成功才 200 `{"accepted": n, "duplicates": m}`；失败 503。
- `GET /healthz`。
- 未做：protobuf 请求体（可选项，未实现）。

## 环境变量
`ADDR`（默认 127.0.0.1:8080）、`KAFKA_BROKERS`（localhost:19092）、`TOPIC`（jobs.ingest）、`SINK`（kafka | null，null 只用于压测）、`MAX_BATCH`（500）、`DEDUP_TTL_SECS`（60）、`RATE_PER_SEC`（0 = 不限）、`RATE_BURST`（1000）。

## 测试
```
cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test
docker compose -f deploy/compose/compose.yaml up -d --wait kafka
cargo test -- --ignored   # Kafka 集成测试
```
