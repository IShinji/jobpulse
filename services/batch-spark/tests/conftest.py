import sqlite3

import pytest


@pytest.fixture(scope="session")
def spark():
    from jobpulse_spark.trends import make_spark

    s = make_spark(app="test", shuffle_partitions=2)
    yield s
    s.stop()


@pytest.fixture
def backup(tmp_path):
    """最小 tt-job-watch 备份：JD 正文由 desc_ids/req_ids → paras 拼出。"""
    db = tmp_path / "jobs.db"
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE paras (id INTEGER PRIMARY KEY, text TEXT);
        CREATE TABLE jobs (key TEXT PRIMARY KEY, source TEXT, title TEXT, description TEXT,
          requirement TEXT, first_seen TEXT, last_seen TEXT, online INTEGER,
          desc_ids TEXT DEFAULT '', req_ids TEXT DEFAULT '');
        INSERT INTO paras VALUES (1, 'Build services in Go and Kafka. '), (2, 'Python, SQL');
        INSERT INTO jobs VALUES
          ('s:1','S','Backend Engineer','', '',
           '2026-11-02T10:00:00Z','2026-11-20T00:00:00Z',0,'1','2'),
          ('s:2','S','Backend Engineer','We use Go.', 'Python', '2026-11-10T10:00:00Z',
           '2026-11-10T12:00:00Z',1,'',''),
          ('s:3','S','Frontend Engineer','React and TypeScript', '', '2026-11-03T00:00:00Z',
           '2026-11-03T01:00:00Z',1,'','');
        """
    )
    con.commit()
    con.close()
    return db
