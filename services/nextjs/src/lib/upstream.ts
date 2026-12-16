// 数据来自 services/web/api 的只读接口（GET /api/jobs、/api/jobs/:key、/api/stats）。
export const LIST_REVALIDATE_S = 60;
export const DETAIL_REVALIDATE_S = 300;

export const CACHE_TAGS = {
  list: "jobs",
  detail: (key: string) => `job:${key}`,
};

export type JobItem = { key: string; source: string; title: string; cities: string[] | null; category: string | null; online: boolean; published_at: string | null };
export type JobDetail = JobItem & { description?: string | null; requirement?: string | null; url?: string | null };
export type Stats = { total: number; online: number; bySource: { name: string; count: number }[] };

export function buildUrl(base: string, path: string, query: Record<string, string>): URL {
  const url = new URL(path, base);
  for (const [k, v] of Object.entries(query)) url.searchParams.set(k, v);
  return url;
}

function base(): string {
  const b = process.env.UPSTREAM_URL;
  if (!b) throw new Error("UPSTREAM_URL 未设置");
  return b;
}

type NextInit = RequestInit & { next?: { revalidate?: number | false; tags?: string[] } };

async function getJson<T>(url: URL, init: NextInit): Promise<T | null> {
  const res = await fetch(url, { ...init, signal: AbortSignal.timeout(5000) });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`upstream ${url.pathname} -> ${res.status}`);
  return (await res.json()) as T;
}

/** 列表：按时间重新验证（ISR）+ tag，可被 /api/revalidate 按需失效。 */
export async function fetchJobs(limit = 50): Promise<JobItem[]> {
  const r = await getJson<{ items: JobItem[] }>(buildUrl(base(), "/api/jobs", { limit: String(limit) }), {
    next: { revalidate: LIST_REVALIDATE_S, tags: [CACHE_TAGS.list] },
  });
  return r?.items ?? [];
}

export function fetchJob(key: string): Promise<JobDetail | null> {
  return getJson<JobDetail>(buildUrl(base(), `/api/jobs/${encodeURIComponent(key)}`, {}), {
    next: { revalidate: DETAIL_REVALIDATE_S, tags: [CACHE_TAGS.list, CACHE_TAGS.detail(key)] },
  });
}

/** 统计：登录后页面用，永不缓存（与用户态页面一致，避免把登录页内容放进共享缓存）。 */
export function fetchStats(): Promise<Stats | null> {
  return getJson<Stats>(buildUrl(base(), "/api/stats", {}), { cache: "no-store" });
}
