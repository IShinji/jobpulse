"""LangGraph 对照实现的故障注入（与 tests/e2e/test_kill.py 同口径：真实子进程 + kill -9，副作用写文件）。

不需要 Temporal 服务；依赖 `uv sync --group compare`。
"""

import multiprocessing
import os
import signal
import time
from collections.abc import Callable, Iterator
from multiprocessing.process import BaseProcess
from pathlib import Path

import pytest

from compare import langgraph_flow

pytestmark = pytest.mark.compare
WAIT_S = 60.0
CFG = {"configurable": {"thread_id": "t"}}


@pytest.fixture
def procs() -> Iterator[list[BaseProcess]]:
    started: list[BaseProcess] = []
    yield started
    for p in started:  # 只停自己起的子进程
        if p.is_alive():
            p.kill()
        p.join()


@pytest.fixture
def spawn(
    monkeypatch: pytest.MonkeyPatch, procs: list[BaseProcess], tmp_path: Path
) -> Callable[..., BaseProcess]:
    def _spawn(
        phase: str, *, idempotent: bool = True, hang: str = "", fail_collect: int = 0
    ) -> BaseProcess:
        monkeypatch.setenv("CMP_THREAD", "t")
        monkeypatch.setenv("CMP_IDEMPOTENT", "1" if idempotent else "0")
        monkeypatch.setenv("CMP_HANG", hang)
        monkeypatch.setenv("CMP_FAIL_COLLECT", str(fail_collect))
        p = multiprocessing.get_context("spawn").Process(
            target=langgraph_flow.run_phase, args=(phase, str(tmp_path))
        )
        p.start()
        procs.append(p)
        return p

    return _spawn


def lines(p: Path) -> list[str]:
    return p.read_text().splitlines() if p.exists() else []


def until(cond: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        if cond():
            return
        time.sleep(0.2)
    pytest.fail(f"超时未达成：{what}")


def kill9(p: BaseProcess) -> None:
    os.kill(p.pid or 0, signal.SIGKILL)
    p.join(10)
    assert p.exitcode == -signal.SIGKILL


def state(root: Path):
    return langgraph_flow.build(root, "t", idempotent=True, hang="").get_state(CFG)


def test_interrupt_then_new_process_resumes(spawn, tmp_path: Path) -> None:
    spawn("start").join(WAIT_S)
    assert state(tmp_path).next == ("approve",)
    spawn("resume").join(WAIT_S)
    assert len(lines(tmp_path / "collect.log")) == 1
    assert len(lines(tmp_path / "publish.log")) == 1


@pytest.mark.parametrize(("idempotent", "effects"), [(True, 1), (False, 2)])
def test_kill9_during_publish(spawn, tmp_path: Path, *, idempotent: bool, effects: int) -> None:
    spawn("start", idempotent=idempotent).join(WAIT_S)
    p = spawn("resume", idempotent=idempotent, hang="publish")
    until(lambda: len(lines(tmp_path / "publish.log")) == 1, "副作用已落盘")
    kill9(p)
    spawn("resume", idempotent=idempotent).join(WAIT_S)
    assert len(lines(tmp_path / "collect.log")) == 1
    assert len(lines(tmp_path / "publish.log")) == effects


def test_no_auto_recovery_after_kill9(spawn, tmp_path: Path) -> None:
    """进程被杀后没有任何东西自动接手：checkpoint 停在 publish 之前，直到调用方再次 invoke。"""
    spawn("start").join(WAIT_S)
    p = spawn("resume", hang="publish")
    until(lambda: len(lines(tmp_path / "publish.log")) == 1, "副作用已落盘")
    kill9(p)
    time.sleep(3)
    s = state(tmp_path)
    assert s.next == ("publish",)
    assert "published_id" not in s.values


def test_kill9_during_collect_reruns_node(spawn, tmp_path: Path) -> None:
    """collect 副作用已发生、节点未完成时被杀：恢复后整个节点重跑（collect 2 次）。"""
    p = spawn("start", hang="collect")
    until(lambda: len(lines(tmp_path / "collect.log")) == 1, "collect 副作用已落盘")
    kill9(p)
    spawn("start").join(WAIT_S)
    assert state(tmp_path).next == ("approve",)
    assert len(lines(tmp_path / "collect.log")) == 2


def test_node_retry_policy_recovers_transient_failure(spawn, tmp_path: Path) -> None:
    spawn("start", fail_collect=2).join(WAIT_S)
    assert state(tmp_path).next == ("approve",)
    assert len(lines(tmp_path / "collect.log")) == 3  # 前 2 次抛错也各留下一次副作用
