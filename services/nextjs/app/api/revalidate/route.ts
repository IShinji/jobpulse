import { revalidateTag } from "next/cache";
import { safeEqualStr } from "../../../src/lib/session.ts";
import { CACHE_TAGS } from "../../../src/lib/upstream.ts";

// 按需失效：POST /api/revalidate（Authorization: Bearer $REVALIDATE_TOKEN），失效列表与所有详情（共用 "jobs" tag）。
export async function POST(req: Request) {
  const token = process.env.REVALIDATE_TOKEN;
  const given = (req.headers.get("authorization") ?? "").replace(/^Bearer /, "");
  if (!token || !safeEqualStr(given, token)) return Response.json({ error: "unauthorized" }, { status: 401 });
  revalidateTag(CACHE_TAGS.list, "max");
  return Response.json({ revalidated: CACHE_TAGS.list });
}
