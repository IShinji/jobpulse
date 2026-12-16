// 模拟前端侧：引用 web 里的共享类型与 AppRouter，用法正确应能通过 tsc。
import { createTRPCClient, httpBatchLink } from "@trpc/client";
import type { AppRouter } from "../../src/router.ts";
import type { BffOverview, BffJobSearchInput } from "../../../web/src/bffTypes.ts";

const client = createTRPCClient<AppRouter>({ links: [httpBatchLink({ url: "http://127.0.0.1:3491/trpc" })] });
export async function total(i: BffJobSearchInput): Promise<number> {
  const o: BffOverview = await client.overview.query({});
  const r = await client.jobs.search.query(i);
  return o.stats.total + r.items.length;
}
