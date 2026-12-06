# 项目组合规划：2 个固定项目 + 1 个轮换位

> 约束：一份简历最多写 3 个项目。A、B 固定不换，只调 bullet；第 3 个位置按岗位从 C / D / E 里选一个。
> 原因：3 个完全固定的项目覆盖不了音视频和网络协议岗（见第 2 节末尾的核对）。
> 所以要把精力集中到 3 个主力项目上，其他项目的亮点**并入**这 3 个，或放进技能 / 开源一行。
> 依据：2026-12-05 对本地仓库的只读盘点（git 作者、提交数、README、测试、CI）。不标时间，按优先级排。

## 1. 三个主力项目

### A. JobPulse：招聘聚合与情报平台（新项目 + 并入 tt-job-watch）
- **并入**：tt-job-watch 作为平台的**生产采集层**（Rust、SQLite FTS5，生产环境已在跑，有真实运维经历）。简历上写成一个项目：“生产 Rust 采集器 + 新建的分布式平台”。时间线要如实写：采集器先上线，平台后建。
- **覆盖**：Go 分布式、Java、Kafka/Redis、Spark/Flink 数据工程、PyTorch 推荐、C++、k3s/SRE、前端，外加平台内的 Agent 入口。
- 需求见 [PRD.md](PRD.md)，计划见 [PLAN.md](PLAN.md)。

### B. SuperCard：多端全栈产品（已有，2775 次提交）
- **覆盖**：Rust 后端、全栈、iOS / Android / 桌面客户端、安全与隐私（WebAuthn PRF 客户端加密）、测试与 CI/CD（14 个 workflow、大量测试）。
- **要补的**：
  - 威胁模型文档、审计日志、数据删除流程，依赖与密钥扫描报告（对应安全 / 隐私岗）。
  - Proto 契约兼容性测试、端到端 SLO 看板（对应测试质量、SRE）。
  - 精确统计测试数、迁移数、各端代码量。

### C. Nerv：AI Agent 系统（已有 + 并入 nerv-retrieval-proto）
- **并入**：多语言混合检索原型（FTS5 + e5 向量 + RRF，有 eval）接进 Nerv 当记忆层。
- **覆盖**：AI Agent、LLM、MCP、RAG、eval、Rust。
- **要补的**：
  - Agent eval 集：固定任务，统计成功率、工具调用正确率、token、延迟，每次改动跑回归。
  - 检索升级：加 reranker、扩到万级语料、对比几个 embedding 模型。⚠️ 原型的现有结论是混合检索**不明显优于纯向量**（hit@5 都是 0.732，MRR 0.668 vs 0.647），只能用新数据说提升。
  - 模型路由的成本与质量统计；tracing。

### D. Mira：原生媒体播放器（轮换位，正在开发）
- Emby / Jellyfin 多端播放器：Rust 共享核心 + SwiftUI；播放用 AVPlayer + mpv（MPVKit 从源码重建 LGPL 版），tvOS 刷新率与 HDR 匹配，离线下载（断点续传、本地索引、离线进度）。
- **覆盖**：音视频 / 媒体、iOS / tvOS / macOS 客户端、Rust。
- **要补的**：首帧时间、卡顿率、内存等播放指标，以及测量它们的自动化方法；Android 端。

### E. Thermoptic：Xray-core 的 Rust 重写（轮换位）
- **覆盖**：网络协议、TCP/IP、加密、Rust 系统、互通测试。
- **要补的**：parity 覆盖率数字、Go vs Rust 基准、协议 fuzz。

## 2. 方向 × 项目覆盖矩阵（投递时的写法）

“首位”= 简历上第一个项目、bullet 最多；其余两个保留，bullet 换成和该方向相关的。

| 求职方向 | 首位项目 | 另两个项目写什么 | 工作经历里能呼应的 |
|---|---|---|---|
| 后端（Go） / 分布式 | A：Go 采集、Kafka、lease、幂等、故障注入 | B：Rust 后端、PG、Redis；C：多 agent 并发调度 | 百度 Go 服务 |
| Java 后端 | A：Spring Boot 订阅服务、outbox、Testcontainers | B：后端 API 契约；C：工具服务 | 有道 Spring Boot + Kafka |
| AI Agent / LLM | C | A：平台内 Agent 与 RAG；B：AI 辅助开发流程 | — |
| ML / 推荐 | A：PyTorch 双塔、CTR 排序、A/B | C：检索 eval；B：精简 | — |
| 数据工程 | A：Kafka → Flink / Spark → 数仓 | C：检索数据管道；B：精简 | 有道内推数据管道 |
| SRE / 运维 / 平台 | A：生产采集器运维 + k3s、SLO、chaos | B：CI/CD、多端发布；C：精简 | — |
| 安全 / 隐私 | B：客户端加密、威胁模型、审计 | A：简历 PII 脱敏；C：沙箱与人工确认 | — |
| 测试 / 质量 | B：测试体系、契约测试 | C：Agent eval；A：故障注入 | — |
| 客户端 iOS / Android | B：SwiftUI、Kotlin Compose | A：前端；C：精简 | 有道 Electron、RN 经历 |
| 全栈 / 前端 | B | A：React 看板、流式 Agent UI；C：GUI | 百度 / 有道前端 |
| Rust / 系统 | B 或 C | A：Rust 采集器与网关 | — |
| C++ | A：SimHash / 向量检索内核 + 基准 | B、C 精简 | 百度 C++ 组件 |
| 音视频 / 媒体 | D：mpv / AVPlayer、HDR、离线下载 | A：媒体相关的数据管道；B：客户端 | 百度播放器（MSE、flv.js） |

**第 3 位怎么选**：AI Agent / LLM / 测试 / 默认 → C（Nerv）；音视频 / 客户端 → D（Mira）；网络协议 / 代理 / Live Streaming 的 TCP/IP、NAT → E（Thermoptic）。

**语言覆盖**（每种语言都落在 A 或 B 里，不依赖轮换位）：

| 语言 | JD 占比 | 落在哪 |
|---|---|---|
| Python | 67% | A：Agent（M5）、PyTorch 推荐（M4）、PySpark（M3） |
| C++ | 57% | A：SimHash / 向量检索内核（M6） |
| Go | 50% | A：分布式采集（M1） |
| Java | 40% | A：Spring Boot 订阅服务（M2） |
| TypeScript | 11% | A：前端；B：Web、管理后台、扩展 |
| Rust | 7% | A：生产采集器、网关；B：后端；C、D、E 也是 Rust |
| Swift / Kotlin | 2% | B：iOS / Android；D：Apple 各端 |

**覆盖核对**（对照之前统计的“能投”类别）：后端、SRE、数据、前端全栈、ML、安全、测试、客户端都由 A + B 覆盖；AI Agent 靠 C 加强（A 也有基础版）；音视频只有 D 能撑；网络协议只有 E 能撑。

## 3. 其他项目怎么处理

| 项目 | 处理 |
|---|---|
| tt-job-watch | 并入 A |
| nerv-retrieval-proto | 并入 C |
| Thermoptic | 轮换位 E（网络 / 协议岗） |
| Mira | 轮换位 D（音视频 / 客户端），继续开发 |
| parameter-golf MPS 移植、PyTorch addbmm PR、cargo-chef / rspack PR | 合成简历里的一行“Open Source”，不占项目位；PyTorch PR 值得提交 |
| tg-spider、jav、miaomiaowu-rs、RustPanel、lifeos、SuperSpider、SuperAccounting、libaspace | 不再上简历、不再为求职做扩展；面试被问到“还做过什么”时口头补充 |
| rust-reality、Lite、komari-agent-rs、mobileserver、ImpulseMVP、deepseek-harness、Quantitative | git 里没有或几乎没有本人提交，不写（如果 jacek 是你的账号，告诉我再议） |

## 4. 优先级

1. **C（Nerv）补 eval 和检索**：工作量最小，AI Agent 方向马上能投。
2. **B（SuperCard）补安全文档与测试统计**：工作量小，安全、测试、客户端方向马上能投。
3. **A（JobPulse）按 PLAN 的阶段推进**：工作量最大，覆盖最多方向。先做 Go 分布式 + Java（阶段 1），再部署 k3s（阶段 2），然后是数据、ML、C++。
4. 开源一行：提交 PyTorch PR，刷新其他 PR 的状态。

## 5. 风险
- 三个项目要讲“深”，每个方向至少一个带实测数据的深度点；一项技术只是跑通了，就不写进对应版本的简历。
- 简历上的数字（行数、测试数、性能）在扩展完成后重新精确统计。
- SuperAccounting 仓库里有真实客户文件（盘点 agent 报告），既然不上简历，至少不要公开这个仓库。
