import { useEffect, useState, type FormEvent } from "react";
import { fetchJob, fetchJobs, fetchStats, type JobDetail, type JobSummary, type Stats } from "./api";
import { TrendPanel } from "./TrendChart";
import { VirtualList } from "./VirtualList";
import { Provider } from "react-redux";
import { makeStore } from "./redux/store";
import { SearchRedux } from "./redux/SearchRedux";

// 可切换：URL 带 ?state=redux 时搜索页用 Redux Toolkit 实现；默认仍是原 useState 实现。
const reduxStore = makeStore();

function useHash() {
  const [h, setH] = useState(window.location.hash);
  useEffect(() => {
    const on = () => setH(window.location.hash);
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return h;
}

function CountTable({ caption, rows }: { caption: string; rows: { name: string; count: number }[] }) {
  return (
    <table aria-label={caption}>
      <caption>{caption}</caption>
      <thead><tr><th scope="col">名称</th><th scope="col">岗位数</th></tr></thead>
      <tbody>{rows.map((r) => <tr key={r.name}><td>{r.name || "（空）"}</td><td>{r.count}</td></tr>)}</tbody>
    </table>
  );
}

function Dashboard() {
  const [s, setS] = useState<Stats | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { fetchStats().then(setS, (e) => setErr(String(e))); }, []);
  if (err) return <p role="alert">加载失败：{err}</p>;
  if (!s) return <p aria-live="polite">加载中…</p>;
  return (
    <section aria-labelledby="dash-h">
      <h2 id="dash-h">看板</h2>
      <dl><dt>岗位总数</dt><dd>{s.total}</dd><dt>在线</dt><dd>{s.online}</dd></dl>
      <CountTable caption="按来源" rows={s.bySource} />
      <CountTable caption="按城市" rows={s.byCity} />
      <TrendPanel />
    </section>
  );
}

function Search() {
  const [f, setF] = useState({ q: "", source: "", city: "", online: "" });
  const [items, setItems] = useState<JobSummary[] | null>(null);
  const [err, setErr] = useState("");
  const run = (e?: FormEvent) => {
    e?.preventDefault();
    setErr("");
    fetchJobs(f).then((r) => setItems(r.items), (x) => setErr(String(x)));
  };
  useEffect(() => { run(); }, []); // 首次进入列出最新岗位
  const field = (k: "q" | "source" | "city", label: string) => (
    <label>{label} <input name={k} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>
  );
  return (
    <section aria-labelledby="search-h">
      <h2 id="search-h">搜索</h2>
      <form role="search" onSubmit={run}>
        {field("q", "关键词")} {field("source", "来源")} {field("city", "城市")}
        <label><input type="checkbox" checked={f.online === "1"} onChange={(e) => setF({ ...f, online: e.target.checked ? "1" : "" })} /> 只看在线</label>
        <button type="submit">搜索</button>
      </form>
      {err && <p role="alert">加载失败：{err}</p>}
      {items && <p aria-live="polite">共 {items.length} 条</p>}
      {items && (
        <VirtualList items={items} rowHeight={48} height={480} label="搜索结果" renderRow={(j) => (
          <a href={`#/jobs/${encodeURIComponent(j.key)}`}>{j.title || j.key} <small>· {j.source} · {j.cities.join(" / ")}</small></a>
        )} />
      )}
    </section>
  );
}

function Detail({ jobKey }: { jobKey: string }) {
  const [j, setJ] = useState<JobDetail | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { fetchJob(jobKey).then(setJ, (e) => setErr(String(e))); }, [jobKey]);
  if (err) return <p role="alert">加载失败：{err}</p>;
  if (!j) return <p aria-live="polite">加载中…</p>;
  return (
    <article aria-labelledby="job-h">
      <h2 id="job-h">{j.title || j.key}</h2>
      <p>{j.source} · {j.cities.join(" / ")} · {j.category} · {j.online ? "在线" : "已下线"}</p>
      <h3>职责</h3><p style={{ whiteSpace: "pre-wrap" }}>{j.description}</p>
      <h3>要求</h3><p style={{ whiteSpace: "pre-wrap" }}>{j.requirement}</p>
      {j.url && <p><a href={j.url} target="_blank" rel="noreferrer noopener">原始岗位页</a></p>}
      <p><a href="#/search">返回搜索</a></p>
    </article>
  );
}

export function App({ state = new URLSearchParams(window.location.search).get("state") }: { state?: string | null } = {}) {
  const h = useHash();
  const search = state === "redux" ? <Provider store={reduxStore}><SearchRedux /></Provider> : <Search />;
  const m = h.match(/^#\/jobs\/(.+)$/);
  return (
    <>
      <header>
        <h1>JobPulse</h1>
        <nav aria-label="主导航"><a href="#/">看板</a> | <a href="#/search">搜索</a></nav>
      </header>
      <main>{m ? <Detail jobKey={decodeURIComponent(m[1])} /> : h.startsWith("#/search") ? search : <Dashboard />}</main>
    </>
  );
}
