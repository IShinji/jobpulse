import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from temporalio.client import Client
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from jobpulse_temporal.activities import Activities
from jobpulse_temporal.workflow import ReportWorkflow

TASK_QUEUE = "jobpulse-report"


@pytest.fixture(scope="session")
async def env() -> AsyncIterator[WorkflowEnvironment]:
    async with await WorkflowEnvironment.start_time_skipping() as e:
        yield e


@pytest.fixture
def client(env: WorkflowEnvironment) -> Client:
    return env.client


def new_id() -> str:
    return f"wf-{uuid.uuid4().hex[:8]}"


@asynccontextmanager
async def run_worker(client: Client, acts: Activities) -> AsyncIterator[Worker]:
    w = Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[ReportWorkflow],
        activities=[acts.collect, acts.summarize, acts.publish],
        max_cached_workflows=0,  # 不缓存、不用 sticky 队列：模拟进程重启后只能靠历史重放
    )
    async with w:
        yield w
