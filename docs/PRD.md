# JobPulse 需求文档（PRD）

> 一个**招聘聚合 + 招聘情报**平台：多公司岗位采集、JD 技能趋势分析、按简历推荐岗位、AI Agent 问答。
> 部署在一台 ARM 单机（4 核 / 24 GB / 200 GB，Debian arm64）上，用 Kubernetes 运行，对外提供展示站。

## 1. 背景与目标

### 1.1 为什么做
- **求职目标**：覆盖目标岗位 JD 里的高频要求。依据：tt-job-watch 数据库里美国在线的 TikTok/ByteDance 工程岗（2026-12-05 备份，1022 个）的关键词统计——Python 67%、C++ 57%、distributed 53%、Go 50%、Java 40%、LLM 38%、recommendation 36%、Agent 27%、Spark/Flink 17%、K8s 13%、Kafka 12%、RAG 8%、Rust 7%（正则统计，仅作量级参考）。
- **一个项目，多份简历**：每个模块对应一个岗位方向（后端 / 分布式 / AI Agent / ML / 数据 / SRE / Java / C++ / Rust / 前端），投哪类岗位就把哪个模块放到简历最前面。
- **真实数据、真实业务理由**：数据来自已在生产运行的 tt-job-watch（字节系岗位、JD 修改历史），每个技术都有站得住的使用理由，而不是为了凑关键词。

### 1.2 非目标
- 不替代 tt-job-watch（它继续在原机器上跑；本项目只读它的备份）。
- 不追求真实大流量；规模用压测和故障注入来证明，**简历只写实测数字**。
- 不做多租户商业化、不做支付。

### 1.3 成功标准
- 展示站公开可访问，有看板、搜索、推荐、Agent 对话。
- 每个模块有：可运行代码 + 自动化测试 + 一个**能讲 5 分钟的深度点**（带实测数据或对照实验）。
- README 有架构图、各模块实测数字、一键本地启动（docker compose / kind）。

## 2. 用户与场景

| 用户 | 场景 |
|---|---|
| 求职者（访客） | 浏览聚合岗位，按公司/城市/技能筛选；看某项技能的需求趋势；上传简历拿到匹配岗位和差距分析 |
| 求职者（Agent 对话） | “按我的简历找 10 个最匹配的后端岗，说明理由和缺什么技能” |
| 订阅用户 | 订阅关键词/公司，有新岗位或 JD 修改时收到邮件/Webhook |
| 管理员 | 查看采集状态、数据质量、SLO 看板、触发重跑 |
| 面试官（展示对象） | 打开站点、看架构页和监控大盘、看 eval/压测报告 |

## 3. 系统模块与需求

每个模块写明：职责 / 技术栈 / 功能需求 / 深度点（面试主讲） / 对应简历方向。

### M1 分布式采集（Go）
- **职责**：多公司岗位采集，调度、限流、去重、断点续抓。
- **技术栈**：Go、Kafka、Redis、PostgreSQL。
- **需求**
  - 调度器把“公司 × 页”切成任务写入 Kafka；worker 组成 consumer group 横向扩展。
  - Redis 做每站点令牌桶限流、任务 lease + 心跳；worker 死掉后 lease 过期，任务被别的 worker 接手。
  - 每条岗位按内容哈希判定新增/修改/下线；完整性判定（抓不全不标下线）。
  - 适配器接口：新增一家公司 = 一个适配器文件。首批：导入 tt-job-watch 备份（字节系）+ 2～3 家公开招聘 API 的公司。
  - 礼貌抓取：遵守 robots/频率限制，遇到 429/403 立即退避。
- **深度点**：Kafka rebalance 与重复消费的处理（幂等写入）；lease 过期与“脑裂”双写的防护（fencing token）。
- **简历方向**：后端、分布式、Go。

### M2 业务服务（Java / Spring Boot）
- **职责**：用户、订阅、通知——典型 Java 后端业务服务。
- **技术栈**：Java 21、Spring Boot 3、Spring Data JPA、PostgreSQL（或 MySQL）、Kafka、Redis、Flyway。
- **需求**
  - 用户注册/登录（JWT），订阅规则（关键词、公司、城市、薪资区间）。
  - 消费 Kafka 的“岗位变更事件”，匹配订阅规则，生成通知；**outbox 模式**保证“写库 + 发消息”一致。
  - 通知投递：邮件 / Webhook，失败重试 + 死信队列；幂等去重（同一用户同一岗位不重复通知）。
  - 对外 REST API（OpenAPI 文档），对内 gRPC 调用 M5/M3。
  - 测试：JUnit 5 + Testcontainers（真实 Postgres/Kafka）。
- **深度点**：outbox + 幂等消费实现 effectively-once 通知；高并发订阅匹配（规则倒排索引，压测 QPS / P99）。
- **简历方向**：Java 后端、微服务、高并发。

### M3 流处理与批处理（数据工程）
- **职责**：JD 变更实时检测、技能趋势统计、数据质量。
- **技术栈**：Flink（或 Kafka Streams）、Spark（PySpark）、Parquet/对象存储（MinIO）、Airflow（或 k8s CronJob）。
- **需求**
  - 流：消费原始岗位流，实时识别 JD 修改、新岗位，输出事件给 M2/M6。
  - 批：Spark 每日跑技能词抽取与聚合（公司 × 技能 × 周），写入数仓表供看板使用。
  - 数据质量检查：空 JD、重复岗位、字段漂移告警。
- **深度点**：窗口与迟到数据处理；Spark 作业在单机小内存下的调优（分区、shuffle、内存实测）。
- **简历方向**：数据工程、大数据。

### M4 ML 推荐（Python / PyTorch）
- **职责**：JD 与简历的语义匹配、岗位分类、推荐排序。
- **技术栈**：PyTorch、sentence embedding、FAISS（或自写 M6 检索内核）、MLflow（实验记录）。
- **需求**
  - 双塔模型（JD 塔 / 简历塔）：用公开预训练模型做基线，再在岗位数据上做对比学习微调。
  - 岗位方向分类（后端 / 前端 / ML / SRE…）与技能标签抽取。
  - 离线评估：recall@k、NDCG；基线 vs 微调的对照实验。
  - 推理服务：CPU（ARM）上的批量向量化 + 在线查询接口。
- **深度点**：负样本构造与微调前后的指标对比；ARM CPU 上的推理优化（量化 / ONNX）实测。
- **简历方向**：ML、推荐系统、Python。

### M5 AI Agent（Python）
- **职责**：自然语言找岗位、简历差距分析、求职问答。
- **技术栈**：Python、LLM API（function calling）、MCP（复用 Nerv 的 MCP server 思路/实现）、RAG（M4 向量 + 关键词混合检索）、可选 LangGraph 适配层、OpenTelemetry。
- **需求**
  - 工具集：搜岗位、查技能趋势、读 JD、算简历匹配度、创建订阅（调 M2）。工具以 MCP server 暴露。
  - RAG：混合检索 + 重排；引用来源（回答里链接到具体岗位）。
  - 多步任务：计划 → 调工具 → 汇总，写操作（创建订阅）需要用户确认。
  - **Eval harness**：固定任务集，自动判分（成功率、工具调用正确率、token、延迟），每次改动跑回归。
  - Tracing：每个 turn、tool call、重试都有 span，可回放。
  - 成本与限流：每用户 token 预算、请求限流。
- **深度点**：eval 驱动的迭代（某次改动成功率 X→Y 的证据）；检索召回 recall@k 的提升。
- **简历方向**：AI Agent、LLM 应用。

### M6 高性能组件（C++ / Rust）
- **职责**：性能关键路径，各给出与基线的对照数据。
- **C++**
  - SimHash / MinHash 近重复 JD 检测内核 + 向量检索（暴力 SIMD / 小型 HNSW），pybind11 暴露给 Python。
  - 基准：与纯 Python / numpy 实现对比吞吐与延迟（Google Benchmark）。
- **Rust**
  - 高吞吐 ingestion 网关（Axum/Tokio）：接收采集结果、校验、批量写 Kafka。
  - 基准：与 Go 版同功能网关对比吞吐、P99、内存（同机同负载）。
- **深度点**：SIMD / 内存布局优化的实测收益；Rust vs Go 的尾延迟与内存差异及原因分析（附 profile）。
- **简历方向**：C++、Rust、系统 / 性能。

### M7 平台与 SRE
- **职责**：部署、可观测性、可靠性。
- **技术栈**：k3s（单节点 Kubernetes）、Helm、Prometheus、Grafana、Loki、OpenTelemetry Collector、Cloudflare Tunnel 或反向代理、GitHub Actions（CI，构建 arm64 镜像）。
- **需求**
  - 所有服务 Helm 化，资源 requests/limits 按单机 24 GB 预算分配；worker 按 Kafka lag 用 HPA/KEDA 伸缩。
  - 指标 / 日志 / 链路三件套；为展示站定义 SLO（可用性、P95 延迟），配错误预算与告警。
  - 故障注入（chaos）：杀 Pod、注入网络延迟、Kafka broker 重启，验证自愈与数据不丢不重。
  - 备份与恢复：Postgres 定时备份 + 恢复演练（有记录）。
  - Runbook：常见故障的排查步骤。
  - 安全：密钥用 k8s Secret（不入库），只暴露网关，最小权限。
- **深度点**：一次真实或注入故障的完整复盘（检测→定位→修复→改进）；资源预算与 OOM 调优。
- **简历方向**：SRE、运维、平台工程、K8s。
- **附加素材**：tt-job-watch 的真实生产运维经历（低内存调优、索引优化、迁移、备份校验）可并入 SRE 版简历。

### M8 前端（TypeScript / React）
- **职责**：展示站。
- **技术栈**：React、TypeScript、Vite、图表库、SSE（Agent 流式输出）。
- **需求**：岗位看板与搜索、技能趋势图、简历上传与匹配结果、Agent 对话、架构与监控展示页、管理后台。
- **深度点**：大列表虚拟化与首屏性能（Lighthouse 实测）；流式 Agent 输出与可中断。
- **简历方向**：前端、全栈。

## 4. 总体架构

```
                 Cloudflare（Tunnel / 代理, HTTPS）
                              │
                     Ingress（按路径分发）
     ┌──────────┬────────────┼─────────────┬──────────────┐
   /  前端    /api 网关     /agent         /grafana       /admin
  (M8)      (Rust M6)     (Python M5)     (M7)          (M2/M8)
              │
   ┌──────────┼───────────────────────────────┐
 Go 采集(M1) ─► Kafka ─► Flink(M3) ─► 变更事件 ─► Java 订阅/通知(M2)
              │                │
              ▼                ▼
          PostgreSQL      Spark 批处理(M3) ─► 数仓表 ─► 看板
              │
         M4 向量化/推荐 ◄── C++ 检索/去重内核(M6)
              │
         M5 Agent（RAG + MCP 工具，调用 M2/M4）
   Redis：限流 / lease / 缓存      Prometheus·Grafana·Loki：全部服务
```

- **对外入口**：一个域名，Ingress 按路径分发到不同服务（`/`、`/api`、`/agent`、`/grafana` 等）。443 端口与机器上现有服务的关系部署前再确认；优先 Cloudflare Tunnel（不新开入站端口、不暴露源站 IP）。
- **服务间通信**：同步 gRPC/REST，异步 Kafka 事件。事件契约用 Protobuf / JSON Schema 统一定义在 `contracts/`。

## 5. 部署环境与资源预算

- 目标机：Oracle Always Free A1（arm64，4 核 / 24 GB / 200 GB，Debian 13），单节点 k3s。
- **所有镜像必须支持 linux/arm64**（CI 用 buildx 构建）。
- 内存预算（估算，部署后以实测为准）：k3s ~1 GB、Kafka 1–2 GB、Postgres+Redis ~1.5 GB、Flink/Spark 按需 2–4 GB、监控 ~1 GB、各业务服务 2–3 GB、Java 服务 ~1 GB、PyTorch 训练临时 2–4 GB；总量控制在 ~16 GB 内，留余量。
- 重任务（Spark、模型训练）用 Job/CronJob 错峰运行，不常驻。
- 线上修改一律先出脚本 + 回滚方案，经用户确认后执行。

## 6. 仓库结构（monorepo）

```
jobpulse/
  docs/            PRD、计划、架构决策记录(ADR)、runbook
  contracts/       Protobuf / 事件 Schema
  services/
    collector-go/      M1
    subscription-java/ M2
    stream-flink/      M3（流）
    batch-spark/       M3（批）
    ml-py/             M4
    agent-py/          M5
    gateway-rs/        M6 Rust
    simcore-cpp/       M6 C++
    web/               M8
  deploy/
    compose/       本地 docker compose
    helm/          各服务 chart
    k3s/           单机部署脚本（预检、安装、回滚）
  bench/           压测与基准脚本、结果
  eval/            Agent eval 任务集与报告
```

## 7. 质量要求（全模块通用）

- 先写失败测试再实现；每个服务有单元测试 + 集成测试（Testcontainers / compose）。
- CI：lint、类型检查、测试、arm64 镜像构建。
- 仓库内不出现真实 IP、域名、令牌；配置走环境变量 / Secret。
- 所有写进 README 和简历的数字必须来自 `bench/`、`eval/` 里可复现的脚本输出。
- 每个模块完成时在 `docs/` 记录“深度点”：问题、方案、对照数据、取舍。

## 8. 待定事项

- 目标机目前 ssh 连不上（2026-12-05），原因未查；部署前需恢复访问。
- 机器原有的 jav 下载 / 备份服务已不再需要（用户 2026-12-05 告知），部署前确认哪些服务可停、数据是否要迁走。
- 对外 443 与现有 sing-box 出口的冲突，部署阶段再定方案（Tunnel / 路径分发）。
- 首批接入哪几家公司（需公开 API、允许抓取）。
- LLM 供应商与月度预算。
