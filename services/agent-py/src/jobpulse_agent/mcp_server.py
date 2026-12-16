"""以 MCP server（官方 mcp Python SDK）暴露工具。DSN 读 JOBPULSE_PG_DSN。

检索模式读 JOBPULSE_SEARCH_MODE（keyword 默认 / vector / hybrid），
非 keyword 时编码器由 JOBPULSE_EMBED_MODEL 决定（见 retrieval.embedder_from_env）。
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import psycopg
from mcp.server import MCPServer

from . import retrieval, tools

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

SEARCH_MODES = ("keyword", "vector", "hybrid")


def search_config(env: Mapping[str, str] | None = None, loader=retrieval.E5Embedder):
    """返回 (mode, embedder)；keyword 不加载模型。"""
    env = os.environ if env is None else env
    mode = (env.get("JOBPULSE_SEARCH_MODE") or "keyword").strip()
    if mode not in SEARCH_MODES:
        raise ValueError(f"JOBPULSE_SEARCH_MODE={mode!r} 只能是 {SEARCH_MODES}")
    if mode == "keyword":
        return mode, None
    return mode, retrieval.embedder_from_env(env, loader=loader)


def build_server(get_conn: Callable[[], object], mode: str = "keyword", embedder=None) -> MCPServer:
    mcp = MCPServer("jobpulse-agent")

    @mcp.tool()
    def search_jobs(
        query: str, source: str | None = None, city: str | None = None, limit: int = 10
    ) -> list[dict]:
        """按关键词检索在线岗位，返回 key/标题/城市/url。"""
        opts = tools.SearchOptions(source, city, limit, mode, embedder)
        return tools.search_jobs(get_conn(), query, opts)

    @mcp.tool()
    def read_jd(key: str) -> dict:
        """按岗位 key 读取 JD 全文（职责 + 要求）。"""
        return tools.read_jd(get_conn(), key) or {"error": f"not found: {key}"}

    @mcp.tool()
    def skill_trends(skills: list[str], source: str | None = None) -> list[dict]:
        """统计给定技能词在在线岗位中出现的岗位数。"""
        return tools.skill_trends(get_conn(), skills, source=source)

    return mcp


def main() -> None:
    conn = psycopg.connect(os.environ["JOBPULSE_PG_DSN"], autocommit=True)
    mode, emb = search_config()
    build_server(lambda: conn, mode=mode, embedder=emb).run()  # stdio


if __name__ == "__main__":
    main()
