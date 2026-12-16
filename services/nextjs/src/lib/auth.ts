import { cookies } from "next/headers";
import { SESSION_COOKIE, verifySession } from "./session.ts";

export async function currentUser(): Promise<string | null> {
  const secret = process.env.SESSION_SECRET ?? "";
  const jar = await cookies();
  const s = verifySession(jar.get(SESSION_COOKIE)?.value, secret, Math.floor(Date.now() / 1000));
  return s?.user ?? null;
}
