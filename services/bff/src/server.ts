import { buildApp } from "./app.ts";
import { httpUpstream } from "./upstream.ts";

const upstream = httpUpstream(process.env.UPSTREAM_URL ?? "http://127.0.0.1:3552");
const port = Number(process.env.BFF_PORT ?? 3491);
const app = buildApp(upstream);
await app.listen({ port, host: "127.0.0.1" });
console.warn(`bff listening on ${port}`);
