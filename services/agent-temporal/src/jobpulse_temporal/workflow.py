from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

from .models import Options, PublishInput, ReportRequest, ReportResult

with workflow.unsafe.imports_passed_through():
    from .activities import Activities


@workflow.defn
class ReportWorkflow:
    """收集岗位 -> 摘要 -> 等人工审批 -> 发布。每步落进 Temporal 历史，崩溃后从断点继续。"""

    def __init__(self) -> None:
        self._decision: bool | None = None
        self._step = "init"

    @workflow.signal
    def approve(self) -> None:
        self._decision = True

    @workflow.signal
    def reject(self) -> None:
        self._decision = False

    @workflow.query
    def step(self) -> str:
        return self._step

    @workflow.run
    async def run(self, req: ReportRequest) -> ReportResult:
        opts: Options = req.options
        retry = RetryPolicy(
            initial_interval=timedelta(milliseconds=opts.initial_backoff_ms),
            backoff_coefficient=2.0,
            maximum_attempts=opts.max_attempts,
        )
        timeout = timedelta(seconds=opts.start_to_close_s)

        self._step = "collect"
        jobs = await workflow.execute_activity_method(
            Activities.collect, req.question, start_to_close_timeout=timeout, retry_policy=retry
        )
        self._step = "summarize"
        report = await workflow.execute_activity_method(
            Activities.summarize, jobs, start_to_close_timeout=timeout, retry_policy=retry
        )

        self._step = "awaiting_approval"
        try:
            await workflow.wait_condition(
                lambda: self._decision is not None,
                timeout=timedelta(seconds=opts.approval_timeout_s),
            )
        except TimeoutError:
            self._step = "expired"
            return ReportResult("expired", report, None)
        if not self._decision:
            self._step = "rejected"
            return ReportResult("rejected", report, None)

        self._step = "publish"
        # 幂等键只由工作流 id 决定：重试、worker 崩溃重放都复用同一个键。
        key = f"{workflow.info().workflow_id}:publish"
        published = await workflow.execute_activity_method(
            Activities.publish,
            PublishInput(key, report, opts.use_idempotency_key),
            start_to_close_timeout=timeout,
            retry_policy=retry,
        )
        self._step = "done"
        return ReportResult("published", report, published)
