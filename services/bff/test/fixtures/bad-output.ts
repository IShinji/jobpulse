import { createTRPCClient, httpBatchLink } from "@trpc/client";
import type { AppRouter } from "../../src/router.ts";

const client = createTRPCClient<AppRouter>({ links: [httpBatchLink({ url: "http://127.0.0.1:3491/trpc" })] });
export async function bad(): Promise<string> {
  const s = await client.stats.query();
  return s.total; // total 是 number，赋给 string 必须编译失败
}
