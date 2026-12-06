export type JobSummary = { key: string; source: string; title: string; cities: string[]; category: string; online: boolean; published_at: string | null };
export type JobDetail = JobSummary & { description: string; requirement: string; url: string };
export type Stats = { total: number; online: number; bySource: { name: string; count: number }[]; byCity: { name: string; count: number }[] };

async function get<T>(u: string): Promise<T> {
  const r = await fetch(u);
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json() as Promise<T>;
}
export const fetchStats = () => get<Stats>("/api/stats");
export const fetchJobs = (f: Record<string, string>) => {
  const p = new URLSearchParams(Object.entries(f).filter(([, v]) => v));
  return get<{ items: JobSummary[] }>(`/api/jobs?${p}`);
};
export const fetchJob = (key: string) => get<JobDetail>(`/api/jobs/${encodeURIComponent(key)}`);
export type TrendPoint = { week: string; skill: string; count: number };
export type Trends = { metric: "active" | "new"; directions: string[]; points: TrendPoint[] };
export const fetchTrends = (metric: string, direction: string) => {
  const p = new URLSearchParams({ metric });
  if (direction) p.set("direction", direction);
  return get<Trends>(`/api/trends?${p}`);
};
