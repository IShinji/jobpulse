-- SQL Server 版订阅表（规范化：SQL Server 没有数组类型，关键词/城市拆成子表）。幂等。
IF OBJECT_ID(N'dbo.subscriptions', N'U') IS NULL
CREATE TABLE dbo.subscriptions (
    subscription_id UNIQUEIDENTIFIER NOT NULL PRIMARY KEY,
    user_id         UNIQUEIDENTIFIER NOT NULL,
    channel         SMALLINT NOT NULL,
    target          NVARCHAR(512) NOT NULL DEFAULT N'',
    active          BIT NOT NULL DEFAULT 1,
    created_at      DATETIMEOFFSET(3) NOT NULL DEFAULT SYSDATETIMEOFFSET()
);
IF OBJECT_ID(N'dbo.subscription_keywords', N'U') IS NULL
CREATE TABLE dbo.subscription_keywords (
    subscription_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.subscriptions(subscription_id) ON DELETE CASCADE,
    keyword         NVARCHAR(100) NOT NULL,
    PRIMARY KEY (subscription_id, keyword)
);
IF OBJECT_ID(N'dbo.subscription_cities', N'U') IS NULL
CREATE TABLE dbo.subscription_cities (
    subscription_id UNIQUEIDENTIFIER NOT NULL REFERENCES dbo.subscriptions(subscription_id) ON DELETE CASCADE,
    city            NVARCHAR(100) NOT NULL,
    PRIMARY KEY (subscription_id, city)
);
