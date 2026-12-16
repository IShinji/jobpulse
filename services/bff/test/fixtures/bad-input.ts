import { createTRPCClient, httpBatchLink } from "@trpc/client";
import type { AppRouter } from "../../src/router.ts";

const client = createTRPCClient<AppRouter>({ links: [httpBatchLink({ url: "http://127.0.0.1:3491/trpc" })] });
export const p = client.jobs.search.query({ limit: "10" }); // limit 应为 number
