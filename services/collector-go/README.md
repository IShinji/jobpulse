# services/collector-go

M1 分布式采集：调度器 + worker。栈：Go、Kafka（franz-go）、Redis（go-redis）、Postgres（pgx）。

## 流程
```
scheduler ──「公司×页」任务──► Kafka collector.tasks ──► worker × N（同一 consumer group）
worker：Redis lease(+fencing token) → Redis 令牌桶限流 → 适配器抓取（429/403 退避）
       → Postgres 事务（fencing 校验 + 内容哈希判定 + outbox）→ Kafka jobpulse.job_changed
       → 写库成功后整页 Job 快照 → Kafka jobpulse.job_snapshots（stream-flink 的输入）
```

| 模块 | 位置 | 说明 |
|---|---|---|
| 适配器接口 | `internal/adapter/adapter.go` | 新增公司 = 一个适配器文件；`Page.Complete=true` 才允许标下线 |
| Greenhouse 适配器 | `internal/adapter/greenhouse.go` | 公开 board API，一次返回全部在线岗位 |
| 令牌桶 | `internal/ratelimit/bucket.go` | Redis Lua，每站点一个桶，多 worker 共享 |
| lease / 心跳 / fencing | `internal/lease/lease.go` | 获取时 INCR 得到单调 token；只有持有者能续期/释放 |
| 幂等写库 | `internal/store/store.go` | `task_fences` 拒绝旧 token；内容哈希判定新增/修改/重新上线/下线；变更写 `job_events` outbox |
| 发事件 | `internal/events/outbox.go` | outbox → Kafka（至少一次，消费端按 `event_id` 去重），键 = `job_key` |
| 发快照 | `internal/events/snapshot.go` | 每个抓到的岗位（含未变化的）一条 protobuf `jobpulse.v1.Job`，键 = job key，`last_seen_at` = 抓取时间；fencing 拒绝时不发；发送失败只告警，下一轮抓取会再发 |
| 消费循环 | `internal/kafkax/kafkax.go` | 处理完才提交 offset；可重试错误 seek 回原位重拉 |

表结构见 `migrations/0002_collector.sql`。Protobuf 代码 `gen/` 由 `contracts/` 生成（`make collector-gen`）。

## 配置（环境变量）
`KAFKA_BROKERS`、`PG_URL`、`REDIS_ADDR`（默认指向本地 compose）、`TASKS_TOPIC`（collector.tasks）、
`EVENTS_TOPIC`（jobpulse.job_changed）、`SNAPSHOTS_TOPIC`（jobpulse.job_snapshots）、`CONSUMER_GROUP`、`WORKER_ID`、`LEASE_TTL`（30s）、
`RATE_CAPACITY`/`RATE_PER_SEC`（2 / 0.5）、`BACKOFF_BASE`/`BACKOFF_MAX`、`SCHEDULE_INTERVAL`（空 = 只跑一轮）、
`GREENHOUSE_BOARDS`（`来源名=board,…`）、`GREENHOUSE_BASE_URL`（Greenhouse 公开 board API 根地址，不写死在代码里）。

## 测试
```
make collector-test                 # vet + gofmt + 单元测试（-race）
make up && make collector-test-integration && make down
```
集成测试覆盖：lease 过期被接管且老 worker 写入被 fencing 拒绝；同一任务重复消费只写一次、事件不重复；
修改/下线识别；同组两个 consumer 分摊分区；worker 经真实 Kafka 发布快照，消费端按契约解析（两轮各 2 条）。
快照字节格式由 `internal/events/testdata/job_snapshot.golden.bin` 固定，stream-flink 的 `SnapshotContractTest`/`KafkaPipelineIT`
读同一文件；改契约后用 `go test ./internal/events -run Golden -update` 重写并跑 stream-flink 测试。

## 事件 topic 的消费方
- `jobpulse.job_changed`（本服务 outbox，权威事件源）→ subscription-java `JobChangedListener`。
- `jobpulse.job_snapshots`（本服务快照）→ stream-flink 变更检测。
- `jobpulse.job_changed.stream`（stream-flink 输出）→ 目前没有消费方，作为流式检测结果单独保留，不与 outbox 写同一 topic（见 stream-flink README）。

## 已知限制
- Greenhouse 只有 1 页；多页来源的“抓全才标下线”需要跨页汇总（尚未实现，多页适配器应返回 `Complete=false`）。
- lease 被占时任务直接提交跳过，依赖下一轮调度补抓。
- 尚未实现 robots.txt 检查。

## 调用 gateway-go（Issue #43）
`internal/gwclient`：带单次超时、总预算、退避重试与 traceparent 透传的 HTTP 客户端，契约 `contracts/openapi/gateway-ingest.yaml`。尚未接入 worker。设计与测试见 `docs/service-boundaries.md`；边界集成测试用 `-tags boundary`。
