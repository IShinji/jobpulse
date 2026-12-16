using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.Hosting;
using Testcontainers.MsSql;

namespace JobPulse.Subscription.Tests;

/// <summary>起一个真实的 SQL Server 容器（宿主端口 3451），再用它启动整个 Web 应用。</summary>
public sealed class ApiFactory : WebApplicationFactory<Program>, IAsyncLifetime
{
    private const string Image = "mcr.microsoft.com/mssql/server:2022-latest";
    private readonly MsSqlContainer _sql = new MsSqlBuilder(Image)
        .WithPortBinding(3451, 1433)
        .Build();

    public async ValueTask InitializeAsync() => await _sql.StartAsync();

    public override async ValueTask DisposeAsync()
    {
        await base.DisposeAsync();
        await _sql.DisposeAsync();
        GC.SuppressFinalize(this);
    }

    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        builder.UseSetting("SQL_CONNECTION", _sql.GetConnectionString());
        builder.UseSetting("JWT_SECRET", "test-secret-test-secret-test-secret-0123456789");
    }
}
