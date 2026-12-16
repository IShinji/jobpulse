using JobPulse.Subscription.Api;
using JobPulse.Subscription.Core;
using Microsoft.AspNetCore.Authentication.JwtBearer;
using Microsoft.AspNetCore.Identity;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;
using Microsoft.IdentityModel.Tokens;

var builder = WebApplication.CreateBuilder(args);

builder.Services.ConfigureHttpJsonOptions(o => o.SerializerOptions.TypeInfoResolverChain.Insert(0, ApiJsonContext.Default));
builder.Services.AddDbContext<SubscriptionDbContext>((sp, o) =>
    o.UseSqlServer(sp.GetRequiredService<IConfiguration>()["SQL_CONNECTION"]
        ?? throw new InvalidOperationException("需要 SQL_CONNECTION")));
builder.Services.AddSingleton<IPasswordHasher<User>, PasswordHasher<User>>();
builder.Services.AddSingleton<TokenService>();
builder.Services.AddOpenApi();
builder.Services.AddAuthentication(JobPulseAuth.Scheme).AddJwtBearer(JobPulseAuth.Scheme);
builder.Services.AddSingleton<IConfigureOptions<JwtBearerOptions>, JobPulseAuth>();
builder.Services.AddAuthorization();

var app = builder.Build();

using (var scope = app.Services.CreateScope())
{
    await scope.ServiceProvider.GetRequiredService<SubscriptionDbContext>().Database.EnsureCreatedAsync();
}

app.UseAuthentication();
app.UseAuthorization();
app.MapOpenApi();
app.MapApi();
await app.RunAsync();

namespace JobPulse.Subscription.Api
{
    /// <summary>JWT 校验参数在选项实例化时读取配置（测试里的 UseSetting 在构建之后才生效）。</summary>
    internal sealed class JobPulseAuth : IConfigureNamedOptions<JwtBearerOptions>
    {
        public const string Scheme = JwtBearerDefaults.AuthenticationScheme;
        private readonly IConfiguration _configuration;

        public JobPulseAuth(IConfiguration configuration) => _configuration = configuration;

        public void Configure(string? name, JwtBearerOptions options)
        {
            if (name != Scheme)
            {
                return;
            }

            options.MapInboundClaims = false;
            options.TokenValidationParameters = new TokenValidationParameters
            {
                ValidIssuer = TokenService.IssuerName,
                ValidateAudience = false,
                IssuerSigningKey = TokenService.KeyFrom(_configuration),
                ValidAlgorithms = [SecurityAlgorithms.HmacSha256],
                NameClaimType = "sub",
            };
        }

        public void Configure(JwtBearerOptions options) => Configure(Scheme, options);
    }
}
