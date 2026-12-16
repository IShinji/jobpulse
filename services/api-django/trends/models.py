from django.conf import settings
from django.db import models


class SkillTrend(models.Model):
    """对应 migrations/0005_skill_trends.sql 的 skill_trends（Spark 批写入，这里只读）。"""

    pk = models.CompositePrimaryKey("week", "skill", "direction")
    week = models.DateField()
    skill = models.TextField()
    direction = models.TextField()
    new_jobs = models.IntegerField(default=0)
    active_jobs = models.IntegerField(default=0)
    source = models.TextField(default="")
    computed_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "skill_trends"
        managed = settings.TRENDS_MANAGED

    def __str__(self) -> str:
        return f"{self.week} {self.skill} {self.direction}"
