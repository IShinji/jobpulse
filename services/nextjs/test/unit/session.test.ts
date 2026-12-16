import { describe, expect, test } from "bun:test";
import { checkCredentials, signSession, verifySession } from "../../src/lib/session.ts";

const secret = "unit-test-secret-not-real";

describe("session cookie", () => {
  test("签发后可校验并取回用户名", () => {
    const v = signSession("alice", secret, 1000, 60);
    expect(verifySession(v, secret, 1030)).toEqual({ user: "alice" });
  });
  test("过期、篡改、换密钥、格式错误都返回 null", () => {
    const v = signSession("alice", secret, 1000, 60);
    expect(verifySession(v, secret, 1061)).toBeNull();
    const [body, sig] = v.split(".");
    const forged = Buffer.from(JSON.stringify({ u: "root", exp: 9999 })).toString("base64url");
    expect(verifySession(`${forged}.${sig}`, secret, 1030)).toBeNull();
    expect(verifySession(`${body}.x`, secret, 1030)).toBeNull();
    expect(verifySession(v, "other", 1030)).toBeNull();
    expect(verifySession("garbage", secret, 1030)).toBeNull();
    expect(verifySession(undefined, secret, 1030)).toBeNull();
  });
});

describe("checkCredentials", () => {
  const env = { APP_USER: "demo", APP_PASSWORD: "pw-for-test" };
  test("正确凭据通过，错误用户或口令不通过", () => {
    expect(checkCredentials("demo", "pw-for-test", env)).toBe(true);
    expect(checkCredentials("demo", "bad", env)).toBe(false);
    expect(checkCredentials("x", "pw-for-test", env)).toBe(false);
  });
  test("环境变量缺失时一律拒绝（凭据不入库，不设默认值）", () => {
    expect(checkCredentials("", "", {})).toBe(false);
    expect(checkCredentials("demo", "pw", { APP_USER: "demo" })).toBe(false);
  });
});
