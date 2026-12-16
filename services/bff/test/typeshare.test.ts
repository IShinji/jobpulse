// 编译期类型共享测试：对 fixtures 单独跑 tsc。good 必须通过，故意写错的必须失败。
import { describe, expect, test } from "bun:test";
import { join } from "node:path";

const root = join(import.meta.dir, "..");
const tsc = join(root, "node_modules/.bin/tsc");

function check(file: string): { code: number; out: string } {
  const r = Bun.spawnSync([tsc, "--ignoreConfig", "--noEmit", "--strict", "--skipLibCheck", "--target", "ES2022", "--module", "ESNext",
    "--moduleResolution", "Bundler", "--allowImportingTsExtensions", "--lib", "ES2022,DOM", "--types", "bun", file], { cwd: root });
  return { code: r.exitCode, out: r.stdout.toString() + r.stderr.toString() };
}

describe("前后端共享 AppRouter 类型", () => {
  test("前端侧（含 services/web/src/bffTypes.ts）正确用法能通过 tsc", () => {
    const r = check("test/fixtures/good.ts");
    expect(r.out).toBe("");
    expect(r.code).toBe(0);
  });
  test("输出类型被误用时 tsc 失败", () => {
    const r = check("test/fixtures/bad-output.ts");
    expect(r.code).not.toBe(0);
    expect(r.out).toContain("TS2322");
  });
  test("输入类型被误用时 tsc 失败", () => {
    const r = check("test/fixtures/bad-input.ts");
    expect(r.code).not.toBe(0);
    expect(r.out).toMatch(/TS2(322|345|353)/);
  });
});
