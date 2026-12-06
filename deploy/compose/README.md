# deploy/compose

本地依赖：Postgres 15432、Redis 16379、Kafka（KRaft 单节点）19092、MinIO 19000 / 控制台 19001，均只绑 127.0.0.1，镜像均支持 linux/arm64。

- 启动：`make up`（`docker compose up -d --wait`，等全部健康检查通过）
- 停止：`make down`；连数据卷一起删：`make down V=1`
- 端口与密码可用环境变量覆盖（见 compose.yaml 中的 `${VAR:-默认}`），默认密码仅供本地开发。
