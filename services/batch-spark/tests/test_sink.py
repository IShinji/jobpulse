import datetime as dt

from jobpulse_spark.sink import UPSERT, write_rows


class FakeCur:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append(("execute", sql, params))

    def executemany(self, sql, seq):
        self.calls.append(("many", sql, list(seq)))


def test_write_rows_replaces_run_window_and_upserts():
    cur = FakeCur()
    rows = [(dt.date(2026, 11, 2), "go", "backend", 1, 2)]
    write_rows(cur, rows, source="backup:2026-12-05")
    kinds = [c[0] for c in cur.calls]
    assert kinds == ["execute", "many"]
    assert "DELETE FROM skill_trends" in cur.calls[0][1]
    assert cur.calls[1][1] == UPSERT
    assert cur.calls[1][2] == [(dt.date(2026, 11, 2), "go", "backend", 1, 2, "backup:2026-12-05")]
