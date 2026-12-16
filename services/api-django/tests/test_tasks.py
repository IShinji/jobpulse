from unittest import mock

import pytest
from celery.utils.time import get_exponential_backoff_interval
from django.core.cache import cache

from config.celery import app
from trends import tasks
from trends.tasks import TrendSourceError, refresh_trend_snapshot


@pytest.fixture(autouse=True)
def eager() -> None:
    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = False
    cache.clear()


def test_task_backoff_config() -> None:
    task = refresh_trend_snapshot
    assert task.autoretry_for == (TrendSourceError,)
    assert task.retry_backoff == 2
    assert task.retry_backoff_max == 60
    assert task.retry_jitter is False
    assert task.max_retries == 4


def test_success_caches_snapshot(db: None) -> None:
    del db
    with mock.patch.object(tasks, "load_snapshot", return_value={"points": [1, 2, 3]}):
        assert refresh_trend_snapshot.apply().get() == 3
    assert cache.get(tasks.CACHE_KEY) == {"points": [1, 2, 3]}


def test_failure_retries_with_exponential_backoff() -> None:
    delays: list[int] = []
    real_retry = refresh_trend_snapshot.retry

    def spy(*args: object, **kwargs: object) -> None:
        delays.append(kwargs["countdown"])
        return real_retry(*args, **kwargs)

    with (
        mock.patch.object(tasks, "load_snapshot", side_effect=TrendSourceError("down")) as load,
        mock.patch.object(refresh_trend_snapshot, "retry", side_effect=spy),
    ):
        result = refresh_trend_snapshot.apply()
    assert result.failed()
    assert isinstance(result.result, TrendSourceError)
    assert load.call_count == 5  # 首次 + 4 次重试
    # 第 5 次调用 retry 时已超 max_retries，Celery 直接抛原异常，不再排队；前 4 个是真正排队的退避秒数。
    assert delays == [2, 4, 8, 16, 32]
    assert delays == [
        get_exponential_backoff_interval(2, n, 60, full_jitter=False) for n in range(5)
    ]


def test_recovers_midway(db: None) -> None:
    del db
    effects = [TrendSourceError("a"), TrendSourceError("b"), {"points": []}]
    with mock.patch.object(tasks, "load_snapshot", side_effect=effects) as load:
        assert refresh_trend_snapshot.apply().get() == 0
    assert load.call_count == 3


def test_unexpected_error_not_retried() -> None:
    with mock.patch.object(tasks, "load_snapshot", side_effect=ValueError("bug")) as load:
        result = refresh_trend_snapshot.apply()
    assert isinstance(result.result, ValueError)
    assert load.call_count == 1
