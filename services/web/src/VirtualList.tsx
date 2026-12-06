import { useState, type ReactNode } from "react";

type Props<T> = { items: T[]; rowHeight: number; height: number; label: string; overscan?: number; renderRow: (item: T, i: number) => ReactNode };

// 定高行虚拟列表：只渲染可视区 + overscan 的行。
export function VirtualList<T>({ items, rowHeight, height, label, overscan = 5, renderRow }: Props<T>) {
  const [top, setTop] = useState(0);
  const start = Math.max(0, Math.floor(top / rowHeight) - overscan);
  const end = Math.min(items.length, Math.ceil((top + height) / rowHeight) + overscan);
  return (
    <ul aria-label={label} style={{ height, overflowY: "auto", position: "relative", listStyle: "none", margin: 0, padding: 0 }}
      onScroll={(e) => setTop(e.currentTarget.scrollTop)}>
      <li aria-hidden="true" role="presentation" style={{ height: items.length * rowHeight }} />
      {items.slice(start, end).map((it, k) => (
        <li key={start + k} aria-setsize={items.length} aria-posinset={start + k + 1}
          style={{ position: "absolute", top: (start + k) * rowHeight, height: rowHeight, left: 0, right: 0 }}>
          {renderRow(it, start + k)}
        </li>
      ))}
    </ul>
  );
}
