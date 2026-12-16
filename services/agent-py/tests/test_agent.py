from jobpulse_agent.agent import Agent, AgentOptions
from jobpulse_agent.llm import LLMResponse, ToolCall


class ScriptedLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, _system, messages, tools):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        return self.responses.pop(0)


def fake_search_jobs(query, **_kw):
    return [{"key": "tt:1", "title": "Go", "url": "https://jobs.example.org/tt/1", "q": query}]


def fake_tools():
    return {"search_jobs": fake_search_jobs}


def test_loop_executes_tool_then_answers_with_citations():
    llm = ScriptedLLM(
        [
            LLMResponse(text="", tool_calls=[ToolCall("c1", "search_jobs", {"query": "go"})]),
            LLMResponse(text="有 1 个 Go 岗位 [tt:1]。", tool_calls=[]),
        ]
    )
    res = Agent(llm, fake_tools()).run("找 Go 岗位")
    assert res.steps == 2
    assert res.tool_calls == [("search_jobs", {"query": "go"})]
    assert res.citations == [{"key": "tt:1", "url": "https://jobs.example.org/tt/1"}]
    assert "https://jobs.example.org/tt/1" in res.answer
    # 第二次调用里带着工具结果
    last = llm.calls[1]["messages"][-1]
    assert last["role"] == "tool" and last["tool_call_id"] == "c1"


def test_unknown_tool_and_bad_args_reported_not_raised():
    llm = ScriptedLLM(
        [
            LLMResponse(
                text="",
                tool_calls=[
                    ToolCall("c1", "rm_rf", {}),
                    ToolCall("c2", "search_jobs", {"bogus": 1}),
                ],
            ),
            LLMResponse(text="没找到", tool_calls=[]),
        ]
    )
    res = Agent(llm, fake_tools()).run("x")
    msgs = llm.calls[1]["messages"]
    assert '"error"' in msgs[-2]["content"] and '"error"' in msgs[-1]["content"]
    assert res.citations == []


def test_max_steps_stops_loop():
    looping = [
        LLMResponse(text="", tool_calls=[ToolCall(f"c{i}", "search_jobs", {"query": "go"})])
        for i in range(10)
    ]
    res = Agent(ScriptedLLM(looping), fake_tools(), AgentOptions(max_steps=3)).run("x")
    assert res.steps == 3 and res.stopped_reason == "max_steps"
