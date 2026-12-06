from mcp import Client

from jobpulse_agent.mcp_server import build_server


async def test_mcp_exposes_three_tools_and_calls(pg_conn):
    server = build_server(lambda: pg_conn)
    async with Client(server) as client:
        names = {t.name for t in (await client.list_tools()).tools}
        assert names == {"search_jobs", "read_jd", "skill_trends"}
        res = await client.call_tool("read_jd", {"key": "tt:2"})
        assert "Frontend Engineer" in res.content[0].text
        res = await client.call_tool("search_jobs", {"query": "kafka"})
        assert "tt:1" in " ".join(c.text for c in res.content)
