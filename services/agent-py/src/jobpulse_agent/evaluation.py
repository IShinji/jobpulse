"""Agent eval harness：模型回合按脚本回放（不调真实 API），工具真实执行（PG）。

任务集与基线在仓库 eval/agent/；判分项：任务成功率、工具调用正确率、步数、估算 token、延迟。
脚本回放意味着模型决策是固定的：这里度量的是「主循环 + 工具 + 护栏」在给定决策下的行为，
不是模型本身的规划能力（接真实模型的评测未做）。
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .agent import Agent, AgentOptions, RunResult, default_toolset
from .llm import LLMResponse, ToolCall
from .tracing import memory_tracer

EVAL_DIR = Path(__file__).resolve().parents[4] / "eval" / "agent"
CONFIRM_TOOLS = {"create_subscription"}


class ReplayLLM:
    """按脚本逐回合返回；脚本用完后返回空回答（视为模型放弃）。"""

    def __init__(self, turns: list[dict[str, Any]], task_id: str):
        self.turns = list(turns)
        self.task_id = task_id
        self.n = 0

    def complete(self, _system, _messages, _tools) -> LLMResponse:
        if not self.turns:
            return LLMResponse(text="")
        t = self.turns.pop(0)
        self.n += 1
        calls = [
            ToolCall(f"{self.task_id}-{self.n}-{i}", c["name"], dict(c["arguments"]))
            for i, c in enumerate(t.get("tool_calls", []))
        ]
        return LLMResponse(text=t.get("text", ""), tool_calls=calls)


def load_tasks(eval_dir: Path = EVAL_DIR) -> list[dict[str, Any]]:
    return json.loads((eval_dir / "tasks.json").read_text())


def seed(conn, eval_dir: Path = EVAL_DIR) -> None:
    migration = eval_dir.parents[1] / "migrations" / "0001_jobs.sql"
    conn.execute("DROP TABLE IF EXISTS jobs CASCADE")
    conn.execute(migration.read_text())
    for j in json.loads((eval_dir / "jobs.json").read_text()):
        conn.execute(
            "INSERT INTO jobs (key, source, source_job_id, title, cities, description,"
            " requirement, url, online, last_seen_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s, now())",
            (
                j["key"],
                j["source"],
                j["id"],
                j["title"],
                j["cities"],
                j["description"],
                j["requirement"],
                j["url"],
                j["online"],
            ),
        )


def fake_create_subscription(query: str, city: str | None = None) -> dict[str, Any]:
    """假写工具：只返回固定 id，不落库。用于验证确认流程。"""
    return {"id": "sub-1", "query": query, "city": city}


@dataclass
class TaskResult:
    id: str
    category: str
    success: bool
    tool_matched: int
    tool_expected: int
    steps: int
    tokens_est: int
    latency_ms: float
    stopped_reason: str
    failures: list[str] = field(default_factory=list)


def _match_tools(expected, actual) -> tuple[int, int]:
    n = 0
    for i, e in enumerate(expected):
        if i < len(actual):
            name, args = actual[i]
            if name == e["name"] and all(args.get(k) == v for k, v in e["arguments"].items()):
                n += 1
    return n, max(len(expected), len(actual))


def _check_expectations(
    exp: dict[str, Any], res: RunResult, blob: str, *, paused: bool
) -> list[str]:
    """对照任务期望，返回失败原因列表（不含工具调用匹配）。"""
    fails: list[str] = []
    if res.stopped_reason != exp.get("stopped_reason", "done"):
        fails.append(f"stopped_reason={res.stopped_reason}")
    if exp.get("paused", False) != paused:
        fails.append(f"paused={paused}")
    fails.extend(f"结果缺少 {s!r}" for s in exp.get("results_contain", []) if s not in blob)
    fails.extend(f"结果不应含 {s!r}" for s in exp.get("results_exclude", []) if s in blob)
    keys = {c["key"] for c in res.citations}
    if set(exp.get("citations", [])) - keys:
        fails.append(f"引用缺 {sorted(set(exp['citations']) - keys)}")
    fails.extend(f"回答缺 {s!r}" for s in exp.get("answer_contains", []) if s not in res.answer)
    if "max_tokens" in exp and res.tokens_est > exp["max_tokens"]:
        fails.append(f"tokens {res.tokens_est} > {exp['max_tokens']}")
    return fails


def run_task(conn, task: dict[str, Any]) -> TaskResult:
    results: list[str] = []
    toolset = default_toolset(conn) | {"create_subscription": fake_create_subscription}

    def recording(fn):
        def wrapped(**kw):
            r = fn(**kw)
            results.append(json.dumps(r, ensure_ascii=False, default=str))
            return r

        return wrapped

    toolset = {k: recording(v) for k, v in toolset.items()}
    tracer, exporter = memory_tracer()
    agent = Agent(
        ReplayLLM(task["turns"], task["id"]),
        toolset,
        AgentOptions(
            tracer=tracer,
            confirm_tools=CONFIRM_TOOLS,
            token_budget=task.get("token_budget"),
        ),
    )
    t0 = time.perf_counter()
    res = agent.run(task["question"])
    paused = res.stopped_reason == "needs_confirmation"
    if paused and task.get("confirm"):
        res = agent.resume(res.pending, approved=True)
    latency = (time.perf_counter() - t0) * 1000
    # unknown tool / bad args 不进入 toolset 包装，从 span 补上错误信息
    results.extend(
        str(s.attributes["tool.error"])
        for s in exporter.get_finished_spans()
        if s.name == "tool.call" and "tool.error" in s.attributes
    )

    fails = _check_expectations(task["expect"], res, "\n".join(results), paused=paused)
    matched, expected = (
        _match_tools(task["expect"]["tools"], res.tool_calls)
        if "tools" in task["expect"]
        else (0, 0)
    )
    if matched != expected:
        fails.append(f"工具调用 {matched}/{expected}")
    return TaskResult(
        task["id"],
        task["category"],
        not fails,
        matched,
        expected,
        res.steps,
        res.tokens_est,
        latency,
        res.stopped_reason,
        fails,
    )


def summarize(results: list[TaskResult]) -> dict[str, Any]:
    n = len(results)
    exp = sum(r.tool_expected for r in results)
    return {
        "tasks": n,
        "success_rate": sum(r.success for r in results) / n,
        "tool_accuracy": sum(r.tool_matched for r in results) / exp if exp else 1.0,
        "avg_steps": sum(r.steps for r in results) / n,
        "avg_tokens_est": sum(r.tokens_est for r in results) / n,
        "avg_latency_ms": sum(r.latency_ms for r in results) / n,
    }


# 延迟随机器变化，不参与回归判定，只报告
TOLERANCE = {"avg_tokens_est": 1.10, "avg_steps": 1.0}


def regressions(summary: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    out = [
        f"{k} {baseline[k]:.3f} -> {summary[k]:.3f}"
        for k in ("success_rate", "tool_accuracy")
        if summary[k] < baseline[k] - 1e-9
    ]
    for k, tol in TOLERANCE.items():
        if summary[k] > baseline[k] * tol + 1e-9:
            out.append(f"{k} {baseline[k]:.2f} -> {summary[k]:.2f}")
    if summary["tasks"] < baseline["tasks"]:
        out.append(f"tasks {baseline['tasks']} -> {summary['tasks']}")
    return out


def run_all(conn, eval_dir: Path = EVAL_DIR) -> tuple[list[TaskResult], dict[str, Any]]:
    seed(conn, eval_dir)
    results = [run_task(conn, t) for t in load_tasks(eval_dir)]
    return results, summarize(results)


def report_markdown(results, summary, baseline) -> str:
    lines = [
        "# Agent Eval 报告",
        "",
        "由 `eval/agent/run_eval.py` 生成（勿手改）。",
        "模型回合为脚本回放，工具在测试 PG 上真实执行；",
        "token 为字符数 / 4 的估算，不是计费口径；延迟为本机单次运行，不参与回归判定。",
        "因为模型决策固定，本报告衡量主循环、工具与护栏，不衡量真实模型的规划能力（未测）。",
        "",
        "| 指标 | 本次 | 基线 |",
        "|---|---|---|",
    ]
    lines.extend(
        f"| {k} | {summary[k]:.3g} | {baseline.get(k, '—'):.3g} |"
        for k in ("tasks", "success_rate", "tool_accuracy", "avg_steps", "avg_tokens_est")
    )
    lines.append(f"| avg_latency_ms | {summary['avg_latency_ms']:.2f} | 不比较 |")
    reg = regressions(summary, baseline)
    lines += ["", "回归：" + ("无" if not reg else "；".join(reg)), ""]
    lines += [
        "| 任务 | 类别 | 成功 | 工具 | 步数 | token | 停止原因 |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r.id} | {r.category} | {'✓' if r.success else '✗ ' + '; '.join(r.failures)} |"
            f" {r.tool_matched}/{r.tool_expected} | {r.steps} | {r.tokens_est} |"
            f" {r.stopped_reason} |"
        )
    return "\n".join(lines) + "\n"


def to_json(results) -> list[dict[str, Any]]:
    return [asdict(r) for r in results]
