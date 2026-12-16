"""tracing span 结构、写操作确认、token 预算。"""

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from jobpulse_agent.agent import Agent, AgentOptions, estimate_tokens
from jobpulse_agent.llm import LLMResponse, ToolCall
from jobpulse_agent.tracing import memory_tracer

from .test_agent import ScriptedLLM, fake_tools


def _tracer():
    exp = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(SimpleSpanProcessor(exp))
    return tp.get_tracer("test"), exp


def _script():
    return ScriptedLLM(
        [
            LLMResponse(
                text="",
                tool_calls=[
                    ToolCall("c1", "search_jobs", {"query": "go"}),
                    ToolCall("c2", "nope", {}),
                ],
            ),
            LLMResponse(text="答 [tt:1]", tool_calls=[]),
        ]
    )


def test_spans_for_each_llm_turn_and_tool_call():
    tracer, exp = _tracer()
    Agent(_script(), fake_tools(), AgentOptions(tracer=tracer)).run("找 Go")
    spans = exp.get_finished_spans()
    names = [s.name for s in spans]
    assert names.count("llm.complete") == 2
    assert names.count("tool.call") == 2
    root = next(s for s in spans if s.name == "agent.run")
    assert root.attributes["agent.stopped_reason"] == "done"
    assert all(s.parent.span_id == root.context.span_id for s in spans if s is not root)
    tools = [s for s in spans if s.name == "tool.call"]
    assert tools[0].attributes["tool.name"] == "search_jobs"
    assert "tool.error" not in tools[0].attributes
    assert tools[1].attributes["tool.name"] == "nope"
    assert "unknown tool" in tools[1].attributes["tool.error"]
    assert all(s.attributes["duration_ms"] >= 0 for s in spans if s is not root)
    assert spans[0].attributes["llm.step"] == 1


def test_memory_tracer_helper():
    tracer, exp = memory_tracer()
    Agent(_script(), fake_tools(), AgentOptions(tracer=tracer)).run("x")
    assert len(exp.get_finished_spans()) == 5


def test_default_behavior_unchanged_without_options():
    res = Agent(_script(), fake_tools()).run("x")
    assert res.stopped_reason == "done" and res.pending is None
    assert res.tokens_est > 0


def _write_tools(log):
    t = fake_tools()
    t["create_subscription"] = lambda query: log.append(query) or {"id": "sub-1", "query": query}
    return t


def _write_script():
    return ScriptedLLM(
        [
            LLMResponse(
                text="将创建订阅",
                tool_calls=[ToolCall("w1", "create_subscription", {"query": "go"})],
            ),
            LLMResponse(text="已订阅 sub-1", tool_calls=[]),
        ]
    )


def test_write_tool_pauses_until_confirmed():
    log = []
    agent = Agent(
        _write_script(), _write_tools(log), AgentOptions(confirm_tools={"create_subscription"})
    )
    res = agent.run("订阅 Go 岗位")
    assert res.stopped_reason == "needs_confirmation"
    assert res.pending.tool_call.name == "create_subscription"
    assert res.pending.tool_call.arguments == {"query": "go"}
    assert log == []  # 未确认前没执行
    done = agent.resume(res.pending, approved=True)
    assert log == ["go"]
    assert done.stopped_reason == "done" and "sub-1" in done.answer
    assert ("create_subscription", {"query": "go"}) in done.tool_calls


def test_write_tool_rejected_is_not_executed():
    log = []
    llm = _write_script()
    agent = Agent(llm, _write_tools(log), AgentOptions(confirm_tools={"create_subscription"}))
    res = agent.resume(agent.run("订阅").pending, approved=False)
    assert log == []
    assert "rejected" in llm.calls[-1]["messages"][-1]["content"]
    assert res.stopped_reason == "done"


def test_token_budget_stops_gracefully():
    looping = [
        LLMResponse(text="", tool_calls=[ToolCall(f"c{i}", "search_jobs", {"query": "go"})])
        for i in range(10)
    ]
    res = Agent(ScriptedLLM(looping), fake_tools(), AgentOptions(token_budget=120)).run(
        "找 Go 岗位"
    )
    assert res.stopped_reason == "token_budget"
    assert "token" in res.answer
    assert res.tokens_est <= 120
    assert res.steps < 10


def test_estimate_tokens_monotonic():
    assert estimate_tokens("") == 0
    assert estimate_tokens("a" * 400) > estimate_tokens("a" * 40) > 0
