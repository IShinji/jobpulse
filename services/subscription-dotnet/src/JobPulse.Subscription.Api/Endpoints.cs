using System.Net.Mail;
using System.Security.Claims;
using JobPulse.Subscription.Core;
using Microsoft.AspNetCore.Identity;
using Microsoft.EntityFrameworkCore;

namespace JobPulse.Subscription.Api;

internal static class Endpoints
{
    private const int MaxListItems = 50;
    private const int MaxTargetLength = 2048;

    public static void MapApi(this IEndpointRouteBuilder app)
    {
        var auth = app.MapGroup("/api/auth");
        auth.MapPost("/register", RegisterAsync);
        auth.MapPost("/login", LoginAsync);

        var subs = app.MapGroup("/api/subscriptions").RequireAuthorization();
        subs.MapGet("/", ListAsync);
        subs.MapPost("/", CreateAsync);
        subs.MapGet("/{id:guid}", GetAsync);
        subs.MapPut("/{id:guid}", UpdateAsync);
        subs.MapDelete("/{id:guid}", DeleteAsync);

        app.MapGet("/api/notifications", NotificationsAsync).RequireAuthorization();
    }

    private static Guid UserId(ClaimsPrincipal user) =>
        Guid.Parse(user.FindFirstValue(ClaimTypes.NameIdentifier) ?? user.FindFirstValue("sub") ?? throw new InvalidOperationException("缺少 sub"));

    private static IResult Invalid(string field, string message) =>
        Results.ValidationProblem(new Dictionary<string, string[]> { [field] = [message] });

    private static bool TryNormalizeEmail(string? raw, out string email)
    {
        email = (raw ?? "").Trim().ToLowerInvariant();
        return email.Length is > 0 and <= 320 && MailAddress.TryCreate(email, out var parsed) && parsed.Address == email && email.Contains('.', StringComparison.Ordinal);
    }

    private static async Task<IResult> RegisterAsync(
        Credentials body, SubscriptionDbContext db, IPasswordHasher<User> hasher, TokenService tokens, CancellationToken ct)
    {
        if (!TryNormalizeEmail(body.Email, out var email))
        {
            return Invalid("email", "邮箱格式不正确");
        }

        if (body.Password is not { Length: >= 8 and <= 128 } password)
        {
            return Invalid("password", "密码长度须为 8 到 128");
        }

        if (await db.Users.AnyAsync(u => u.Email == email, ct))
        {
            return Results.Problem("email already registered", statusCode: StatusCodes.Status409Conflict);
        }

        var user = new User { Id = Guid.NewGuid(), Email = email, CreatedAt = DateTimeOffset.UtcNow };
        user.PasswordHash = hasher.HashPassword(user, password);
        db.Users.Add(user);
        try
        {
            await db.SaveChangesAsync(ct);
        }
        catch (DbUpdateException)
        {
            // 并发注册同一邮箱：唯一索引兜底；其他数据库错误原样抛出
            db.ChangeTracker.Clear();
            if (await db.Users.AsNoTracking().AnyAsync(u => u.Email == email, ct))
            {
                return Results.Problem("email already registered", statusCode: StatusCodes.Status409Conflict);
            }

            throw;
        }

        var (token, expires) = tokens.Issue(user.Id, email);
        return Results.Json(new TokenResponse(user.Id, token, expires), ApiJsonContext.Default.TokenResponse, statusCode: StatusCodes.Status201Created);
    }

    private static async Task<IResult> LoginAsync(
        Credentials body, SubscriptionDbContext db, IPasswordHasher<User> hasher, TokenService tokens, CancellationToken ct)
    {
        if (!TryNormalizeEmail(body.Email, out var email) || string.IsNullOrEmpty(body.Password))
        {
            return Invalid("email", "邮箱或密码缺失");
        }

        var user = await db.Users.AsNoTracking().FirstOrDefaultAsync(u => u.Email == email, ct);
        if (user is null || hasher.VerifyHashedPassword(user, user.PasswordHash, body.Password) == PasswordVerificationResult.Failed)
        {
            return Results.Problem("bad credentials", statusCode: StatusCodes.Status401Unauthorized);
        }

        var (token, expires) = tokens.Issue(user.Id, email);
        return Results.Json(new TokenResponse(user.Id, token, expires), ApiJsonContext.Default.TokenResponse);
    }

    private static SubscriptionResponse ToResponse(SubscriptionEntity s) => new(
        s.Id, [.. s.Sources], [.. s.Keywords], [.. s.Cities], [.. s.Categories],
        s.Channel == NotificationChannel.Email ? "EMAIL" : "WEBHOOK", s.Target, s.Active, s.CreatedAt);

    private static string[] Clean(string[]? values) => [.. (values ?? []).Select(v => v.Trim())];

    /// <summary>校验请求体；通过时把规则写入 <paramref name="entity"/>。</summary>
    private static IResult? Apply(SubscriptionRequest r, SubscriptionEntity entity)
    {
        foreach (var (name, values) in new[] { ("sources", r.Sources), ("keywords", r.Keywords), ("cities", r.Cities), ("categories", r.Categories) })
        {
            if (values is not null && (values.Length > MaxListItems || values.Any(string.IsNullOrWhiteSpace)))
            {
                return Invalid(name, $"最多 {MaxListItems} 项，且不能有空白项");
            }
        }

        var channel = r.Channel switch
        {
            "EMAIL" => NotificationChannel.Email,
            "WEBHOOK" => NotificationChannel.Webhook,
            _ => (NotificationChannel?)null,
        };
        if (channel is null)
        {
            return Invalid("channel", "channel 必须是 EMAIL 或 WEBHOOK");
        }

        if (string.IsNullOrWhiteSpace(r.Target) || r.Target.Trim().Length > MaxTargetLength)
        {
            return Invalid("target", $"target 不能为空且不超过 {MaxTargetLength} 字符");
        }

        entity.Sources = Clean(r.Sources);
        entity.Keywords = Clean(r.Keywords);
        entity.Cities = Clean(r.Cities);
        entity.Categories = Clean(r.Categories);
        entity.Channel = channel.Value;
        entity.Target = r.Target.Trim();
        entity.Active = r.Active ?? true;
        return null;
    }

    private static async Task<IResult> ListAsync(ClaimsPrincipal user, SubscriptionDbContext db, CancellationToken ct)
    {
        var userId = UserId(user);
        var rows = await db.Subscriptions.AsNoTracking().Where(s => s.UserId == userId).OrderBy(s => s.CreatedAt).ToListAsync(ct);
        return Results.Json((SubscriptionResponse[])[.. rows.Select(ToResponse)], ApiJsonContext.Default.SubscriptionResponseArray);
    }

    private static async Task<IResult> CreateAsync(ClaimsPrincipal user, SubscriptionRequest body, SubscriptionDbContext db, CancellationToken ct)
    {
        var entity = new SubscriptionEntity { Id = Guid.NewGuid(), UserId = UserId(user), CreatedAt = DateTimeOffset.UtcNow };
        if (Apply(body, entity) is { } error)
        {
            return error;
        }

        db.Subscriptions.Add(entity);
        await db.SaveChangesAsync(ct);
        return Results.Json(ToResponse(entity), ApiJsonContext.Default.SubscriptionResponse, statusCode: StatusCodes.Status201Created);
    }

    private static async Task<IResult> GetAsync(Guid id, ClaimsPrincipal user, SubscriptionDbContext db, CancellationToken ct)
    {
        var userId = UserId(user);
        var s = await db.Subscriptions.AsNoTracking().FirstOrDefaultAsync(x => x.Id == id && x.UserId == userId, ct);
        return s is null ? Results.NotFound() : Results.Json(ToResponse(s), ApiJsonContext.Default.SubscriptionResponse);
    }

    private static async Task<IResult> UpdateAsync(Guid id, ClaimsPrincipal user, SubscriptionRequest body, SubscriptionDbContext db, CancellationToken ct)
    {
        var userId = UserId(user);
        var s = await db.Subscriptions.FirstOrDefaultAsync(x => x.Id == id && x.UserId == userId, ct);
        if (s is null)
        {
            return Results.NotFound();
        }

        if (Apply(body, s) is { } error)
        {
            return error;
        }

        await db.SaveChangesAsync(ct);
        return Results.Json(ToResponse(s), ApiJsonContext.Default.SubscriptionResponse);
    }

    private static async Task<IResult> DeleteAsync(Guid id, ClaimsPrincipal user, SubscriptionDbContext db, CancellationToken ct)
    {
        var userId = UserId(user);
        var deleted = await db.Subscriptions.Where(x => x.Id == id && x.UserId == userId).ExecuteDeleteAsync(ct);
        return deleted == 0 ? Results.NotFound() : Results.NoContent();
    }

    private static async Task<IResult> NotificationsAsync(ClaimsPrincipal user, SubscriptionDbContext db, CancellationToken ct, int limit = 50)
    {
        var userId = UserId(user);
        var n = Math.Clamp(limit, 1, 200);
        var rows = await db.Notifications.AsNoTracking().Where(x => x.UserId == userId)
            .OrderByDescending(x => x.CreatedAt).Take(n).ToListAsync(ct);
        var result = rows.Select(x => new NotificationResponse(
            x.Id, x.SubscriptionId, x.EventId, x.JobKey, EnumName(x.ChangeType), EnumName(x.Status), x.Attempts, x.CreatedAt, x.SentAt)).ToArray();
        return Results.Json(result, ApiJsonContext.Default.NotificationResponseArray);
    }

    private static string EnumName<T>(T value)
        where T : struct, Enum => Enum.IsDefined(value) ? value.ToString().ToUpperInvariant() : "UNKNOWN";
}
