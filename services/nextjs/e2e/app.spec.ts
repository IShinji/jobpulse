import { expect, test } from "@playwright/test";

const UP = `http://127.0.0.1:${process.env.FAKE_UPSTREAM_PORT ?? 3512}`;
const USER = process.env.E2E_USER ?? "demo";
const PASSWORD = process.env.E2E_PASSWORD ?? "pw-for-test";
const TOKEN = process.env.E2E_REVALIDATE_TOKEN ?? "rv-token-test";

test("未登录访问 /account 跳到 /login", async ({ page }) => {
  await page.goto("/account");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "登录" })).toBeVisible();
});

test("错误密码：留在登录页并提示", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("用户名").fill(USER);
  await page.getByLabel("口令").fill("wrong-password");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/login\?error=1/);
  await expect(page.locator("p[role=alert]")).toHaveText("用户名或口令错误");
  expect((await page.context().cookies()).some((c) => c.name === "jp_session")).toBe(false);
});

test("表单登录完整流程：写 HttpOnly cookie、进 /account 看统计、退出后再被拦", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("用户名").fill(USER);
  await page.getByLabel("口令").fill(PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByTestId("user")).toHaveText(`当前用户：${USER}`);
  await expect(page.getByTestId("stats")).toHaveText("岗位总数 7，在线 5");
  const cookie = (await page.context().cookies()).find((c) => c.name === "jp_session");
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.sameSite).toBe("Lax");

  await page.getByRole("button", { name: "退出" }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect((await page.context().cookies()).some((c) => c.name === "jp_session")).toBe(false);
  await page.goto("/account");
  await expect(page).toHaveURL(/\/login$/);
});

test("列表页 SSR：不执行 JS 也有岗位内容", async ({ browser }) => {
  const ctx = await browser.newContext({ javaScriptEnabled: false });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.getByTestId("count")).toHaveText("共 2 条");
  await expect(page.getByRole("link", { name: "Rust Engineer" })).toBeVisible();
  await page.getByRole("link", { name: "Rust Engineer" }).click();
  await expect(page.getByText("desc-k1")).toBeVisible();
  await ctx.close();
});

test("revalidate 接口失效后列表页更新", async ({ page, request }) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Rust Engineer" })).toBeVisible();
  await request.post(`${UP}/__title`, { data: "Rust Staff Engineer" });
  expect((await request.post("/api/revalidate")).status()).toBe(401);
  expect((await request.post("/api/revalidate", { headers: { authorization: `Bearer ${TOKEN}` } })).status()).toBe(200);
  // stale-while-revalidate：第一次访问触发后台刷新，随后轮询到新内容
  await expect(async () => {
    await page.reload();
    await expect(page.getByRole("link", { name: "Rust Staff Engineer" })).toBeVisible({ timeout: 500 });
  }).toPass({ timeout: 15_000 });
});
