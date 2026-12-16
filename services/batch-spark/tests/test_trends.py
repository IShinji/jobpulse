import datetime as dt
import importlib

from jobpulse_spark import rules
from jobpulse_spark.trends import aggregate, load_backup, week_starts

W1, W2, W3 = dt.date(2026, 11, 2), dt.date(2026, 11, 9), dt.date(2026, 11, 16)


def test_rules_reuse_ml_py_dictionary():
    classify = importlib.import_module("jobpulse_ml.classify")
    skills = importlib.import_module("jobpulse_ml.skills")

    assert rules.extract_skills is skills.extract_skills
    assert rules.classify is classify.classify
    assert rules.tag("Backend Engineer", "Go and Kafka") == ("backend", ["go", "kafka"])


def test_week_starts_covers_every_monday_in_range():
    assert week_starts("2026-11-02T10:00:00Z", "2026-11-20T00:00:00Z") == [W1, W2, W3]
    assert week_starts("2026-11-08T23:00:00Z", None) == [W1]
    assert week_starts(None, None) == []


def test_load_backup_joins_paras(spark, backup):
    rows = {r.key: r for r in load_backup(spark, backup).collect()}
    assert "Go and Kafka" in rows["s:1"].body and "Python, SQL" in rows["s:1"].body
    assert rows["s:2"].body.startswith("We use Go.")


def test_aggregate_week_skill_direction(spark, backup):
    out = {
        (r.week, r.skill, r.direction): (r.new_jobs, r.active_jobs)
        for r in aggregate(load_backup(spark, backup)).collect()
    }
    # s:1 首次出现在 W1，在线 W1..W3；s:2 首次出现 W2
    assert out[(W1, "go", "backend")] == (1, 1)
    assert out[(W2, "go", "backend")] == (1, 2)
    assert out[(W3, "go", "backend")] == (0, 1)
    assert out[(W1, "kafka", "backend")] == (1, 1)
    assert out[(W1, "react", "frontend")] == (1, 1)
    assert (W2, "react", "frontend") not in out
