# subscription-java：MyBatis-Plus 与 JPA 持久层对照

Refs #47。同一张表 `subscriptions`（`migrations/0003_subscription.sql`）两套实现，默认仍是 JPA，不改生产路径；
MyBatis-Plus 版放在 `services/subscription-java/src/main/java/dev/jobpulse/subscription/mybatis/`，
仅在 `spring.profiles.active=mybatis` 时装配（`MpPersistenceConfig` 的 `@Profile("mybatis")`），控制器未接入。

版本：`mybatis-plus-spring-boot3-starter` 与 `mybatis-plus-jsqlparser` 均 3.5.19（Maven Central 最新稳定版，2026-11-30 发布，2026-12-15 查询）。
3.5.9 起分页插件拆到 jsqlparser 包，需单独依赖。

## 对照

| 维度 | JPA（现有） | MyBatis-Plus（本次） |
|---|---|---|
| 代码量 | 54 行（实体 + Repository） | 169 行（实体、Mapper、Store、配置、2 个 TypeHandler）；范围更大（含分页/批量/动态条件），不是同口径。复现：`sh services/subscription-java/scripts/loc-compare.sh` |
| 简单查询 | 方法名派生 `findByIdAndUserId`，零 SQL | `LambdaQueryWrapper` 链式条件，字段名用方法引用，重命名时编译期报错 |
| 复杂/动态查询 | 需 `@Query` / Specification / Criteria | `apply("{0} = ANY(keywords)", kw)` 直接拼 PG 片段；条件按参数是否为空追加（`MpSubscriptionStore.search`） |
| 数组列 TEXT[] | `@JdbcTypeCode(SqlTypes.ARRAY)` 一行 | 要自写 `StringListTypeHandler`，并且实体要 `autoResultMap = true` |
| UUID | 内置 | 没有内置 UUID 处理器：不注册会在建 Mapper 时抛 `No typehandler found for property id`（测试首次红灯所见），要自写 `UuidTypeHandler` 并注册 |
| 分页 | `Pageable`/`Page` 内置 | `PaginationInnerInterceptor` + `Page`，自动补 count 与 LIMIT/OFFSET（测试覆盖第 2 页） |
| 批量 | `saveAll`（是否合并为 JDBC batch 取决于 hibernate 配置，本仓库未测） | `MybatisBatch` 一个 batch session 执行（测试 20 条）；耗时未测 |
| 更新 | 脏检查，改实体即可（需事务） | 显式 `updateById`，没有脏检查，也没有一级缓存 |
| N+1 | 本表无关联映射，两边都不会出现；JPA 一旦加 `@OneToMany` 懒加载就有风险，需 fetch join/EntityGraph | 无懒加载，关联要手写 join 或二次查询，N+1 是写法问题而非框架默认行为；本表未实测 |
| 性能 | 未测 | 未测 |
| 测试方式 | `IntegrationTestBase` 共享上下文（Postgres + Kafka 容器 + 整个应用） | `MpSubscriptionStoreIT`：只起 Postgres 容器 + 最小上下文，约 4 秒；数组、UUID 在真实 PG 上验证（不用 H2，H2 对 TEXT[]/`ANY` 语义不同） |

## 取舍小结
- 单表 CRUD、动态条件、手写 SQL 多的场景，MyBatis-Plus 更直接；类型映射（数组/UUID/时间）要自己补。
- 实体生命周期、脏检查、方法名派生、内置类型映射多的场景，JPA 更省代码。
- 两者都可在同一数据源并存（本次即如此）；未验证两者同时写同一行时的缓存一致性。

## 验证
`cd services/subscription-java && gradle test`：全部 13 个测试通过（含原有 9 个与新增 4 个 `MpSubscriptionStoreIT`）。
