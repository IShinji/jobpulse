# 多架构（linux/amd64 + linux/arm64）：基础镜像与全部依赖都有 arm64 轮子。
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.6 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY . .
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
EXPOSE 8000
# web：gunicorn；worker 用同一镜像覆盖命令：celery -A config worker -l info
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000"]
