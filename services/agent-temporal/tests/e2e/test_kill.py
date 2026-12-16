"""真实进程测试：Temporal dev server + 子进程 worker，用 kill -9 杀 worker。

和 start_time_skipping 不同，这里服务器是真的 `temporal server start-dev`（由 temporalio 下载并拉起），
worker 是独立 OS 进程。默认随全量 pytest 运行；单独跑：`uv run pytest -m e2e tests/e2e`。
"""

import asyncio
import multiprocessing
import os
import signal
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from multiprocessing.process import BaseProcess
from pathlib import Path

import pytest
from temporalio.client import Client, WorkflowHandle
from temporalio.service import RPCError
from temporalio.testing import WorkflowEnvironment

from jobpulse_temporal.models import Options, ReportRequest, ReportResult
from jobpulse_temporal.workflow import ReportWorkflow

from . import worker_proc
from .worker_proc import TASK_QUEUE

pytestmark = pytest.mark.e2e

PORT = int(os.environ.get("E2E_TEMPORAL_PORT", "3441"))
PUBLISH_TIMEOUT_S = 3.0
WAIT_S = 60.0


@pytest.fixture(scope="module")
async def server() -> AsyncIterator[WorkflowEnvironment]:
    async with await WorkflowEnvironment.start_local(port=PORT, ui=False) as e:
        yield e


@pytest.fixture
def work_dir(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
def procs() -> Iterator[list[BaseProcess]]:
    started: list[BaseProcess] = []
    yield started
    for p in started:  # 只停自己起的子进程（按句柄）
        if p.is_alive():
            p.kill()
        p.join()


def spawn_worker(
    procs: list[BaseProcess],
    work_dir: Path,
    *,
    hang_after_publish: bool = False,
    hang_after_collect: bool = False,
    dedup_collect: bool = False,
) -> BaseProcess:
    # spawn 出来的子进程继承当前环境变量；kill -9 杀的是真实 OS 进程。
    os.environ["E2E_DIR"] = str(work_dir)
    os.environ["E2E_HANG_AFTER_PUBLISH"] = "1" if hang_after_publish else "0"
    os.environ["E2E_HANG_AFTER_COLLECT"] = "1" if hang_after_collect else "0"
    os.environ["E2E_DEDUP_COLLECT"] = "1" if dedup_collect else "0"
    p = multiprocessing.get_context("spawn").Process(
        target=worker_proc.run, args=(f"localhost:{PORT}",)
    )
    p.start()
    procs.append(p)
    return p


def lines(p: Path) -> list[str]:
    return p.read_text().splitlines() if p.exists() else []


async def until(cond, what: str) -> None:
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        if cond():
            return
        await asyncio.sleep(0.2)
    pytest.fail(f"超时未达成：{what}")


async def wait_step(h: WorkflowHandle, step: str) -> None:
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        try:
            if await h.query(ReportWorkflow.step) == step:
                return
        except RPCError:  # worker 尚未就绪时 query 会失败，稍后重试
            await asyncio.sleep(0.2)
            continue
        await asyncio.sleep(0.2)
    pytest.fail(f"超时未到步骤 {step}")


async def start(client: Client, opts: Options) -> WorkflowHandle:
    return await client.start_workflow(
        ReportWorkflow.run,
        ReportRequest("agent", opts),
        id=f"e2e-{uuid.uuid4().hex[:8]}",
        task_queue=TASK_QUEUE,
    )


async def test_kill9_while_awaiting_approval(
    server: WorkflowEnvironment, work_dir: Path, procs: list[BaseProcess]
) -> None:
    w1 = spawn_worker(procs, work_dir)
    h = await start(server.client, Options(initial_backoff_ms=50))
    await wait_step(h, "awaiting_approval")
    assert len(lines(work_dir / "collect.log")) == 1

    os.kill(w1.pid or 0, signal.SIGKILL)
    w1.join(timeout=10)
    assert w1.exitcode == -signal.SIGKILL

    spawn_worker(procs, work_dir)
    await asyncio.sleep(1)
    await wait_step(h, "awaiting_approval")
    await h.signal(ReportWorkflow.approve)
    res: ReportResult = await h.result()

    assert res.status == "published"
    assert len(lines(work_dir / "collect.log")) == 1  # collect 没有因换 worker 重跑
    assert len(lines(work_dir / "publish.log")) == 1


@pytest.mark.parametrize(("idempotent", "expected_effects"), [(True, 1), (False, 2)])
async def test_kill9_during_publish(
    server: WorkflowEnvironment,
    work_dir: Path,
    procs: list[BaseProcess],
    *,
    idempotent: bool,
    expected_effects: int,
) -> None:
    """发布副作用已落盘、回执前 worker 被 kill -9；新 worker 重试。有幂等键 1 次，对照（无键）2 次。"""
    opts = Options(
        initial_backoff_ms=50, start_to_close_s=PUBLISH_TIMEOUT_S, use_idempotency_key=idempotent
    )
    w1 = spawn_worker(procs, work_dir, hang_after_publish=True)
    h = await start(server.client, opts)
    await wait_step(h, "awaiting_approval")
    await h.signal(ReportWorkflow.approve)
    await until(lambda: len(lines(work_dir / "publish.log")) == 1, "副作用已落盘")

    os.kill(w1.pid or 0, signal.SIGKILL)
    w1.join(timeout=10)
    spawn_worker(procs, work_dir)
    res: ReportResult = await h.result()

    assert res.status == "published"
    assert len(lines(work_dir / "collect.log")) == 1
    assert len(lines(work_dir / "publish.log")) == expected_effects


@pytest.mark.parametrize(("dedup", "expected_effects"), [(False, 2), (True, 1)])
async def test_kill9_during_collect(
    server: WorkflowEnvironment,
    work_dir: Path,
    procs: list[BaseProcess],
    *,
    dedup: bool,
    expected_effects: int,
) -> None:
    """collect 副作用已落盘、返回前 worker 被 kill -9；新 worker 重试。

    collect 活动本身不带幂等键（activities.py），所以「有键」是下游（FileSource）按问题去重；
    与 compare/test_langgraph_fi.py 同口径：无去重时副作用 2 次。
    """
    opts = Options(initial_backoff_ms=50, start_to_close_s=PUBLISH_TIMEOUT_S)
    w1 = spawn_worker(procs, work_dir, hang_after_collect=True, dedup_collect=dedup)
    h = await start(server.client, opts)
    await until(lambda: len(lines(work_dir / "collect.log")) == 1, "collect 副作用已落盘")

    os.kill(w1.pid or 0, signal.SIGKILL)
    w1.join(timeout=10)
    spawn_worker(procs, work_dir, dedup_collect=dedup)
    await wait_step(h, "awaiting_approval")
    await h.signal(ReportWorkflow.approve)
    res: ReportResult = await h.result()

    assert res.status == "published"
    assert len(lines(work_dir / "collect.log")) == expected_effects
    assert len(lines(work_dir / "publish.log")) == 1
