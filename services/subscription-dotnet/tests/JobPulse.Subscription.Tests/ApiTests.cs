using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using JobPulse.Subscription.Core;
using Microsoft.Extensions.DependencyInjection;

namespace JobPulse.Subscription.Tests;

public sealed class ApiTests : IClassFixture<ApiFactory>
{
    private const string Password = "correct-horse";
    private static readonly string[] Boss = ["boss"];
    private static readonly string[] DotNet = [".NET"];
    private static readonly string[] Shanghai = ["Shanghai"];
    private static readonly string[] Golang = ["golang"];
    private static readonly string[] None = [];
    private readonly ApiFactory _factory;

    public ApiTests(ApiFactory factory) => _factory = factory;

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private static string NewEmail() => $"u{Guid.NewGuid():N}@example.org";

    private static async Task<HttpResponseMessage> SendAsync(HttpClient client, HttpMethod method, string url, object? body = null)
    {
        using var request = new HttpRequestMessage(method, url);
        if (body is not null)
        {
            request.Content = new StringContent(JsonSerializer.Serialize(body), Encoding.UTF8, "application/json");
        }

        return await client.SendAsync(request, Ct);
    }

    private static async Task<JsonElement> ReadAsync(HttpResponseMessage response)
    {
        using var doc = JsonDocument.Parse(await response.Content.ReadAsStringAsync(Ct));
        return doc.RootElement.Clone();
    }

    private static async Task<JsonElement> GetJsonAsync(HttpClient client, string url)
    {
        using var response = await SendAsync(client, HttpMethod.Get, url);
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        return await ReadAsync(response);
    }

    private async Task<(HttpClient Client, Guid UserId)> RegisterAsync()
    {
        var client = _factory.CreateClient();
        using var response = await SendAsync(client, HttpMethod.Post, "/api/auth/register", new { email = NewEmail(), password = Password });
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        var body = await ReadAsync(response);
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", body.GetProperty("token").GetString());
        return (client, body.GetProperty("userId").GetGuid());
    }

    private static object Body(string target = "https://hooks.example.org/a", string channel = "WEBHOOK") => new
    {
        sources = Boss,
        keywords = DotNet,
        cities = Shanghai,
        categories = None,
        channel,
        target,
    };

    private static async Task<Guid> CreateSubscriptionAsync(HttpClient client)
    {
        using var created = await SendAsync(client, HttpMethod.Post, "/api/subscriptions", Body());
        Assert.Equal(HttpStatusCode.Created, created.StatusCode);
        return (await ReadAsync(created)).GetProperty("subscriptionId").GetGuid();
    }

    [Fact]
    public async Task Register_DuplicateEmail_Returns409()
    {
        var email = NewEmail();
        using var client = _factory.CreateClient();
        using var first = await SendAsync(client, HttpMethod.Post, "/api/auth/register", new { email, password = Password });
        Assert.Equal(HttpStatusCode.Created, first.StatusCode);
        using var second = await SendAsync(client, HttpMethod.Post, "/api/auth/register", new { email = email.ToUpperInvariant(), password = Password });
        Assert.Equal(HttpStatusCode.Conflict, second.StatusCode);
    }

    [Theory]
    [InlineData("not-an-email", Password)]
    [InlineData("a@example.org", "short")]
    public async Task Register_InvalidInput_Returns400(string email, string password)
    {
        using var client = _factory.CreateClient();
        using var response = await SendAsync(client, HttpMethod.Post, "/api/auth/register", new { email, password });
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Login_WrongPassword_Returns401_RightPassword_ReturnsToken()
    {
        var email = NewEmail();
        using var client = _factory.CreateClient();
        using var register = await SendAsync(client, HttpMethod.Post, "/api/auth/register", new { email, password = Password });
        Assert.Equal(HttpStatusCode.Created, register.StatusCode);
        using var bad = await SendAsync(client, HttpMethod.Post, "/api/auth/login", new { email, password = "wrong-password" });
        Assert.Equal(HttpStatusCode.Unauthorized, bad.StatusCode);
        using var ok = await SendAsync(client, HttpMethod.Post, "/api/auth/login", new { email, password = Password });
        Assert.Equal(HttpStatusCode.OK, ok.StatusCode);
        Assert.False(string.IsNullOrEmpty((await ReadAsync(ok)).GetProperty("token").GetString()));
    }

    [Fact]
    public async Task Subscriptions_WithoutToken_Returns401()
    {
        using var client = _factory.CreateClient();
        using var response = await SendAsync(client, HttpMethod.Get, "/api/subscriptions");
        Assert.Equal(HttpStatusCode.Unauthorized, response.StatusCode);
    }

    [Fact]
    public async Task Subscriptions_Crud_RoundTrips()
    {
        var (client, _) = await RegisterAsync();
        using var owned = client;

        using var created = await SendAsync(client, HttpMethod.Post, "/api/subscriptions", Body());
        Assert.Equal(HttpStatusCode.Created, created.StatusCode);
        var first = await ReadAsync(created);
        var id = first.GetProperty("subscriptionId").GetGuid();
        Assert.True(first.GetProperty("active").GetBoolean());
        Assert.Equal("WEBHOOK", first.GetProperty("channel").GetString());
        Assert.Equal(".NET", first.GetProperty("keywords")[0].GetString());

        Assert.Equal(1, (await GetJsonAsync(client, "/api/subscriptions")).GetArrayLength());

        using var put = await SendAsync(client, HttpMethod.Put, $"/api/subscriptions/{id}", new
        {
            sources = None,
            keywords = Golang,
            cities = None,
            categories = None,
            channel = "EMAIL",
            target = "me@example.org",
            active = false,
        });
        Assert.Equal(HttpStatusCode.OK, put.StatusCode);
        var got = await GetJsonAsync(client, $"/api/subscriptions/{id}");
        Assert.Equal("EMAIL", got.GetProperty("channel").GetString());
        Assert.False(got.GetProperty("active").GetBoolean());
        Assert.Equal("golang", got.GetProperty("keywords")[0].GetString());
        Assert.Equal(0, got.GetProperty("sources").GetArrayLength());

        using var deleted = await SendAsync(client, HttpMethod.Delete, $"/api/subscriptions/{id}");
        Assert.Equal(HttpStatusCode.NoContent, deleted.StatusCode);
        using var gone = await SendAsync(client, HttpMethod.Get, $"/api/subscriptions/{id}");
        Assert.Equal(HttpStatusCode.NotFound, gone.StatusCode);
    }

    [Fact]
    public async Task Subscriptions_OtherUsersSubscription_Returns404()
    {
        var (alice, _) = await RegisterAsync();
        var (bob, _) = await RegisterAsync();
        using var a = alice;
        using var b = bob;
        var id = await CreateSubscriptionAsync(alice);

        using var get = await SendAsync(bob, HttpMethod.Get, $"/api/subscriptions/{id}");
        using var put = await SendAsync(bob, HttpMethod.Put, $"/api/subscriptions/{id}", Body());
        using var delete = await SendAsync(bob, HttpMethod.Delete, $"/api/subscriptions/{id}");
        using var aliceGet = await SendAsync(alice, HttpMethod.Get, $"/api/subscriptions/{id}");
        Assert.Equal(HttpStatusCode.NotFound, get.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, put.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, delete.StatusCode);
        Assert.Equal(HttpStatusCode.OK, aliceGet.StatusCode);
        Assert.Equal(0, (await GetJsonAsync(bob, "/api/subscriptions")).GetArrayLength());
    }

    [Theory]
    [InlineData("", "WEBHOOK")]
    [InlineData("https://hooks.example.org/a", "SMS")]
    public async Task Subscriptions_InvalidBody_Returns400(string target, string channel)
    {
        var (client, _) = await RegisterAsync();
        using var owned = client;
        using var response = await SendAsync(client, HttpMethod.Post, "/api/subscriptions", Body(target, channel));
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Notifications_ListsOnlyMine_NewestFirst_AndClampsLimit()
    {
        var (alice, aliceId) = await RegisterAsync();
        var (bob, _) = await RegisterAsync();
        using var a = alice;
        using var b = bob;
        var subscriptionId = await CreateSubscriptionAsync(alice);

        var now = DateTimeOffset.UtcNow;
        using (var scope = _factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<SubscriptionDbContext>();
            for (var i = 0; i < 3; i++)
            {
                db.Notifications.Add(new NotificationRecord
                {
                    Id = Guid.NewGuid(),
                    SubscriptionId = subscriptionId,
                    UserId = aliceId,
                    EventId = $"evt-{i}",
                    JobKey = "boss:1",
                    ChangeType = JobChangeType.Created,
                    Status = NotificationStatus.Sent,
                    Attempts = 1,
                    CreatedAt = now.AddMinutes(i),
                });
            }

            await db.SaveChangesAsync(Ct);
        }

        var mine = await GetJsonAsync(alice, "/api/notifications");
        Assert.Equal(3, mine.GetArrayLength());
        Assert.Equal("evt-2", mine[0].GetProperty("eventId").GetString());
        Assert.Equal("CREATED", mine[0].GetProperty("changeType").GetString());
        Assert.Equal("SENT", mine[0].GetProperty("status").GetString());
        Assert.Equal(1, (await GetJsonAsync(alice, "/api/notifications?limit=1")).GetArrayLength());
        Assert.Equal(1, (await GetJsonAsync(alice, "/api/notifications?limit=0")).GetArrayLength());
        Assert.Equal(0, (await GetJsonAsync(bob, "/api/notifications")).GetArrayLength());
    }

    [Fact]
    public async Task OpenApiDocument_IsServed()
    {
        using var client = _factory.CreateClient();
        using var response = await SendAsync(client, HttpMethod.Get, "/openapi/v1.json");
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Contains("/api/subscriptions", await response.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
    }
}
