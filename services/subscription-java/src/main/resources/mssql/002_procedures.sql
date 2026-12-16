-- 存储过程：找出匹配某个职位事件的启用订阅。
-- 语义同 SubscriptionMatcher：关键词列表内 OR、空列表 = 不限；城市同理；字段之间 AND。
-- 写法是「集合式」：先分别求出 关键词命中 / 城市命中 的候选集（命中 + 该字段为空即不限），再求交，
-- 避免对每个订阅各做一次相关子查询（旧写法见 scripts/mssql-bench.sh 里的 usp_match_subscriptions_naive）。
CREATE OR ALTER PROCEDURE dbo.usp_match_subscriptions
    @keyword NVARCHAR(100),
    @city    NVARCHAR(100)
AS
BEGIN
    SET NOCOUNT ON;
    SELECT s.subscription_id, s.user_id, s.channel, s.target
    FROM dbo.subscriptions s
    JOIN (SELECT subscription_id FROM dbo.subscription_keywords WHERE keyword = @keyword
          UNION
          SELECT s2.subscription_id FROM dbo.subscriptions s2
          LEFT JOIN dbo.subscription_keywords k ON k.subscription_id = s2.subscription_id
          WHERE k.subscription_id IS NULL) kw ON kw.subscription_id = s.subscription_id
    JOIN (SELECT subscription_id FROM dbo.subscription_cities WHERE city = @city
          UNION
          SELECT s3.subscription_id FROM dbo.subscriptions s3
          LEFT JOIN dbo.subscription_cities c ON c.subscription_id = s3.subscription_id
          WHERE c.subscription_id IS NULL) ct ON ct.subscription_id = s.subscription_id
    WHERE s.active = 1;
END;
