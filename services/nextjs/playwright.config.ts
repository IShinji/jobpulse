import { defineConfig, devices } from "@playwright/test";

// 端口段 3511（应用）/ 3512（假上游）；凭据与密钥只用测试专用假值，来自环境变量。
const UP = process.env.FAKE_UPSTREAM_PORT ?? "3512";
const env = {
  UPSTREAM_URL: `http://127.0.0.1:${UP}`,
  SESSION_SECRET: process.env.E2E_SESSION_SECRET ?? "e2e-secret-not-real",
  APP_USER: process.env.E2E_USER ?? "demo",
  APP_PASSWORD: process.env.E2E_PASSWORD ?? "pw-for-test",
  REVALIDATE_TOKEN: process.env.E2E_REVALIDATE_TOKEN ?? "rv-token-test",
};

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  fullyParallel: false,
  reporter: "list",
  use: { baseURL: "http://127.0.0.1:3511", ...devices["Desktop Chrome"] },
  webServer: [
    { command: "bun e2e/fake-upstream.ts", url: `http://127.0.0.1:${UP}/api/stats`, reuseExistingServer: false, timeout: 30_000 },
    {
      // 先清 dist（含 fetch 数据缓存），再构建（构建期需要假上游）并启动
      command: "rm -rf dist && bunx next build && bunx next start -p 3511 -H 127.0.0.1",
      url: "http://127.0.0.1:3511/login",
      reuseExistingServer: false,
      timeout: 240_000,
      env,
    },
  ],
});
