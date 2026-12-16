import { fetchJobs } from "../src/lib/upstream.ts";

// 公开列表：ISR。页面本身不读 cookie，保持可静态缓存；fetch 级 revalidate + tag 控制上游数据新鲜度。
export const revalidate = 60; // Next 要求字面量；与 LIST_REVALIDATE_S 同值（单测 + 集成测试校验 s-maxage=60）
export const dynamic = "force-static";

export default async function Home() {
  const jobs = await fetchJobs();
  return (
    <section>
      <h1>岗位列表</h1>
      <p data-testid="count">共 {jobs.length} 条</p>
      <ul>
        {jobs.map((j) => (
          <li key={j.key}>
            <a href={`/jobs/${encodeURIComponent(j.key)}`}>{j.title}</a> ({j.source})
          </li>
        ))}
      </ul>
    </section>
  );
}
