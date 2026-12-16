using System.Text.Json;
using System.Text.Json.Serialization;

namespace JobPulse.Subscription.Api;

public sealed record Credentials(string? Email, string? Password);

public sealed record TokenResponse(Guid UserId, string Token, DateTimeOffset ExpiresAt);

/// <summary>字段之间 AND、列表内 OR、空列表 = 不限；active 缺省为 true；channel 取 EMAIL 或 WEBHOOK。</summary>
public sealed record SubscriptionRequest(
    string[]? Sources,
    string[]? Keywords,
    string[]? Cities,
    string[]? Categories,
    string? Channel,
    string? Target,
    bool? Active);

public sealed record SubscriptionResponse(
    Guid SubscriptionId,
    string[] Sources,
    string[] Keywords,
    string[] Cities,
    string[] Categories,
    string Channel,
    string Target,
    bool Active,
    DateTimeOffset CreatedAt);

public sealed record NotificationResponse(
    Guid NotificationId,
    Guid SubscriptionId,
    string EventId,
    string JobKey,
    string ChangeType,
    string Status,
    int Attempts,
    DateTimeOffset CreatedAt,
    DateTimeOffset? SentAt);

[JsonSourceGenerationOptions(JsonSerializerDefaults.Web)]
[JsonSerializable(typeof(Credentials))]
[JsonSerializable(typeof(TokenResponse))]
[JsonSerializable(typeof(SubscriptionRequest))]
[JsonSerializable(typeof(SubscriptionResponse))]
[JsonSerializable(typeof(SubscriptionResponse[]))]
[JsonSerializable(typeof(NotificationResponse[]))]
[JsonSerializable(typeof(Microsoft.AspNetCore.Mvc.ProblemDetails))]
[JsonSerializable(typeof(Microsoft.AspNetCore.Http.HttpValidationProblemDetails))]
internal sealed partial class ApiJsonContext : JsonSerializerContext;
