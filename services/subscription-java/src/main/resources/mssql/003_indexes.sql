-- 优化：按「关键词」反查订阅，原来只有 (subscription_id, keyword) 主键，反查要扫全表。
-- 前后对照见 docs/sqlserver-optimization.md 与 scripts/mssql-bench.sh。
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_subscription_keywords_keyword')
CREATE INDEX ix_subscription_keywords_keyword ON dbo.subscription_keywords (keyword) INCLUDE (subscription_id);
