// 复现 README 的对比数据：假上游每次响应延迟 UP_DELAY_MS，比较 no-store 动态页（每次打上游）与 ISR 列表页（缓存命中）的 TTFB。
// 前置：UPSTREAM_URL=http://127.0.0.1:3512 SESSION_SECRET=... 已 build 并 next start -p 3511。用法：bun bench/ssr-cache.ts
import { SESSION_COOKIE, signSession } from "../src/lib/session.ts";

const DELAY = Number(process.env.UP_DELAY_MS ?? 50);
const N = Number(process.env.N ?? 50);
const secret = process.env.SESSION_SECRET ?? "bench-secret-not-real";
const up = Bun.serve({
  port: 3512, hostname: "127.0.0.1",
  async fetch(req) {
    await Bun.sleep(DELAY);
    const p = new URL(req.url).pathname;
    if (p === "/api/jobs") return Response.json({ items: [{ key: "k1", source: "fake", title: "T", cities: [], category: null, online: true, published_at: null }] });
    return Response.json({ total: 1, online: 1, bySource: [] });
  },
});

async function ttfb(url: string, headers: Record<string, string> = {}): Promise<number> {
  const t = performance.now();
  const r = await fetch(url, { headers });
  await r.text();
  return performance.now() - t;
}
const med = (a: number[]) => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)] ?? 0;
const cookie = `${SESSION_COOKIE}=${signSession("bench", secret, Math.floor(Date.now() / 1000))}`;

const isr: number[] = [];
const dyn: number[] = [];
await ttfb("http://127.0.0.1:3511/");
for (let i = 0; i < N; i++) {
  isr.push(await ttfb("http://127.0.0.1:3511/"));
  dyn.push(await ttfb("http://127.0.0.1:3511/account", { cookie }));
}
console.warn(JSON.stringify({ upstream_delay_ms: DELAY, n: N, isr_hit_median_ms: +med(isr).toFixed(2), dynamic_no_store_median_ms: +med(dyn).toFixed(2) }));
up.stop(true);
