# services/stream-flink

M3 流处理：JD 变更实时检测 → `JobChanged` 事件。栈：Flink 1.20 DataStream API（Java 21）。

## 数据流

```
Kafka SNAPSHOT_TOPIC (protobuf jobpulse.v1.Job, key=job_key)
  → WatermarkStrategy：事件时间 = last_seen_at，有界乱序 OUT_OF_ORDER_MINUTES，空闲分区 5 分钟
  → keyBy(job_key) → JobChangeDetector（KeyedProcessFunction + keyed state）
  → Kafka CHANGES_TOPIC (protobuf jobpulse.v1.JobChanged, key=job_key)
  → 侧输出：迟到快照 → Kafka LATE_TOPIC
```

`JobChangeDetector`（src/main/java/dev/jobpulse/stream/JobChangeDetector.java）规则：

| 情况 | 输出 |
|---|---|
| key 第一次出现 | CREATED（带快照） |
| 内容哈希变化 | UPDATED，`changed_fields` 列出变化字段 |
| 内容哈希相同（重复快照，cities 顺序不同也算相同） | 无 |
| 时间戳 < 当前 watermark（迟到） | 侧输出 `LATE`，不改状态 |
| 未迟到但比状态里的快照旧（乱序） | 忽略，不回滚 |
| 快照 `online=false` | REMOVED（只发一次） |
| 超过 OFFLINE_AFTER_HOURS 没再看到（事件时间 timer） | REMOVED，事件时间 = timer 时间 |
| 下线后再次出现 | UPDATED，`changed_fields` 含 `online` |

- 内容哈希与 collector-go `internal/model/model.go` 的 `ContentHash()` 同一算法（`ContentHashTest` 用 Go 算出的向量校验）。
- `event_id` = sha256(job_key | 类型 | 内容哈希 | 事件时间) 前 16 字节；从 checkpoint 重放得到相同 ID，sink 为 at-least-once，消费端按 `event_id` 幂等。
- keyed state 带 TTL（STATE_TTL_DAYS，按写入刷新，必须大于下线时长），长期不出现的 key 被清理。

## 与 collector-go 的分工（避免重复发事件）

collector-go 已经在写 Postgres 的同一事务里比对 `content_hash` 并把 `JobChanged` 写入 outbox，再发到 `jobpulse.job_changed`（`services/collector-go/internal/store/store.go` 的 `upsertJob`/`addEvent`）。这是**权威事件源**，M2（subscription-java）消费它。

本作业是**流式那一层**：只看 Kafka 里的快照流、不读数据库，补上 collector 做不到的两件事——事件时间语义下的乱序/迟到处理，和“多久没看到就算下线”的 timer（collector 只在整轮抓取 `Complete` 时才判下线）。为避免同一变更被 M2 收到两次：

- 默认输出到**独立 topic** `jobpulse.job_changed.stream`，不写 `jobpulse.job_changed`。
- 只有决定由 Flink 取代 collector 的 outbox 发布时，才把 CHANGES_TOPIC 指向 `jobpulse.job_changed`，同时关闭 collector 的 outbox 发布；两者不同时向同一 topic 写。
- 两边 `event_id` 算法不同（collector 用 fencing token，这里用事件时间），不能靠 ID 跨源去重。

输入 topic `jobpulse.job_snapshots` 由 collector-go 生产（`services/collector-go/internal/events/snapshot.go`）：每次抓取写库成功后，把整页岗位（含未变化的）逐条发成 protobuf `Job`，键 = job key，`last_seen_at` = 抓取时间。字节格式由 Go 侧 golden 文件固定，`SnapshotContractTest` 解析它，`KafkaPipelineIT` 用 Testcontainers 起 Kafka 跑完整 KafkaSource → 检测 → KafkaSink。

消费方：`jobpulse.job_changed` → subscription-java；`jobpulse.job_changed.stream` → 目前没有消费方。

## 配置（环境变量）

| 变量 | 默认 |
|---|---|
| KAFKA_BROKERS | localhost:19092 |
| SNAPSHOT_TOPIC / CHANGES_TOPIC / LATE_TOPIC | jobpulse.job_snapshots / jobpulse.job_changed.stream / jobpulse.job_snapshots.late |
| GROUP_ID | stream-flink |
| OUT_OF_ORDER_MINUTES | 10 |
| OFFLINE_AFTER_HOURS | 48 |
| STATE_TTL_DAYS | 30 |
| CHECKPOINT_MS | 60000 |

## 开发

```bash
./gradlew build      # 算子 harness 测试 + MiniCluster 端到端 + 契约哈希向量 + Testcontainers Kafka 端到端（需要 Docker）
./gradlew run        # 本地跑作业（需要 Kafka）
```

测试：`JobChangeDetectorTest`（KeyedOneInputStreamOperatorTestHarness：新增/修改/重复/乱序/迟到/下线 timer/显式下线/TTL）、`JobChangePipelineIT`（MiniCluster）、`ContentHashTest`。
未做：Kafka Testcontainers 集成测试、部署（Helm/compose）、吞吐压测（未测）。
