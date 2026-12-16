# services/nextjs

Issue #51：Next.js App Router 做公开岗位页的 SSR、缓存策略与登录态。独立可选服务，不动现有生产路径；数据来自 `services/web/api` 的只读接口（`/api/jobs`、`/api/jobs/:key`、`/api/stats`）。

版本（2026-12-15 安装，`bun.lock` 锁定）：next 16.5.2、react / react-dom 19.3.1、typescript 6.0.3、bun 1.4.5。

## 页面与缓存选择

| 路由 | 渲染 | 缓存 | 选择理由 |
|---|---|---|---|
| `/` | SSR 后静态化（ISR） | 页面 `revalidate = 60`；上游 fetch `revalidate: 60` + tag `jobs` | 列表公开、读多写少，几十秒陈旧可接受；命中缓存时不打上游 |
| `/jobs/[key]` | 首次访问 SSR，之后缓存（`generateStaticParams` 返回空，`dynamicParams`） | fetch `revalidate: 300` + tag `jobs`、`job:<key>` | 岗位多且会下线，不预生成；上游 404 返回 404 |
| `/account` | 动态（读 cookie） | 统计 fetch `no-store`，响应不可共享缓存 | 用户态页面不能进共享缓存 |
| `POST /api/revalidate` | route handler | `Authorization: Bearer $REVALIDATE_TOKEN` 后 `revalidateTag("jobs", "max")` | 爬虫入库后可按需刷新，不必等 60 秒 |

登录：`/login` 的 Server Action 校验 `APP_USER` / `APP_PASSWORD`（环境变量，缺失一律拒绝，仓库无默认值，常量时间比较），成功后写 HttpOnly + SameSite=Lax 的 cookie `jp_session`（HMAC-SHA256 签名，密钥 `SESSION_SECRET`，8 小时过期，`COOKIE_SECURE=1` 时加 Secure）。无会话访问 `/account` 跳 `/login`。实现见 `src/lib/session.ts`、`app/actions.ts`。

## 运行

```sh
bun install
UPSTREAM_URL=https://api.example.org SESSION_SECRET=... APP_USER=... APP_PASSWORD=... REVALIDATE_TOKEN=... bun run build
# 同样的环境变量再 bun run start（端口 3511）
```

注意：`next build` 会预渲染 `/`，构建时 `UPSTREAM_URL` 必须可访问（集成测试里用假上游）。构建产物目录是 `dist`（`next.config.mjs` 的 `distDir`），这样基线 `eslint.config.js` 不用改就能忽略生成代码。

## 测试与检查

```sh
bun test test/unit              # 会话签名/校验、凭据、缓存常量
bun test test/integration       # 假上游 + next build + next start（3511/3512），断言 SSR HTML、s-maxage、HIT、tag 失效、cookie 登录态
bun run test:e2e                # Playwright（chromium）端到端，见下
bun run test:all                # 单测 + 集成 + e2e
bun run typecheck && bun run lint   # 基线 lint-web.sh（eslint --max-warnings 0 + tsc），无任何压制注释
```

## 对比数据（可复现）

`bench/ssr-cache.ts`：假上游每次响应延迟 50 ms，各请求 50 次取中位数。2026-12-15 本机一次结果：ISR 命中的 `/` 约 0.87 ms，不缓存的动态页 `/account` 约 54.11 ms。仅是本机单次测量，不含真实上游，不代表线上。

## Playwright e2e

版本（2026-12-15 安装）：@playwright/test 1.66.0（`bun add -d`，仍只有 `bun.lock`）。首次需 `bunx playwright install chromium`（自带 chromium，arm64 可用）。

`bun run test:e2e`：`playwright.config.ts` 先起假上游（`e2e/fake-upstream.ts`，3512），再清 `dist`、`next build`、`next start -p 3511`。覆盖：未登录访问 `/account` 跳 `/login`、错误密码提示且不写 cookie、表单登录完整点击流程（Server Action 写 HttpOnly + SameSite=Lax cookie → `/account` 显示统计 → 退出 → 再访问被拦）、关闭 JS 时列表页仍有 SSR 内容、`/api/revalidate` 失效后列表页更新。凭据与密钥是测试专用假值，可由 `E2E_USER` / `E2E_PASSWORD` / `E2E_SESSION_SECRET` / `E2E_REVALIDATE_TOKEN` 覆盖。e2e 与集成测试都占用 3511/3512，不能并行跑。

改坏对照：把 `app/actions.ts` 里 cookie 名改成 `x_jp_session`，表单登录用例失败（其余 4 个仍过），还原后 5 个全过。

## Docker

```sh
docker buildx build --platform linux/arm64 -t jobpulse-nextjs services/nextjs
# docker.io 认证域名不通时：--build-arg REGISTRY=mirror.gcr.io
docker run -d --name jp-nextjs -p 3511:3511 -e UPSTREAM_URL=... -e SESSION_SECRET=... -e APP_USER=... -e APP_PASSWORD=... -e REVALIDATE_TOKEN=... jobpulse-nextjs
```

multi-stage（oven/bun:1.4.5 构建、1.4.5-slim 运行，非 root），`NEXT_OUTPUT=standalone` 仅在镜像构建时开启。构建期没有真实上游，用 `docker/build-stub.ts` 桩返回空数据预渲染 `/`；因此新容器首次访问首页可能先看到空列表，ISR 的 60 秒重新验证后才是真数据。2026-12-15 本机验证：arm64 构建通过，容器起来后首页 200、`/account` 未登录 307，随后按名停止并删除。镜像内真实上游数据未测。

## 未做 / 未测

- 未接 CI（`.github/workflows` 不在本次范围）。
- 未对接真实 `services/web/api` 与数据库。
- Playwright 只测 chromium，未测 firefox / webkit。
