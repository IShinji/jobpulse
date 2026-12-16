// e2e 用假上游：与集成测试同一套数据；POST /__title 修改 k1 标题，用来验证 revalidate 后页面更新。
const port = Number(process.env.FAKE_UPSTREAM_PORT ?? 3512);
let title = "Rust Engineer";
const job = (k: string) => ({ key: k, source: "fake", title: k === "k1" ? title : "Go Engineer", cities: ["X"], category: null, online: true, published_at: null, description: `desc-${k}` });

Bun.serve({
  port, hostname: "127.0.0.1",
  async fetch(req) {
    const p = new URL(req.url).pathname;
    if (p === "/__title" && req.method === "POST") { title = (await req.text()) || title; return Response.json({ title }); }
    if (p === "/api/jobs") return Response.json({ items: [job("k1"), job("k2")] });
    if (p === "/api/jobs/k1") return Response.json(job("k1"));
    if (p === "/api/stats") return Response.json({ total: 7, online: 5, bySource: [] });
    return Response.json({ error: "not found" }, { status: 404 });
  },
});
