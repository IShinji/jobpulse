import { describe, expect, test } from "bun:test";
import { buildUrl, CACHE_TAGS, LIST_REVALIDATE_S } from "../../src/lib/upstream.ts";

describe("upstream", () => {
  test("buildUrl 拼接路径与参数，key 做 URL 编码", () => {
    expect(buildUrl("https://up.example.org", "/api/jobs", { limit: "20" }).toString()).toBe("https://up.example.org/api/jobs?limit=20");
    expect(buildUrl("https://up.example.org", `/api/jobs/${encodeURIComponent("tiktok:1")}`, {}).pathname).toBe("/api/jobs/tiktok%3A1");
  });
  test("缓存策略常量：列表 60s，tag 区分列表/详情", () => {
    expect(LIST_REVALIDATE_S).toBe(60);
    expect(CACHE_TAGS.list).toBe("jobs");
    expect(CACHE_TAGS.detail("k1")).toBe("job:k1");
  });
});
