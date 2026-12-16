namespace JobPulse.Subscription.Core;

/// <summary>对应 jobpulse.v1.NotificationChannel（数值与契约一致）。</summary>
public enum NotificationChannel : short
{
    Email = 1,
    Webhook = 2,
}

/// <summary>对应 jobpulse.v1.JobChangeType。</summary>
public enum JobChangeType : short
{
    Unspecified = 0,
    Created = 1,
    Updated = 2,
    Removed = 3,
}

/// <summary>对应 jobpulse.v1.NotificationStatus。</summary>
public enum NotificationStatus : short
{
    Unspecified = 0,
    Pending = 1,
    Sent = 2,
    Failed = 3,
}

public sealed class User
{
    public Guid Id { get; set; }

    public string Email { get; set; } = "";

    public string PasswordHash { get; set; } = "";

    public DateTimeOffset CreatedAt { get; set; }
}

public sealed class SubscriptionEntity
{
    public Guid Id { get; set; }

    public Guid UserId { get; set; }

    public IReadOnlyList<string> Sources { get; set; } = [];

    public IReadOnlyList<string> Keywords { get; set; } = [];

    public IReadOnlyList<string> Cities { get; set; } = [];

    public IReadOnlyList<string> Categories { get; set; } = [];

    public NotificationChannel Channel { get; set; }

    public string Target { get; set; } = "";

    public bool Active { get; set; } = true;

    public DateTimeOffset CreatedAt { get; set; }
}

public sealed class NotificationRecord
{
    public Guid Id { get; set; }

    public Guid SubscriptionId { get; set; }

    public Guid UserId { get; set; }

    public string EventId { get; set; } = "";

    public string JobKey { get; set; } = "";

    public JobChangeType ChangeType { get; set; }

    public NotificationStatus Status { get; set; }

    public int Attempts { get; set; }

    public DateTimeOffset CreatedAt { get; set; }

    public DateTimeOffset? SentAt { get; set; }
}
