import { test, expect } from "@playwright/test";

// API 用 page.route mock，不依赖数据库。
const jobs = Array.from({ length: 2000 }, (_, i) => ({ key: `s:${i}`, source: "s", title: `Job ${i}`, cities: ["NYC"], category: "Eng", online: true, published_at: null }));

test.beforeEach(async ({ page }) => {
  await page.route("**/api/stats", (r) => r.fulfill({ json: { total: 2000, online: 2000, bySource: [{ name: "s", count: 2000 }], byCity: [{ name: "NYC", count: 2000 }] } }));
  await page.route("**/api/trends?*", (r) => r.fulfill({ json: { metric: "active", directions: ["backend"], points: [{ week: "2026-11-02", skill: "go", count: 3 }, { week: "2026-11-09", skill: "go", count: 5 }] } }));
  await page.route("**/api/jobs?*", (r) => r.fulfill({ json: { items: jobs } }));
  await page.route("**/api/jobs/*", (r) => r.fulfill({ json: { ...jobs[1], description: "JD 职责全文", requirement: "JD 要求全文", url: "https://example.org/j/1" } }));
});

test("看板 → 搜索（键盘）→ 详情", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("table", { name: "按来源" })).toContainText("2000");
  await expect(page.getByRole("img", { name: /技能趋势/ })).toBeVisible();
  await page.getByRole("link", { name: "搜索" }).click();
  await page.getByLabel("关键词").fill("Job");
  await page.keyboard.press("Enter");
  await expect(page.getByText("共 2000 条")).toBeVisible();
  expect(await page.getByRole("listitem").count()).toBeLessThan(40); // 虚拟列表
  const link = page.getByRole("link", { name: /Job 1 / });
  await link.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("JD 职责全文")).toBeVisible();
  await expect(page.getByText("JD 要求全文")).toBeVisible();
});

test("?state=redux：搜索页用 Redux Toolkit 实现，行为一致", async ({ page }) => {
  await page.goto("/?state=redux#/search");
  await page.getByLabel("关键词").fill("Job");
  await page.keyboard.press("Enter");
  await expect(page.getByText("共 2000 条")).toBeVisible();
  expect(await page.getByRole("listitem").count()).toBeLessThan(40);
  await page.getByRole("link", { name: /Job 1 / }).click();
  await expect(page.getByText("JD 职责全文")).toBeVisible();
});
