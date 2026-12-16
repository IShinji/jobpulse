# services/gateway-go

M6 ingestion 网关的 Go 对照版（net/http + franz-go，与 collector-go 相同的 Kafka 客户端）。接口、环境变量、行为与 `services/gateway-rs/README.md` 完全一致。

- `cmd/gateway`：网关；`cmd/loadgen`：两边共用的闭环压测器（见 `bench/gateway.md`）。
- 测试：`go vet ./... && go test -race ./...`；Kafka 集成：`go test -tags integration ./integration/...`。

服务边界（超时/重试/trace 透传、OpenAPI 契约）见 `docs/service-boundaries.md`；`SINK_TIMEOUT_MS`（默认 5000）限制写 Sink 的时间，请求带 `traceparent` 时日志写 `trace_id`。镜像：`Dockerfile`、`compose.yaml`。
