"use server";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { checkCredentials, SESSION_COOKIE, SESSION_TTL_S, signSession } from "../src/lib/session.ts";

export async function login(formData: FormData): Promise<void> {
  const user = String(formData.get("user") ?? "");
  const password = String(formData.get("password") ?? "");
  const secret = process.env.SESSION_SECRET;
  if (!secret || !checkCredentials(user, password, process.env)) redirect("/login?error=1");
  const jar = await cookies();
  jar.set(SESSION_COOKIE, signSession(user, secret, Math.floor(Date.now() / 1000)), {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.COOKIE_SECURE === "1",
    path: "/",
    maxAge: SESSION_TTL_S,
  });
  redirect("/account");
}

export async function logout(): Promise<void> {
  const jar = await cookies();
  jar.delete(SESSION_COOKIE);
  redirect("/login");
}
