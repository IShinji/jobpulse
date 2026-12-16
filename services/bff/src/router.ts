import { initTRPC, TRPCError, type inferRouterInputs, type inferRouterOutputs } from "@trpc/server";
import { z } from "zod";
import { jobDetail, jobSearchResult, statsSchema, trendsSchema } from "./schemas.ts";
import { UpstreamError, type Upstream } from "./upstream.ts";

const t = initTRPC.context<{ upstream: Upstream }>().create();

async function call(up: Upstream, path: string, query: Record<string, string> = {}): Promise<unknown> {
  try {
    return await up(path, query);
  } catch (e) {
    if (e instanceof UpstreamError && e.status === 404) throw new TRPCError({ code: "NOT_FOUND", message: e.message });
    throw new TRPCError({ code: "INTERNAL_SERVER_ERROR", message: "upstream failed", cause: e });
  }
}

const searchInput = z.object({
  q: z.string().max(200).optional(),
  source: z.string().max(100).optional(),
  city: z.string().max(100).optional(),
  online: z.boolean().optional(),
  limit: z.number().int().min(1).max(1000).optional(),
});
const trendsInput = z.object({ metric: z.enum(["active", "new"]).optional(), direction: z.string().max(100).optional() });

function trendsQuery(i: z.infer<typeof trendsInput>): Record<string, string> {
  const q: Record<string, string> = {};
  if (i.metric) q.metric = i.metric;
  if (i.direction) q.direction = i.direction;
  return q;
}

export const appRouter = t.router({
  stats: t.procedure.output(statsSchema).query(async ({ ctx }) => statsSchema.parse(await call(ctx.upstream, "/api/stats"))),
  jobs: t.router({
    search: t.procedure.input(searchInput).output(jobSearchResult).query(async ({ ctx, input }) => {
      const q: Record<string, string> = {};
      if (input.q) q.q = input.q;
      if (input.source) q.source = input.source;
      if (input.city) q.city = input.city;
      if (input.online) q.online = "1";
      if (input.limit) q.limit = String(input.limit);
      return jobSearchResult.parse(await call(ctx.upstream, "/api/jobs", q));
    }),
    detail: t.procedure.input(z.object({ key: z.string().min(1).max(200) })).output(jobDetail).query(async ({ ctx, input }) => {
      const body = await call(ctx.upstream, `/api/jobs/${encodeURIComponent(input.key)}`);
      if (body === undefined) throw new TRPCError({ code: "NOT_FOUND" });
      return jobDetail.parse(body);
    }),
  }),
  trends: t.procedure.input(trendsInput).output(trendsSchema).query(async ({ ctx, input }) =>
    trendsSchema.parse(await call(ctx.upstream, "/api/trends", trendsQuery(input)))),
  // 聚合：一次往返取回首页需要的 stats + trends（两个上游并发）。
  overview: t.procedure.input(trendsInput).query(async ({ ctx, input }) => {
    const [stats, trends] = await Promise.all([
      call(ctx.upstream, "/api/stats"),
      call(ctx.upstream, "/api/trends", trendsQuery(input)),
    ]);
    return { stats: statsSchema.parse(stats), trends: trendsSchema.parse(trends) };
  }),
});

export type AppRouter = typeof appRouter;
export type BffInputs = inferRouterInputs<AppRouter>;
export type BffOutputs = inferRouterOutputs<AppRouter>;
