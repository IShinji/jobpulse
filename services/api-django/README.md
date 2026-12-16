# services/api-django

补课服务（Issue #41）：用 **Django + DRF** 重写 `/api/trends`，并加一个带**重试 + 指数退避**的 **Celery** 任务。独立小服务，不接入现有生产路径。

## 选了哪个接口，为什么
仓库里没有 FastAPI 服务；现有只读 HTTP 接口在 `services/web/api/query.ts`（Node，`/api/stats`、`/api/jobs`、`/api/trends`）。选 `/api/trends`：
- 只读、单表（`migrations/0005_skill_trends.sql` 的 `skill_trends`），不依赖 pgvector 等扩展；
- 有可对照的行为（`metric` 白名单回退、`direction` 过滤但 `directions` 列全部、按周+技能聚合排序）；
- 数据由 Spark 批作业整表替换，正好对应「批作业后刷新快照」这个 Celery 任务场景。

## 做法
- `trends/models.py`：`SkillTrend` 映射已有表（复合主键、`managed` 由 `TRENDS_MANAGED` 控制，生产为 False，表仍由 SQL 迁移管）。
- `trends/services.py`：聚合查询（ORM `Sum`，列名走白名单），`trends/views.py`：`APIView` + `TrendsSerializer`，只开放 GET/HEAD/OPTIONS，其余 DRF 回 405。
- `trends/tasks.py`：`refresh_trend_snapshot`，数据源暂时失败（`OperationalError` 转成 `TrendSourceError`）时 `autoretry_for` + `retry_backoff=2`（等待 2、4、8、16 秒，上限 60）+ `max_retries=4`；`retry_jitter=False` 让退避可断言，生产可打开。其他异常不重试。
- Redis 作 broker（`CELERY_BROKER_URL`）；测试用 `task_always_eager`，不需要 Redis。

## 怎么跑
```sh
cd services/api-django
uv sync --python 3.12
uv run pytest -q                                                  # 11 个测试，无需 Redis / Postgres
PY_DIR=../../services/api-django bash ../../scripts/baseline/lint-python.sh check   # ruff select=ALL
# 起服务（Postgres 用 JOBPULSE_PG_NAME/HOST/PORT/USER/PASSWORD；不设则退回本地 sqlite，需自己建 skill_trends 表）
uv run gunicorn config.wsgi:application --bind 127.0.0.1:3411
uv run celery -A config worker -l info                            # 需要 Redis
```
镜像：`docker buildx build --platform linux/arm64 .`（基础镜像与依赖均有 arm64 轮子）。

## 与 Node 版（query.ts）对照
| 点 | Node `query.ts` | Django/DRF |
|---|---|---|
| 路由/方法限制 | 手写 `handle` 分派 | `APIView` + `http_method_names`，405 由框架给 |
| SQL | 手拼 + `$n` 参数 | ORM `values().annotate(Sum())`，参数化由 ORM 负责 |
| 输出形状 | 手写对象 | Serializer 声明（字段类型即文档） |
| 异步任务 | 无 | Celery + Redis |
本服务只实现 `/api/trends`，没有 `/api/jobs`、`/api/stats`。

## 依赖版本（查 PyPI，2026-12-15，均为当日最新稳定版并用 `==` 锁定）
Django 6.1.4、djangorestframework 3.18.3、celery 5.7.0（`[redis]` extra）、psycopg 3.3.2、gunicorn 27.0.1、pytest 9.2.0、pytest-django 4.14.0。Ruff 用基线固定的 0.17.6（PyPI 最新为 0.17.7，随基线版本升级）。

## 未测
- 真实 Redis broker 与真实 worker 的端到端重试（只测了 eager 模式下的重试次数与 `countdown`）；
- 对真实 Postgres 的查询（测试与冒烟用 sqlite）；
- 性能：未测，不给数字。
