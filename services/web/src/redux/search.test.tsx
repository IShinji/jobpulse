import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Provider } from "react-redux";
import { makeStore } from "./store";
import { filterChanged, initialFilters, searchReducer } from "./searchSlice";
import { SearchRedux } from "./SearchRedux";

const job = { key: "s:1", source: "s", title: "Rust Engineer", cities: ["NYC"], category: "Eng", online: true, published_at: null };

describe("searchSlice（纯 reducer，无需渲染）", () => {
  it("字段变更只改对应字段", () => {
    const s = searchReducer(initialFilters, filterChanged({ k: "q", v: "rust" }));
    expect(s).toEqual({ ...initialFilters, q: "rust" });
  });
});

describe("SearchRedux 与原 Search 行为一致", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockImplementation(async () => new Response(JSON.stringify({ items: [job] }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
  });
  const urls = () => fetchMock.mock.calls.map((c) => String(c[0]instanceof Request ? c[0].url : c[0]));

  it("首次进入列出最新岗位；键盘提交带过滤参数", async () => {
    render(<Provider store={makeStore()}><SearchRedux /></Provider>);
    expect(await screen.findByText("共 1 条")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("关键词"), "rust");
    await user.type(screen.getByLabelText("城市"), "NYC{Enter}");
    await waitFor(() => expect(urls().some((u) => u.includes("q=rust") && u.includes("city=NYC"))).toBe(true));
    expect(screen.getByRole("link", { name: /Rust Engineer/ })).toHaveAttribute("href", "#/jobs/s%3A1");
  });

  it("只看在线映射为 online=1；相同条件再次提交仍重新请求（与原实现一致）", async () => {
    render(<Provider store={makeStore()}><SearchRedux /></Provider>);
    await screen.findByText("共 1 条");
    const user = userEvent.setup();
    await user.click(screen.getByLabelText(/只看在线/));
    await user.click(screen.getByRole("button", { name: "搜索" }));
    await user.click(screen.getByRole("button", { name: "搜索" }));
    await waitFor(() => expect(urls().filter((u) => u.includes("online=1")).length).toBe(2));
  });

  it("请求失败显示 role=alert", async () => {
    fetchMock.mockImplementation(async () => new Response("x", { status: 500 }));
    render(<Provider store={makeStore()}><SearchRedux /></Provider>);
    expect(await screen.findByRole("alert")).toHaveTextContent("加载失败");
  });
});
