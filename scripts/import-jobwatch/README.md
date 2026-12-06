# import-jobwatch

把 tt-job-watch 的 SQLite 备份（只读打开）导入 Postgres `jobs` 表（表结构见 `migrations/0001_jobs.sql`），
按 `desc_ids` / `req_ids` 的顺序拼接 `paras.text` 重建 JD 全文。重复导入按 `key` upsert，幂等。

```sh
pip install -r requirements.txt
python -m pytest -q                                   # 单元测试；设 JOBPULSE_PG_DSN 时加跑 Postgres 集成测试
gunzip -c jobs-YYYY-MM-DD.db.gz > /某个临时目录/jobs.db   # 备份不要放进仓库
python importer.py /某个临时目录/jobs.db --dsn postgresql://jobpulse:jobpulse-dev@localhost:15432/jobpulse
```

试导记录（2026-12-05 备份，本机 compose Postgres）：56,984 条，约 7.8 秒；其中 43 条在源库里既无段落 ID 也无 description，导入后 JD 为空。
