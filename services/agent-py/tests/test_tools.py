from jobpulse_agent import tools


def test_search_jobs_full_text_online_only(pg_conn):
    hits = tools.search_jobs(pg_conn, "kafka")
    assert {h["key"] for h in hits} == {"tt:1", "bd:3"}
    assert all(h["url"].startswith("https://") for h in hits)


def test_search_jobs_ilike_fallback_for_symbols(pg_conn):
    # "TypeScript" 全文检索可命中；"Type" 前缀只能靠 ILIKE 兜底
    hits = tools.search_jobs(pg_conn, "Type")
    assert [h["key"] for h in hits] == ["tt:2"]


def test_search_jobs_filters_and_limit(pg_conn):
    hits = tools.search_jobs(pg_conn, "kafka", tools.SearchOptions(source="bytedance", limit=5))
    assert [h["key"] for h in hits] == ["bd:3"]
    assert len(tools.search_jobs(pg_conn, "engineer", tools.SearchOptions(limit=1))) == 1


def test_read_jd(pg_conn):
    jd = tools.read_jd(pg_conn, "tt:1")
    assert jd["title"] == "Backend Engineer - Go"
    assert "Kafka" in jd["requirement"]
    assert tools.read_jd(pg_conn, "nope") is None


def test_skill_trends_counts_online_jobs(pg_conn):
    out = tools.skill_trends(pg_conn, ["Kafka", "Go", "Rust"])
    counts = {r["skill"]: r["jobs"] for r in out}
    assert counts == {"Kafka": 2, "Go": 1, "Rust": 0}
    assert out[0]["skill"] == "Kafka"  # 降序
