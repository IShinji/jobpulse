import { notFound } from "next/navigation";
import { fetchJob } from "../../../src/lib/upstream.ts";

// 详情：不预生成（岗位多且会下线），首次访问时 SSR 并缓存，之后按 fetch 的 revalidate 刷新。
export const revalidate = 300;
export const dynamicParams = true;
export function generateStaticParams() {
  return [];
}

export default async function JobPage({ params }: { params: Promise<{ key: string }> }) {
  const { key } = await params;
  const job = await fetchJob(decodeURIComponent(key));
  if (!job) notFound();
  return (
    <article>
      <h1>{job.title}</h1>
      <p>
        {job.source} / {(job.cities ?? []).join(", ")}
      </p>
      <p>{job.description}</p>
    </article>
  );
}
