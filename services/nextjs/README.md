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
bun run typecheck && bun run lint   # 基线 lint-web.sh（eslint --max-warnings 0 + tsc），无任何压制注释
```

## 对比数据（可复现）

`bench/ssr-cache.ts`：假上游每次响应延迟 50 ms，各请求 50 次取中位数。2026-12-15 本机一次结果：ISR 命中的 `/` 约 0.87 ms，不缓存的动态页 `/account` 约 54.11 ms。仅是本机单次测量，不含真实上游，不代表线上。

## 未做 / 未测

- 未做 Playwright 浏览器测试（Issue 原文提到），当前用 HTTP 级集成测试代替；未测浏览器里表单登录的完整点击流程（Server Action 的 cookie 写入只由单测覆盖签名逻辑，未在集成测试里走表单）。
- 未接 CI（`.github/workflows` 不在本次范围）、未做 Docker 镜像（linux/arm64 未验证）。
- 未对接真实 `services/web/api` 与数据库。
