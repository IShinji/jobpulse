from django.db.models import Sum

from trends.models import SkillTrend

# 列名走白名单，不拼用户输入（与 services/web/api/query.ts 的 METRIC_COL 对应）。
METRIC_FIELD = {"active": "active_jobs", "new": "new_jobs"}


def build_payload(metric: str | None, direction: str | None) -> dict[str, object]:
    key = "new" if metric == "new" else "active"
    qs = SkillTrend.objects.all()
    if direction:
        qs = qs.filter(direction=direction)
    points = (
        qs.values("week", "skill").annotate(count=Sum(METRIC_FIELD[key])).order_by("week", "skill")
    )
    directions = (
        SkillTrend.objects.order_by("direction").values_list("direction", flat=True).distinct()
    )
    return {"metric": key, "directions": list(directions), "points": list(points)}
