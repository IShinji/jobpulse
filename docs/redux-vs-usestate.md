# Web 搜索页：Redux Toolkit 与 useState 对照（Refs #50）

范围：`services/web` 的搜索页（表单过滤 + 结果列表）。原实现 `src/App.tsx` 的 `Search` 保留且为默认；
URL 带 `?state=redux` 时切到 `src/redux/` 下的 Redux Toolkit 实现，行为一致，生产路径不变。

依赖（2026-12-15 `npm i` 取得的最新稳定版）：`@reduxjs/toolkit` 2.16.0、`react-redux` 9.3.1。

| 维度 | useState（原） | Redux Toolkit |
|---|---|---|
| 代码行数 | `Search` 函数 31 行（App.tsx） | 90 行，4 个文件（searchSlice 17、jobsApi 22、store 12、SearchRedux 39） |
| 重渲染（Profiler commit 数） | 8 | 8 |
| 测试方式 | 只能经组件 + mock fetch | 表单逻辑可直接测 reducer；组件测试同上 |

- 重渲染数来自 `services/web/src/redux/renderCount.test.tsx`（`npx vitest run src/redux/renderCount.test.tsx --silent=false`），
  场景为首次加载、输入 "rust"、回车，StrictMode 下，两者各 8 次。该场景下无差别；更大状态树或多组件共享时的差异未测。
- 行数是真实多出来的成本：这个模块只有一张表单，Redux 的收益（跨组件共享、可预测的 action 日志、DevTools）在此用不上。
- RTK Query 默认按参数缓存，相同条件再次提交不会重发；为保持与原实现一致，用的是 `useLazySearchJobsQuery` 的 trigger（默认不吃缓存）。
- 校验：vitest 17 项通过（含新增 reducer、组件、App 切换测试），Playwright e2e 2 项通过（含 `?state=redux`）。
- lint：web 目录当前未装 eslint；`typescript-eslint` 8.76 在导入时拒绝 TypeScript 7.0（`does not support TS 7.0`），
  因此只能在 TypeScript 6 的临时目录跑基线 `eslint.config.js`：本次新增文件 0 问题，存量 `TrendChart.tsx:14`、`main.tsx:5` 有 2 处非空断言。未入库、未处理。
