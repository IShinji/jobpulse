// 极小只读 API。连接串来自 DATABASE_URL；建议用只有 SELECT 权限的账号。
import { createServer } from "node:http";
import pg from "pg";
import { handle } from "./query.ts";

const pool = new pg.Pool({ connectionString: process.env.DATABASE_URL });
pool.on("connect", (c) => { c.query("SET default_transaction_read_only = on").catch(() => {}); });
const port = Number(process.env.API_PORT ?? 3552);

createServer(async (req, res) => {
  try {
    if (req.method !== "GET") { res.writeHead(405).end(); return; }
    const out = await handle((sql, params) => pool.query(sql, params), new URL(req.url ?? "/", "http://localhost"));
    res.writeHead(out.status, { "content-type": "application/json" }).end(JSON.stringify(out.body));
  } catch (e) {
    console.error(e);
    res.writeHead(500, { "content-type": "application/json" }).end('{"error":"internal"}');
  }
}).listen(port, "127.0.0.1", () => console.log(`api listening on ${port}`));
