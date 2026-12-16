# jobpulse-bff（Fastify + tRPC）

独立可选的 Node BFF，不改现有生产路径（web 仍直连 `services/web/api`）。BFF 代理并聚合那组只读接口（`/api/stats`、`/api/jobs`、`/api/jobs/:key`、`/api/trends`）。

## 做法
- `src/app.ts`：Fastify，`/healthz` 带响应 JSON Schema；tRPC 经 `@trpc/server/adapters/fastify` 挂在 `/trpc`。
- `src/router.ts`：`stats`、`jobs.search`、`jobs.detail`、`trends`、`overview`（并发聚合 stats + trends）。输入用 zod 校验（如 `limit` 1..1000），输出用 `src/schemas.ts` 校验，上游结构变了会报错而不是把脏数据传给前端。
- `src/upstream.ts`：`UPSTREAM_URL`（默认 `http://127.0.0.1:3552`）的 fetch 封装，带超时；测试里换成假实现。
- 类型共享：`export type AppRouter`、`BffInputs`、`BffOutputs`。前端侧 `services/web/src/bffTypes.ts` 只做 `import type`（编译后擦除，web 无需新依赖）。本仓库没有 workspace 配置，用相对路径引用；web 的 `tsc -p tsconfig.json` 已验证通过。
- 运行：`bun install --frozen-lockfile && BFF_PORT=3491 bun src/server.ts`，只监听 127.0.0.1。

## 测试与检查
- `bun test`：`test/app.test.ts`（真实 Fastify + tRPC client 的集成测试，端口 3491/3492）；`test/typeshare.test.ts`（编译期：fixtures 里引用 web 共享类型的正确用法 tsc 通过，输出/输入类型被误用则失败）。
- `bun run typecheck`；`bun run lint`（dev-baseline 的 eslint.config.js + lint-web.sh，零 warning，无压制注释）。

## 依赖版本（2026-12-15 `bun add` 解析到的最新稳定版）
fastify 5.12.10、@trpc/server / @trpc/client 11.36.15、zod 4.6.7、eslint 10.17.0、typescript 6.0.3、bun 1.4.5。
typescript 不用 7.x：typescript-eslint 8.x 运行时拒绝 TS 7（`typescript-eslint does not support TS 7.0`，跟踪 issue typescript-eslint#10940）；待其支持 7.1+ 后升级。

## 与 services/web 的差异
web 仍用 npm（`package-lock.json`，未改动），与基线要求的 bun 不一致；BFF 新目录只有 `bun.lock`。

## 性能
未测（没有 BFF 相对直连的基准）。
