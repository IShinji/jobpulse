import { useEffect, type FormEvent } from "react";
import { useDispatch, useSelector } from "react-redux";
import { VirtualList } from "../VirtualList";
import { useLazySearchJobsQuery } from "./jobsApi";
import { filterChanged, type Filters } from "./searchSlice";
import type { AppDispatch, RootState } from "./store";

// 与 App.tsx 的 Search 行为一致；状态在 Redux store（表单）+ RTK Query（结果/错误）。
export function SearchRedux() {
  const dispatch = useDispatch<AppDispatch>();
  const f = useSelector((s: RootState) => s.search);
  // lazy trigger 默认不吃缓存：相同条件再次提交也会重新请求，与原实现一致。
  const [trigger, { data: items, error }] = useLazySearchJobsQuery();
  const run = (e?: FormEvent) => {
    e?.preventDefault();
    void trigger(f);
  };
  useEffect(() => { void trigger(f); }, []); // 首次进入列出最新岗位
  const field = (k: Exclude<keyof Filters, "online">, label: string) => (
    <label>{label} <input name={k} value={f[k]} onChange={(e) => dispatch(filterChanged({ k, v: e.target.value }))} /></label>
  );
  return (
    <section aria-labelledby="search-h">
      <h2 id="search-h">搜索</h2>
      <form role="search" onSubmit={run}>
        {field("q", "关键词")} {field("source", "来源")} {field("city", "城市")}
        <label><input type="checkbox" checked={f.online === "1"} onChange={(e) => dispatch(filterChanged({ k: "online", v: e.target.checked ? "1" : "" }))} /> 只看在线</label>
        <button type="submit">搜索</button>
      </form>
      {error && <p role="alert">加载失败：{String(error)}</p>}
      {items && <p aria-live="polite">共 {items.length} 条</p>}
      {items && (
        <VirtualList items={items} rowHeight={48} height={480} label="搜索结果" renderRow={(j) => (
          <a href={`#/jobs/${encodeURIComponent(j.key)}`}>{j.title || j.key} <small>· {j.source} · {j.cities.join(" / ")}</small></a>
        )} />
      )}
    </section>
  );
}
