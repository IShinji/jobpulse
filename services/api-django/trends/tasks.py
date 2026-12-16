from celery import shared_task
from django.core.cache import cache
from django.db import OperationalError

from trends.services import build_payload

CACHE_KEY = "trends:snapshot"


class TrendSourceError(Exception):
    """读取趋势数据源（数仓表）暂时失败，可重试。"""


def load_snapshot() -> dict[str, object]:
    try:
        return build_payload("active", None)
    except OperationalError as exc:
        raise TrendSourceError(str(exc)) from exc


@shared_task(
    autoretry_for=(TrendSourceError,),
    retry_backoff=2,  # 第 n 次重试等待 2 * 2**n 秒：2、4、8、16
    retry_backoff_max=60,
    retry_jitter=False,  # 关抖动，退避秒数可断言；生产可打开以错开重试
    max_retries=4,
)
def refresh_trend_snapshot() -> int:
    """重算趋势快照写入缓存，返回点数。Spark 批作业完成后触发。"""
    snapshot = load_snapshot()
    cache.set(CACHE_KEY, snapshot, timeout=3600)
    return len(snapshot["points"])
