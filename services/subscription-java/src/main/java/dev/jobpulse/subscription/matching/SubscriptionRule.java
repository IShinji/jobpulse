package dev.jobpulse.subscription.matching;

import java.util.List;

/** 订阅匹配条件：字段之间 AND，列表内 OR，空列表 = 不限。 */
public record SubscriptionRule(List<String> sources, List<String> keywords, List<String> cities, List<String> categories) {}
