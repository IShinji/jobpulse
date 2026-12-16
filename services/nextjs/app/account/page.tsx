import { redirect } from "next/navigation";
import { logout } from "../actions.ts";
import { currentUser } from "../../src/lib/auth.ts";
import { fetchStats } from "../../src/lib/upstream.ts";

// 读 cookie => 动态渲染，响应 Cache-Control 为 private/no-store，不进共享缓存。
export default async function Account() {
  const user = await currentUser();
  if (!user) redirect("/login");
  const stats = await fetchStats();
  return (
    <section>
      <h1>账号</h1>
      <p data-testid="user">当前用户：{user}</p>
      <p data-testid="stats">岗位总数 {stats?.total ?? "未知"}，在线 {stats?.online ?? "未知"}</p>
      <form action={logout}>
        <button type="submit">退出</button>
      </form>
    </section>
  );
}
