// 只读 API：只执行 SELECT，所有用户输入都走 $n 参数。
export type Db = (sql: string, params: unknown[]) => Promise<{ rows: any[] }>;
export type Res = { status: number; body: unknown };

const LIST_COLS = "key, source, title, cities, category, online, published_at";
const MAX_LIMIT = 1000;

export async function handle(db: Db, url: URL): Promise<Res> {
  const p = url.pathname;
  if (p === "/api/stats") return stats(db);
  if (p === "/api/jobs") return search(db, url.searchParams);
  if (p === "/api/trends") return trends(db, url.searchParams);
  const m = p.match(/^\/api\/jobs\/([^/]+)$/);
  if (m) return detail(db, decodeURIComponent(m[1]));
  return { status: 404, body: { error: "not found" } };
}

async function stats(db: Db): Promise<Res> {
  const [t, s, c] = await Promise.all([
    db("SELECT count(*)::int AS total, count(*) FILTER (WHERE online)::int AS online FROM jobs", []),
    db("SELECT source AS name, count(*)::int AS count FROM jobs GROUP BY source ORDER BY count DESC", []),
    db("SELECT city AS name, count(*)::int AS count FROM jobs, unnest(cities) AS city GROUP BY city ORDER BY count DESC LIMIT 20", []),
  ]);
  return { status: 200, body: { total: t.rows[0]?.total ?? 0, online: t.rows[0]?.online ?? 0, bySource: s.rows, byCity: c.rows } };
}

async function search(db: Db, q: URLSearchParams): Promise<Res> {
  const where: string[] = [];
  const params: unknown[] = [];
  const kw = q.get("q")?.trim();
  if (kw) {
    params.push(`%${kw}%`);
    where.push(`(title ILIKE $${params.length} OR description ILIKE $${params.length} OR requirement ILIKE $${params.length})`);
  }
  const source = q.get("source")?.trim();
  if (source) { params.push(source); where.push(`source = $${params.length}`); }
  const city = q.get("city")?.trim();
  if (city) { params.push(city); where.push(`$${params.length} = ANY(cities)`); }
  if (q.get("online") === "1") where.push("online");
  const limit = Math.min(Math.max(Number(q.get("limit")) || 200, 1), MAX_LIMIT);
  params.push(limit);
  const sql = `SELECT ${LIST_COLS} FROM jobs${where.length ? " WHERE " + where.join(" AND ") : ""} ORDER BY last_seen_at DESC NULLS LAST, key LIMIT $${params.length}`;
  const r = await db(sql, params);
  return { status: 200, body: { items: r.rows } };
}

async function detail(db: Db, key: string): Promise<Res> {
  const r = await db(`SELECT ${LIST_COLS}, code, state, country, recruit_type, description, requirement, url, first_seen_at, last_seen_at FROM jobs WHERE key = $1`, [key]);
  return r.rows[0] ? { status: 200, body: r.rows[0] } : { status: 404, body: { error: "not found" } };
}

// 技能趋势（Spark 批写入 skill_trends）：周 × 技能，方向可选过滤。列名来自白名单，不拼用户输入。
const METRIC_COL = { active: "active_jobs", new: "new_jobs" } as const;

async function trends(db: Db, q: URLSearchParams): Promise<Res> {
  const m = q.get("metric");
  const metric: keyof typeof METRIC_COL = m === "new" ? "new" : "active";
  const params: unknown[] = [];
  const dir = q.get("direction")?.trim();
  if (dir) params.push(dir);
  const sql = `SELECT week::text AS week, skill, sum(${METRIC_COL[metric]})::int AS count FROM skill_trends${dir ? " WHERE direction = $1" : ""} GROUP BY week, skill ORDER BY week, skill`;
  const [pts, dirs] = await Promise.all([
    db(sql, params),
    db("SELECT DISTINCT direction FROM skill_trends ORDER BY direction", []),
  ]);
  return { status: 200, body: { metric, directions: dirs.rows.map((r) => r.direction), points: pts.rows } };
}
