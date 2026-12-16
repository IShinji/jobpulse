// 仅用于镜像构建：next build 要预渲染 `/`，构建时没有真实上游，这里返回空数据。
// 运行时容器用真实 UPSTREAM_URL，ISR 首次重新验证（revalidate=60）后会换成真数据。
Bun.serve({
  port: 3512, hostname: "127.0.0.1",
  fetch(req) {
    const p = new URL(req.url).pathname;
    if (p === "/api/jobs") return Response.json({ items: [] });
    if (p === "/api/stats") return Response.json({ total: 0, online: 0, bySource: [] });
    return Response.json({ error: "not found" }, { status: 404 });
  },
});
