import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";

const job = { key: "s:1", source: "s", title: "Rust Engineer", cities: ["NYC"], category: "Eng", online: true, published_at: null };

beforeEach(() => {
  window.location.hash = "";
  vi.stubGlobal("fetch", vi.fn(async (u: string) => {
    const body = u.startsWith("/api/stats")
      ? { total: 3, online: 2, bySource: [{ name: "s", count: 3 }], byCity: [{ name: "NYC", count: 2 }] }
      : u.startsWith("/api/jobs/")
        ? { ...job, description: "职责全文", requirement: "要求全文", url: "https://example.org/j/1" }
        : { items: [job] };
    return new Response(JSON.stringify(body), { status: 200 });
  }));
});

it("看板显示总数与统计", async () => {
  render(<App />);
  expect((await screen.findByText("岗位总数")).nextElementSibling).toHaveTextContent("3");
  expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
  expect(screen.getByRole("table", { name: "按来源" })).toHaveTextContent("s");
  expect(screen.getByRole("table", { name: "按城市" })).toHaveTextContent("NYC");
});

it("搜索用键盘提交并带上过滤参数，进入详情看到 JD 全文", async () => {
  window.location.hash = "#/search";
  render(<App />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("关键词"), "rust");
  await user.type(screen.getByLabelText("城市"), "NYC{Enter}");
  await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([u]) => String(u).includes("q=rust") && String(u).includes("city=NYC"))).toBe(true));
  await user.click(await screen.findByRole("link", { name: /Rust Engineer/ }));
  expect(await screen.findByText("职责全文")).toBeInTheDocument();
  expect(screen.getByText("要求全文")).toBeInTheDocument();
});
