"""独立 worker 进程入口：python -m tests.e2e.worker_proc <temporal 地址>。"""

import asyncio
import sys

from temporalio.client import Client
from temporalio.worker import Worker

from jobpulse_temporal.workflow import ReportWorkflow

from .procs import build_activities

TASK_QUEUE = "jobpulse-e2e"


async def main(address: str) -> None:
    client = await Client.connect(address)
    acts = build_activities()
    async with Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[ReportWorkflow],
        activities=[acts.collect, acts.summarize, acts.publish],
    ):
        await asyncio.Event().wait()


def run(address: str) -> None:
    asyncio.run(main(address))


if __name__ == "__main__":
    run(sys.argv[1])
