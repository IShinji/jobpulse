# subscription-java 接入 SQL Server：存储过程与查询优化示例（#46）

范围：`services/subscription-java` 的 `profile=mssql` 是**独立可选**的存储（`mssql` 包），不替换默认的 Postgres/JPA 路径，Postgres 测试不受影响。SQL Server 没有数组类型，所以关键词/城市拆成子表（`src/main/resources/mssql/001_schema.sql`）。

## 版本与日期（2026-12-15 查询）
- `com.microsoft.sqlserver:mssql-jdbc:13.6.3.jre11`：Maven Central 最新非 preview 版（preview 另有 14.1.1）。
- Testcontainers `mssqlserver`：由 Spring Boot BOM 管理，当前 1.21.4。
- 镜像 `mcr.microsoft.com/mssql/server:2022-latest`。

## 存储过程
`dbo.usp_match_subscriptions(@keyword,@city)`（`002_procedures.sql`）：返回匹配事件的启用订阅，语义同 `SubscriptionMatcher`（列表内 OR、空 = 不限、字段间 AND）。Java 侧用 `SimpleJdbcCall` 调用（`MssqlSubscriptionRepository.match`）。

## 查询优化前后对照
复现：`DOCKER_HOST=... services/subscription-java/scripts/mssql-bench.sh 200000`（本机 Docker 起容器，造 20 万订阅，每个 1 个关键词 kw0..kw999，1/3 限定城市，1/10 停用；探针 `kw7` + `上海`）。
说明：本机 OrbStack 上该镜像以 amd64 模拟运行（脚本输出有平台警告），耗时仅供同机对比，不代表生产。单次测量，未做多次取中位数。

| 版本 | keywords 表逻辑读 | subscriptions 逻辑读 | elapsed |
|---|---|---|---|
| 旧写法（每个订阅一次相关子查询），无 keyword 索引 | 1,080,351 | 2,187 | 591 ms |
| 集合式改写，仍无索引 | 1,944 | 3,024 | 96 ms |
| 集合式改写 + `ix_subscription_keywords_keyword` | 977 | 3,024 | 58 ms |

两种写法返回行数一致（脚本最后一段校验：170 / 170，差集 0）。

结论：先试「只加 keyword 索引」时计划不变（逻辑读仍约 108 万），因为瓶颈是相关子查询对 18 万个订阅各做一次 seek，不是缺索引；真正的收益来自改成集合式，索引在此基础上再把 keywords 的读取减半。执行计划图未导出（只有 STATISTICS IO/TIME 数字）。

## 测试
`MssqlSubscriptionRepositoryIT`（Testcontainers 起真实 SQL Server）：迁移幂等、存储过程语义（OR/空=不限/停用/城市不符）、索引存在。红灯检查：故意把过程里 `k.keyword = @keyword` 改成 `<>`，测试失败；还原后通过。全量 `./gradlew test` 通过。
