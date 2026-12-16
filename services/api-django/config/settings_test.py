from config import settings

globals().update({k: v for k, v in vars(settings).items() if k.isupper()})

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
TRENDS_MANAGED = True
MIGRATION_MODULES = {"trends": None}
CELERY_BROKER_URL = "memory://"
