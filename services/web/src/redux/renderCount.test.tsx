// 可复现对照脚本：npx vitest run src/redux/renderCount.test.tsx
// 场景：搜索页首次加载 → 在关键词框输入 "rust" → 回车提交。用 React Profiler 统计提交（commit）次数。
import { Profiler, StrictMode } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Provider } from "react-redux";
import { App } from "../App";
import { makeStore } from "./store";
import { SearchRedux } from "./SearchRedux";

const job = { key: "s:1", source: "s", title: "Rust Engineer", cities: ["NYC"], category: "Eng", online: true, published_at: null };

async function scenario(ui: React.ReactElement): Promise<number> {
  let commits = 0;
  render(<StrictMode><Profiler id="p" onRender={() => { commits++; }}>{ui}</Profiler></StrictMode>);
  await screen.findByText("共 1 条");
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("关键词"), "rust{Enter}");
  await screen.findByText("共 1 条");
  return commits;
}

it("对照：原 useState 实现 vs Redux Toolkit 实现的提交次数", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ items: [job] }), { status: 200 })));
  window.location.hash = "#/search";
  const local = await scenario(<App state={null} />);
  document.body.innerHTML = "";
  const redux = await scenario(<Provider store={makeStore()}><SearchRedux /></Provider>);
  console.warn(`render-count local=${local} redux=${redux}`);
  expect(local).toBeGreaterThan(0);
  expect(redux).toBeGreaterThan(0);
});
