"""Agent 主循环：function calling，工具结果回灌，回答附岗位引用。

可选护栏（默认关闭，行为不变）：
- tracer：OpenTelemetry span（agent.run / llm.complete / tool.call）。
- confirm_tools：写工具名集合；模型调用它们时暂停，返回 PendingAction，resume() 确认后才执行。
- token_budget：每次任务的估算 token 上限；下一次 LLM 调用会超限时停止并说明原因。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any

from opentelemetry import trace

from . import tools

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from .llm import LLMClient, ToolCall

SYSTEM = (
    "你是 JobPulse 求职助手。先规划，再调用工具检索岗位、读 JD、查技能趋势，最后汇总。"
    "只依据工具结果回答，引用岗位时写成 [岗位key]。"
)


def estimate_tokens(text: str) -> int:
    """粗估 token：约 4 字符 / token（中文偏低估），只用于预算与 eval 对比，不是计费口径。"""
    return (len(text) + 3) // 4


def _prompt_tokens(system: str, messages: list[dict[str, Any]], specs: list[dict[str, Any]]) -> int:
    def enc(m: dict[str, Any]) -> dict[str, Any]:
        out = dict(m)
        if "tool_calls" in out:
            out["tool_calls"] = [[c.id, c.name, c.arguments] for c in out["tool_calls"]]
        return out

    body = json.dumps([enc(m) for m in messages], ensure_ascii=False, default=str)
    return estimate_tokens(system + body + json.dumps(specs, ensure_ascii=False))


@dataclass
class PendingAction:
    """等待用户确认的写操作。state 是恢复主循环所需的内部状态。"""

    tool_call: ToolCall
    question: str
    state: dict[str, Any] = field(repr=False, default_factory=dict)


@dataclass
class RunResult:
    answer: str
    citations: list[dict[str, str]]
    tool_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    steps: int = 0
    stopped_reason: str = "done"  # done / max_steps / token_budget / needs_confirmation
    tokens_est: int = 0
    pending: PendingAction | None = None


def _search_jobs_tool(conn) -> Callable[..., Any]:
    """面向模型的 search_jobs：只暴露 query / source / city / limit，检索模式固定为关键词。"""

    def search_jobs(
        query: str, source: str | None = None, city: str | None = None, limit: int = 10
    ) -> list[dict[str, Any]]:
        return tools.search_jobs(conn, query, tools.SearchOptions(source, city, limit))

    return search_jobs


def default_toolset(conn) -> dict[str, Callable[..., Any]]:
    return {
        "search_jobs": _search_jobs_tool(conn),
        "read_jd": partial(tools.read_jd, conn),
        "skill_trends": partial(tools.skill_trends, conn),
    }


def _collect_jobs(result: Any, seen: dict[str, str]) -> None:
    items = result if isinstance(result, list) else [result]
    for it in items:
        if isinstance(it, dict) and it.get("key") and it.get("url"):
            seen.setdefault(it["key"], it["url"])


@dataclass(frozen=True)
class AgentOptions:
    """Agent 的可选项（都有默认值，默认行为不变）。"""

    specs: list[dict[str, Any]] | None = None
    max_steps: int = 8
    tracer: trace.Tracer | None = None
    confirm_tools: Iterable[str] = ()
    token_budget: int | None = None


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        toolset: dict[str, Callable[..., Any]],
        options: AgentOptions | None = None,
    ):
        opts = options or AgentOptions()
        self.llm = llm
        self.toolset = toolset
        self.specs = (
            opts.specs
            if opts.specs is not None
            else [s for s in tools.TOOL_SPECS if s["name"] in toolset]
        )
        self.max_steps = opts.max_steps
        self.tracer = opts.tracer or trace.get_tracer("jobpulse_agent")
        self.confirm_tools = frozenset(opts.confirm_tools)
        self.token_budget = opts.token_budget

    def _call(self, name: str, args: dict[str, Any]) -> Any:
        with self.tracer.start_as_current_span("tool.call") as span:
            span.set_attribute("tool.name", name)
            t0 = time.perf_counter()
            fn = self.toolset.get(name)
            if fn is None:
                result: Any = {"error": f"unknown tool: {name}"}
            else:
                try:
                    result = fn(**args)
                except TypeError as e:
                    result = {"error": f"bad arguments: {e}"}
            if isinstance(result, dict) and "error" in result:
                span.set_attribute("tool.error", str(result["error"]))
            span.set_attribute("duration_ms", (time.perf_counter() - t0) * 1000)
            return result

    def run(self, question: str) -> RunResult:
        state = {
            "messages": [{"role": "user", "content": question}],
            "retrieved": {},
            "calls": [],
            "text": "",
            "step": 0,
            "tokens": 0,
            "queue": [],
        }
        return self._loop(question, state)

    def resume(self, pending: PendingAction, *, approved: bool) -> RunResult:
        """用户确认（approved=True）后执行写工具并继续；拒绝则回灌拒绝结果，由模型收尾。"""
        state = pending.state
        c = pending.tool_call
        if approved:
            self._exec(c, state)
        else:
            state["calls"].append((c.name, c.arguments))
            self._append_result(c, {"error": "rejected by user: 用户拒绝执行该写操作"}, state)
        return self._loop(pending.question, state)

    def _append_result(self, c: ToolCall, result: Any, state: dict[str, Any]) -> None:
        state["messages"].append(
            {
                "role": "tool",
                "tool_call_id": c.id,
                "content": json.dumps(result, ensure_ascii=False, default=str),
            }
        )

    def _exec(self, c: ToolCall, state: dict[str, Any]) -> None:
        state["calls"].append((c.name, c.arguments))
        result = self._call(c.name, c.arguments)
        _collect_jobs(result, state["retrieved"])
        self._append_result(c, result, state)

    def _loop(self, question: str, state: dict[str, Any]) -> RunResult:
        with self.tracer.start_as_current_span("agent.run") as root:
            res = self._loop_inner(question, state)
            root.set_attribute("agent.stopped_reason", res.stopped_reason)
            root.set_attribute("agent.steps", res.steps)
            root.set_attribute("agent.tokens_est", res.tokens_est)
            return res

    def _drain(self, question: str, state: dict[str, Any]) -> RunResult | None:
        """执行本回合剩余的工具调用；遇到需确认的写工具就暂停。"""
        while state["queue"]:
            c = state["queue"].pop(0)
            if c.name in self.confirm_tools:
                return self._finish(state, "needs_confirmation", PendingAction(c, question, state))
            self._exec(c, state)
        return None

    def _loop_inner(self, question: str, state: dict[str, Any]) -> RunResult:
        paused = self._drain(question, state)
        if paused:
            return paused
        while state["step"] < self.max_steps:
            messages = state["messages"]
            prompt = _prompt_tokens(SYSTEM, messages, self.specs)
            if self.token_budget is not None and state["tokens"] + prompt > self.token_budget:
                return self._finish(state, "token_budget")
            state["step"] += 1
            with self.tracer.start_as_current_span("llm.complete") as span:
                span.set_attribute("llm.step", state["step"])
                t0 = time.perf_counter()
                resp = self.llm.complete(SYSTEM, messages, self.specs)
                out = estimate_tokens(
                    resp.text + json.dumps([[c.name, c.arguments] for c in resp.tool_calls])
                )
                span.set_attribute("llm.tokens_est", prompt + out)
                span.set_attribute("llm.tool_calls", len(resp.tool_calls))
                span.set_attribute("duration_ms", (time.perf_counter() - t0) * 1000)
            state["tokens"] += prompt + out
            state["text"] = resp.text
            if not resp.tool_calls:
                return self._finish(state, "done")
            messages.append(
                {"role": "assistant", "content": resp.text, "tool_calls": resp.tool_calls}
            )
            state["queue"] = list(resp.tool_calls)
            paused = self._drain(question, state)
            if paused:
                return paused
        return self._finish(state, "max_steps")

    @staticmethod
    def _finish(state, reason, pending: PendingAction | None = None) -> RunResult:
        text, retrieved = state["text"], state["retrieved"]
        if reason == "token_budget":
            text = (text + "\n\n" if text else "") + "已达到本次任务的 token 预算上限，提前停止。"
        cited = [k for k in retrieved if k in text] or list(retrieved)[:5]
        citations = [{"key": k, "url": retrieved[k]} for k in cited]
        answer = text
        if citations and pending is None:
            answer += "\n\n引用：\n" + "\n".join(f"- [{c['key']}] {c['url']}" for c in citations)
        return RunResult(
            answer,
            citations,
            list(state["calls"]),
            state["step"],
            reason,
            state["tokens"],
            pending,
        )
