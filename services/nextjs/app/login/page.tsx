import { login } from "../actions.ts";

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  return (
    <form action={login}>
      <h1>登录</h1>
      {error ? <p role="alert">用户名或口令错误</p> : null}
      <label>
        用户名 <input name="user" autoComplete="username" required />
      </label>
      <label>
        口令 <input name="password" type="password" autoComplete="current-password" required />
      </label>
      <button type="submit">登录</button>
    </form>
  );
}
