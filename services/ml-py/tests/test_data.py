import sqlite3

from jobpulse_ml.data import click_stats, group_split, read_jobs, title_group


def _mk(tmp_path):
    db = tmp_path / "jobs.db"
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE paras (id INTEGER PRIMARY KEY, text TEXT);
        CREATE TABLE jobs (key TEXT PRIMARY KEY, source TEXT, title TEXT, category TEXT,
          recruit_type TEXT, description TEXT, requirement TEXT, online INTEGER,
          cities TEXT DEFAULT '', city TEXT DEFAULT '', desc_ids TEXT DEFAULT '',
          req_ids TEXT DEFAULT '');
        CREATE TABLE link_clicks (key TEXT, date TEXT, kind TEXT, clicks INTEGER);
        INSERT INTO paras VALUES (1, 'Build '), (2, 'APIs.'), (3, 'Go.');
        INSERT INTO jobs VALUES ('T:1','TikTok','Backend Engineer - Ads','R&D','Full',
          '', '', 1, '["Seattle"]', '', '1,2', '3');
        INSERT INTO jobs VALUES ('T:2','TikTok','Backend Engineer - Live','R&D','Full',
          'inline desc', 'inline req', 0, '', 'SJ', '', '');
        INSERT INTO link_clicks VALUES ('T:1','2026-10-01','default',2),
          ('T:1','2026-10-02','official',1), ('T:9','2026-10-02','default',1);
        """
    )
    con.commit()
    con.close()
    return db


def test_read_jobs_joins_paras(tmp_path):
    db = _mk(tmp_path)
    jobs = {j["key"]: j for j in read_jobs(db, source="TikTok", online_only=False)}
    assert jobs["T:1"]["description"] == "Build APIs."
    assert jobs["T:1"]["requirement"] == "Go."
    assert jobs["T:2"]["description"] == "inline desc"
    assert list(read_jobs(db, source="TikTok")) and len(list(read_jobs(db, "TikTok"))) == 1


def test_click_stats(tmp_path):
    s = click_stats(_mk(tmp_path))
    assert s["rows"] == 3 and s["clicks"] == 4 and s["distinct_jobs"] == 2
    assert s["by_kind"]["default"]["clicks"] == 3
    assert s["has_user_or_session"] is False
    assert s["has_impressions"] is False


def test_title_group_strips_team_suffix_and_level():
    assert title_group("Backend Engineer - Ads") == title_group("Backend Engineer - Live")
    assert title_group("Senior Backend Engineer (TikTok Shop)") == title_group("Backend Engineer")


def test_group_split_no_leak():
    jobs = [{"key": str(i), "title": t} for i, t in enumerate(["A - x", "A - y", "B", "C", "D"])]
    tr, te = group_split(jobs, test_frac=0.4, seed=0)
    g_tr = {title_group(j["title"]) for j in tr}
    g_te = {title_group(j["title"]) for j in te}
    assert not g_tr & g_te
    assert len(tr) + len(te) == 5
    assert group_split(jobs, 0.4, 0) == (tr, te)  # 固定种子可复现
