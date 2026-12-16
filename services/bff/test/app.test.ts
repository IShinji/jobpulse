import { afterAll, beforeAll, describe, expect, test } from "bun:test";
import { createTRPCClient, httpBatchLink, TRPCClientError } from "@trpc/client";
import type { FastifyInstance } from "fastify";
import { buildApp } from "../src/app.ts";
import type { AppRouter } from "../src/router.ts";
import type { Upstream } from "../src/upstream.ts";

const calls: string[] = [];
const fake: Upstream = async (path, query) => {
  calls.push(`${path}?${new URLSearchParams(query).toString()}`);
  if (path === "/api/stats") return { total: 3, online: 2, bySource: [{ name: "a", count: 3 }], byCity: [{ name: "X", count: 3 }] };
  if (path === "/api/jobs") return { items: [{ key: "k1", source: "a", title: "T", cities: ["X"], category: null, online: true, published_at: null }] };
  if (path === "/api/trends") return { metric: "active", directions: ["d"], points: [{ week: "2026-01-05", skill: "go", count: 4 }] };
  if (path === "/api/jobs/k1") return { key: "k1", source: "a", title: "T", cities: ["X"], category: null, online: true, published_at: null, description: "d" };
  return undefined;
};

let app: FastifyInstance;
let client: ReturnType<typeof createTRPCClient<AppRouter>>;

beforeAll(async () => {
  app = buildApp(fake);
  const url = await app.listen({ port: 3491, host: "127.0.0.1" });
  client = createTRPCClient<AppRouter>({ links: [httpBatchLink({ url: `${url}/trpc` })] });
});
afterAll(async () => { await app.close(); });

describe("BFF", () => {
  test("healthz 走 Fastify schema，返回固定结构", async () => {
    const r = await app.inject({ method: "GET", url: "/healthz" });
    expect(r.statusCode).toBe(200);
    expect(r.json()).toEqual({ ok: true });
  });

  test("stats 透传上游", async () => {
    expect((await client.stats.query()).total).toBe(3);
  });

  test("jobs.search 把输入映射成上游查询参数", async () => {
    calls.length = 0;
    const r = await client.jobs.search.query({ q: "go", online: true, limit: 5 });
    expect(r.items[0]?.key).toBe("k1");
    expect(calls[0]).toBe("/api/jobs?q=go&online=1&limit=5");
  });

  test("jobs.search 输入越界被 zod 拒绝，不会打到上游", async () => {
    calls.length = 0;
    await expect(client.jobs.search.query({ limit: 100000 })).rejects.toBeInstanceOf(TRPCClientError);
    expect(calls).toHaveLength(0);
  });

  test("jobs.detail 找不到时返回 NOT_FOUND", async () => {
    await expect(client.jobs.detail.query({ key: "nope" })).rejects.toMatchObject({ data: { code: "NOT_FOUND" } });
    expect((await client.jobs.detail.query({ key: "k1" })).description).toBe("d");
  });

  test("overview 聚合 stats 与 trends 两个上游接口", async () => {
    calls.length = 0;
    const r = await client.overview.query({ direction: "d" });
    expect(r.stats.total).toBe(3);
    expect(r.trends.points).toHaveLength(1);
    expect(calls.sort()).toEqual(["/api/stats?", "/api/trends?direction=d"]);
  });

  test("上游返回结构不符时报 INTERNAL_SERVER_ERROR（输出校验）", async () => {
    const bad = buildApp(async () => ({ total: "x" }));
    const url = await bad.listen({ port: 3492, host: "127.0.0.1" });
    const c = createTRPCClient<AppRouter>({ links: [httpBatchLink({ url: `${url}/trpc` })] });
    await expect(c.stats.query()).rejects.toMatchObject({ data: { code: "INTERNAL_SERVER_ERROR" } });
    await bad.close();
  });
});
