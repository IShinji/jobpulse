from types import SimpleNamespace

from jobpulse_agent.llm import DEFAULT_MODEL, AnthropicLLM, ToolCall


class FakeMessages:
    def __init__(self):
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(
            content=[
                SimpleNamespace(type="text", text="查一下"),
                SimpleNamespace(
                    type="tool_use", id="tu1", name="search_jobs", input={"query": "go"}
                ),
            ]
        )


def test_model_from_env(monkeypatch):
    monkeypatch.delenv("JOBPULSE_AGENT_MODEL", raising=False)
    assert AnthropicLLM(client=object()).model == DEFAULT_MODEL == "claude-sonnet-5-5"
    monkeypatch.setenv("JOBPULSE_AGENT_MODEL", "claude-x")
    assert AnthropicLLM(client=object()).model == "claude-x"


def test_translates_messages_and_tool_use():
    fm = FakeMessages()
    llm = AnthropicLLM(client=SimpleNamespace(messages=fm), model="m")
    msgs = [
        {"role": "user", "content": "q"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [ToolCall("a", "read_jd", {"key": "k"})],
        },
        {"role": "tool", "tool_call_id": "a", "content": "{}"},
    ]
    tools = [{"name": "read_jd", "description": "d", "parameters": {"type": "object"}}]
    out = llm.complete("sys", msgs, tools)
    assert out.text == "查一下"
    assert out.tool_calls == [ToolCall("tu1", "search_jobs", {"query": "go"})]
    kw = fm.kwargs
    assert kw["model"] == "m" and kw["system"] == "sys"
    assert kw["tools"][0]["input_schema"] == {"type": "object"}
    assert kw["messages"][1]["content"][0]["type"] == "tool_use"
    assert kw["messages"][2] == {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": "a", "content": "{}"}],
    }
