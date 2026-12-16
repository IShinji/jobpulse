namespace JobPulse.Subscription.Core;

/// <summary>订阅匹配条件：字段之间 AND，列表内 OR，空列表 = 不限。</summary>
public sealed record SubscriptionRule(
    IReadOnlyList<string> Sources,
    IReadOnlyList<string> Keywords,
    IReadOnlyList<string> Cities,
    IReadOnlyList<string> Categories);

/// <summary>参与匹配的岗位字段（对应 jobpulse.v1.Job 的子集）。</summary>
public sealed record JobInfo(
    string Source,
    IReadOnlyList<string> Cities,
    string Category,
    string Title,
    string Description,
    string Requirement);

/// <summary>纯函数匹配器，与 subscription-java 的 SubscriptionMatcher 同语义：大小写不敏感，关键词在标题 + JD 里做子串匹配。</summary>
public static class SubscriptionMatcher
{
    public static bool Matches(SubscriptionRule rule, JobInfo job)
    {
        ArgumentNullException.ThrowIfNull(rule);
        ArgumentNullException.ThrowIfNull(job);
        return AnyEquals(rule.Sources, [job.Source])
            && AnyEquals(rule.Cities, job.Cities)
            && AnyEquals(rule.Categories, [job.Category])
            && AnyKeyword(rule.Keywords, job);
    }

    private static List<string> Clean(IReadOnlyList<string> values) =>
        [.. values.Where(s => !string.IsNullOrWhiteSpace(s)).Select(s => s.Trim().ToLowerInvariant())];

    private static bool AnyEquals(IReadOnlyList<string> wanted, IReadOnlyList<string> actual)
    {
        var w = Clean(wanted);
        return w.Count == 0 || actual.Any(a => w.Contains(a.Trim().ToLowerInvariant()));
    }

    private static bool AnyKeyword(IReadOnlyList<string> keywords, JobInfo job)
    {
        var k = Clean(keywords);
        if (k.Count == 0)
        {
            return true;
        }

        var text = $"{job.Title}\n{job.Description}\n{job.Requirement}".ToLowerInvariant();
        return k.Any(word => text.Contains(word, StringComparison.Ordinal));
    }
}
