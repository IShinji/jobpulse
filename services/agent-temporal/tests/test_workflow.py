import asyncio

import pytest
from temporalio.client import Client, WorkflowFailureError

from jobpulse_temporal.activities import Activities
from jobpulse_temporal.models import Options, ReportRequest
from jobpulse_temporal.ports import InMemorySink
from jobpulse_temporal.workflow import ReportWorkflow

from .conftest import TASK_QUEUE, new_id, run_worker
from .faults import AckLostSink, FlakySource

FAST = Options(initial_backoff_ms=10)


async def start(client: Client, opts: Options = FAST, wf_id: str | None = None):
    return await client.start_workflow(
        ReportWorkflow.run,
        ReportRequest("agent", opts),
        id=wf_id or new_id(),
        task_queue=TASK_QUEUE,
    )


async def test_approve_publishes_once(client: Client) -> None:
    sink = InMemorySink()
    async with run_worker(client, Activities(FlakySource(), sink)):
        h = await start(client)
        await wait_for_step(h, "awaiting_approval")
        await h.signal(ReportWorkflow.approve)
        res = await h.result()
    assert res.status == "published"
    assert len(sink.effects) == 1


async def test_reject_does_not_publish(client: Client) -> None:
    sink = InMemorySink()
    async with run_worker(client, Activities(FlakySource(), sink)):
        h = await start(client)
        await wait_for_step(h, "awaiting_approval")
        await h.signal(ReportWorkflow.reject)
        res = await h.result()
    assert res.status == "rejected"
    assert sink.effects == []


async def test_approval_timeout_expires(client: Client) -> None:
    sink = InMemorySink()
    async with run_worker(client, Activities(FlakySource(), sink)):
        h = await start(client, Options(initial_backoff_ms=10, approval_timeout_s=3600))
        res = await h.result()  # 时间跳跃：不用真等一小时
    assert res.status == "expired"
    assert sink.effects == []


async def test_duplicate_approve_signal_publishes_once(client: Client) -> None:
    sink = InMemorySink()
    async with run_worker(client, Activities(FlakySource(), sink)):
        h = await start(client)
        await wait_for_step(h, "awaiting_approval")
        await h.signal(ReportWorkflow.approve)
        await h.signal(ReportWorkflow.approve)
        res = await h.result()
    assert res.status == "published"
    assert len(sink.effects) == 1


async def test_tool_failure_is_retried(client: Client) -> None:
    src = FlakySource(fail_times=2)
    async with run_worker(client, Activities(src, InMemorySink())):
        h = await start(client)
        await wait_for_step(h, "awaiting_approval")
        await h.signal(ReportWorkflow.approve)
        res = await h.result()
    assert res.status == "published"
    assert src.calls == 3


async def test_control_without_retry_tool_failure_fails(client: Client) -> None:
    """对照：把重试关掉（max_attempts=1），同样的故障必须让工作流失败。"""
    src = FlakySource(fail_times=2)
    async with run_worker(client, Activities(src, InMemorySink())):
        h = await start(client, Options(max_attempts=1))
        with pytest.raises(WorkflowFailureError):
            await h.result()
    assert src.calls == 1


async def test_tool_timeout_is_retried(client: Client) -> None:
    src = FlakySource(slow_first=True)
    async with run_worker(client, Activities(src, InMemorySink())):
        h = await start(client, Options(initial_backoff_ms=10, start_to_close_s=1))
        await wait_for_step(h, "awaiting_approval")
        await h.signal(ReportWorkflow.approve)
        res = await h.result()
    assert res.status == "published"
    assert src.calls == 2


async def test_lost_ack_publish_is_idempotent(client: Client) -> None:
    sink = AckLostSink()
    async with run_worker(client, Activities(FlakySource(), sink)):
        h = await start(client)
        await wait_for_step(h, "awaiting_approval")
        await h.signal(ReportWorkflow.approve)
        res = await h.result()
    assert res.status == "published"
    assert sink.calls == 2  # 确实被重试过
    assert len(sink.effects) == 1


async def test_control_without_idempotency_key_duplicates(client: Client) -> None:
    """对照：幂等键每次尝试都换（模拟没做幂等），同样的回执丢失会重复发布。"""
    sink = AckLostSink()
    async with run_worker(client, Activities(FlakySource(), sink)):
        h = await start(client, Options(initial_backoff_ms=10, use_idempotency_key=False))
        await wait_for_step(h, "awaiting_approval")
        await h.signal(ReportWorkflow.approve)
        await h.result()
    assert len(sink.effects) == 2


async def test_worker_crash_resumes_without_redoing_steps(client: Client) -> None:
    """worker 在等审批时消失，另一个 worker（全新进程状态）接手：不重跑已完成的步骤，只发布一次。"""
    src = FlakySource()
    sink = InMemorySink()
    wf_id = new_id()
    async with run_worker(client, Activities(src, sink)):
        h = await start(client, wf_id=wf_id)
        await wait_for_step(h, "awaiting_approval")
    # 第一个 worker 已退出；审批在没有 worker 时到达
    await h.signal(ReportWorkflow.approve)
    src2 = FlakySource()
    async with run_worker(client, Activities(src2, sink)):
        res = await h.result()
    assert res.status == "published"
    assert src.calls == 1
    assert src2.calls == 0  # collect 没有被重跑
    assert len(sink.effects) == 1


async def wait_for_step(handle, step: str) -> None:
    for _ in range(300):
        if await handle.query(ReportWorkflow.step) == step:
            return
        await asyncio.sleep(0.05)
    msg = f"工作流没有进入步骤 {step}"
    raise AssertionError(msg)
