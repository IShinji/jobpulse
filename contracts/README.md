# contracts

跨服务共享的 Protobuf 契约（`proto/jobpulse/v1/`）：Job、JobChanged、Subscription、Notification。

校验：`cd contracts && buf lint`（或 `docker run --rm -v "$PWD:/w" -w /w bufbuild/buf lint`）。
