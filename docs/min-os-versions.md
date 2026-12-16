# 最低系统版本

JobPulse 是后端 / 数据管线项目（Go、Rust、Java、Python、Spark、Flink、C++ 内核与一个 Web 管理页），**没有客户端应用，因此无客户端最低系统版本**（iOS / Android / macOS / Windows 均不适用）。

各服务的运行时版本由其构建文件锁定，不是系统版本覆盖率问题：

- Python：`target-version = "py312"`（`scripts/baseline/ruff.toml`；各服务 `pyproject.toml` 的 `requires-python`）。
- Rust：`services/gateway-rs/rust-toolchain.toml`。
- 容器镜像：必须支持 linux/arm64（见 AGENTS.md）。

Web 前端在浏览器里运行，目前未单独定义浏览器最低版本，未测。
