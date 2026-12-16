import { rmSync } from "node:fs";
import { afterAll, beforeAll, describe, expect, test } from "bun:test";
import type { Subprocess } from "bun";
import { SESSION_COOKIE, signSession } from "../../src/lib/session.ts";

const APP = "http://127.0.0.1:3511";
const UP_PORT = 3512;
const SECRET = "integration-secret-not-real";
const hits: Record<string, number> = {};
let title = "Rust Engineer";

const job = (k: string) => ({ key: k, source: "fake", title: k === "k1" ? title : "Go Engineer", cities: ["X"], category: null, online: true, published_at: null, description: `desc-${k}` });
let upstream: ReturnType<typeof Bun.serve>;
let app: Subprocess;

async function waitUp(): Promise<void> {
  for (let i = 0; i < 100; i++) {
    try { await fetch(`${APP}/login`); return; } catch { await Bun.sleep(200); }
  }
  throw new Error("next start 未就绪");
}

beforeAll(async () => {
  upstream = Bun.serve({
    port: UP_PORT, hostname: "127.0.0.1",
    fetch(req) {
      const p = new URL(req.url).pathname;
      hits[p] = (hits[p] ?? 0) + 1;
      if (p === "/api/jobs") return Response.json({ items: [job("k1"), job("k2")] });
      if (p === "/api/jobs/k1") return Response.json(job("k1"));
      if (p === "/api/stats") return Response.json({ total: 7, online: 5, bySource: [] });
      return Response.json({ error: "not found" }, { status: 404 });
    },
  });
  const env = { ...process.env, UPSTREAM_URL: `http://127.0.0.1:${UP_PORT}`, SESSION_SECRET: SECRET, APP_USER: "demo", APP_PASSWORD: "pw-for-test", REVALIDATE_TOKEN: "rv-token-test" };
  // 清掉上次运行留在 dist/cache 的 fetch 数据缓存，否则重复运行会读到旧标题
  rmSync("dist", { recursive: true, force: true });
  // 必须异步等待：同进程里的假上游要在构建期间继续响应（next build 会预渲染 /）
  const build = Bun.spawn(["bunx", "next", "build"], { env, stdout: "ignore", stderr: "inherit" });
  if ((await build.exited) !== 0) throw new Error("next build 失败");
  app = Bun.spawn(["bunx", "next", "start", "-p", "3511", "-H", "127.0.0.1"], { env, stdout: "ignore", stderr: "ignore" });
  await waitUp();
}, 240_000);

afterAll(() => { app?.kill(); upstream?.stop(true); });

describe("SSR 与缓存", () => {
  test("列表页服务端渲染：HTML 里直接有岗位标题，且带 ISR 缓存头", async () => {
    const r = await fetch(`${APP}/`);
    const html = (await r.text()).replaceAll("<!-- -->", "");
    expect(html).toContain("Rust Engineer");
    expect(html).toContain("共 2 条");
    expect(r.headers.get("cache-control")).toContain("s-maxage=60");
  });
  test("重复请求命中缓存，不再打上游", async () => {
    const before = hits["/api/jobs"] ?? 0;
    for (let i = 0; i < 5; i++) await (await fetch(`${APP}/`)).text();
    expect(hits["/api/jobs"] ?? 0).toBe(before);
    expect((await fetch(`${APP}/`)).headers.get("x-nextjs-cache")).toBe("HIT");
  });
  test("详情页 SSR，上游 404 时返回 404", async () => {
    const ok = await fetch(`${APP}/jobs/k1`);
    expect(await ok.text()).toContain("desc-k1");
    expect((await fetch(`${APP}/jobs/nope`)).status).toBe(404);
  });
  test("按 tag 失效：无令牌 401，有令牌后重新取数", async () => {
    expect((await fetch(`${APP}/api/revalidate`, { method: "POST" })).status).toBe(401);
    title = "Rust Staff Engineer";
    const r = await fetch(`${APP}/api/revalidate`, { method: "POST", headers: { authorization: "Bearer rv-token-test" } });
    expect(r.status).toBe(200);
    // stale-while-revalidate：先触发后台刷新，随后拿到新内容
    await (await fetch(`${APP}/`)).text();
    let html = "";
    for (let i = 0; i < 30 && !html.includes("Staff"); i++) { await Bun.sleep(200); html = await (await fetch(`${APP}/`)).text(); }
    expect(html).toContain("Rust Staff Engineer");
  });
});

describe("登录态", () => {
  test("无 cookie 访问 /account 跳到 /login", async () => {
    const r = await fetch(`${APP}/account`, { redirect: "manual" });
    expect([307, 308]).toContain(r.status);
    expect(r.headers.get("location")).toContain("/login");
  });
  test("伪造或错误密钥的 cookie 不放行", async () => {
    const bad = signSession("demo", "wrong-secret", Math.floor(Date.now() / 1000));
    const r = await fetch(`${APP}/account`, { redirect: "manual", headers: { cookie: `${SESSION_COOKIE}=${bad}` } });
    expect(r.status).toBe(307);
  });
  test("有效 cookie：服务端渲染用户名与实时统计，响应不可共享缓存", async () => {
    const good = signSession("demo", SECRET, Math.floor(Date.now() / 1000));
    const r = await fetch(`${APP}/account`, { headers: { cookie: `${SESSION_COOKIE}=${good}` } });
    const html = (await r.text()).replaceAll("<!-- -->", "");
    expect(r.status).toBe(200);
    expect(html).toContain("当前用户：");
    expect(html).toContain("岗位总数 7");
    expect(r.headers.get("cache-control")).toMatch(/no-store|private/);
  });
});
