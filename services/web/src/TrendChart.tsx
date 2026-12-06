import { useEffect, useState } from "react";
import { fetchTrends, type TrendPoint, type Trends } from "./api";

// 轻量 SVG 折线图（不引图表库）：取总量前 N 的技能，每个技能一条线，附图例和数据表。
const COLORS = ["#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed", "#0891b2", "#be185d", "#4b5563"];
const W = 640, H = 240, PAD = { l: 40, r: 12, t: 12, b: 28 };

export function toSeries(points: TrendPoint[], top: number) {
  const weeks = [...new Set(points.map((p) => p.week))].sort();
  const idx = new Map(weeks.map((w, i) => [w, i]));
  const by = new Map<string, number[]>();
  for (const p of points) {
    const v = by.get(p.skill) ?? Array(weeks.length).fill(0);
    v[idx.get(p.week)!] += p.count;
    by.set(p.skill, v);
  }
  const sum = (v: number[]) => v.reduce((a, b) => a + b, 0);
  const series = [...by].map(([skill, values]) => ({ skill, values }))
    .sort((a, b) => sum(b.values) - sum(a.values) || a.skill.localeCompare(b.skill))
    .slice(0, top);
  return { weeks, series };
}

export function TrendChart({ points, top = 6 }: { points: TrendPoint[]; top?: number }) {
  const { weeks, series } = toSeries(points, top);
  if (!weeks.length || !series.length) return <p>暂无趋势数据（先运行 Spark 批作业写入 skill_trends）。</p>;
  const max = Math.max(1, ...series.flatMap((s) => s.values));
  const x = (i: number) => PAD.l + (weeks.length === 1 ? 0 : (i * (W - PAD.l - PAD.r)) / (weeks.length - 1));
  const y = (v: number) => H - PAD.b - (v / max) * (H - PAD.t - PAD.b);
  return (
    <figure>
      <svg role="img" aria-label={`技能趋势：${series.map((s) => s.skill).join("、")}，共 ${weeks.length} 周`} viewBox={`0 0 ${W} ${H}`} width="100%" style={{ maxWidth: W }}>
        <line x1={PAD.l} y1={H - PAD.b} x2={W - PAD.r} y2={H - PAD.b} stroke="#9ca3af" />
        <text x={PAD.l - 4} y={y(max) + 4} textAnchor="end" fontSize="10">{max}</text>
        <text x={PAD.l - 4} y={H - PAD.b} textAnchor="end" fontSize="10">0</text>
        <text x={x(0)} y={H - 8} fontSize="10">{weeks[0]}</text>
        {weeks.length > 1 && <text x={x(weeks.length - 1)} y={H - 8} textAnchor="end" fontSize="10">{weeks[weeks.length - 1]}</text>}
        {series.map((s, k) => (
          <path key={s.skill} data-skill={s.skill} fill="none" stroke={COLORS[k % COLORS.length]} strokeWidth={2}
            d={s.values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("")} />
        ))}
      </svg>
      <ul aria-label="图例" style={{ display: "flex", gap: 12, listStyle: "none", padding: 0, flexWrap: "wrap" }}>
        {series.map((s, k) => <li key={s.skill}><span aria-hidden="true" style={{ display: "inline-block", width: 10, height: 10, marginRight: 4, background: COLORS[k % COLORS.length] }} />{s.skill}</li>)}
      </ul>
      <details>
        <summary>查看数据表</summary>
        <table aria-label="技能趋势数据">
          <thead><tr><th scope="col">技能</th>{weeks.map((w) => <th scope="col" key={w}>{w}</th>)}</tr></thead>
          <tbody>{series.map((s) => <tr key={s.skill}><th scope="row">{s.skill}</th>{s.values.map((v, i) => <td key={weeks[i]}>{v}</td>)}</tr>)}</tbody>
        </table>
      </details>
    </figure>
  );
}

export function TrendPanel() {
  const [metric, setMetric] = useState("active");
  const [direction, setDirection] = useState("");
  const [t, setT] = useState<Trends | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    setErr("");
    fetchTrends(metric, direction).then(setT, (e) => setErr(String(e)));
  }, [metric, direction]);
  return (
    <section aria-labelledby="trend-h">
      <h3 id="trend-h">技能趋势（按周）</h3>
      <label>指标 <select value={metric} onChange={(e) => setMetric(e.target.value)}>
        <option value="active">在线岗位数</option><option value="new">新增岗位数</option>
      </select></label>{" "}
      <label>方向 <select value={direction} onChange={(e) => setDirection(e.target.value)}>
        <option value="">全部</option>
        {(t?.directions ?? []).map((d) => <option key={d} value={d}>{d}</option>)}
      </select></label>
      {err ? <p role="alert">趋势加载失败：{err}</p> : t ? <TrendChart points={t.points} /> : <p aria-live="polite">加载中…</p>}
    </section>
  );
}
