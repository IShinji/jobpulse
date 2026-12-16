import { createHash, createHmac, timingSafeEqual } from "node:crypto";

export const SESSION_COOKIE = "jp_session";
export const SESSION_TTL_S = 8 * 3600;

type Env = Record<string, string | undefined>;

function mac(body: string, secret: string): string {
  return createHmac("sha256", secret).update(body).digest("base64url");
}

export function safeEqualStr(a: string, b: string): boolean {
  const ha = createHash("sha256").update(a).digest();
  const hb = createHash("sha256").update(b).digest();
  return timingSafeEqual(ha, hb);
}

/** 无状态会话：base64url(JSON{u,exp}) + "." + HMAC。密钥来自环境变量 SESSION_SECRET。 */
export function signSession(user: string, secret: string, nowS: number, ttlS = SESSION_TTL_S): string {
  const body = Buffer.from(JSON.stringify({ u: user, exp: nowS + ttlS })).toString("base64url");
  return `${body}.${mac(body, secret)}`;
}

export function verifySession(value: string | undefined, secret: string, nowS: number): { user: string } | null {
  if (!value || !secret) return null;
  const [body, sig, ...rest] = value.split(".");
  if (!body || !sig || rest.length > 0 || !safeEqualStr(sig, mac(body, secret))) return null;
  try {
    const data = JSON.parse(Buffer.from(body, "base64url").toString("utf8")) as { u?: unknown; exp?: unknown };
    if (typeof data.u !== "string" || typeof data.exp !== "number" || data.exp <= nowS) return null;
    return { user: data.u };
  } catch {
    return null;
  }
}

/** 凭据只来自环境变量 APP_USER / APP_PASSWORD；缺失即一律拒绝，不设默认值。 */
export function checkCredentials(user: string, password: string, env: Env): boolean {
  const eu = env.APP_USER;
  const ep = env.APP_PASSWORD;
  if (!eu || !ep) return false;
  const okUser = safeEqualStr(user, eu);
  const okPass = safeEqualStr(password, ep);
  return okUser && okPass;
}
