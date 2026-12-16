"""多步任务端到端：mock LLM + 真实 Postgres。"""

import json

from jobpulse_agent.agent import Agent, default_toolset
from jobpulse_agent.llm import LLMResponse, ToolCall


class PlannerLLM:
    """按收到的工具结果决定下一步，模拟 计划→搜→读 JD→查趋势→汇总。"""

    def complete(self, _system, messages, _tools):
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        n = len(tool_msgs)
        if n == 0:
            return LLMResponse(
                "", [ToolCall("1", "search_jobs", {"query": "kafka", "city": "San Jose"})]
            )
        if n == 1:
            first = json.loads(tool_msgs[0]["content"])[0]["key"]
            return LLMResponse("", [ToolCall("2", "read_jd", {"key": first})])
        if n == 2:
            return LLMResponse(
                "", [ToolCall("3", "skill_trends", {"skills": ["Kafka", "Go", "Spark"]})]
            )
        jd = json.loads(tool_msgs[1]["content"])
        return LLMResponse(f"推荐 {jd['title']} [{jd['key']}]，Kafka 最热。", [])


def test_multi_step_task(pg_conn):
    res = Agent(PlannerLLM(), default_toolset(pg_conn)).run("圣何塞有哪些 Kafka 岗位？")
    assert [n for n, _ in res.tool_calls] == ["search_jobs", "read_jd", "skill_trends"]
    assert res.stopped_reason == "done" and res.steps == 4
    keys = {c["key"] for c in res.citations}
    assert keys <= {"tt:1", "bd:3"} and keys
    assert any(c["url"] in res.answer for c in res.citations)
