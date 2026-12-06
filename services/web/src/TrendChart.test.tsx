import { render, screen, within } from "@testing-library/react";
import { TrendChart, toSeries } from "./TrendChart";

const pts = [
  { week: "2026-11-02", skill: "go", count: 5 },
  { week: "2026-11-09", skill: "go", count: 8 },
  { week: "2026-11-02", skill: "rust", count: 1 },
  { week: "2026-11-09", skill: "python", count: 9 },
  { week: "2026-11-02", skill: "python", count: 7 },
];

it("toSeries：周排序、缺失补 0、按总量取前 N", () => {
  const s = toSeries(pts, 2);
  expect(s.weeks).toEqual(["2026-11-02", "2026-11-09"]);
  expect(s.series.map((x) => x.skill)).toEqual(["python", "go"]);
  expect(s.series[1].values).toEqual([5, 8]);
  expect(toSeries([{ week: "2026-11-09", skill: "rust", count: 1 }, { week: "2026-11-02", skill: "go", count: 2 }], 5).series.find((x) => x.skill === "rust")!.values).toEqual([0, 1]);
});

it("SVG 折线图：每个技能一条线，有可访问名称、图例和数据表", () => {
  render(<TrendChart points={pts} top={3} />);
  const svg = screen.getByRole("img", { name: /技能趋势/ });
  expect(svg.querySelectorAll("path[data-skill]")).toHaveLength(3);
  const legend = screen.getByRole("list", { name: "图例" });
  expect(within(legend).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["python", "go", "rust"]);
  const table = screen.getByRole("table", { name: "技能趋势数据" });
  expect(within(table).getByText("go").closest("tr")).toHaveTextContent("58");
});

it("没有数据时给出说明而不是空图", () => {
  render(<TrendChart points={[]} />);
  expect(screen.getByText(/暂无趋势数据/)).toBeInTheDocument();
  expect(screen.queryByRole("img")).toBeNull();
});
