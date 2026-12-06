# services/web

M8 前端骨架（Issue #5）：React + TypeScript + Vite。

- 看板 `#/`：岗位总数、在线数、按来源 / 城市统计。
- 搜索 `#/search`：关键词（标题 / JD）+ 来源、城市、只看在线过滤；结果用自写定高虚拟列表（`src/VirtualList.tsx`），只渲染可视区附近的行。
- 详情 `#/jobs/<key>`：JD 全文（职责、要求）与原始链接。
- 可访问性：语义标签（header/nav/main/article、带 caption 的表格、`role=search` 表单、label 关联），全部操作可用键盘完成。

## 只读 API（`api/`）

网关（M6）就绪前的极小只读 API：Node `http` + `pg`，只执行 `SELECT`，用户输入一律参数化，连接设置 `default_transaction_read_only`，非 GET 返回 405。

| 路径 | 说明 |
|---|---|
| `GET /api/stats` | `{total, online, bySource, byCity}` |
| `GET /api/jobs?q=&source=&city=&online=1&limit=` | 列表，`limit` 默认 200、上限 1000 |
| `GET /api/jobs/:key` | 详情，未找到 404 |

```sh
npm ci
DATABASE_URL=postgres://reader:...@localhost:5432/jobpulse npm run api   # 默认端口 3552（API_PORT）
npm run dev                                                              # 3551，/api 代理到 API_PORT
```

建议给 API 用只有 SELECT 权限的数据库账号。

## 测试

```sh
npm test          # Vitest：API 查询构造（参数化、上限、404）、虚拟列表、页面流程
npm run typecheck
npm run e2e       # Playwright 冒烟，API 用 page.route mock，不需要数据库
```

性能（Lighthouse 等）：未测。
