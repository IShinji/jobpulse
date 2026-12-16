// 上游 = services/web/api 的只读 HTTP 接口。BFF 只经此函数访问，测试里可替换。
export type Upstream = (path: string, query: Record<string, string>) => Promise<unknown>;

export class UpstreamError extends Error {
  constructor(readonly status: number, path: string) {
    super(`upstream ${path} -> ${status}`);
  }
}

export function httpUpstream(baseUrl: string, timeoutMs = 5000): Upstream {
  return async (path, query) => {
    const url = new URL(path, baseUrl);
    for (const [k, v] of Object.entries(query)) url.searchParams.set(k, v);
    const res = await fetch(url, { signal: AbortSignal.timeout(timeoutMs) });
    if (!res.ok) throw new UpstreamError(res.status, path);
    return res.json();
  };
}
