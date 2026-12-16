import Fastify, { type FastifyInstance } from "fastify";
import { fastifyTRPCPlugin } from "@trpc/server/adapters/fastify";
import { appRouter, type AppRouter } from "./router.ts";
import type { Upstream } from "./upstream.ts";

export function buildApp(upstream: Upstream): FastifyInstance {
  const app = Fastify({ logger: false });
  app.get("/healthz", {
    schema: { response: { 200: { type: "object", required: ["ok"], properties: { ok: { type: "boolean" } }, additionalProperties: false } } },
  }, async () => ({ ok: true }));
  app.register(fastifyTRPCPlugin, {
    prefix: "/trpc",
    trpcOptions: { router: appRouter, createContext: () => ({ upstream }) } satisfies Parameters<typeof fastifyTRPCPlugin<AppRouter>>[1]["trpcOptions"],
  });
  return app;
}
