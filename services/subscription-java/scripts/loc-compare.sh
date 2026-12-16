#!/usr/bin/env bash
# 统计 JPA 与 MyBatis-Plus 两套订阅持久层的代码行数（非空行、不含 package/import），可复现。
set -euo pipefail
cd "$(dirname "$0")/.."
count() { cat "$@" | grep -vE '^\s*$|^\s*(package|import) ' | wc -l | tr -d ' '; }
A=src/main/java/dev/jobpulse/subscription
echo "JPA   : $(count $A/api/Subscription.java $A/api/SubscriptionRepository.java) 行 (Subscription + SubscriptionRepository)"
echo "MP    : $(count $A/mybatis/MpSubscription.java $A/mybatis/MpSubscriptionMapper.java $A/mybatis/MpSubscriptionStore.java $A/mybatis/MpPersistenceConfig.java $A/mybatis/StringListTypeHandler.java $A/mybatis/UuidTypeHandler.java) 行 (实体 + Mapper + Store + 配置 + 2 个 TypeHandler)"
echo "注意：两套功能范围不同（MP 版额外有分页、批量、动态条件），见 docs/mybatis-vs-jpa.md"
