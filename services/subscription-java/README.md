# services/subscription-java

M2 订阅/通知服务。栈：Java 21、Spring Boot 3.5、Spring Data JPA、Spring Kafka、Spring Security（JWT）、springdoc-openapi、Testcontainers。

## 流程
```
collector ──JobChanged(protobuf, 键=job_key)──► Kafka jobpulse.job_changed
   │ JobChangedListener（解析失败 → 直接进 jobpulse.job_changed.DLT）
   ▼
Postgres 单事务：processed_events 登记 event_id（重复则跳过）→ 匹配 active 订阅
              → notifications（(subscription_id, event_id) 唯一）→ notification_outbox
   │ OutboxRelay（定时轮询，FOR UPDATE SKIP LOCKED，确认后标 published_at）
   ▼
Kafka jobpulse.notifications ──► NotificationDeliveryListener → 邮件 / Webhook
   失败：最多尝试 RETRY_ATTEMPTS 次（间隔 RETRY_BACKOFF_MS）→ 标 FAILED + 发到 jobpulse.notifications.DLT
```

| 模块 | 位置 | 说明 |
|---|---|---|
| JWT 注册/登录 | `auth/AuthController.java`、`auth/SecurityConfig.java` | HS256，密钥 `JWT_SECRET`（≥32 字节）；BCrypt 存密码 |
| 订阅 CRUD | `api/SubscriptionController.java` | 只能读写自己的订阅，别人的返回 404 |
| 通知列表 | `api/NotificationController.java` | `GET /api/notifications` |
| 匹配 | `matching/SubscriptionMatcher.java` | 字段之间 AND、列表内 OR、空 = 不限；关键词在标题 + JD 中做大小写不敏感子串匹配 |
| 消费 + 幂等 | `events/JobChangedHandler.java` | event_id 登记、通知、outbox 同一事务；回滚则 offset 不提交、整体重做 |
| outbox 搬运 | `outbox/OutboxRelay.java` | 至少一次；投递端跳过已 SENT 的通知 |
| 重试 + 死信 | `config/KafkaConfig.java` | `DefaultErrorHandler` + `DeadLetterPublishingRecoverer`，`<topic>.DLT` |
| 投递 | `delivery/` | WEBHOOK = POST JSON 到订阅的 `target`；EMAIL 目前只记日志（未接 SMTP） |
| 建表 | `config/MigrationRunner.java` | 启动时按顺序执行仓库根 `migrations/*.sql`（幂等）；表结构见 `migrations/0003_subscription.sql` |

Protobuf 类由 `contracts/proto` 在构建时生成（只读引用，不复制）。

## API
OpenAPI：`/v3/api-docs`，Swagger UI：`/swagger-ui.html`。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/auth/register` | `{email, password}` → 201 `{userId, token, expiresAt}`；邮箱已存在 409 |
| POST | `/api/auth/login` | → 200 `{token}`；密码错 401 |
| GET/POST | `/api/subscriptions` | 列表 / 创建 `{sources, keywords, cities, categories, channel: EMAIL\|WEBHOOK, target, active}` |
| GET/PUT/DELETE | `/api/subscriptions/{id}` | 查看 / 整体替换 / 删除 |
| GET | `/api/notifications?limit=50` | 我的通知 |

## 配置（环境变量）
`PORT`（3531）、`PG_URL`（`jdbc:postgresql://localhost:15432/jobpulse`）、`PG_USER`、`PG_PASSWORD`、`KAFKA_BROKERS`（localhost:19092）、
`MIGRATIONS_DIR`（空 = 不建表）、`JWT_SECRET`（部署时必须覆盖）、`JWT_TTL_MINUTES`（60）、`EVENTS_TOPIC`（jobpulse.job_changed）、
`NOTIFICATIONS_TOPIC`（jobpulse.notifications）、`CONSUMER_GROUP`（subscription-java）、`RETRY_ATTEMPTS`（3）、`RETRY_BACKOFF_MS`（1000）、
`OUTBOX_POLL_MS`（500）、`OUTBOX_BATCH`（100）。

## 运行与测试
```
make up
MIGRATIONS_DIR=$PWD/../../migrations ./gradlew bootRun     # 在本目录
./gradlew build                                             # 单元测试 + Testcontainers 集成测试（需要 Docker）
```
集成测试用 Testcontainers 起 `postgres:16-alpine` 与 `apache/kafka`（都有 linux/arm64），覆盖：注册/登录/401、订阅 CRUD 与越权 404、
参数校验、OpenAPI 文档；匹配事件生成一条通知并经 outbox 发到 Kafka、投递后 SENT；同一事件重复投 3 次只生成 1 条通知和 1 条 outbox；
无法解析的消息进 DLT；投递连续失败 3 次后 FAILED 并进 DLT。

本机用 OrbStack 而 `/var/run/docker.sock` 指向别处时，需要临时设置
`DOCKER_HOST=unix://$HOME/.orbstack/run/docker.sock TESTCONTAINERS_HOST_OVERRIDE=localhost`。

## 已知限制
- 匹配是对所有 active 订阅逐条扫描（O(订阅数)）；PRD 里的倒排索引与压测未做（未测）。
- EMAIL 渠道未接 SMTP，只记日志；PRD 的薪资区间在契约里没有字段，未实现；对内 gRPC 未做。
- 投递是至少一次：发送成功但写 SENT 前崩溃，重投时会再发一次（Webhook 接收端可按 `notificationId` 去重）。
