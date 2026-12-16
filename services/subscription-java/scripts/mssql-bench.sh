#!/usr/bin/env bash
# 可复现的查询优化对照：在本机 Docker 起 SQL Server 2022，造 N 条订阅，
# 对比「有/无 keyword 索引」时 usp_match_subscriptions 的逻辑读与耗时。
# 用法：DOCKER_HOST=... scripts/mssql-bench.sh [N=200000]
set -euo pipefail
N="${1:-200000}"
NAME="jp-mssql-bench-$$"
PW='Bench-pass-123!'
RES="$(cd "$(dirname "$0")/../src/main/resources/mssql" && pwd)"
SQLCMD=/opt/mssql-tools18/bin/sqlcmd
cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker run -d --name "$NAME" -e ACCEPT_EULA=Y -e "MSSQL_SA_PASSWORD=$PW" -p 127.0.0.1:3461:1433 \
  mcr.microsoft.com/mssql/server:2022-latest >/dev/null
for _ in $(seq 1 60); do
  docker exec "$NAME" $SQLCMD -C -S localhost -U sa -P "$PW" -Q "SELECT 1" >/dev/null 2>&1 && break; sleep 2
done
run() { docker exec -i "$NAME" $SQLCMD -C -S localhost -U sa -P "$PW" -d "${DB:-master}" "$@"; }
run -Q "IF DB_ID('bench') IS NULL CREATE DATABASE bench" >/dev/null
export DB=bench
run < "$RES/001_schema.sql" >/dev/null
run < "$RES/002_procedures.sql" >/dev/null
run -Q "
SET NOCOUNT ON;
;WITH n AS (SELECT TOP ($N) ROW_NUMBER() OVER (ORDER BY (SELECT 1)) AS i FROM sys.all_objects a CROSS JOIN sys.all_objects b)
INSERT dbo.subscriptions(subscription_id,user_id,channel,target,active)
SELECT NEWID(), NEWID(), 1, N'x@example.org', CASE WHEN i % 10 = 0 THEN 0 ELSE 1 END FROM n;
-- 每个订阅 1 个关键词（kw0..kw999，均匀分布），其中 1/3 另限定一个城市
INSERT dbo.subscription_keywords(subscription_id,keyword)
SELECT subscription_id, CONCAT(N'kw', ABS(CHECKSUM(subscription_id)) % 1000) FROM dbo.subscriptions;
INSERT dbo.subscription_cities(subscription_id,city)
SELECT subscription_id, N'上海' FROM dbo.subscriptions WHERE ABS(CHECKSUM(subscription_id)) % 3 = 0;
UPDATE STATISTICS dbo.subscriptions; UPDATE STATISTICS dbo.subscription_keywords; UPDATE STATISTICS dbo.subscription_cities;
SELECT 'subscriptions' t, COUNT(*) c FROM dbo.subscriptions;"
run -Q "
CREATE OR ALTER PROCEDURE dbo.usp_match_subscriptions_naive @keyword NVARCHAR(100), @city NVARCHAR(100) AS
BEGIN SET NOCOUNT ON;
SELECT s.subscription_id, s.user_id, s.channel, s.target FROM dbo.subscriptions s
WHERE s.active = 1
  AND (NOT EXISTS (SELECT 1 FROM dbo.subscription_keywords k WHERE k.subscription_id = s.subscription_id)
       OR EXISTS (SELECT 1 FROM dbo.subscription_keywords k WHERE k.subscription_id = s.subscription_id AND k.keyword = @keyword))
  AND (NOT EXISTS (SELECT 1 FROM dbo.subscription_cities c WHERE c.subscription_id = s.subscription_id)
       OR EXISTS (SELECT 1 FROM dbo.subscription_cities c WHERE c.subscription_id = s.subscription_id AND c.city = @city));
END;" >/dev/null
probe() { printf "SET STATISTICS IO ON; SET STATISTICS TIME ON;\nEXEC %s N'kw7', N'上海';" "$1"; }
echo "=== 优化前：旧写法（相关子查询）、无 keyword 索引 ==="
run -Q "$(probe dbo.usp_match_subscriptions_naive)" 2>&1 | grep -E "subscription_keywords|subscription_cities|subscriptions'|CPU time" | tail -6
run -Q "$(probe dbo.usp_match_subscriptions)" 2>&1 | grep -E "subscription_keywords|subscription_cities|subscriptions'|CPU time" | tail -6 | sed "s/^/[新写法、仍无索引] /"
run < "$RES/003_indexes.sql" >/dev/null
echo "=== 优化后：集合式写法 + ix_subscription_keywords_keyword ==="
run -Q "$(probe dbo.usp_match_subscriptions)" 2>&1 | grep -E "subscription_keywords|subscription_cities|subscriptions'|CPU time" | tail -6
echo "=== 结果一致性（两种写法返回行数）==="
run -h -1 -Q "SET NOCOUNT ON; DECLARE @a TABLE(i UNIQUEIDENTIFIER,u UNIQUEIDENTIFIER,c SMALLINT,t NVARCHAR(512)); DECLARE @b TABLE(i UNIQUEIDENTIFIER,u UNIQUEIDENTIFIER,c SMALLINT,t NVARCHAR(512));
INSERT @a EXEC dbo.usp_match_subscriptions_naive N'kw7', N'上海'; INSERT @b EXEC dbo.usp_match_subscriptions N'kw7', N'上海';
SELECT (SELECT COUNT(*) FROM @a) AS naive_rows, (SELECT COUNT(*) FROM @b) AS new_rows, (SELECT COUNT(*) FROM (SELECT i FROM @a EXCEPT SELECT i FROM @b) d) AS diff;"
