import { render, screen, fireEvent } from "@testing-library/react";
import { VirtualList } from "./VirtualList";

it("一万条只渲染可视窗口内的行，滚动后换行", () => {
  const items = Array.from({ length: 10000 }, (_, i) => `job-${i}`);
  render(<VirtualList items={items} rowHeight={40} height={400} label="岗位" renderRow={(s) => <span>{s}</span>} />);
  const list = screen.getByRole("list", { name: "岗位" });
  expect(screen.getAllByRole("listitem").length).toBeLessThan(30);
  expect(screen.getByText("job-0")).toBeInTheDocument();
  fireEvent.scroll(list, { target: { scrollTop: 40 * 5000 } });
  expect(screen.getByText("job-5000")).toBeInTheDocument();
  expect(screen.queryByText("job-0")).toBeNull();
});
