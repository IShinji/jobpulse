# 项目组合规划：老项目扩展 + JobPulse

> 思路：把已有项目扩展、完善到“做完能讲”，投某类岗位就把对应项目写在前面。JobPulse 只补老项目里没有自然位置的方向。
> 依据：2026-12-05 对本地 `~/Documents/GitHub/` 的只读盘点（git 作者、提交数、代码行数、README、测试和 CI）。行数是 `git ls-files | wc -l` 粗算，含生成代码，**写进简历前要重新精确统计**。不标时间，按优先级排列。

## 1. 可用项目清单（作者已核对，都是本人提交）

| 项目 | 是什么 | 栈 | 规模 / 现状 |
|---|---|---|---|
| SuperCard | 卡片管理，多端共用 Proto 契约 | Rust gRPC-Web、React、SwiftUI、Kotlin Compose、WinUI3、Chrome 扩展 | 2775 次提交；14 个 workflow；有线上部署 |
| Thermoptic | Xray-core 的 Rust 重写，目标是线协议、配置、gRPC、CLI 全兼容 | Rust workspace（12 个 crate） | 532 次提交；interop / parity CI；测试文件多 |
| miaomiaowu-rs | “妙妙屋”的 Rust 移植，加节点管理与计量 | Rust（26 个 crate） | 491 次提交；差分测试、oracle 测试；没有 CI |
| RustPanel | 容器优先的服务器管理面板 | Rust + TS、buf/proto | 239 次本人提交；测试少 |
| tt-job-watch | TikTok / 字节 / 微软岗位监控看板，生产在跑 | Rust、SQLite FTS5、原生 JS | 52 次提交；32 个 `#[test]`；Docker 部署、回滚脚本 |
| tg-spider | Telegram 群归档、分析、本地网页 | Python（约 13.9 万行）、Vue 3、onnxruntime、OpenCV | 1262 次提交；约 76 个测试文件；爬虫与网站拆进程 |
| jav（简历用中性名：媒体目录 / 采集备份系统） | 多站点采集、多车道并发调度、限速、加密备份 | Node、Python、Shell、Vue | 335 次提交；多机常驻；测试少 |
| Nerv | 个人 AI 操作系统，多 agent、MCP | Rust core + TSX GUI | 188 次提交；CI |
| nerv-retrieval-proto | Nerv 的多语言记忆检索原型（FTS5 + e5 向量 + RRF） | Rust、fastembed | 4 次提交，只在本地；有 eval（RESULTS.md） |
| SuperAccounting | 会计事务所的 PDF → 账本，LLM 抽取 | Python（约 3.7 万行） | 95 次提交；pytest + CI；⚠️ 仓库里有真实客户文件 |
| Mira | Emby / Jellyfin 原生多端播放器 | Rust 共享核心 + Swift，server 端 | 58 次提交；多平台 release CI |
| lifeos（Project Aether） | AI 互动叙事 / 沙盒模拟引擎 | Kotlin、TS、Rust、Swift、proto | 67 次提交；CI |
| SuperSpider | 公开来源采集工作台 MVP | Rust gRPC-Web、TS、Chrome 扩展 | 16 次提交；7 个 workflow |
| libaspace（JobNova take-home） | 职位看板 PWA + 自动投递流程 | TS / React | 37 次提交；unit + e2e |
| parameter-golf（fork） | 小模型训练竞赛 | PyTorch | 本人 1 次提交：参赛方案移植到 M4 Max MPS 训练（7 个文件，+1050 行） |
| 开源贡献 | 记录在 `oss-contributions/` | — | 已合并 1 个（async-compression，轻）；cargo-chef、rspack 各 1 个在审（10/01 状态，待刷新）；PyTorch addbmm MPS bug 已准备、未提交 |

**不能写成本人作品**（git 记录里没有或几乎没有你的提交）：rust-reality（jacek / jacek4yang）、Lite（本人 16 次）、komari-agent-rs、mobileserver、ImpulseMVP、deepseek-harness、Quantitative。如果 jacek 是你的另一个账号，请告诉我。mobilewebsite 只能写“参与”（本人 115 / 429 次提交）。
**空的或还没开始**：AegisNode、twitter-spider、tgbot、SuperLife。

## 2. 方向 → 项目对照（投递时按这个排顺序）

| 求职方向 | 主力 | 辅助 | 缺口由谁补 |
|---|---|---|---|
| 后端（Go） | JobPulse M1 | SuperCard（早期是 Go） | JobPulse |
| 后端（Rust） / 系统 | Thermoptic、SuperCard | miaomiaowu-rs、RustPanel、tt-job-watch | — |
| Java 后端 | JobPulse M2 | 有道时期的 Spring Boot | JobPulse |
| 分布式 | JobPulse M1（Kafka、lease、幂等） | jav（多机多车道调度）、tt-job-watch | JobPulse + jav 扩展 |
| AI Agent / LLM | Nerv + nerv-retrieval-proto | SuperAccounting、lifeos、JobPulse M5 | Nerv 扩展 |
| ML / 推荐 | JobPulse M4（用 tt-job-watch 真实点击数据） | parameter-golf MPS、PyTorch 贡献 | JobPulse + 开源 |
| 数据工程 | tg-spider、JobPulse M3 | tt-job-watch、jav | JobPulse（Spark/Flink） |
| SRE / 运维 / 平台 | tt-job-watch（生产运维）、JobPulse M7 | RustPanel、SuperCard 部署 | JobPulse（k3s） |
| 安全 / 隐私 | SuperCard（WebAuthn PRF 客户端加密） | Thermoptic（协议、加密）、RustPanel | SuperCard 扩展 |
| 测试 / 质量 | miaomiaowu-rs（差分 / oracle）、Thermoptic（interop / parity） | SuperCard（669 个测试文件）、libaspace | 小补 |
| 客户端 iOS / Android | SuperCard 原生 App、Mira | lifeos | — |
| 音视频 / 媒体 | Mira（播放器）、百度播放器经历 | tg-spider（图片 / 视频去重） | Mira 扩展 |
| C++ | JobPulse M6 | — | JobPulse |
| 前端 / 全栈 | SuperCard、libaspace | SuperSpider、Mira | — |

## 3. 各项目扩展清单（按优先级）

### P0：花力气小、收益大
1. **Nerv + nerv-retrieval-proto（AI Agent）**
   - 把检索原型接进 Nerv 当记忆层，推到远程仓库。
   - Agent eval 集：固定任务、成功率、工具调用正确率、token、延迟。
   - 模型路由的成本和质量统计。
   - 检索结论要如实写：原型的实测是混合检索**并不明显优于纯向量**（hit@5 同为 0.732，MRR 0.668 vs 0.647）。下一步加 reranker、扩到万级语料、对比其他 embedding 模型，用新数据说话。
2. **开源贡献（ML infra / 测试质量）**
   - 刷新 PR 状态；把 PyTorch addbmm MPS 的 issue 和 PR 提上去。被合并后就是“PyTorch contributor”。
3. **parameter-golf（ML 训练）**
   - 补上 MPS 与 CUDA 参考结果的 loss 曲线和吞吐对比，写成一页说明。
4. **tt-job-watch（SRE）**
   - 把已有的生产运维故事整理成讲稿：低内存调优、FTS 索引、整机迁移、备份校验、误下线排查。
   - 加 Prometheus 指标和 GitHub Actions CI。改动遵守它的“兼容性铁律”。

### P1：中等工作量，补关键方向
5. **SuperCard（安全 / 隐私）**
   - 威胁模型文档、审计日志、字段级加密说明、依赖与密钥扫描（已有 security-audit workflow，补报告）、数据删除流程。
6. **jav → 通用调度库（分布式）**
   - 把 `src/pool.mjs`、`pace.mjs` 等调度和限速逻辑抽成通用任务队列，补单测、去重和一致性指标。对外只用中性描述，不公开业务内容。
7. **miaomiaowu-rs / Thermoptic（测试质量 / Rust）**
   - 给两边加 CI，统计差分测试和 parity 覆盖率；Thermoptic 做 Go vs Rust 基准和协议 fuzz。
8. **tg-spider（数据工程）**
   - 把采集 → 分析 → 去重流水线画成架构图并补指标；加 CI。
9. **Mira（音视频 / 客户端）**
   - 播放和同步链路的集成测试、首帧时间和卡顿率等性能指标；可加转码 / HLS 实验。

### P2：JobPulse（只放老项目没有位置的方向）
- M1 Go 分布式采集、M2 Java 订阅服务、M3 Spark/Flink、M4 PyTorch 推荐（含 CTR 排序与 A/B）、M6 C++ 内核、M7 k3s/SRE、M5 Agent（复用 Nerv）、M8 前端。详见 [PRD.md](PRD.md)、[PLAN.md](PLAN.md)。

## 4. 风险与前置事项
- **SuperAccounting 仓库里有真实客户的工资单和邮件**：公开或给面试官看之前，必须先清理历史并脱敏。
- 简历上每个项目的行数、测试数，要在扩展完成后精确重算（本表是粗算）。
- jav、tg-spider 的业务内容不宜公开展示；简历只写技术，不放链接。
- 作者不是本人的仓库一律不写，除非你确认是自己的账号。
