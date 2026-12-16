using JobPulse.Subscription.Core;

namespace JobPulse.Subscription.Tests;

public sealed class SubscriptionMatcherTests
{
    private static readonly JobInfo Job = new(
        "boss",
        ["Shanghai", "Hangzhou"],
        "backend",
        "Senior .NET Engineer",
        "Build ASP.NET Core services",
        "Experience with SQL Server");

    private static SubscriptionRule Rule(
        string[]? sources = null, string[]? keywords = null, string[]? cities = null, string[]? categories = null) =>
        new(sources ?? [], keywords ?? [], cities ?? [], categories ?? []);

    [Fact]
    public void Matches_EmptyRule_MatchesEverything() =>
        Assert.True(SubscriptionMatcher.Matches(Rule(), Job));

    [Fact]
    public void Matches_ListIsOr_FieldsAreAnd()
    {
        Assert.True(SubscriptionMatcher.Matches(Rule(cities: ["beijing", "hangzhou"], sources: ["BOSS"]), Job));
        Assert.False(SubscriptionMatcher.Matches(Rule(cities: ["beijing"], sources: ["boss"]), Job));
        Assert.False(SubscriptionMatcher.Matches(Rule(cities: ["shanghai"], sources: ["lagou"]), Job));
    }

    [Theory]
    [InlineData("senior")]
    [InlineData("ASP.NET")]
    [InlineData("sql server")]
    public void Matches_KeywordInTitleDescriptionOrRequirement_CaseInsensitive(string keyword) =>
        Assert.True(SubscriptionMatcher.Matches(Rule(keywords: [keyword]), Job));

    [Fact]
    public void Matches_KeywordAbsent_ReturnsFalse() =>
        Assert.False(SubscriptionMatcher.Matches(Rule(keywords: ["golang"]), Job));

    [Fact]
    public void Matches_BlankEntriesAreIgnored() =>
        Assert.True(SubscriptionMatcher.Matches(Rule(keywords: ["  ", ""]), Job));

    [Fact]
    public void Matches_CategoryMismatch_ReturnsFalse() =>
        Assert.False(SubscriptionMatcher.Matches(Rule(categories: ["frontend"]), Job));
}
