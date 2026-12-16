"""最小配置：只读 skill_trends，不用 admin / session / auth。全部来自环境变量。"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-not-for-production")
DEBUG = os.environ.get("DJANGO_DEBUG") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "rest_framework",
    "trends",
]
MIDDLEWARE = ["django.middleware.common.CommonMiddleware"]
ROOT_URLCONF = "config.urls"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True

# 生产指向与 FastAPI/Node 版同一个 Postgres（表由 migrations/0005_skill_trends.sql 建，Django 不管理）；
# 没配 JOBPULSE_PG_NAME 时退回本地 sqlite，方便无依赖地起来看看。
if os.environ.get("JOBPULSE_PG_NAME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["JOBPULSE_PG_NAME"],
            "HOST": os.environ.get("JOBPULSE_PG_HOST", "localhost"),
            "PORT": os.environ.get("JOBPULSE_PG_PORT", "5432"),
            "USER": os.environ.get("JOBPULSE_PG_USER", ""),
            "PASSWORD": os.environ.get("JOBPULSE_PG_PASSWORD", ""),
        },
    }
else:
    DATABASES = {
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "dev.sqlite3"}
    }

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}

# Celery：Redis 作 broker；无结果后端（任务只写缓存）。
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")

# 表由 SQL 迁移管理；仅测试里让 Django 建表。
TRENDS_MANAGED = False
