# 服务边界：collector-go → gateway-go（Issue #43）

个人项目里的多服务练习，不是生产微服务。

## 为什么选这一对
读了各服务 README 与代码后的真实情况：gateway-go / gateway-rs 的调用方目前只有压测器 `cmd/loadgen` 与集成测试，
collector-go 现在直接写 Kafka（`internal/events`），没有同步 HTTP 调用别的自有服务。网关本来就是为“采集端批量写入”设计的入口
（`services/gateway-go/README.md`），所以本次**新增**一条 collector-go → gateway-go 的同步写入路径：`services/collector-go/internal/gwclient`。
它是可选路径：worker 已接线（`worker.WithGateway`），由环境变量 `GATEWAY_URL` 开关，**默认为空 = 关闭**，行为与接线前一致，仍直连 Kafka；设置后每页岗位在写库成功后额外同步 POST 到网关。不选 gateway-rs，因为 Rust 版与 Go 版接口一致，选一个即可；
agent-py 走 stdio MCP 与 Postgres，与这两者无同步调用。

## 契约
- 请求/响应：`contracts/openapi/gateway-ingest.yaml`（OpenAPI 3.1，新增；Job 字段与 `contracts/proto/jobpulse/v1/job.proto` 一致）。
- Protobuf 未改动，向后兼容无影响。`buf lint/breaking` 本机未安装 buf，**未运行**。

## 独立部署
- `services/gateway-go/Dockerfile` + `compose.yaml`（SINK=null，单独 `docker compose up` 即可）。
- `services/collector-go/Dockerfile`（worker 二进制）+ `compose.yaml`（基础设施用 `deploy/compose`）。
- 两个镜像用 `docker buildx build --platform linux/arm64` 验证可构建（结果见 Issue 评论）。

## 超时预算
| 层 | 值（默认） | 位置 |
|---|---|---|
| 总预算（含退避） | 10s | `gwclient.Config.Budget` |
| 单次尝试 | 2s | `AttemptTimeout` |
| 网关写 Sink | 5s（`SINK_TIMEOUT_MS`） | `gw.Config.SinkTimeout` |
规则：网关的 Sink 超时必须小于客户端单次超时，否则客户端放弃后网关还在写下游。总预算 ≥ 尝试次数×单次超时 + 退避之和时，才会真正用满重试次数。

## 重试与放大风险
- 只重试：网络错误、单次超时、429、502、503、504。400/413 等不重试。调用方 ctx 取消或总预算耗尽立即停止。
- 退避：full jitter 指数退避（base 100ms，上限 2s），默认最多 3 次尝试。
- 可重试的前提是幂等：网关按 key 去重（`DEDUP_TTL_SECS` 默认 60s），响应丢失后的重试只会计入 `duplicates`（集成测试覆盖）。去重窗口外或 TTL=0 时，重复写入靠下游按 key/内容哈希消费兜底。
- 放大风险：N 个 worker 同时遇到故障，每个再重试 2 次，网关会收到最多 3N 的请求；这正是网关已经繁忙时最不想要的。缓解：jitter、有限次数、总预算；
  **未做**：熔断、重试预算（全局令牌桶）、读取 `Retry-After`。429 当前按普通退避处理。

## 失败模式
| 现象 | 客户端 | 网关 |
|---|---|---|
| 网关慢/卡住 | 单次超时后重试，耗尽返回错误 | Sink 超时返回 503 |
| Kafka 写失败 | 收到 503，退避重试 | 不记入去重表，下次可重写 |
| 响应丢失 | 重试，得到 duplicates | 去重窗口内不重复写 |
| 请求非法 | 400 立即返回 | 无副作用 |
worker 拿到错误（重试耗尽或 4xx）时只记 warn，不使任务失败、不重新排队（Kafka 路径已写入；下一轮抓取会再发整页）。

## worker 配置（环境变量）
| 变量 | 默认 | 说明 |
|---|---|---|
| `GATEWAY_URL` | 空（关闭） | 网关根地址，如 `http://gateway.example.org:8080`；回退 = 清空该变量 |
| `GATEWAY_ATTEMPT_TIMEOUT` | 2s | 单次尝试超时 |
| `GATEWAY_BUDGET` | 10s | 总预算 |
| `GATEWAY_MAX_ATTEMPTS` | 3 | 含首次 |
测试：`internal/worker/gateway_test.go`（httptest 假网关：慢响应超时重试、503 重试耗尽不致任务失败、400 不重试、traceparent 到达、写库失败不发网关）。

## 链路追踪
OpenTelemetry Go（`go.opentelemetry.io/otel` v1.48.0，2026-12-15 `go get @latest` 取得）。客户端每次提交一个 `gateway.PostJobs` span，
每次尝试一个子 span，并用 W3C `traceparent` 头注入；网关 `gw.WithTracing` 提取后开 server span，访问日志（JSON，stderr）写 `trace_id`。
collector worker 可选导出 OTLP/HTTP（`internal/telemetry`，批处理，进程退出时 Shutdown flush）；未设置端点时为 no-op，默认关闭。
网关侧没有导出器：“两服务同一 trace id”靠 collector 导出的 span 的 trace id 与网关日志里的 `trace_id` 对账。

| 变量 | 默认 | 说明 |
|---|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | 空（关闭） | OTLP/HTTP 基地址，如 `http://otel.example.org:4318`，span 发往 `<基地址>/v1/traces`；回退 = 清空该变量 |

测试：`internal/telemetry/telemetry_test.go`（httptest 假 OTLP 接收端 + 假网关：启用时导出的 trace id 与 traceparent 一致且 Shutdown 后已 flush；未设置时无导出）。

## 测试
- 单元：`cd services/gateway-go && go vet ./... && go test -race ./...`（含 Sink 超时 503、traceparent 延续并写日志）。
- 边界集成（故障注入代理 + 真实网关二进制，SINK=null，不需要 Kafka）：
  `cd services/collector-go && go test -tags boundary -race -count=1 ./integration -run TestBoundary`
  覆盖：超时触发、重试后成功、重试耗尽、4xx 不重试、响应丢失后幂等、trace id 一致。
- 对照：去掉重试与单次超时（客户端）、去掉 Sink 超时（网关）后，上述测试失败（命令与结果见 Issue 评论）。
- Go 暂无 dev-baseline 平台：沿用 `go vet` + `gofmt`，不使用压制注释。

## 未测 / 未做
没有压测数字，不写性能结论；worker 接线已有单测，但未在真实 Kafka+网关环境端到端跑过；未对真实 OTLP collector 验证（只对 httptest 假接收端）；未做网关侧 OTLP 导出、`OTEL_*` 其他标准变量（headers、TLS、采样、service.name 资源属性）、熔断。
