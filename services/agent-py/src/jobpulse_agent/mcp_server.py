"""以 MCP server（官方 mcp Python SDK）暴露工具。DSN 读 JOBPULSE_PG_DSN。"""

from __future__ import annotations

import os
from collections.abc import Callable

from mcp.server import MCPServer

from . import tools as T


def build_server(get_conn: Callable[[], object]) -> MCPServer:
    mcp = MCPServer("jobpulse-agent")

    @mcp.tool()
    def search_jobs(
        query: str, source: str | None = None, city: str | None = None, limit: int = 10
    ) -> list[dict]:
        """按关键词检索在线岗位，返回 key/标题/城市/url。"""
        return T.search_jobs(get_conn(), query, source=source, city=city, limit=limit)

    @mcp.tool()
    def read_jd(key: str) -> dict:
        """按岗位 key 读取 JD 全文（职责 + 要求）。"""
        return T.read_jd(get_conn(), key) or {"error": f"not found: {key}"}

    @mcp.tool()
    def skill_trends(skills: list[str], source: str | None = None) -> list[dict]:
        """统计给定技能词在在线岗位中出现的岗位数。"""
        return T.skill_trends(get_conn(), skills, source=source)

    return mcp


def main() -> None:
    import psycopg

    conn = psycopg.connect(os.environ["JOBPULSE_PG_DSN"], autocommit=True)
    build_server(lambda: conn).run()  # stdio


if __name__ == "__main__":
    main()
