import datetime as dt

import pytest
from rest_framework.test import APIClient

from trends.models import SkillTrend

W1 = dt.date(2026, 12, 7)
W2 = dt.date(2026, 12, 14)


@pytest.fixture
def client() -> APIClient:
    return APIClient()


@pytest.fixture
def rows(db: None) -> None:
    del db
    data = [
        (W1, "python", "backend", 3, 10),
        (W1, "python", "ml", 1, 4),
        (W1, "go", "backend", 2, 6),
        (W2, "python", "backend", 5, 12),
    ]
    SkillTrend.objects.bulk_create(
        SkillTrend(week=w, skill=s, direction=d, new_jobs=n, active_jobs=a)
        for w, s, d, n, a in data
    )


def test_default_sums_active_sorted(client: APIClient, rows: None) -> None:
    del rows
    res = client.get("/api/trends")
    assert res.status_code == 200
    assert res.json() == {
        "metric": "active",
        "directions": ["backend", "ml"],
        "points": [
            {"week": "2026-12-07", "skill": "go", "count": 6},
            {"week": "2026-12-07", "skill": "python", "count": 14},
            {"week": "2026-12-14", "skill": "python", "count": 12},
        ],
    }


def test_metric_new_uses_new_jobs(client: APIClient, rows: None) -> None:
    del rows
    body = client.get("/api/trends", {"metric": "new"}).json()
    assert body["metric"] == "new"
    assert body["points"][1] == {"week": "2026-12-07", "skill": "python", "count": 4}


def test_unknown_metric_falls_back(client: APIClient, rows: None) -> None:
    del rows
    assert client.get("/api/trends", {"metric": "x; DROP TABLE"}).json()["metric"] == "active"


def test_direction_filters_points_not_directions(client: APIClient, rows: None) -> None:
    del rows
    body = client.get("/api/trends", {"direction": "ml"}).json()
    assert body["directions"] == ["backend", "ml"]
    assert body["points"] == [{"week": "2026-12-07", "skill": "python", "count": 4}]


def test_empty_table(client: APIClient, db: None) -> None:
    del db
    assert client.get("/api/trends").json() == {"metric": "active", "directions": [], "points": []}


def test_write_methods_405(client: APIClient, rows: None) -> None:
    del rows
    assert client.post("/api/trends", {}, format="json").status_code == 405
    assert client.delete("/api/trends").status_code == 405
