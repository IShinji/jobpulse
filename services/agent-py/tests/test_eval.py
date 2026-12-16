"""Agent eval 回归：固定任务集全部通过，且指标不低于 eval/agent/baseline.json。"""

import json
import os

import psycopg
import pytest

from jobpulse_agent import evaluation


@pytest.fixture
def eval_conn():
    dsn = os.environ.get("JOBPULSE_PG_DSN")
    if not dsn:
        pytest.skip("需要 JOBPULSE_PG_DSN")
    with psycopg.connect(dsn, autocommit=True) as conn:
        yield conn


def test_task_set_covers_categories():
    tasks = evaluation.load_tasks()
    assert len(tasks) >= 10
    cats = {t["category"] for t in tasks}
    assert {"搜岗位", "读 JD", "技能趋势", "多步", "错误恢复"} <= cats


def test_regressions_detected():
    base = {
        "tasks": 10,
        "success_rate": 1.0,
        "tool_accuracy": 1.0,
        "avg_steps": 2.0,
        "avg_tokens_est": 100.0,
    }
    assert evaluation.regressions(dict(base, avg_latency_ms=1.0), base) == []
    worse = dict(base, success_rate=0.9, avg_tokens_est=120.0, avg_latency_ms=1.0)
    assert len(evaluation.regressions(worse, base)) == 2


def test_eval_against_baseline(eval_conn):
    results, summary = evaluation.run_all(eval_conn)
    failed = {r.id: r.failures for r in results if not r.success}
    assert not failed, failed
    baseline = json.loads((evaluation.EVAL_DIR / "baseline.json").read_text())
    assert evaluation.regressions(summary, baseline) == []
