import { describe, it, expect, vi } from "vitest";
import { handle } from "./query";

function fakeDb(rows: unknown[] = []) {
  return vi.fn(async (_sql: string, _params: unknown[]) => ({ rows }));
}

describe("只读 API", () => {
  it("搜索：关键词和过滤条件走参数，不拼进 SQL", async () => {
    const db = fakeDb([]);
    await handle(db, new URL("http://x/api/jobs?q=rust'; DROP TABLE jobs;--&source=tiktok&city=San Jose&limit=5000"));
    const [sql, params] = db.mock.calls[0];
    expect(sql).not.toContain("DROP");
    expect(sql).toMatch(/^SELECT/);
    expect(params).toContain("%rust'; DROP TABLE jobs;--%");
    expect(params).toContain("tiktok");
    expect(params).toContain("San Jose");
    expect(params).toContain(1000); // limit 上限
  });

  it("详情：按 key 查，未找到返回 404", async () => {
    const db = fakeDb([]);
    const res = await handle(db, new URL("http://x/api/jobs/tiktok%3A123"));
    expect(db.mock.calls[0][1]).toEqual(["tiktok:123"]);
    expect(res.status).toBe(404);
  });

  it("看板：返回总数与按来源/城市统计", async () => {
    const db = vi.fn(async (sql: string) => {
      if (sql.includes("GROUP BY source")) return { rows: [{ name: "a", count: 2 }] };
      if (sql.includes("unnest")) return { rows: [{ name: "NYC", count: 1 }] };
      return { rows: [{ total: 2, online: 1 }] };
    });
    const res = await handle(db, new URL("http://x/api/stats"));
    expect(res.status).toBe(200);
    expect(res.body).toEqual({ total: 2, online: 1, bySource: [{ name: "a", count: 2 }], byCity: [{ name: "NYC", count: 1 }] });
    for (const c of db.mock.calls) expect(c[0]).toMatch(/^SELECT/);
  });

  it("未知路径 404", async () => {
    expect((await handle(fakeDb(), new URL("http://x/api/nope"))).status).toBe(404);
  });
});
