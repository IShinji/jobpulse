# services/subscription-dotnet

订阅/通知接口的 .NET 重写（Issue #45，补课项：ASP.NET Core Web API + EF Core + SQL Server）。独立可选服务，不接入现有生产路径；接口契约对齐 `services/subscription-java` 的 HTTP 部分。

栈：.NET 11（SDK 11.0.101，`global.json` 固定）、ASP.NET Core minimal API、EF Core 11 + SQL Server、JWT（HS256）、`PasswordHasher`（PBKDF2）、xUnit v3 + Testcontainers（真实 SQL Server 容器）。

## 范围
| 做了 | 没做（与 Java 版的差异） |
|---|---|
| `POST /api/auth/register`、`/login`（JWT） | Kafka 消费 `JobChanged`、outbox、投递（邮件 / Webhook）、重试与死信 |
| `GET/POST /api/subscriptions`、`GET/PUT/DELETE /api/subscriptions/{id}`（越权返回 404） | 通知的**写入**：本服务只读 `notifications` 表；测试里直接往库里种数据 |
| `GET /api/notifications?limit=`（默认 50，夹在 1–200，按时间倒序） | 建表用 `EnsureCreated`，不用 `migrations/*.sql`（那是 Postgres 方言），未做 EF 迁移 |
| 匹配器 `SubscriptionMatcher`（语义同 Java 版：字段 AND、列表内 OR、空 = 不限，大小写不敏感，关键词在标题 + JD 子串匹配） | 匹配器目前只有单测，没有被任何接口调用（Java 版由事件消费调用） |
| OpenAPI 文档 `/openapi/v1.json`（Java 版是 `/v3/api-docs`） | 请求校验返回 400 ProblemDetails，字段错误格式与 Spring 不同 |

SQL Server 没有数组类型：`sources / keywords / cities / categories` 以 JSON 数组存在 `nvarchar(max)`（源生成序列化器 + EF `ValueConverter`）；`channel` 存 smallint，数值与 `contracts/proto` 一致（EMAIL=1、WEBHOOK=2）。

## 配置（环境变量）
`SQL_CONNECTION`（必填）、`JWT_SECRET`（必填，至少 32 字节，无默认值）、`JWT_TTL_MINUTES`（60）、`ASPNETCORE_URLS`（如 `http://localhost:3451`）。

## 运行与测试
```
DOCKER_HOST=unix://$HOME/.orbstack/run/docker.sock TESTCONTAINERS_HOST_OVERRIDE=localhost   # 仅本机 OrbStack 需要
bash scripts/verify.sh        # 基线 lint + Api 工程 format + 测试（需要 Docker）
dotnet test --project tests/JobPulse.Subscription.Tests
```
测试起 `mcr.microsoft.com/mssql/server:2022-latest`（有 linux/arm64 镜像，本机 Apple 芯片实测可启动），宿主端口 3451；19 个用例（`dotnet test` 实测 19 通过）：匹配器 8 个单测 + 11 个 HTTP 集成测试（注册 / 重复 409 / 校验 400 / 登录 401、无 token 401、订阅 CRUD 与越权 404、通知只看自己 + 倒序 + limit 夹取、OpenAPI 可访问）。测试数以 `dotnet test` 输出为准。

## 工程基线
按 dev-baseline 的 `platforms/windows`：`Directory.Build.props`、`.editorconfig`、`scripts/lint-windows.sh` 是基线副本（未改动），严格档、警告即错误、NuGet 漏洞审计致命。
- **与基线的一处差异**：三个 csproj 里把 `EnableAotAnalyzer / EnableTrimAnalyzer / EnableSingleFileAnalyzer` 设为 `false`。原因：EF Core（`DbContext` 构造函数带 `RequiresUnreferencedCode` / `RequiresDynamicCode`）与反射式 minimal API 端点绑定不支持 trim / NativeAOT，而本服务是普通 JIT 部署。只改属性，没有 NoWarn / pragma / SuppressMessage / baseline；`TreatWarningsAsErrors` 的 Debug / Release 断言仍然通过。建议基线补一条「非 AOT 工程」的说明。
- `Microsoft.Bcl.Cryptography` 被显式引用到 11.0.1：传递依赖的 10.0.2 触发 NU1903（GHSA-jhxf-6qff-p2jg），基线把它升为致命。
- 基线副本还没登记进仓库根 `.baseline-version`；合并时在 dev-baseline 里跑 `tools/sync.sh --target <项目> windows=services/subscription-dotnet`（会更新根 `.baseline-version`）。
- 依赖版本集中在 `Directory.Packages.props`，均为 nuget.org 最新稳定版，查询日期 2026-12-15。

## 性能数据
未测（没有压测脚本）。
